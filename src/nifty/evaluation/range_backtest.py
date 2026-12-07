"""Phase 3: 80 % ranges. Coverage, width, interval score, Kupiec, calibration chart."""

from __future__ import annotations

import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from nifty.config import Settings, resolve
from nifty.data.universe import survivorship_label
from nifty.evaluation.stats import interval_score, kupiec_pof, mean_ci_hac
from nifty.features.returns import load_panel
from nifty.models.conformal import adaptive_conformal
from nifty.runinfo import run_metadata, write_json

GAMMA = 0.005
WINDOW = 250
CAL_LEVELS = [0.5, 0.6, 0.7, 0.8, 0.9, 0.95]

_MP = multiprocessing.get_context("forkserver")


def _ranges_for_ticker(g: pd.DataFrame, coverage: float) -> pd.DataFrame:
    g = g.sort_values("made_on").reset_index(drop=True)
    m, s, r = (g[c].to_numpy(float) for c in ("mean", "sigma", "ret"))
    out = g[["ticker", "model", "made_on", "target_date", "mean", "sigma", "ret"]].copy()
    out["param_lower"], out["param_upper"] = g["lower_80"], g["upper_80"]
    split = adaptive_conformal(m, s, r, coverage, gamma=0.0, window=WINDOW)
    aci = adaptive_conformal(m, s, r, coverage, gamma=GAMMA, window=WINDOW)
    out["split_lower"], out["split_upper"] = split.lower, split.upper
    out["aci_lower"], out["aci_upper"], out["aci_q"] = aci.lower, aci.upper, aci.q
    # calibration: ACI and normal-parametric coverage at several nominal levels
    for lv in CAL_LEVELS:
        a = adaptive_conformal(m, s, r, lv, gamma=GAMMA, window=WINDOW)
        hit = ((a.lower <= r) & (r <= a.upper)).astype(float)
        out[f"cal_aci_{lv}"] = np.where(np.isnan(a.lower), np.nan, hit)
        z = stats.norm.ppf(0.5 + lv / 2)
        out[f"cal_norm_{lv}"] = (np.abs(r - m) <= z * s).astype(float)
    return out


def build_ranges(fc: pd.DataFrame, models: list[str], coverage: float) -> pd.DataFrame:
    groups = [g for (_, mdl), g in fc.groupby(["ticker", "model"]) if mdl in models]
    with ProcessPoolExecutor(max_workers=8, mp_context=_MP) as ex:
        parts = list(ex.map(_ranges_for_ticker, groups, [coverage] * len(groups)))
    out = pd.concat(parts, ignore_index=True)
    return out.dropna(subset=["aci_lower", "split_lower"])


METHODS = {"parametric": "param", "rolling_conformal": "split", "adaptive_conformal": "aci"}


def _metrics(df: pd.DataFrame, prefix: str, alpha: float) -> dict[str, Any]:
    lo, hi, y = (
        df[f"{prefix}_lower"].to_numpy(),
        df[f"{prefix}_upper"].to_numpy(),
        df["ret"].to_numpy(),
    )
    hit = (lo <= y) & (y <= hi)
    daily_cov = pd.Series(hit, index=df["target_date"]).groupby(level=0).mean()
    m, ci_lo, ci_hi = mean_ci_hac(daily_cov.to_numpy())
    k = kupiec_pof(int((~hit).sum()), len(hit), alpha)
    per_stock = df.assign(hit=hit).groupby("ticker")["hit"].agg(["sum", "size"])
    rejects = [
        kupiec_pof(int(n - h), int(n), alpha).p_value < 0.05
        for h, n in per_stock.itertuples(index=False)
    ]
    return {
        "coverage": float(hit.mean()),
        "daily_coverage_mean": m,
        "daily_coverage_ci95": [ci_lo, ci_hi],
        "avg_width_pct": float(np.mean(hi - lo) * 100),
        "interval_score_pct": float(interval_score(lo, hi, y, alpha).mean() * 100),
        "kupiec_pooled_p": k.p_value,
        "share_stocks_kupiec_reject_5pct": float(np.mean(rejects)),
        "n": len(hit),
        "n_days": int(daily_cov.size),
    }


def high_vol_days(s: Settings, dates: pd.Series) -> tuple[pd.Series, float]:
    """True where India VIX on the forecast day is in its top quartile over the
    evaluation period (a reporting slice only, never a model input)."""
    vix = load_panel(
        resolve(s.data.raw_dir), [s.data.vix_symbol], s.data.history_start, s.development_end
    )[s.data.vix_symbol]
    v = dates.map(vix)
    thr = float(v.quantile(0.75))
    return v >= thr, thr


def run_range_backtest(s: Settings) -> dict[str, Any]:
    reports = resolve(s.data.reports_dir)
    bt = resolve(s.data.raw_dir).parent / "backtest"
    fc = pd.read_parquet(bt / "vol_forecasts.parquet")
    vol = json.loads((reports / "volatility_backtest.json").read_text())
    base = vol["stocks"]["best_model"]  # chosen on development QLIKE, not on coverage
    coverage = s.ranges.coverage
    alpha = 1 - coverage
    rng = build_ranges(fc, [base, "ewma"], coverage)
    rng.to_parquet(bt / "range_forecasts.parquet")

    stocks = rng[rng["ticker"] != s.data.index_symbol].copy()
    hv, thr = high_vol_days(s, stocks["made_on"])
    stocks["high_vol"] = hv.to_numpy()
    index = rng[rng["ticker"] == s.data.index_symbol]

    results: dict[str, Any] = {}
    for model in (base, "ewma"):
        sm = stocks[stocks["model"] == model]
        im = index[index["model"] == model]
        results[model] = {
            meth: {
                "overall": _metrics(sm, p, alpha),
                "high_vol": _metrics(sm[sm["high_vol"]], p, alpha),
                "index": _metrics(im, p, alpha),
            }
            for meth, p in METHODS.items()
        }
    sb = stocks[stocks["model"] == base]
    calib = {
        "levels": CAL_LEVELS,
        "adaptive_conformal": [float(sb[f"cal_aci_{lv}"].mean()) for lv in CAL_LEVELS],
        "parametric_normal": [float(sb[f"cal_norm_{lv}"].mean()) for lv in CAL_LEVELS],
    }
    chart = _calibration_chart(sb, calib, base, reports / "calibration.png")
    rep = run_metadata(
        s,
        phase=3,
        universe_label=survivorship_label(resolve(s.data.membership_file)),
        period="development only (final test window excluded)",
        base_model=base,
        target_coverage=coverage,
        aci_gamma=GAMMA,
        window=WINDOW,
        high_vol_definition=f"India VIX on forecast day >= {thr:.2f} (top quartile)",
        first_target=str(sb["target_date"].min().date()),
        last_target=str(sb["target_date"].max().date()),
        results=results,
        calibration=calib,
        chart=chart.name,
        caveat=(
            "Pooled Kupiec treats every stock-day as independent; stocks move together, "
            "so pooled p-values are far too small. Read the daily-coverage CI, the "
            "per-stock rejection share and the index test instead."
        ),
    )
    write_json(reports / "range_backtest.json", rep)
    (reports / "range_backtest.md").write_text(render(rep), encoding="utf-8")
    return rep


def _calibration_chart(df: pd.DataFrame, calib: dict[str, Any], base: str, path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
    lv = calib["levels"]
    a1.plot([0.45, 1], [0.45, 1], color="#999", lw=1, ls="--", label="perfect")
    a1.plot(lv, calib["parametric_normal"], "o-", color="#d1495b", label="normal ±zσ")
    a1.plot(lv, calib["adaptive_conformal"], "o-", color="#2e6f95", label="adaptive conformal")
    a1.set_xlabel("nominal coverage")
    a1.set_ylabel("observed coverage")
    a1.set_title(f"Calibration ({base}, all stocks)")
    a1.legend(frameon=False)
    daily = df.groupby("target_date").apply(
        lambda g: pd.Series(
            {
                "aci": ((g["aci_lower"] <= g["ret"]) & (g["ret"] <= g["aci_upper"])).mean(),
                "param": ((g["param_lower"] <= g["ret"]) & (g["ret"] <= g["param_upper"])).mean(),
            }
        )
    )
    roll = daily.rolling(60).mean()
    a2.axhline(0.8, color="#999", lw=1, ls="--")
    a2.plot(roll.index, roll["param"], color="#d1495b", lw=1.2, label="parametric")
    a2.plot(roll.index, roll["aci"], color="#2e6f95", lw=1.2, label="adaptive conformal")
    a2.set_title("80 % range: 60-day rolling coverage")
    a2.legend(frameon=False)
    for a in (a1, a2):
        a.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Survivorship-biased backtest, development period", fontsize=9, color="#555")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def render(rep: dict[str, Any]) -> str:
    out = [
        "# 80 % ranges (Phase 3)",
        "",
        f"- Git commit `{rep['git_commit']}`, created {rep['created_utc']} UTC",
        f"- Universe: {rep['universe_label']}; {rep['period']}",
        f"- Targets {rep['first_target']} to {rep['last_target']}; base model "
        f"`{rep['base_model']}` (best development QLIKE)",
        f"- ACI gamma {rep['aci_gamma']}, window {rep['window']} past scores",
        f"- High volatility: {rep['high_vol_definition']}",
        "",
        "Width and interval score are in percentage points of daily log return; lower is",
        "better. Coverage target 80 %.",
    ]
    for model, res in rep["results"].items():
        for slice_ in ("overall", "high_vol", "index"):
            out += [
                "",
                f"## {model}: {slice_.replace('_', ' ')}",
                "",
                "| method | coverage | daily coverage 95% CI | avg width | interval score "
                "| Kupiec p (pooled) | stocks rejecting (5%) |",
                "|---|---|---|---|---|---|---|",
            ]
            for meth, m in res.items():
                mm = m[slice_]
                lo, hi = mm["daily_coverage_ci95"]
                out.append(
                    f"| {meth} | {mm['coverage']:.1%} | {lo:.1%} – {hi:.1%} "
                    f"| {mm['avg_width_pct']:.2f} | {mm['interval_score_pct']:.2f} "
                    f"| {mm['kupiec_pooled_p']:.3g} | {mm['share_stocks_kupiec_reject_5pct']:.0%} |"
                )
    out += ["", f"![calibration]({rep['chart']})", "", f"**Caveat.** {rep['caveat']}"]
    return "\n".join(out) + "\n"
