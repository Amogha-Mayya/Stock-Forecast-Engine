"""Data-quality checks. All pure functions: frame in, list of issues out.

Nothing here edits prices. In particular a missing day is never forward-filled,
because that would create a fake 0 % return.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass(frozen=True, slots=True)
class Issue:
    ticker: str
    check: str
    date: str | None
    detail: str

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)


def check_duplicates(ticker: str, df: pd.DataFrame) -> list[Issue]:
    dup = df.index[df.index.duplicated()]
    return [
        Issue(ticker, "duplicate_date", str(d.date()), "date appears more than once") for d in dup
    ]


def check_non_positive(ticker: str, df: pd.DataFrame) -> list[Issue]:
    price_cols = ["open", "high", "low", "close", "adj_close"]
    bad = df[(df[price_cols] <= 0).any(axis=1)]
    return [Issue(ticker, "non_positive_price", str(d.date()), "a price <= 0") for d in bad.index]


def check_missing_prices(ticker: str, df: pd.DataFrame) -> list[Issue]:
    bad = df[df["adj_close"].isna()]
    return [Issue(ticker, "missing_price", str(d.date()), "adj_close is NaN") for d in bad.index]


def check_off_calendar(ticker: str, df: pd.DataFrame, sessions: pd.DatetimeIndex) -> list[Issue]:
    extra = df.index.difference(sessions)
    return [
        Issue(ticker, "off_calendar_date", str(d.date()), "not an NSE session (dropped)")
        for d in extra
    ]


def check_gaps(ticker: str, df: pd.DataFrame, sessions: pd.DatetimeIndex) -> list[Issue]:
    """Sessions between the ticker's first and last bar that have no bar."""
    if df.empty:
        return []
    span = sessions[(sessions >= df.index.min()) & (sessions <= df.index.max())]
    missing = span.difference(df.index)
    return [Issue(ticker, "gap", str(d.date()), "NSE session with no bar") for d in missing]


def is_index_like(ticker: str) -> bool:
    """Indices (``^NSEI``, ``^INDIAVIX``) have no reliable volume."""
    return ticker.startswith("^")


def filler_mask(ticker: str, df: pd.DataFrame) -> pd.Series:
    """Rows with zero volume and a close identical to the previous bar.

    Yahoo inserts these on holidays and outages. Keeping one would create a fake 0 %
    return, so they are dropped for tradable tickers.
    """
    if is_index_like(ticker):
        return pd.Series(False, index=df.index)
    unchanged = df["close"].eq(df["close"].shift(1))
    return df["volume"].eq(0) & unchanged


def check_filler(ticker: str, df: pd.DataFrame) -> list[Issue]:
    bad = df.index[filler_mask(ticker, df)]
    return [
        Issue(ticker, "zero_volume_filler", str(d.date()), "volume 0, close unchanged (dropped)")
        for d in bad
    ]


def load_events(path: Path) -> pd.DataFrame:
    """Reviewed events: ``drop_row`` (bad bar), ``drop_return`` (price real, return
    across it not economic), ``keep`` (real move, explained)."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(df.columns) != ["ticker", "date", "action", "reason"]:
        raise ValueError(f"{path} must have columns ticker,date,action,reason")
    bad = set(df["action"]) - {"drop_row", "drop_return", "keep"}
    if bad:
        raise ValueError(f"unknown actions {bad}")
    return df


def events_for(events: pd.DataFrame | None, ticker: str, action: str) -> pd.DatetimeIndex:
    if events is None:
        return pd.DatetimeIndex([])
    sel = events[(events["ticker"] == ticker) & (events["action"] == action)]
    return pd.DatetimeIndex(pd.to_datetime(sel["date"]))


def check_large_moves(ticker: str, df: pd.DataFrame, threshold: float) -> list[Issue]:
    """Day-on-day adjusted moves with |simple return| > threshold.

    Adjusted prices already absorb splits and dividends, so a move this big is
    'unexplained' until someone records a reason (e.g. a demerger or a crash).
    """
    ret = df["adj_close"].pct_change()
    big = ret[ret.abs() > threshold]
    return [
        Issue(ticker, "large_move", str(pd.Timestamp(str(d)).date()), f"adjusted move {r:+.1%}")
        for d, r in big.items()
    ]


def check_stale(ticker: str, df: pd.DataFrame, max_unchanged: int) -> list[Issue]:
    """Runs of identical closes longer than ``max_unchanged`` (often stale data)."""
    c = df["close"].to_numpy()
    if len(c) < 2:
        return []
    same = np.r_[False, c[1:] == c[:-1]]
    issues: list[Issue] = []
    run = 0
    for i, s in enumerate(same):
        run = run + 1 if s else 0
        if run == max_unchanged:
            issues.append(
                Issue(
                    ticker,
                    "stale_run",
                    str(pd.Timestamp(df.index[i]).date()),
                    f"{run + 1} identical closes",
                )
            )
    return issues


def validate_frame(
    ticker: str,
    df: pd.DataFrame,
    sessions: pd.DatetimeIndex,
    max_move: float,
    max_unchanged: int,
    events: pd.DataFrame | None = None,
    vix_symbol: str = "^INDIAVIX",
) -> list[Issue]:
    """Run every check on the raw frame (before any cleaning)."""
    issues = check_duplicates(ticker, df)
    issues += check_non_positive(ticker, df)
    issues += check_missing_prices(ticker, df)
    issues += check_off_calendar(ticker, df, sessions)
    deduped = df[~df.index.duplicated(keep="first")].sort_index()
    issues += check_filler(ticker, deduped[deduped.index.isin(sessions)])
    clean = clean_frame(ticker, df, sessions, events)
    issues += check_gaps(ticker, clean, sessions)
    if ticker != vix_symbol:  # VIX is a volatility level; 25 % days are normal
        explained = {
            str(d.date()): "explained"
            for a in ("keep", "drop_return")
            for d in events_for(events, ticker, a)
        }
        for issue in check_large_moves(ticker, clean, max_move):
            if issue.date in explained:
                issue = Issue(ticker, "large_move_explained", issue.date, issue.detail)
            issues.append(issue)
    issues += check_stale(ticker, clean, max_unchanged)
    return issues


def clean_frame(
    ticker: str,
    df: pd.DataFrame,
    sessions: pd.DatetimeIndex,
    events: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """The only cleaning we allow, all of it deletion: keep the first of duplicate
    dates; drop non-sessions, zero-volume fillers, reviewed bad bars, and rows with a
    missing or non-positive adj_close. No filling, no smoothing."""
    out = df[~df.index.duplicated(keep="first")].sort_index()
    out = out[out.index.isin(sessions)]
    out = out[~filler_mask(ticker, out)]
    out = out[~out.index.isin(events_for(events, ticker, "drop_row"))]
    out = out[out["adj_close"].notna() & (out["adj_close"] > 0)]
    return out
