"""Price providers behind one interface.

``yfinance`` first; Angel One SmartAPI can be added later as another class with the
same ``fetch`` signature.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Protocol

import pandas as pd

log = logging.getLogger(__name__)

PRICE_COLUMNS = ["open", "high", "low", "close", "adj_close", "volume"]


class PriceProvider(Protocol):
    name: str

    def fetch(self, tickers: list[str], start: date, end: date) -> dict[str, pd.DataFrame]:
        """Daily bars for ``start <= date <= end``.

        Returns {ticker: frame} with a tz-naive DatetimeIndex named ``date`` and
        ``PRICE_COLUMNS``. Tickers with no data are left out.
        """
        ...


def normalise_yahoo_frame(raw: pd.DataFrame) -> pd.DataFrame:
    """Rename Yahoo columns and index to our schema; drop all-empty rows."""
    rename = {
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Adj Close": "adj_close",
        "Volume": "volume",
    }
    df = raw.rename(columns=rename)
    missing = [c for c in PRICE_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"provider frame missing columns {missing}")
    df = df[PRICE_COLUMNS].astype("float64")
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df.index.name = "date"
    return df.dropna(how="all")


class YFinanceProvider:
    """Yahoo Finance via ``yfinance``. ``auto_adjust=False`` keeps both the raw close
    and the split/dividend-adjusted close (``Adj Close``)."""

    name = "yfinance"

    def fetch(self, tickers: list[str], start: date, end: date) -> dict[str, pd.DataFrame]:
        import yfinance as yf

        out: dict[str, pd.DataFrame] = {}
        for ticker in tickers:
            raw = yf.download(
                ticker,
                start=start.isoformat(),
                end=(end + timedelta(days=1)).isoformat(),  # yfinance end is exclusive
                auto_adjust=False,
                actions=False,
                progress=False,
                multi_level_index=False,
                threads=False,
            )
            if raw is None or raw.empty:
                log.warning("no data for %s", ticker)
                continue
            out[ticker] = normalise_yahoo_frame(raw)
        return out
