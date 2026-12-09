"""Stock universe from ``index_membership.csv``.

Until point-in-time membership is sourced, the list is today's constituents, so
every backtest over it is survivorship-biased and is labelled as such.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

SURVIVORSHIP_LABEL = "survivorship-biased (current NIFTY 50 constituents, not point-in-time)"


def load_membership(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    expected = ["symbol", "start", "end", "source"]
    if list(df.columns) != expected:
        raise ValueError(f"{path} must have columns {expected}")
    if df["symbol"].duplicated().any():
        raise ValueError("duplicate symbols in membership file")
    return df


def yahoo_ticker(symbol: str) -> str:
    return f"{symbol}.NS"


def symbol_from_ticker(ticker: str) -> str:
    return ticker.removesuffix(".NS")


def stock_tickers(path: Path) -> list[str]:
    return [yahoo_ticker(s) for s in load_membership(path)["symbol"]]


def is_point_in_time(path: Path) -> bool:
    """True only once every row has a sourced start date."""
    return bool((load_membership(path)["start"] != "").all())


def survivorship_label(path: Path) -> str:
    return "point-in-time membership" if is_point_in_time(path) else SURVIVORSHIP_LABEL


def members_on(path: Path, day: date) -> list[str]:
    """Members on ``day`` where dates are known; unknown starts count as members."""
    df = load_membership(path)
    d = day.isoformat()
    ok = ((df["start"] == "") | (df["start"] <= d)) & ((df["end"] == "") | (df["end"] >= d))
    return [yahoo_ticker(s) for s in df.loc[ok, "symbol"]]
