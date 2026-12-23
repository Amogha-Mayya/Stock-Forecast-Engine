from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from nifty.config import Settings, load_settings
from nifty.data import calendar
from nifty.data.ingest import last_complete_session, run_ingest
from nifty.data.validate import (
    check_duplicates,
    check_large_moves,
    check_non_positive,
    clean_frame,
    validate_frame,
)
from nifty.features.returns import log_returns_on_grid
from tests.fixtures import FakeProvider, price_frame

SESSIONS = calendar.sessions(date(2024, 1, 1), date(2024, 3, 29))


def test_calendar_skips_holidays_and_weekends() -> None:
    assert not calendar.is_session(date(2024, 1, 26))  # Republic Day
    assert not calendar.is_session(date(2024, 1, 27))  # Saturday
    assert calendar.next_session(date(2024, 1, 25)) == date(2024, 1, 29)
    assert calendar.previous_session(date(2024, 1, 29)) == date(2024, 1, 25)


def test_last_complete_session_waits_for_close() -> None:
    # Mon 2024-01-29, 10:00 IST: today's bar is not final, use Thursday 25th.
    assert last_complete_session(datetime(2024, 1, 29, 4, 30, tzinfo=UTC)) == date(2024, 1, 25)
    # Same day 17:00 IST: today's bar is final.
    assert last_complete_session(datetime(2024, 1, 29, 11, 30, tzinfo=UTC)) == date(2024, 1, 29)


def test_checks_find_injected_problems() -> None:
    df = price_frame(date(2024, 1, 1), date(2024, 3, 29))
    dup = pd.concat([df, df.iloc[[5]]]).sort_index()
    assert len(check_duplicates("X", dup)) == 1
    bad = df.copy()
    bad.iloc[3, bad.columns.get_loc("low")] = 0.0
    assert len(check_non_positive("X", bad)) == 1
    jump = df.copy()
    jump.iloc[10:, jump.columns.get_loc("adj_close")] *= 1.4
    assert [i.check for i in check_large_moves("X", jump, 0.25)] == ["large_move"]


def test_gap_reported_and_never_filled() -> None:
    df = price_frame(date(2024, 1, 1), date(2024, 3, 29)).drop(SESSIONS[20])
    issues = validate_frame("X.NS", df, SESSIONS, 0.25, 5)
    assert [i.date for i in issues if i.check == "gap"] == [str(SESSIONS[20].date())]
    r = log_returns_on_grid(df["adj_close"], SESSIONS)
    # Both the return into and out of the gap are unknown, not 0 %.
    assert np.isnan(r.iloc[20]) and np.isnan(r.iloc[21])
    assert (r.dropna() != 0).all()


def test_zero_volume_filler_and_off_calendar_rows_dropped() -> None:
    df = price_frame(date(2024, 1, 1), date(2024, 3, 29))
    holiday = pd.Timestamp("2024-01-26")
    extra = df.iloc[[17]].copy()
    extra.index = pd.DatetimeIndex([holiday], name="date")
    df = pd.concat([df, extra]).sort_index()
    df.iloc[30, df.columns.get_loc("close")] = df.iloc[29]["close"]
    df.iloc[30, df.columns.get_loc("volume")] = 0.0
    out = clean_frame("X.NS", df, SESSIONS)
    assert holiday not in out.index
    assert df.index[30] not in out.index


def _settings(tmp_path: Path) -> Settings:
    base = load_settings()
    data = base.data.model_copy(
        update={"raw_dir": tmp_path / "raw", "reports_dir": tmp_path / "reports"}
    )
    return base.model_copy(update={"data": data})


def test_ingest_is_rerunnable_and_lists_missing(tmp_path: Path) -> None:
    s = _settings(tmp_path)
    frames = {
        "AAA.NS": price_frame(date(2023, 1, 2), date(2024, 3, 29), seed=1),
        "^NSEI": price_frame(date(2023, 1, 2), date(2024, 3, 29), seed=2),
    }
    now = datetime(2024, 3, 29, 12, 0, tzinfo=UTC)  # 17:30 IST
    tickers = ["AAA.NS", "^NSEI", "MISSING.NS"]
    r1 = run_ingest(s, FakeProvider(frames), now_utc=now, tickers=tickers)
    first = pd.read_parquet(tmp_path / "raw" / "AAA.NS.parquet")
    r2 = run_ingest(s, FakeProvider(frames), now_utc=now, tickers=tickers)
    second = pd.read_parquet(tmp_path / "raw" / "AAA.NS.parquet")
    pd.testing.assert_frame_equal(first, second)
    assert r1["missing_symbols"] == r2["missing_symbols"] == ["MISSING.NS"]
    assert (tmp_path / "reports" / "data_quality.md").exists()


def test_ingest_drops_partial_bar_for_today(tmp_path: Path) -> None:
    s = _settings(tmp_path)
    frames = {"AAA.NS": price_frame(date(2024, 1, 1), date(2024, 3, 28))}
    now = datetime(2024, 3, 28, 5, 0, tzinfo=UTC)  # 10:30 IST, market open
    run_ingest(s, FakeProvider(frames), now_utc=now, tickers=["AAA.NS"])
    stored = pd.read_parquet(tmp_path / "raw" / "AAA.NS.parquet")
    assert stored.index.max() == pd.Timestamp("2024-03-27")


@pytest.mark.parametrize("ticker", ["^INDIAVIX"])
def test_vix_large_moves_not_flagged(ticker: str) -> None:
    df = price_frame(date(2024, 1, 1), date(2024, 3, 29))
    df.iloc[10:, df.columns.get_loc("adj_close")] *= 1.5
    issues = validate_frame(ticker, df, SESSIONS, 0.25, 5)
    assert not [i for i in issues if i.check.startswith("large_move")]


def test_validate_filler_handles_unsorted_duplicates() -> None:
    df = price_frame(date(2024, 1, 1), date(2024, 3, 29))
    df.iloc[10, df.columns.get_loc("close")] = df.iloc[9]["close"]
    df.iloc[10, df.columns.get_loc("volume")] = 0.0
    shuffled = df.iloc[::-1]
    issues = validate_frame("X.NS", shuffled, SESSIONS, 0.25, 5)
    assert [i.date for i in issues if i.check == "zero_volume_filler"] == [str(df.index[10].date())]


def test_load_events_keeps_empty_strings(tmp_path: Path) -> None:
    from nifty.data.validate import load_events

    p = tmp_path / "events.csv"
    p.write_text("ticker,date,action,reason\nAAA.NS,2024-01-02,keep,\n", encoding="utf-8")
    df = load_events(p)
    assert df.loc[0, "reason"] == ""
