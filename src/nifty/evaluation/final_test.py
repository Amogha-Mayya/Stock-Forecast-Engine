"""The final test: the 12 months before the project started, run exactly once.

Every choice is frozen from development: the models, the base model for ranges
(best development QLIKE), ACI settings, the high-volatility VIX threshold, the
LightGBM feature set and hyperparameters, and the portfolio rules. The procedures
run through the end of the window (walk-forward, so each forecast still sees only
its past) and only targets inside the window are scored.

A lock file records the run; a second run is refused.
"""

from __future__ import annotations

import json
import multiprocessing
import time
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

from nifty.config import Settings, resolve
from nifty.data.universe import stock_tickers, survivorship_label
from nifty.evaluation.ml_backtest import ABLATION, build_inputs, evaluate
from nifty.evaluation.range_backtest import METHODS, _metrics, build_ranges
from nifty.evaluation.vol_backtest import development_returns, run_vol_forecasts, summarise
from nifty.features.panel import feature_columns
from nifty.features.returns import load_panel
from nifty.models.ml import walk_forward_ml
from nifty.portfolio.backtest import SimResult, metrics
from nifty.portfolio.run import simulate_strategies
from nifty.runinfo import git_commit, run_metadata, write_json

_MP = multiprocessing.get_context("forkserver")


class FinalTestLockedError(RuntimeError):
    pass


def _lock_path(s: Settings) -> Any:
    return resolve(s.data.reports_dir) / "final_test" / "LOCK.json"


def _in_window(dates: pd.Series, s: Settings) -> pd.Series:
    ft = s.final_test
    return (dates >= pd.Timestamp(ft.start)) & (dates <= pd.Timestamp(ft.end))


def run_final_test(s: Settings, include_foundation: bool = True) -> dict[str, Any]:
    lock = _lock_path(s)
    if lock.exists():
        raise FinalTestLockedError(f"final test already run: {lock.read_text()}")
    commit = git_commit()
    if commit.endswith("-dirty") or commit == "unknown":
        raise RuntimeError("commit all code before the final test, so the run is reproducible")
    reports = resolve(s.data.reports_dir)
    dev = {
        name: json.loads((reports / f"{name}.json").read_text())
        for name in ("volatility_backtest", "range_backtest", "ml_backtest")
    }
    end = s.final_test.end
    t0 = time.time()
    lock.parent.mkdir(parents=True, exist_ok=True)
    # Every attempt is logged. The lock is written only on completion, so a crash
    # (which reveals no result) does not block a retry, but it stays on record.
    attempt = {"started_utc": datetime.now(UTC).isoformat(), "git_commit": commit}
    with (lock.parent / "attempts.jsonl").open("a") as fh:
        fh.write(json.dumps(attempt) + "\n")

    tickers = stock_tickers(resolve(s.data.membership_file))
    rets = development_returns(s, [*tickers, s.data.index_symbol], end)
    fc = run_vol_forecasts(s, rets)
    fc_win = fc[_in_window(fc["target_date"], s)]
    stocks = fc_win[fc_win["ticker"] != s.data.index_symbol]
    vol = summarise(stocks)
    base = dev["volatility_backtest"]["stocks"]["best_model"]
    vol_out = {
        "frozen_choice": base,
        "best_model": vol["best_model"],
        "best_p_beats_ewma": next(
            r["p_better_than_ewma"] for r in vol["table"] if r["model"] == base
        ),
        **vol,
    }

    # ranges: ACI runs over the whole history; only window targets are scored
    rng = build_ranges(fc, [base], s.ranges.coverage)
    rng = rng[_in_window(rng["target_date"], s) & (rng["ticker"] != s.data.index_symbol)]
    thr = float(dev["range_backtest"]["high_vol_definition"].split(">=")[1].split()[0])
    vix = load_panel(resolve(s.data.raw_dir), [s.data.vix_symbol], s.data.history_start, end)[
        s.data.vix_symbol
    ]
    rng["high_vol"] = (rng["made_on"].map(vix) >= thr).to_numpy()
    alpha = 1 - s.ranges.coverage
    range_out: dict[str, Any] = {
        meth: {
            "overall": _metrics(rng, p, alpha),
            "high_vol": _metrics(rng[rng["high_vol"]], p, alpha)
            if rng["high_vol"].sum() > 20
            else None,
        }
        for meth, p in METHODS.items()
    }
    aci = range_out["adaptive_conformal"]["overall"]

    # ML: the full-feature set, frozen hyperparameters, scored in the window
    panel, _ = build_inputs(s, end)
    feats = feature_columns(ABLATION[-1][1], panel)
    pred = walk_forward_ml(panel, feats, s.walk_forward.min_train_days, 63, s.project.random_seed)
    d = pred.index.get_level_values("date")
    pred = pred[_in_window(pd.Series(d, index=pred.index), s).to_numpy()]
    target = panel.loc[pred.index, "target"].dropna()
    ml_out = evaluate(pred.loc[target.index], target)

    # portfolio: same rules; window performance with fresh capital
    sims, _, _ = simulate_strategies(s, end)
    port = {}
    for k, sim in sims.items():
        r = sim.daily_return[_in_window(pd.Series(sim.daily_return.index), s).to_numpy()]
        nav = s.portfolio.capital_inr * (1 + r).cumprod()
        win = SimResult(
            nav=nav,
            daily_return=r,
            weights=pd.DataFrame(),
            turnover=sim.turnover[_in_window(pd.Series(sim.turnover.index), s).to_numpy()],
            costs=sim.costs[_in_window(pd.Series(sim.costs.index), s).to_numpy()],
        )
        port[k] = metrics(win, s.portfolio.capital_inr)

    foundation = _foundation(s, rets, fc_win, base) if include_foundation else None

    rep = run_metadata(
        s,
        phase=8,
        kind="final test (run once)",
        window={"start": str(s.final_test.start), "end": str(s.final_test.end)},
        universe_label=survivorship_label(resolve(s.data.membership_file)),
        volatility=vol_out,
        ranges={
            "base_model": base,
            "coverage": aci["coverage"],
            "n": aci["n"],
            "high_vol_threshold_vix": thr,
            "methods": range_out,
        },
        ml={"features": feats, **ml_out},
        portfolio=port,
        foundation=foundation,
        runtime_seconds=round(time.time() - t0),
    )
    write_json(reports / "final_test" / "final_test.json", rep)
    (reports / "final_test" / "final_test.md").write_text(render(rep), encoding="utf-8")
    lock.write_text(
        json.dumps(
            {
                "completed_utc": datetime.now(UTC).isoformat(),
                "git_commit": commit,
                "note": "Final test has been run. Do not rerun or tune on this window.",
            },
            indent=2,
        )
    )
    return rep


def _foundation(
    s: Settings, rets: pd.DataFrame, fc_win: pd.DataFrame, base: str
) -> dict[str, Any] | None:
    from nifty.live.jobs import foundation_available

    if not foundation_available():
        return None
    from nifty.evaluation.foundation_backtest import compare, run_foundation_rows
    from nifty.evaluation.stats import diebold_mariano
    from nifty.models.foundation import CONTAMINATION_LABEL

    stock_rets = rets.drop(columns=[s.data.index_symbol])
    dates = sorted(pd.DatetimeIndex(fc_win["made_on"].unique()))
    fm, timing = run_foundation_rows(s, stock_rets, dates)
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
    classical = fc_win[
        fc_win["model"].isin([base, "ewma"]) & (fc_win["ticker"] != s.data.index_symbol)
    ]
    rows = compare(pd.concat([classical[keep], fm[keep]], ignore_index=True))
    daily = rows.pivot_table(index="made_on", columns="model", values="qlike", aggfunc="mean")
    out = {}
    for m, g in rows.groupby("model"):
        out[str(m)] = {
            "mean_qlike": float(daily[m].mean()),
            "dm_p_beats_ewma": None
            if m == "ewma"
            else diebold_mariano(daily[m].to_numpy(), daily["ewma"].to_numpy()).p_model_better,
            "coverage_80": float(g["hit"].mean()),
            "avg_width_pct": float(g["width"].mean()),
            "interval_score_pct": float(g["iscore"].mean()),
            "ms_per_forecast": timing.get(str(m)),
        }
    return {"label": CONTAMINATION_LABEL, "n_days": len(daily), "models": out}


def _p(x: float | None, nd: int = 1) -> str:
    return "–" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x * 100:.{nd}f}%"


def render(rep: dict[str, Any]) -> str:
    w, v, r, ml = rep["window"], rep["volatility"], rep["ranges"], rep["ml"]
    out = [
        f"# Final test: {w['start']} to {w['end']} (run once)",
        "",
        f"- Git commit `{rep['git_commit']}`, created {rep['created_utc']} UTC",
        f"- Universe: {rep['universe_label']}",
        "- All model choices frozen from the development period.",
        "",
        "## Volatility (QLIKE, Diebold-Mariano vs EWMA)",
        "",
        f"Frozen choice `{v['frozen_choice']}`: one-sided p (beats EWMA) = "
        f"{v['best_p_beats_ewma']:.4f}. {v['n_stocks']} stocks, {v['n_days']} days.",
        "",
        "| model | mean QLIKE | diff vs EWMA | p (beats EWMA) |",
        "|---|---|---|---|",
    ]
    for row in v["table"]:
        p = row["p_better_than_ewma"]
        out.append(
            f"| {row['model']} | {row['mean_qlike']:.4f} | {row['diff_vs_ewma']:+.4f} "
            f"| {'–' if p is None else f'{p:.4f}'} |"
        )
    out += [
        "",
        f"## 80% ranges ({r['base_model']})",
        "",
        "| method | coverage | daily CI | width | interval score | Kupiec rejects "
        "| high-vol coverage |",
        "|---|---|---|---|---|---|---|",
    ]
    for meth, m in r["methods"].items():
        o, h = m["overall"], m["high_vol"]
        out.append(
            f"| {meth} | {_p(o['coverage'])} | {_p(o['daily_coverage_ci95'][0])}–"
            f"{_p(o['daily_coverage_ci95'][1])} | {o['avg_width_pct']:.2f} "
            f"| {o['interval_score_pct']:.2f} | {o['share_stocks_kupiec_reject_5pct']:.0%} "
            f"| {'–' if h is None else _p(h['coverage'])} |"
        )
    out += [
        "",
        "## Direction model (LightGBM, all features) vs zero",
        "",
        f"OOS R² {ml['oos_r2_vs_zero']:+.3%}, DM p (beats zero) {ml['dm_p_better_than_zero']:.3f}, "
        f"rank IC {ml['rank_ic_mean']:+.4f}, direction {_p(ml['direction_acc'])} "
        f"[{_p(ml['direction_ci95'][0])}, {_p(ml['direction_ci95'][1])}].",
        "",
        "## Paper portfolio over the window (after costs)",
        "",
        "| strategy | return | volatility | Sharpe | max drawdown | CVaR 95% |",
        "|---|---|---|---|---|---|",
    ]
    for k, m in rep["portfolio"].items():
        total = m["final_value_inr"] / rep["config"]["portfolio"]["capital_inr"] - 1
        out.append(
            f"| {k} | {_p(total)} | {_p(m['volatility'])} | {m['sharpe_rf0']:.2f} "
            f"| {_p(m['max_drawdown'])} | {_p(m['cvar95_daily'], 2)} |"
        )
    f = rep.get("foundation")
    if f:
        out += [
            "",
            f"## Foundation models ({f['label']})",
            "",
            "| model | mean QLIKE | p (beats EWMA) | coverage | width | interval score |",
            "|---|---|---|---|---|---|",
        ]
        for k, m in f["models"].items():
            p = m["dm_p_beats_ewma"]
            out.append(
                f"| {k} | {m['mean_qlike']:.4f} | {'–' if p is None else f'{p:.3f}'} "
                f"| {_p(m['coverage_80'])} | {m['avg_width_pct']:.2f} "
                f"| {m['interval_score_pct']:.2f} |"
            )
    return "\n".join(out) + "\n"
