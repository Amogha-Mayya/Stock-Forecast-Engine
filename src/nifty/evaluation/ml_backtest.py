"""Phase 5: HMM regimes + LightGBM ablation, against a predict-zero baseline."""

from __future__ import annotations

import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from nifty.config import Settings, resolve
from nifty.data.universe import stock_tickers, survivorship_label
from nifty.evaluation.stats import diebold_mariano, mean_ci_hac
from nifty.evaluation.vol_backtest import development_returns
from nifty.features.panel import build_panel, feature_columns
from nifty.features.returns import load_panel
from nifty.models.hmm import choose_n_states, filtered_probabilities, hmm_observations
from nifty.models.ml import walk_forward_ml
from nifty.runinfo import run_metadata, write_json

_MP = multiprocessing.get_context("forkserver")
ML_REFIT = 63  # quarterly
HMM_REFIT = 63
LEAK_THRESHOLD = 0.55

ABLATION: list[tuple[str, list[str]]] = [
    ("momentum", ["momentum"]),
    ("+volatility", ["momentum", "volatility"]),
    ("+volume", ["momentum", "volatility", "volume"]),
    ("+vix", ["momentum", "volatility", "volume", "vix"]),
    ("+relative", ["momentum", "volatility", "volume", "vix", "relative"]),
    ("+hmm", ["momentum", "volatility", "volume", "vix", "relative", "hmm"]),
]


def build_inputs(s: Settings, end: date | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    end = end or s.development_end
    tickers = stock_tickers(resolve(s.data.membership_file))
    rets = development_returns(s, [*tickers, s.data.index_symbol], end)
    index_ret = rets.pop(s.data.index_symbol)
    raw = resolve(s.data.raw_dir)
    volume = load_panel(raw, list(rets.columns), s.data.history_start, end, "volume")
    vix = load_panel(raw, [s.data.vix_symbol], s.data.history_start, end)[s.data.vix_symbol]
    obs = hmm_observations(index_ret)
    min_train = s.walk_forward.min_train_days
    k = choose_n_states(obs.to_numpy()[:min_train], s.project.random_seed)
    probs = filtered_probabilities(obs, min_train, HMM_REFIT, k, s.project.random_seed)
    panel = build_panel(rets, volume, index_ret, vix, probs)
    info = {
        "hmm_states": k,
        "hmm_state_selection": "BIC on the first training window only",
        "hmm_first_date": str(probs.index.min().date()),
        "hmm_mean_probs": {c: float(probs[c].mean()) for c in probs.columns},
    }
    return panel, info


def _run_set(args: tuple[pd.DataFrame, list[str], int, int]) -> pd.Series:
    panel, feats, min_train, seed = args
    return walk_forward_ml(panel, feats, min_train, ML_REFIT, seed)


def evaluate(pred: pd.Series, target: pd.Series) -> dict[str, Any]:
    df = pd.DataFrame({"pred": pred, "y": target}).dropna()
    by_day = df.groupby(level="date")
    se_m = by_day.apply(lambda g: float(((g["y"] - g["pred"]) ** 2).mean()))
    se_0 = by_day.apply(lambda g: float((g["y"] ** 2).mean()))
    dm = diebold_mariano(se_m.to_numpy(), se_0.to_numpy())
    ic = by_day.apply(
        lambda g: (
            stats.spearmanr(g["pred"], g["y"]).statistic
            if len(g) >= 10 and g["pred"].nunique() > 1
            else np.nan
        )
    ).dropna()
    nz = df[df["y"] != 0]
    hit = (np.sign(nz["pred"]) == np.sign(nz["y"])).groupby(level="date").mean()
    ic_m, ic_lo, ic_hi = mean_ci_hac(ic.to_numpy())
    da_m, da_lo, da_hi = mean_ci_hac(hit.to_numpy())
    return {
        "oos_r2_vs_zero": float(1 - se_m.sum() / se_0.sum()),
        "dm_vs_zero_stat": dm.stat,
        "dm_p_better_than_zero": dm.p_model_better,
        "rank_ic_mean": ic_m,
        "rank_ic_ci95": [ic_lo, ic_hi],
        "direction_acc": da_m,
        "direction_ci95": [da_lo, da_hi],
        "share_predicted_up": float((df["pred"] > 0).mean()),
        "suspected_leak": bool(da_m > LEAK_THRESHOLD),
        "n_days": len(se_m),
        "n_rows": len(df),
    }


def run_ml_backtest(s: Settings) -> dict[str, Any]:
    panel, info = build_inputs(s)
    min_train = s.walk_forward.min_train_days
    jobs = [
        (panel, feature_columns(groups, panel), min_train, s.project.random_seed)
        for _, groups in ABLATION
    ]
    with ProcessPoolExecutor(max_workers=len(jobs), mp_context=_MP) as ex:
        preds = list(ex.map(_run_set, jobs))
    # identical rows for every set: those every set predicted, with a known target
    common = preds[0].index
    for p in preds[1:]:
        common = common.intersection(p.index)
    target = panel.loc[common, "target"].dropna()
    common = target.index
    rows = [{"model": "zero (baseline)", **_zero_row(target)}]
    prev_r2 = None
    for (name, groups), p in zip(ABLATION, preds, strict=True):
        ev = evaluate(p.loc[common], target)
        ev["delta_r2_vs_previous"] = None if prev_r2 is None else ev["oos_r2_vs_zero"] - prev_r2
        prev_r2 = ev["oos_r2_vs_zero"]
        rows.append({"model": f"lgbm {name}", "features": feature_columns(groups, panel), **ev})
    out_dir = resolve(s.data.raw_dir).parent / "backtest"
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"pred": preds[-1].loc[common], "target": target}).to_parquet(
        out_dir / "ml_predictions.parquet"
    )
    dates = target.index.get_level_values("date")
    rep = run_metadata(
        s,
        phase=5,
        universe_label=survivorship_label(resolve(s.data.membership_file)),
        period="development only (final test window excluded)",
        first_date=str(dates.min().date()),
        last_date=str(dates.max().date()),
        ml_refit_every=ML_REFIT,
        **info,
        table=rows,
        notes=[
            "Every row is scored on identical (stock, day) pairs.",
            "Daily metrics are averaged across stocks first; CIs are Newey-West on daily series.",
            f"Direction accuracy above {LEAK_THRESHOLD:.0%} would be treated as a suspected leak.",
        ],
    )
    reports = resolve(s.data.reports_dir)
    write_json(reports / "ml_backtest.json", rep)
    (reports / "ml_backtest.md").write_text(render(rep), encoding="utf-8")
    return rep


def _zero_row(target: pd.Series) -> dict[str, Any]:
    nz = target[target != 0]
    up = (nz > 0).groupby(level="date").mean()
    m, lo, hi = mean_ci_hac(up.to_numpy())
    return {
        "oos_r2_vs_zero": 0.0,
        "rank_ic_mean": None,
        "direction_acc": None,
        "note": f"share of up days (always-up accuracy): {m:.1%} [{lo:.1%}, {hi:.1%}]",
    }


def render(rep: dict[str, Any]) -> str:
    out = [
        "# Market mood and ML (Phase 5)",
        "",
        f"- Git commit `{rep['git_commit']}`, created {rep['created_utc']} UTC",
        f"- Universe: {rep['universe_label']}; {rep['period']}",
        f"- Predictions {rep['first_date']} to {rep['last_date']}; LightGBM refit every "
        f"{rep['ml_refit_every']} sessions, fixed hyperparameters",
        f"- HMM: {rep['hmm_states']} states ({rep['hmm_state_selection']}), filtered "
        "probabilities only",
        "",
        "Target: next-day log return. R² is out-of-sample against predicting zero",
        "(negative = worse than zero). DM p: one-sided, model has lower daily MSE than zero.",
        "",
        "| model | OOS R² | ΔR² vs previous row | DM p (beats zero) | rank IC [95% CI] "
        "| direction acc. [95% CI] |",
        "|---|---|---|---|---|---|",
    ]
    for r in rep["table"]:
        if r["model"].startswith("zero"):
            out.append(f"| {r['model']} | 0 | – | – | – | {r['note']} |")
            continue
        d = r["delta_r2_vs_previous"]
        lo, hi = r["rank_ic_ci95"]
        dlo, dhi = r["direction_ci95"]
        out.append(
            f"| {r['model']} | {r['oos_r2_vs_zero'] * 100:+.3f}% "
            f"| {'–' if d is None else f'{d * 100:+.3f}%'} | {r['dm_p_better_than_zero']:.3f} "
            f"| {r['rank_ic_mean']:+.4f} [{lo:+.4f}, {hi:+.4f}] "
            f"| {r['direction_acc']:.1%} [{dlo:.1%}, {dhi:.1%}] |"
        )
    out += ["", *[f"- {n}" for n in rep["notes"]]]
    return "\n".join(out) + "\n"
