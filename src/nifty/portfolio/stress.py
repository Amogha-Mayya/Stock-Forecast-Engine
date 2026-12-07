"""Crash tests: block-bootstrap Monte Carlo and a Feb-Mar 2020 replay."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from nifty.portfolio.backtest import max_drawdown


def block_bootstrap_paths(
    daily: pd.DataFrame, block: int, horizon: int, n_paths: int, seed: int
) -> np.ndarray:
    """Resample whole blocks of consecutive days (circular), the same blocks for every
    strategy, so volatility clustering and cross-strategy correlation survive.

    Returns array (n_paths, horizon, n_strategies) of daily returns.
    """
    rng = np.random.default_rng(seed)
    x = daily.to_numpy(float)
    n = len(x)
    n_blocks = int(np.ceil(horizon / block))
    starts = rng.integers(0, n, size=(n_paths, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    idx = idx.reshape(n_paths, -1)[:, :horizon]
    return np.asarray(x[idx], dtype=float)


def monte_carlo_summary(
    daily: pd.DataFrame, block: int = 20, horizon: int = 252, n_paths: int = 5000, seed: int = 42
) -> dict[str, Any]:
    paths = block_bootstrap_paths(daily, block, horizon, n_paths, seed)
    out: dict[str, Any] = {}
    for j, name in enumerate(daily.columns):
        nav = np.cumprod(1 + paths[:, :, j], axis=1)
        final = nav[:, -1] - 1
        dd = (nav / np.maximum.accumulate(nav, axis=1) - 1).min(axis=1)
        worst = np.sort(final)[: max(1, int(0.05 * n_paths))]
        out[str(name)] = {
            "median_1y_return": float(np.median(final)),
            "p5_1y_return": float(np.percentile(final, 5)),
            "p95_1y_return": float(np.percentile(final, 95)),
            "cvar95_1y_return": float(worst.mean()),
            "prob_loss_over_20pct": float((final < -0.2).mean()),
            "median_max_drawdown": float(np.median(dd)),
            "p5_max_drawdown": float(np.percentile(dd, 5)),
        }
    return out


def window_stats(daily: pd.Series, start: str, end: str) -> dict[str, float]:
    r = daily.loc[start:end]
    nav = (1 + r).cumprod()
    return {
        "return": float(nav.iloc[-1] - 1),
        "max_drawdown": max_drawdown(pd.concat([pd.Series([1.0]), nav], ignore_index=True)),
        "worst_day": float(r.min()),
        "days": len(r),
    }


def replay_weights(
    weights: pd.Series, returns: pd.DataFrame, start: str, end: str
) -> dict[str, float]:
    """Hold fixed ``weights`` (drifting, no rebalance) through a past window."""
    r = returns.loc[start:end, weights.index].fillna(0.0)
    growth = (1 + r).cumprod()
    nav = (growth * weights).sum(axis=1) / weights.sum()
    daily = nav.pct_change().fillna(nav.iloc[0] - 1)
    return window_stats(daily, start, end)
