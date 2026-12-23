from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from nifty.config import Settings, load_settings
from nifty.data.ingest import run_ingest
from nifty.live import commit
from nifty.live.db import CommitmentRow, ForecastRow, ScoreRow, get_engine
from nifty.live.jobs import forecast_job, run_daily, scoreboard
from tests.fixtures import FakeProvider, price_frame

TICKERS = ["RELIANCE.NS", "TCS.NS", "INFY.NS"]


def ist(y: int, m: int, d: int, hh: int, mm: int = 0) -> datetime:
    # IST = UTC + 5:30
    total = hh * 60 + mm - 330
    return datetime(y, m, d, total // 60, total % 60, tzinfo=UTC)


def _settings(tmp_path: Path) -> Settings:
    base = load_settings()
    data = base.data.model_copy(
        update={"raw_dir": tmp_path / "raw", "reports_dir": tmp_path / "reports"}
    )
    live = base.live.model_copy(update={"foundation_models": False})  # no downloads in tests
    return base.model_copy(update={"data": data, "live": live})


@pytest.fixture
def env(tmp_path: Path):  # type: ignore[no-untyped-def]
    frames = {
        t: price_frame(date(2019, 1, 1), date(2024, 2, 9), seed=i) for i, t in enumerate(TICKERS)
    }
    return (
        _settings(tmp_path),
        get_engine(f"sqlite:///{tmp_path / 'live.sqlite'}"),
        FakeProvider(frames),
        tmp_path / "live",
    )


def test_three_trading_days_unattended_with_holiday_and_late_run(env) -> None:  # type: ignore[no-untyped-def]
    s, engine, provider, live = env
    # Thu 25 Jan 2024, 19:30 IST: forecast for Mon 29 (Fri 26 is Republic Day).
    r1 = run_daily(s, engine, provider, ist(2024, 1, 25, 19, 30), live)
    assert r1["forecast"]["target_date"] == "2024-01-29"
    assert r1["forecast"]["recorded"] == 2 * len(TICKERS)
    # Holiday and weekend: nothing happens.
    assert "skipped" in run_daily(s, engine, provider, ist(2024, 1, 26, 19, 30), live)
    assert "skipped" in run_daily(s, engine, provider, ist(2024, 1, 27, 19, 30), live)
    # Running before the close is refused.
    assert "too early" in run_daily(s, engine, provider, ist(2024, 1, 29, 11, 0), live)["skipped"]
    # Mon 29: score Monday's forecasts, reveal, forecast Tuesday.
    r2 = run_daily(s, engine, provider, ist(2024, 1, 29, 19, 30), live)
    assert r2["score"]["scored"] == 2 * len(TICKERS)
    assert r2["score"]["revealed"] == 1
    # Rerun the same evening: idempotent.
    r2b = run_daily(s, engine, provider, ist(2024, 1, 29, 20, 0), live)
    assert r2b["forecast"]["note"] == "already recorded"
    assert r2b["score"]["scored"] == 0
    # The job broke and Wednesday's forecast was recorded at 10:00 IST Wednesday: late.
    run_ingest(s, provider, now_utc=ist(2024, 1, 31, 10, 0))
    late = forecast_job(s, engine, ist(2024, 1, 31, 10, 0), live, workers=2)
    assert late["target_date"] == "2024-01-31" and late["late"]
    # Tue 30 evening was missed entirely; Wed 31 evening catches up.
    r3 = run_daily(s, engine, provider, ist(2024, 1, 31, 19, 30), live)
    assert r3["score"]["scored"] == 2 * len(TICKERS)  # Tuesday's targets
    assert r3["score"]["void"] == 2 * len(TICKERS)  # Wednesday's late forecasts
    # Every hash verifies; the late one is flagged.
    statuses = {v.target_date: v.status for v in commit.verify_all(live, use_git=False)}
    assert statuses == {
        "2024-01-29": "ok",
        "2024-01-30": "ok",
        "2024-01-31": "late",
        "2024-02-01": "pending",
    }
    board = scoreboard(engine)["models"]["gjr_garch_t+aci@v1"]
    assert board["trading_days_scored"] == 2 and board["void"] == len(TICKERS)


def test_forecasts_are_append_only(env) -> None:  # type: ignore[no-untyped-def]
    s, engine, provider, live = env
    run_daily(s, engine, provider, ist(2024, 1, 25, 19, 30), live)
    with Session(engine) as db:
        assert db.scalar(select(func.count(ForecastRow.id))) > 0
    for stmt in (
        "UPDATE forecasts SET sigma = 1",
        "DELETE FROM forecasts",
        "DELETE FROM commitments",
    ):
        with pytest.raises(DatabaseError, match="append-only"), engine.begin() as conn:
            conn.execute(text(stmt))


def test_published_commitment_hides_forecasts(env) -> None:  # type: ignore[no-untyped-def]
    s, engine, provider, live = env
    run_daily(s, engine, provider, ist(2024, 1, 25, 19, 30), live)
    published = (live / "commitments" / "2024-01-29.json").read_text()
    with Session(engine) as db:
        c = db.scalars(select(CommitmentRow)).one()
        f = db.scalars(select(ForecastRow)).first()
    assert c.sha256 in published
    assert c.salt not in published and f is not None and f.symbol not in published
    assert not (live / "reveals").exists()


def test_tampered_reveal_fails_verification(tmp_path: Path) -> None:
    content = "model_version,symbol\nv1,X\n"
    salt = commit.new_salt()
    commit.write_commitment(
        tmp_path,
        date(2024, 1, 29),
        commit.commitment_hash(salt, content),
        ist(2024, 1, 25, 19, 30),
        1,
        ["v1"],
    )
    commit.write_reveal(tmp_path, date(2024, 1, 29), content.replace("X", "Y"), salt)
    [v] = commit.verify_all(tmp_path, use_git=False)
    assert v.status == "mismatch"


def test_void_rule_boundary() -> None:
    target = date(2024, 1, 29)
    assert not commit.is_late(ist(2024, 1, 29, 8, 59), target)
    assert commit.is_late(ist(2024, 1, 29, 9, 0), target)


def test_scores_reference_real_forecasts(env) -> None:  # type: ignore[no-untyped-def]
    s, engine, provider, live = env
    run_daily(s, engine, provider, ist(2024, 1, 25, 19, 30), live)
    run_daily(s, engine, provider, ist(2024, 1, 29, 19, 30), live)
    with Session(engine) as db:
        rows = db.execute(
            select(ScoreRow.realised_return, ForecastRow.symbol).join(
                ForecastRow, ForecastRow.id == ScoreRow.forecast_id
            )
        ).all()
    assert rows and all(r[0] is not None for r in rows)


def test_forecast_symbol_drops_gap_returns_using_full_sessions() -> None:
    import pandas as pd

    from nifty.data import calendar
    from nifty.evaluation.walkforward import walk_forward_sigma
    from nifty.live.jobs import _forecast_symbol
    from nifty.models.volatility import EWMA
    from tests.fixtures import garch_returns

    sessions = calendar.sessions(date(2019, 1, 1), date(2024, 1, 31))
    r = pd.Series(garch_returns(len(sessions), seed=7), index=sessions)
    # Remove a day right before the end: without full sessions, the return across
    # the gap is treated as a 1-day target inside ACI history.
    r_with_gap = r.drop(sessions[-3])
    wf_full = walk_forward_sigma(lambda: EWMA(0.94), r_with_gap, 756, 21, sessions)
    wf_bad = walk_forward_sigma(
        lambda: EWMA(0.94), r_with_gap, 756, 21, pd.DatetimeIndex(r_with_gap.index)
    )
    assert len(wf_bad) == len(wf_full) + 1
    assert sessions[-2] not in set(wf_full["target_date"])
    f_full = _forecast_symbol(
        "AAA.NS", r_with_gap, sessions, lambda: EWMA(0.94), 756, 21, 0.8, sessions[-1].date()
    )
    assert f_full is not None
    assert f_full.target_date == calendar.next_session(sessions[-1].date())


def test_git_commit_time_handles_relative_path(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    class _Res:
        stdout = "2026-12-08T14:05:00+00:00\n"

    def _fake_run(cmd: list[str], cwd: Path, **_kw: object) -> _Res:
        seen["cmd"] = cmd
        seen["cwd"] = cwd
        return _Res()

    monkeypatch.setattr(commit.subprocess, "run", _fake_run)
    rel = Path("live/commitments/2026-12-09.json")
    ts = commit._git_commit_time(rel)
    assert ts is not None
    assert seen["cwd"] == rel.resolve().parent
    assert seen["cmd"][-1] == rel.name  # type: ignore[index]
