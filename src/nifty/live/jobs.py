"""The daily live job: score past forecasts, reveal them, record new ones.

Runs around 19:30 IST on NSE sessions. Each step is idempotent: running twice in a
day records nothing new and changes nothing.
"""

from __future__ import annotations

import json
import logging
import multiprocessing
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime, time
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from nifty.config import PROJECT_ROOT, Settings, resolve
from nifty.data import calendar
from nifty.data.ingest import IST, last_complete_session, run_ingest
from nifty.data.provider import PriceProvider
from nifty.data.universe import stock_tickers
from nifty.data.validate import load_events
from nifty.evaluation.stats import qlike
from nifty.evaluation.walkforward import walk_forward_sigma
from nifty.features.returns import returns_panel
from nifty.forecast import Forecast
from nifty.live import commit
from nifty.live.db import CommitmentRow, ForecastRow, RevealRow, ScoreRow
from nifty.models.conformal import live_multiplier
from nifty.models.volatility import EWMA, GjrGarch, VolModel

log = logging.getLogger(__name__)

LIVE_DIR = PROJECT_ROOT / "live"
JOB_EARLIEST_IST = time(16, 30)  # today's bar must be final
NO_DATA_AFTER_SESSIONS = 5

_MP = multiprocessing.get_context("forkserver")


def model_versions(s: Settings) -> dict[str, Callable[[], VolModel]]:
    """Live model versions. A change to a model gets a new version string; old
    versions keep their record."""
    v = s.volatility
    return {
        "gjr_garch_t+aci@v1": partial(GjrGarch, v.return_scale),
        "ewma+aci@v1": partial(EWMA, v.ewma_lambda),
    }


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None)


def _forecast_symbol(
    ticker: str,
    r: pd.Series,
    sessions: pd.DatetimeIndex,
    factory: Callable[[], VolModel],
    min_train: int,
    refit_every: int,
    coverage: float,
    made_on: date,
) -> Forecast | None:
    wf = walk_forward_sigma(factory, r, min_train, refit_every, sessions, include_last=True)
    if wf.empty or pd.Timestamp(wf["made_on"].iloc[-1]).date() != made_on:
        return None  # no price on the forecast day: no forecast
    past, last = wf.iloc[:-1], wf.iloc[-1]
    if len(past) <= 250:
        return None
    q = live_multiplier(
        past["mean"].to_numpy(float),
        past["sigma"].to_numpy(float),
        past["ret"].to_numpy(float),
        coverage,
    )
    m, sd = float(last["mean"]), float(last["sigma"])
    return Forecast(
        symbol=ticker,
        made_on=made_on,
        target_date=pd.Timestamp(last["target_date"]).date(),
        mean=m,
        sigma=sd,
        lower_80=m - q * sd,
        upper_80=m + q * sd,
    )


FOUNDATION_VERSIONS = {
    "chronos3_mini@v1": "chronos3_mini",
    "timesfm2p5_200m@v1": "timesfm2p5_200m",
}


def foundation_available() -> bool:
    import importlib.util

    return all(importlib.util.find_spec(m) for m in ("torch", "chronos", "timesfm"))


def foundation_rows(rets: pd.DataFrame, made_on: date) -> list[tuple[str, Forecast]]:
    """Zero-shot forecasts as separate model versions. Raw q10-q90 ranges, no conformal
    step. Skipped (with a log line) when the optional dependencies are missing."""
    if not foundation_available():
        log.warning("foundation models not installed; skipping (uv sync --group foundation)")
        return []
    from nifty.models.foundation import CONTEXT, QUANTILE_FNS, to_forecast

    target = calendar.next_session(made_on)
    tickers, ctx = [], []
    for t in rets.columns:
        r = rets[t].dropna()
        if len(r) >= CONTEXT and r.index[-1].date() == made_on:
            tickers.append(t)
            ctx.append(r.to_numpy(float))
    out: list[tuple[str, Forecast]] = []
    if not ctx:
        return out
    for version, name in FOUNDATION_VERSIONS.items():
        q = QUANTILE_FNS[name](ctx)
        out += [
            (version, to_forecast(t, made_on, target, qi)) for t, qi in zip(tickers, q, strict=True)
        ]
    return out


def _live_returns(s: Settings, end: date) -> pd.DataFrame:
    tickers = stock_tickers(resolve(s.data.membership_file))
    return returns_panel(
        resolve(s.data.raw_dir),
        tickers,
        s.data.history_start,
        end,
        load_events(resolve(s.data.events_file)),
    )


def forecast_job(
    s: Settings,
    engine: Engine,
    now_utc: datetime,
    live_dir: Path = LIVE_DIR,
    rets: pd.DataFrame | None = None,
    workers: int = 8,
) -> dict[str, Any]:
    made_on = last_complete_session(now_utc)
    target = calendar.next_session(made_on)
    with Session(engine) as db:
        if db.scalar(select(CommitmentRow).where(CommitmentRow.target_date == target)):
            return {"target_date": str(target), "recorded": 0, "note": "already recorded"}
    rets = rets if rets is not None else _live_returns(s, made_on)
    rets = rets.loc[: pd.Timestamp(made_on)]
    rows: list[tuple[str, Forecast]] = []
    wf = s.walk_forward
    sessions = pd.DatetimeIndex(rets.index)
    with ProcessPoolExecutor(max_workers=workers, mp_context=_MP) as ex:
        for version, factory in model_versions(s).items():
            futs = [
                ex.submit(
                    _forecast_symbol,
                    t,
                    rets[t].dropna(),
                    sessions,
                    factory,
                    wf.min_train_days,
                    wf.refit_every,
                    s.ranges.coverage,
                    made_on,
                )
                for t in rets.columns
            ]
            rows += [(version, f) for fut in futs if (f := fut.result()) is not None]
    if s.live.foundation_models:
        rows += foundation_rows(rets, made_on)
    if not rows:
        return {"target_date": str(target), "recorded": 0, "note": "no forecastable symbols"}

    content = commit.canonical_csv(rows)
    salt = commit.new_salt()
    digest = commit.commitment_hash(salt, content)
    now_naive = _naive_utc(now_utc)
    with Session(engine) as db, db.begin():
        for version, f in rows:
            db.add(
                ForecastRow(
                    model_version=version,
                    symbol=f.symbol,
                    made_on=f.made_on,
                    target_date=f.target_date,
                    mean=f.mean,
                    sigma=f.sigma,
                    lower_80=f.lower_80,
                    upper_80=f.upper_80,
                    recorded_at_utc=now_naive,
                )
            )
        db.add(
            CommitmentRow(
                target_date=target,
                content=content,
                salt=salt,
                sha256=digest,
                created_at_utc=now_naive,
            )
        )
    commit.write_commitment(
        live_dir, target, digest, now_utc, len(rows), sorted({v for v, _ in rows})
    )
    return {
        "made_on": str(made_on),
        "target_date": str(target),
        "recorded": len(rows),
        "sha256": digest,
        "late": commit.is_late(now_utc, target),
    }


def score_job(
    s: Settings,
    engine: Engine,
    now_utc: datetime,
    live_dir: Path = LIVE_DIR,
    rets: pd.DataFrame | None = None,
) -> dict[str, Any]:
    last = last_complete_session(now_utc)
    counts = {"scored": 0, "void": 0, "no_data": 0, "waiting": 0, "revealed": 0}
    with Session(engine) as db:
        pending = db.scalars(
            select(ForecastRow)
            .outerjoin(ScoreRow, ScoreRow.forecast_id == ForecastRow.id)
            .where(ScoreRow.id.is_(None), ForecastRow.target_date <= last)
        ).all()
    if pending:
        rets = rets if rets is not None else _live_returns(s, last)
    now_naive = _naive_utc(now_utc)
    with Session(engine) as db, db.begin():
        for f in pending:
            if commit.is_late(f.recorded_at_utc, f.target_date):
                db.add(ScoreRow(forecast_id=f.id, status="void", scored_at_utc=now_naive))
                counts["void"] += 1
                continue
            assert rets is not None
            ts = pd.Timestamp(f.target_date)
            r = rets[f.symbol].get(ts, np.nan) if f.symbol in rets.columns else np.nan
            if not np.isfinite(r):
                age = len(calendar.sessions(f.target_date, last)) - 1
                if age >= NO_DATA_AFTER_SESSIONS:
                    db.add(ScoreRow(forecast_id=f.id, status="no_data", scored_at_utc=now_naive))
                    counts["no_data"] += 1
                else:
                    counts["waiting"] += 1
                continue
            db.add(
                ScoreRow(
                    forecast_id=f.id,
                    status="scored",
                    realised_return=float(r),
                    covered=bool(f.lower_80 <= r <= f.upper_80),
                    qlike=float(qlike(np.array([f.sigma**2]), np.array([r**2]))[0]),
                    scored_at_utc=now_naive,
                )
            )
            counts["scored"] += 1
    counts["revealed"] = reveal_job(engine, now_utc, live_dir)
    return counts


def reveal_job(engine: Engine, now_utc: datetime, live_dir: Path = LIVE_DIR) -> int:
    """Reveal each commitment once every forecast in it has a score row."""
    n = 0
    with Session(engine) as db, db.begin():
        commitments = db.scalars(
            select(CommitmentRow)
            .outerjoin(RevealRow, RevealRow.commitment_id == CommitmentRow.id)
            .where(RevealRow.id.is_(None))
        ).all()
        for c in commitments:
            unscored = db.scalar(
                select(ForecastRow.id)
                .outerjoin(ScoreRow, ScoreRow.forecast_id == ForecastRow.id)
                .where(ForecastRow.target_date == c.target_date, ScoreRow.id.is_(None))
                .limit(1)
            )
            if unscored is not None:
                continue
            commit.write_reveal(live_dir, c.target_date, c.content, c.salt)
            db.add(RevealRow(commitment_id=c.id, revealed_at_utc=_naive_utc(now_utc)))
            n += 1
    return n


def scoreboard(engine: Engine) -> dict[str, Any]:
    """Per model: coverage, QLIKE, counts. Daily averages first, as in the backtest."""
    with Session(engine) as db:
        q = select(
            ForecastRow.model_version,
            ForecastRow.symbol,
            ForecastRow.target_date,
            ForecastRow.lower_80,
            ForecastRow.upper_80,
            ScoreRow.status,
            ScoreRow.covered,
            ScoreRow.qlike,
            ScoreRow.realised_return,
        ).join(ScoreRow, ScoreRow.forecast_id == ForecastRow.id)
        df = pd.DataFrame(db.execute(q).all(), columns=[c.name for c in q.selected_columns])
    out: dict[str, Any] = {"models": {}}
    if df.empty:
        return out
    for version, g in df.groupby("model_version"):
        sc = g[g["status"] == "scored"]
        daily = sc.groupby("target_date").agg(coverage=("covered", "mean"), qlike=("qlike", "mean"))
        out["models"][str(version)] = {
            "trading_days_scored": len(daily),
            "forecasts_scored": len(sc),
            "void": int((g["status"] == "void").sum()),
            "no_data": int((g["status"] == "no_data").sum()),
            "coverage": float(sc["covered"].astype(float).mean()) if len(sc) else None,
            "mean_daily_qlike": float(daily["qlike"].mean()) if len(daily) else None,
            "avg_width_pct": float(((sc["upper_80"] - sc["lower_80"]) * 100).mean())
            if len(sc)
            else None,
            "daily": [
                {"date": str(d), "coverage": float(r.coverage), "qlike": float(r.qlike)}
                for d, r in daily.iterrows()
            ],
        }
    return out


def run_daily(
    s: Settings,
    engine: Engine,
    provider: PriceProvider,
    now_utc: datetime | None = None,
    live_dir: Path = LIVE_DIR,
) -> dict[str, Any]:
    now_utc = now_utc or datetime.now(UTC)
    now_ist = now_utc.astimezone(IST)
    today = now_ist.date()
    if not calendar.is_session(today):
        return {"skipped": f"{today} is not an NSE session"}
    if now_ist.time() < JOB_EARLIEST_IST:
        return {"skipped": f"too early: run after {JOB_EARLIEST_IST} IST"}
    ingest = run_ingest(s, provider, now_utc=now_utc)
    scored = score_job(s, engine, now_utc, live_dir)
    recorded = forecast_job(s, engine, now_utc, live_dir)
    board = scoreboard(engine)
    live_dir.mkdir(parents=True, exist_ok=True)
    (live_dir / "scoreboard.json").write_text(json.dumps(board, indent=2) + "\n")
    return {"data_end": ingest["data_end"], "score": scored, "forecast": recorded}
