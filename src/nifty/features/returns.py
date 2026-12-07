"""Log returns on the NSE session grid.

``r[t] = ln(adj_close[t] / adj_close[t-1])`` where ``t-1`` is the previous NSE
session. If either price is missing the return is NaN: a gap is never bridged
and never filled, so it can never become a fake 0 % day.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from nifty.data import calendar
from nifty.data.store import read_prices
from nifty.data.validate import events_for


def log_returns_on_grid(
    prices: pd.Series, grid: pd.DatetimeIndex, drop_dates: pd.DatetimeIndex | None = None
) -> pd.Series:
    """Session-aligned log returns; NaN where a neighbouring price is missing."""
    p = prices.reindex(grid)  # missing sessions become NaN, not filled
    r = pd.Series(np.log(p / p.shift(1)), index=grid, name=prices.name)
    if drop_dates is not None and len(drop_dates):
        r[r.index.isin(drop_dates)] = np.nan
    return r


def load_panel(
    raw_dir: Path,
    tickers: list[str],
    start: date,
    end: date,
    field: str = "adj_close",
) -> pd.DataFrame:
    """Wide frame (sessions x tickers) of one price field. Tickers with no file are
    skipped."""
    grid = calendar.sessions(start, end)
    cols = {}
    for t in tickers:
        try:
            cols[t] = read_prices(raw_dir, t)[field].reindex(grid)
        except FileNotFoundError:
            continue
    return pd.DataFrame(cols, index=grid)


def returns_panel(
    raw_dir: Path,
    tickers: list[str],
    start: date,
    end: date,
    events: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Wide frame of session log returns, with reviewed ``drop_return`` days removed."""
    prices = load_panel(raw_dir, tickers, start, end)
    out = {
        t: log_returns_on_grid(
            prices[t], pd.DatetimeIndex(prices.index), events_for(events, t, "drop_return")
        )
        for t in prices.columns
    }
    return pd.DataFrame(out, index=prices.index)
