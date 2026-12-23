"""Phase 6: all models on identical dates, with inference time."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd

from nifty.config import Settings, resolve
from nifty.data.universe import stock_tickers, survivorship_label
from nifty.evaluation.stats import diebold_mariano, interval_score, qlike
from nifty.evaluation.vol_backtest import _factories, development_returns
from nifty.evaluation.walkforward import walk_forward_sigma
from nifty.models.foundation import CONTAMINATION_LABEL, CONTEXT, QUANTILE_FNS
from nifty.models.volatility import Z80_NORMAL
from nifty.runinfo import run_metadata, write_json

EVERY_NTH_DAY = 5


def _classical_rows(s: Settings) -> pd.DataFrame:
    """Phase-2 forecasts (parametric ranges) plus the Phase-3 ACI ranges."""
    bt = resolve(s.data.raw_dir).parent / "backtest"
    vol = pd.read_parquet(bt / "vol_forecasts.parquet")
    vol = vol[vol["ticker"] != s.data.index_symbol]
    keep = [
        "model",
        "ticker",
        "made_on",
        "target_date",
        "mean",
        "sigma",
        "ret",
        "lower_80",
        "upper_80",
    ]
    rows = [vol[keep]]
    rng = pd.read_parquet(bt / "range_forecasts.parquet")
    rng = rng[rng["ticker"] != s.data.index_symbol]
    for m in rng["model"].unique():
        a = rng[rng["model"] == m][
            ["ticker", "made_on", "target_date", "mean", "sigma", "ret"]
        ].copy()
        a["lower_80"] = rng.loc[rng["model"] == m, "aci_lower"].to_numpy()
        a["upper_80"] = rng.loc[rng["model"] == m, "aci_upper"].to_numpy()
        a["model"] = f"{m}+aci"
        rows.append(a[keep])
    return pd.concat(rows, ignore_index=True)


def _eval_dates(classical: pd.DataFrame) -> list[pd.Timestamp]:
    """Dates every classical model forecast for, thinned to every Nth day."""
    n_models = classical["model"].nunique()
    per_date = classical.groupby("made_on")["model"].nunique()
    dates = sorted(per_date[per_date == n_models].index)
    return dates[::EVERY_NTH_DAY]


def run_foundation_rows(
    s: Settings, rets: pd.DataFrame, dates: list[pd.Timestamp]
) -> tuple[pd.DataFrame, dict[str, float]]:
    """Zero-shot forecasts for every stock on ``dates``, batched by date."""
    nxt = pd.Series(rets.index[1:], index=rets.index[:-1])
    out, timing = [], {}
    for name, fn in QUANTILE_FNS.items():
        fn([np.zeros(CONTEXT)])  # load weights before timing
        t0, n = time.perf_counter(), 0
        for d in dates:
            if d not in nxt.index:
                continue
            hist = rets.loc[:d]
            tickers, ctx = [], []
            for t in rets.columns:
                r = hist[t].dropna()
                if len(r) >= CONTEXT and r.index[-1] == d:
                    tickers.append(t)
                    ctx.append(r.to_numpy(float))
            if not ctx:
                continue
            q = np.sort(fn(ctx), axis=1)
            n += len(ctx)
            target = nxt[d]
            out.append(
                pd.DataFrame(
                    {
                        "model": name,
                        "ticker": tickers,
                        "made_on": d,
                        "target_date": target,
                        "mean": q[:, 1],
                        "sigma": np.maximum((q[:, 2] - q[:, 0]) / (2 * Z80_NORMAL), 1e-6),
                        "lower_80": q[:, 0],
                        "upper_80": q[:, 2],
                        "ret": [rets.at[target, t] for t in tickers],
                    }
                )
            )
        timing[name] = (time.perf_counter() - t0) / max(n, 1) * 1000
    return pd.concat(out, ignore_index=True), timing


def classical_timing(s: Settings, rets: pd.DataFrame) -> dict[str, float]:
    """Milliseconds per forecast, amortised over a full walk-forward (refits included),
    measured on one stock."""
    r = rets[rets.columns[0]]
    sessions = pd.DatetimeIndex(rets.index)
    out = {}
    for name, factory in _factories(s).items():
        t0 = time.perf_counter()
        f = walk_forward_sigma(
            factory, r, s.walk_forward.min_train_days, s.walk_forward.refit_every, sessions
        )
        out[name] = (time.perf_counter() - t0) / max(len(f), 1) * 1000
    return out


def compare(rows: pd.DataFrame) -> pd.DataFrame:
    rows = rows.dropna(subset=["sigma", "ret", "lower_80", "upper_80"])
    n_models = rows["model"].nunique()
    k = rows.groupby(["ticker", "made_on"])["model"].transform("nunique")
    rows = rows[k == n_models].copy()
    y = rows["ret"].to_numpy()
    rows["qlike"] = qlike(rows["sigma"].to_numpy() ** 2, y**2)
    rows["hit"] = (rows["lower_80"] <= y) & (y <= rows["upper_80"])
    rows["width"] = (rows["upper_80"] - rows["lower_80"]) * 100
    rows["iscore"] = (
        interval_score(rows["lower_80"].to_numpy(), rows["upper_80"].to_numpy(), y, 0.2) * 100
    )
    return rows


def run_foundation_backtest(s: Settings) -> dict[str, Any]:
    tickers = stock_tickers(resolve(s.data.membership_file))
    rets = development_returns(s, tickers)
    classical = _classical_rows(s)
    dates = _eval_dates(classical)
    fm_rows, fm_time = run_foundation_rows(s, rets, dates)
    sub = classical[classical["made_on"].isin(dates)]
    rows = compare(pd.concat([sub, fm_rows], ignore_index=True))
    daily = rows.pivot_table(index="made_on", columns="model", values="qlike", aggfunc="mean")
    timing = {**classical_timing(s, rets), **fm_time}
    table = []
    for m, g in rows.groupby("model"):
        base = str(m).split("+")[0]
        dm = diebold_mariano(daily[m].to_numpy(), daily["ewma"].to_numpy())
        table.append(
            {
                "model": str(m),
                "mean_qlike": float(daily[m].mean()),
                # +aci rows share their base model's sigma, so their QLIKE is identical
                "dm_p_beats_ewma": None if m == "ewma" or "+aci" in str(m) else dm.p_model_better,
                "coverage_80": float(g["hit"].mean()),
                "avg_width_pct": float(g["width"].mean()),
                "interval_score_pct": float(g["iscore"].mean()),
                "ms_per_forecast": timing.get(base),
                "label": CONTAMINATION_LABEL if base in QUANTILE_FNS else "",
            }
        )
    table.sort(key=lambda r: float(r["interval_score_pct"]))  # type: ignore[arg-type]
    rep = run_metadata(
        s,
        phase=6,
        universe_label=survivorship_label(resolve(s.data.membership_file)),
        period="development only (final test window excluded)",
        sampling=f"every {EVERY_NTH_DAY}th trading day, all stocks; identical rows for all models",
        n_dates=len(daily),
        n_rows_per_model=int(len(rows) / rows["model"].nunique()),
        first_date=str(min(dates).date()),
        last_date=str(max(dates).date()),
        models={
            "chronos3_mini": "amazon/chronos-3-mini",
            "timesfm2p5_200m": "google/timesfm-2.5-200m-pytorch",
        },
        context_days=CONTEXT,
        table=table,
        notes=[
            "Foundation-model sigma is implied from the q10-q90 spread: (q90 - q10) / 2.563.",
            "Foundation-model 80% ranges are their raw q10-q90 quantiles (no conformal step).",
            "Classical timings: amortised over a full walk-forward on one stock, refits included.",
            "Foundation timings are CPU, batched by day across stocks.",
        ],
    )
    reports = resolve(s.data.reports_dir)
    write_json(reports / "model_comparison.json", rep)
    (reports / "model_comparison.md").write_text(render(rep), encoding="utf-8")
    bt = resolve(s.data.raw_dir).parent / "backtest"
    bt.mkdir(parents=True, exist_ok=True)
    rows.to_parquet(bt / "model_comparison_rows.parquet")
    return rep


def render(rep: dict[str, Any]) -> str:
    out = [
        "# Model comparison (Phase 6)",
        "",
        f"- Git commit `{rep['git_commit']}`, created {rep['created_utc']} UTC",
        f"- Universe: {rep['universe_label']}; {rep['period']}",
        f"- Sampling: {rep['sampling']}; {rep['n_dates']} dates "
        f"({rep['first_date']} to {rep['last_date']}), "
        f"{rep['n_rows_per_model']} forecasts per model",
        f"- Foundation models (zero-shot, {rep['context_days']}-day context): "
        + ", ".join(f"`{v}`" for v in rep["models"].values()),
        "- **Chronos and TimesFM rows are possibly contaminated**: their pretraining data may "
        "include these prices. Only their live results count as clean.",
        "",
        "Sorted by interval score (lower is better). QLIKE lower is better.",
        "",
        "| model | mean QLIKE | DM p (beats EWMA) | 80% coverage | avg width | interval score "
        "| ms / forecast |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rep["table"]:
        p = r["dm_p_beats_ewma"]
        ms = r["ms_per_forecast"]
        flag = " ⚠" if r["label"] else ""
        out.append(
            f"| {r['model']}{flag} | {r['mean_qlike']:.4f} | {'–' if p is None else f'{p:.3f}'} "
            f"| {r['coverage_80']:.1%} | {r['avg_width_pct']:.2f} | {r['interval_score_pct']:.2f} "
            f"| {'–' if ms is None else f'{ms:.2f}'} |"
        )
    out += ["", "⚠ possibly contaminated.", "", *[f"- {n}" for n in rep["notes"]]]
    return "\n".join(out) + "\n"
