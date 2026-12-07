"""Paper portfolio simulation. Virtual money only; there is no order-placement code.

Timing: the signal uses data to the close of day t (the last session of a week);
trades fill at the close of the next session t+1, never at the signal-day close.
Accounting uses simple returns. A stock with no quote on a day is marked at its last
price (0 % that day), and its next quote carries the whole move, so total P&L is
exact. This is bookkeeping, not modelling; models never see filled prices.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from nifty.portfolio.optimiser import historical_cvar

WeightFn = Callable[[pd.DataFrame], pd.Series]


def simple_returns_marked(prices: pd.DataFrame) -> pd.DataFrame:
    """Return from the last available price; 0 on days without a quote."""
    last = prices.ffill()
    r = prices / last.shift(1) - 1
    return r.where(prices.notna(), 0.0).fillna(0.0)


def weekly_signal_days(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last NSE session of each ISO week."""
    s = pd.Series(sessions, index=sessions)
    iso = sessions.isocalendar()
    key = iso["year"].astype(str) + "-" + iso["week"].astype(str)
    return pd.DatetimeIndex(s.groupby(key.to_numpy()).max().sort_values().to_numpy())


@dataclass
class SimResult:
    nav: pd.Series  # rupees, after costs
    daily_return: pd.Series
    weights: pd.DataFrame  # target weights at each trade date
    turnover: pd.Series  # one-way traded fraction of NAV at each trade
    costs: pd.Series  # rupees


def simulate(
    returns: pd.DataFrame,
    signal_days: pd.DatetimeIndex,
    weight_fn: Callable[[pd.Timestamp], pd.Series | None],
    capital: float,
    cost_per_side: float,
    start: pd.Timestamp,
) -> SimResult:
    """Run a strategy. ``weight_fn(t)`` returns target weights using data up to t
    (or None to skip). Trades fill at the close of the session after t."""
    dates = returns.index[returns.index >= start]
    pos = pd.Series(dtype=float)  # rupees per stock
    cash = capital
    nav_hist, rets_hist, w_hist, to_hist, cost_hist = {}, {}, {}, {}, {}
    pending: pd.Series | None = None
    signals = set(signal_days)
    prev_nav = capital
    for d in dates:
        # 1. today's market move on yesterday's holdings
        if len(pos):
            pos = pos * (1 + returns.loc[d, pos.index].fillna(0.0))
        nav = cash + float(pos.sum())
        # 2. fill the order generated at the previous signal, at today's close
        if pending is not None:
            target = pending.reindex(pending.index.union(pos.index), fill_value=0.0) * nav
            current = pos.reindex(target.index, fill_value=0.0)
            traded = float((target - current).abs().sum())
            cost = traded * cost_per_side
            nav -= cost
            pos = (pending * nav)[pending > 0]
            cash = nav - float(pos.sum())
            w_hist[d] = pending
            to_hist[d] = traded / (2 * (nav + cost)) if nav > 0 else 0.0
            cost_hist[d] = cost
            pending = None
        nav_hist[d] = nav
        rets_hist[d] = nav / prev_nav - 1
        prev_nav = nav
        # 3. signal at today's close, to be filled tomorrow
        if d in signals:
            w = weight_fn(d)
            if w is not None and len(w):
                pending = w / w.sum()
    return SimResult(
        nav=pd.Series(nav_hist),
        daily_return=pd.Series(rets_hist),
        weights=pd.DataFrame(w_hist).T.fillna(0.0),
        turnover=pd.Series(to_hist, dtype=float),
        costs=pd.Series(cost_hist, dtype=float),
    )


def buy_and_hold(returns: pd.Series, capital: float, cost_per_side: float) -> SimResult:
    """Single purchase at the first close (paying one side of costs), then hold."""
    nav0 = capital * (1 - cost_per_side)
    nav = nav0 * (1 + returns).cumprod()
    daily = nav.pct_change()
    daily.iloc[0] = nav.iloc[0] / capital - 1
    return SimResult(
        nav=nav,
        daily_return=daily,
        weights=pd.DataFrame(),
        turnover=pd.Series([0.5], index=returns.index[:1]),
        costs=pd.Series([capital * cost_per_side], index=returns.index[:1]),
    )


def max_drawdown(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1).min())


def metrics(res: SimResult, capital: float) -> dict[str, float]:
    r = res.daily_return
    years = len(r) / 252
    total = float(res.nav.iloc[-1] / capital)
    vol = float(r.std() * np.sqrt(252))
    return {
        "final_value_inr": float(res.nav.iloc[-1]),
        "cagr": total ** (1 / years) - 1,
        "volatility": vol,
        "sharpe_rf0": float(r.mean() * 252 / vol) if vol > 0 else float("nan"),
        "max_drawdown": max_drawdown(res.nav),
        "cvar95_daily": historical_cvar(r.to_numpy(), 0.95),
        "turnover_per_year": float(res.turnover.sum() / years),
        "costs_paid_inr": float(res.costs.sum()),
        "years": years,
    }
