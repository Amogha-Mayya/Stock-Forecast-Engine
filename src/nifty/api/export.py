"""Export the JSON the dashboard reads, into ``reports/dashboard/``.

Everything here comes from saved runs: headline numbers from ``reports/*.json``,
time series from the matching backtest files. No raw OHLCV is exported; the stock
detail holds forecast ranges and the realised daily log return for the last year.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from nifty.config import PROJECT_ROOT, Settings, resolve

DISCLAIMER = "Research project. Not investment advice."
STOCK_DAYS = 250


def _read(path: Path) -> dict[str, Any] | None:
    return json.loads(path.read_text()) if path.exists() else None


def _r(x: float, nd: int = 6) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), nd)


def stock_detail(rng: pd.DataFrame, model: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    sel = rng[rng["model"] == model].sort_values("target_date")
    for t, g in sel.groupby("ticker"):
        g = g.tail(STOCK_DAYS)
        hit = (g["aci_lower"] <= g["ret"]) & (g["ret"] <= g["aci_upper"])
        out[str(t)] = {
            "coverage": float(hit.mean()),
            "rows": [
                [str(d.date()), _r(lo), _r(hi), _r(y)]
                for d, lo, hi, y in zip(
                    g["target_date"], g["aci_lower"], g["aci_upper"], g["ret"], strict=True
                )
            ],
        }
    return out


def portfolio_series(nav: pd.DataFrame) -> dict[str, Any]:
    weekly = nav.resample("W-FRI").last().dropna(how="all")
    dd = weekly / weekly.cummax() - 1
    return {
        "dates": [str(d.date()) for d in weekly.index],
        "nav": {c: [_r(v, 0) for v in weekly[c]] for c in weekly.columns},
        "drawdown": {c: [_r(v, 4) for v in dd[c]] for c in dd.columns},
    }


def commitments(live_dir: Path) -> list[dict[str, Any]]:
    from nifty.live.commit import verify_all

    status = {v.target_date: v.status for v in verify_all(live_dir)}
    rows = []
    for p in sorted((live_dir / "commitments").glob("*.json"), reverse=True):
        c = json.loads(p.read_text())
        rows.append({**c, "status": status.get(c["target_date"], "pending")})
    return rows


def export_dashboard(s: Settings, live_dir: Path | None = None) -> Path:
    reports = resolve(s.data.reports_dir)
    bt = resolve(s.data.raw_dir).parent / "backtest"
    live_dir = live_dir or PROJECT_ROOT / "live"
    out = reports / "dashboard"
    out.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {
        "disclaimer": DISCLAIMER,
        "volatility": _read(reports / "volatility_backtest.json"),
        "ranges": _read(reports / "range_backtest.json"),
        "ml": _read(reports / "ml_backtest.json"),
        "comparison": _read(reports / "model_comparison.json"),
        "portfolio": _read(reports / "portfolio.json"),
        "final_test": _read(reports / "final_test" / "final_test.json"),
        "data_quality": {
            k: v
            for k, v in (_read(reports / "data_quality.json") or {}).items()
            if k in ("data_end", "stored", "requested", "missing_symbols", "issue_counts")
        },
    }
    for k in ("volatility", "ranges", "ml", "comparison", "portfolio", "final_test"):
        if summary[k]:
            summary[k].pop("config", None)
    (out / "summary.json").write_text(json.dumps(summary, default=str))
    live = {
        "scoreboard": _read(live_dir / "scoreboard.json") or {"models": {}},
        "commitments": commitments(live_dir) if (live_dir / "commitments").exists() else [],
    }
    (out / "live.json").write_text(json.dumps(live, default=str))
    rng_path = bt / "range_forecasts.parquet"
    if rng_path.exists() and summary["ranges"]:
        rng = pd.read_parquet(rng_path)
        rng = rng[rng["ticker"] != s.data.index_symbol]
        detail = stock_detail(rng, summary["ranges"]["base_model"])
        (out / "stocks.json").write_text(json.dumps(detail))
    nav_path = bt / "portfolio_nav.parquet"
    if nav_path.exists():
        (out / "portfolio_series.json").write_text(
            json.dumps(portfolio_series(pd.read_parquet(nav_path)))
        )
    return out
