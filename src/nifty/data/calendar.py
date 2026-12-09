"""NSE trading-day calendar.

``exchange_calendars`` has no NSE calendar, so we use BSE (``XBOM``): both exchanges
follow the same SEBI-notified holiday list. Special one-hour sessions (e.g. Muhurat
trading on Diwali) are not in the calendar; ingest reports and drops them.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

import exchange_calendars as xcals
import pandas as pd

CALENDAR_NAME = "XBOM"


@lru_cache(maxsize=1)
def _calendar() -> xcals.ExchangeCalendar:
    return xcals.get_calendar(CALENDAR_NAME, start="2010-01-01")


def _check_range(d: date) -> None:
    cal = _calendar()
    if not cal.first_session.date() <= d <= cal.last_session.date():
        raise ValueError(
            f"{d} is outside the known NSE calendar ({cal.last_session.date()}); "
            "upgrade exchange-calendars to get the new holiday list"
        )


def sessions(start: date, end: date) -> pd.DatetimeIndex:
    """All NSE trading days in [start, end], tz-naive dates."""
    _check_range(start)
    _check_range(end)
    return pd.DatetimeIndex(_calendar().sessions_in_range(start, end)).tz_localize(None)


def is_session(d: date) -> bool:
    _check_range(d)
    return bool(_calendar().is_session(pd.Timestamp(d)))


def next_session(d: date) -> date:
    """First trading day strictly after ``d``."""
    _check_range(d)
    nxt = _calendar().date_to_session(pd.Timestamp(d), direction="next")
    if nxt.date() == d:
        nxt = _calendar().next_session(nxt)
    return nxt.date()  # type: ignore[no-any-return]


def previous_session(d: date) -> date:
    """Last trading day strictly before ``d``."""
    _check_range(d)
    prv = _calendar().date_to_session(pd.Timestamp(d), direction="previous")
    if prv.date() == d:
        prv = _calendar().previous_session(prv)
    return prv.date()  # type: ignore[no-any-return]
