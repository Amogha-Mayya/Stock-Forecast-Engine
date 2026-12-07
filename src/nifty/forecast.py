"""The shared forecast record and the interface every model implements.

A forecast made on trading day ``t`` (after the close) describes the log return
``r[t+1] = ln(adj_close[t+1] / adj_close[t])`` of the next NSE trading day.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Protocol, runtime_checkable

import pandas as pd


@dataclass(frozen=True, slots=True)
class Forecast:
    """One next-day forecast for one symbol.

    ``mean`` and ``sigma`` are in log-return units (0.01 = about 1 %).
    ``lower_80`` / ``upper_80`` bound the central 80 % range for the return.
    """

    symbol: str
    made_on: date
    target_date: date
    mean: float
    sigma: float
    lower_80: float
    upper_80: float

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ValueError("symbol must be non-empty")
        if self.target_date <= self.made_on:
            raise ValueError("target_date must be after made_on (no same-day forecasts)")
        values = (self.mean, self.sigma, self.lower_80, self.upper_80)
        if not all(math.isfinite(v) for v in values):
            raise ValueError("forecast values must be finite")
        if self.sigma <= 0:
            raise ValueError("sigma must be positive")
        if not self.lower_80 <= self.mean <= self.upper_80:
            raise ValueError("need lower_80 <= mean <= upper_80")

    @property
    def width_80(self) -> float:
        return self.upper_80 - self.lower_80

    def contains(self, realised_return: float) -> bool:
        """True if the realised return falls inside the 80 % range."""
        return self.lower_80 <= realised_return <= self.upper_80


@runtime_checkable
class Forecaster(Protocol):
    """Interface shared by baselines, GARCH models, ML models and foundation models.

    ``history`` holds only rows dated on or before the forecast day ``t``.
    Implementations must never look past its last row.
    """

    name: str

    def fit(self, history: pd.DataFrame) -> None: ...

    def predict(self, history: pd.DataFrame) -> Forecast: ...
