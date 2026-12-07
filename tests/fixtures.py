"""Small offline fixtures. Tests never touch the network."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from nifty.data import calendar
from nifty.data.provider import PRICE_COLUMNS


def price_frame(start: date, end: date, seed: int = 0, base: float = 100.0) -> pd.DataFrame:
    """Synthetic daily bars on real NSE sessions."""
    idx = calendar.sessions(start, end)
    rng = np.random.default_rng(seed)
    close = base * np.exp(np.cumsum(rng.normal(0, 0.015, len(idx))))
    df = pd.DataFrame(
        {
            "open": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "adj_close": close,
            "volume": rng.integers(1_000, 10_000, len(idx)).astype(float),
        },
        index=idx,
    )
    df.index.name = "date"
    return df[PRICE_COLUMNS]


def garch_returns(n: int, seed: int = 0) -> np.ndarray:
    """Simulated GARCH(1,1) log returns (daily, decimal units)."""
    rng = np.random.default_rng(seed)
    omega, alpha, beta = 2e-6, 0.08, 0.9
    var = omega / (1 - alpha - beta)
    out = np.empty(n)
    for i in range(n):
        out[i] = np.sqrt(var) * rng.standard_t(6) / np.sqrt(6 / 4)
        var = omega + alpha * out[i] ** 2 + beta * var
    return out


class FakeProvider:
    name = "fake"

    def __init__(self, frames: dict[str, pd.DataFrame]) -> None:
        self.frames = frames

    def fetch(self, tickers: list[str], start: date, end: date) -> dict[str, pd.DataFrame]:
        return {t: self.frames[t].loc[str(start) : str(end)] for t in tickers if t in self.frames}
