"""Phase 2: volatility backtest. QLIKE per model, Diebold-Mariano against EWMA."""

from __future__ import annotations

import multiprocessing
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from functools import partial
from typing import Any

import numpy as np
import pandas as pd

from nifty.config import Settings, resolve
from nifty.data.universe import stock_tickers, survivorship_label
from nifty.data.validate import load_events
from nifty.evaluation.stats import diebold_mariano, qlike
from nifty.evaluation.walkforward import walk_forward_sigma
from nifty.features.returns import returns_panel
from nifty.models.volatility import EWMA, Garch, GjrGarch, RollingStd, VolModel
from nifty.runinfo import run_metadata, write_json

BASELINE = "ewma"

_MP = multiprocessing.get_context("forkserver")


def _factories(s: Settings) -> dict[str, Callable[[], VolModel]]:
    v = s.volatility
    return {
        "rolling20": partial(RollingStd, v.rolling_window),
        "ewma": partial(EWMA, v.ewma_lambda),
        "garch_t": partial(Garch, v.return_scale),
        "gjr_garch_t": partial(GjrGarch, v.return_scale),
    }


def _one_ticker(ticker: str, r: pd.Series, s: Settings, sessions: pd.DatetimeIndex) -> pd.DataFrame:
    frames = []
    for name, factory in _factories(s).items():
        f = walk_forward_sigma(
            factory, r, s.walk_forward.min_train_days, s.walk_forward.refit_every, sessions
        )
        f["model"] = name
        f["ticker"] = ticker
        frames.append(f)
    return pd.concat(frames, ignore_index=True)


def development_returns(s: Settings, tickers: list[str], end: date | None = None) -> pd.DataFrame:
    """Session log returns from history_start to the end of development data. The
    final test window is excluded here, at the source; only the one-off final test
    passes a later ``end``."""
    return returns_panel(
        resolve(s.data.raw_dir),
        tickers,
        s.data.history_start,
        end or s.development_end,
        load_events(resolve(s.data.events_file)),
    )


def run_vol_forecasts(s: Settings, rets: pd.DataFrame, workers: int = 8) -> pd.DataFrame:
    sessions = pd.DatetimeIndex(rets.index)
    with ProcessPoolExecutor(max_workers=workers, mp_context=_MP) as ex:
        futures = [
            ex.submit(_one_ticker, t, rets[t], s, sessions)
            for t in rets.columns
            if rets[t].notna().sum() > s.walk_forward.min_train_days + 1
        ]
        parts = [f.result() for f in futures]
    out = pd.concat(parts, ignore_index=True)
    out["lower_80"] = out["mean"] - out["z80"] * out["sigma"]
    out["upper_80"] = out["mean"] + out["z80"] * out["sigma"]
    return out


def common_rows(fc: pd.DataFrame) -> pd.DataFrame:
    """Keep (ticker, target_date) pairs that every model forecast, so all models are
    scored on identical days."""
    n_models = fc["model"].nunique()
    ok = fc.dropna(subset=["sigma"]).groupby(["ticker", "target_date"])["model"].transform("size")
    return fc.loc[fc["sigma"].notna() & (ok == n_models)].copy()


def daily_loss(fc: pd.DataFrame) -> pd.DataFrame:
    """QLIKE per row, then the mean across stocks for each day (sessions x models).

    Stocks move together, so the daily cross-sectional average, not each
    stock-day, is the unit of evidence."""
    fc = fc.assign(loss=qlike(fc["sigma"].to_numpy() ** 2, fc["ret"].to_numpy() ** 2))
    return fc.pivot_table(index="target_date", columns="model", values="loss", aggfunc="mean")


def summarise(fc: pd.DataFrame, baseline: str = BASELINE) -> dict[str, Any]:
    fc = common_rows(fc)
    daily = daily_loss(fc)
    per_stock = (
        fc.assign(loss=qlike(fc["sigma"].to_numpy() ** 2, fc["ret"].to_numpy() ** 2))
        .groupby(["model", "ticker"])["loss"]
        .mean()
        .unstack("model")
    )
    rows = []
    for m in daily.columns:
        dm = diebold_mariano(daily[m].to_numpy(), daily[baseline].to_numpy())
        rows.append(
            {
                "model": m,
                "mean_qlike": float(daily[m].mean()),
                "diff_vs_ewma": dm.mean_diff,
                "dm_stat": dm.stat if m != baseline else None,
                "p_two_sided": dm.p_two_sided if m != baseline else None,
                "p_better_than_ewma": dm.p_model_better if m != baseline else None,
                "share_stocks_beating_ewma": float((per_stock[m] < per_stock[baseline]).mean()),
            }
        )
    rows.sort(key=lambda x: float(x["mean_qlike"]))  # type: ignore[arg-type]
    return {
        "n_days": len(daily),
        "n_stocks": int(fc["ticker"].nunique()),
        "n_forecasts_per_model": int(len(fc) / fc["model"].nunique()),
        "first_target": str(daily.index.min().date()),
        "last_target": str(daily.index.max().date()),
        "table": rows,
        "best_model": rows[0]["model"],
    }


def run_vol_backtest(s: Settings) -> dict[str, Any]:
    tickers = stock_tickers(resolve(s.data.membership_file))
    rets = development_returns(s, [*tickers, s.data.index_symbol])
    fc = run_vol_forecasts(s, rets)
    out_dir = resolve(s.data.raw_dir).parent / "backtest"
    out_dir.mkdir(parents=True, exist_ok=True)
    fc.to_parquet(out_dir / "vol_forecasts.parquet")

    stocks = fc[fc["ticker"] != s.data.index_symbol]
    index = fc[fc["ticker"] == s.data.index_symbol]
    report = run_metadata(
        s,
        phase=2,
        universe_label=survivorship_label(resolve(s.data.membership_file)),
        period="development only (final test window excluded)",
        loss="QLIKE = ln(sigma^2) + r^2/sigma^2, averaged across stocks per day",
        test="Diebold-Mariano with Newey-West variance and HLN correction, vs EWMA",
        stocks=summarise(stocks),
        index=summarise(index),
    )
    reports = resolve(s.data.reports_dir)
    write_json(reports / "volatility_backtest.json", report)
    (reports / "volatility_backtest.md").write_text(render(report), encoding="utf-8")
    return report


def _fmt(x: float | None, nd: int = 4) -> str:
    return "–" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{nd}f}"


def render(rep: dict[str, Any]) -> str:
    out = [
        "# Volatility backtest (Phase 2)",
        "",
        f"- Git commit `{rep['git_commit']}`, created {rep['created_utc']} UTC",
        f"- Universe: {rep['universe_label']}",
        f"- Period: {rep['period']}",
        f"- Loss: {rep['loss']}",
        f"- Test: {rep['test']}",
    ]
    for key, title in (("stocks", "NIFTY 50 stocks"), ("index", "NIFTY 50 index")):
        r = rep[key]
        out += [
            "",
            f"## {title}",
            "",
            f"{r['n_stocks']} series, {r['n_days']} days "
            f"({r['first_target']} to {r['last_target']}), "
            f"{r['n_forecasts_per_model']} forecasts per model.",
            "",
            "| model | mean QLIKE | diff vs EWMA | DM stat | p (two-sided) | p (beats EWMA) "
            "| stocks beating EWMA |",
            "|---|---|---|---|---|---|---|",
        ]
        for row in r["table"]:
            out.append(
                f"| {row['model']} | {_fmt(row['mean_qlike'])} | {_fmt(row['diff_vs_ewma'])} "
                f"| {_fmt(row['dm_stat'], 2)} | {_fmt(row['p_two_sided'])} "
                f"| {_fmt(row['p_better_than_ewma'])} "
                f"| {row['share_stocks_beating_ewma']:.0%} |"
            )
    out += [
        "",
        "QLIKE is shown for returns in decimals, so values are negative; lower is better.",
        "Every model is scored on identical (stock, day) pairs.",
    ]
    return "\n".join(out) + "\n"
