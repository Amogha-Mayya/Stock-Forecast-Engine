"""Zero-shot time-series foundation models: Chronos-3 (Amazon) and TimesFM 2.5 (Google).

Idea: large transformers pretrained on huge collections of time series. Given the
last ``context`` daily returns, they output quantiles of the next value directly, so
no fitting is done here ("zero-shot").

From their 10 % and 90 % quantiles we take the 80 % range as-is, the median as the
mean, and an implied sigma = (q90 - q10) / (2 * 1.2816), the sigma a normal
distribution would need to have that 80 % width.

Caveat (contamination): their pretraining corpora may include historical stock
prices, so their backtests are labelled "possibly contaminated"; only live
forecasts count as clean.

Requires the optional ``foundation`` dependency group: ``uv sync --group foundation``.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd

from nifty.forecast import Forecast
from nifty.models.volatility import Z80_NORMAL

CONTEXT = 512
CHRONOS_ID = "amazon/chronos-3-mini"
TIMESFM_ID = "google/timesfm-2.5-200m-pytorch"
CONTAMINATION_LABEL = "possibly contaminated (pretraining may include these prices)"
SCALE = 100.0  # models see returns in percent


@lru_cache(maxsize=1)
def _chronos() -> Any:
    from chronos import Chronos3Pipeline

    return Chronos3Pipeline.from_pretrained(CHRONOS_ID, device_map="cpu")


@lru_cache(maxsize=1)
def _timesfm(batch: int = 64) -> Any:
    import timesfm

    model = timesfm.TimesFM_2p5_200M_torch.from_pretrained(TIMESFM_ID)
    model.compile(
        timesfm.ForecastConfig(
            max_context=CONTEXT,
            max_horizon=128,
            normalize_inputs=True,
            per_core_batch_size=batch,
            use_continuous_quantile_head=True,
            fix_quantile_crossing=True,
        )
    )
    return model


def quantiles_chronos(contexts: list[np.ndarray]) -> np.ndarray:
    """(n, 3) array of q10, q50, q90 for the next return, decimal units."""
    q, _ = _chronos().predict_quantiles(
        [c[-CONTEXT:].astype(np.float32) * SCALE for c in contexts],
        prediction_length=1,
        quantile_levels=[0.1, 0.5, 0.9],
    )
    return np.stack([t[0, 0].numpy() for t in q]) / SCALE


def quantiles_timesfm(contexts: list[np.ndarray]) -> np.ndarray:
    """(n, 3) array of q10, q50, q90. TimesFM returns [mean, q10, ..., q90]."""
    _, qt = _timesfm().forecast(
        horizon=1, inputs=[c[-CONTEXT:].astype(np.float32) * SCALE for c in contexts]
    )
    return np.asarray(qt[:, 0, [1, 5, 9]], dtype=float) / SCALE


QUANTILE_FNS = {"chronos3_mini": quantiles_chronos, "timesfm2p5_200m": quantiles_timesfm}


def to_forecast(symbol: str, made_on: date, target: date, q: np.ndarray) -> Forecast:
    q10, q50, q90 = (float(v) for v in np.sort(q))
    sigma = max((q90 - q10) / (2 * Z80_NORMAL), 1e-6)
    return Forecast(symbol, made_on, target, q50, sigma, q10, q90)


class FoundationForecaster:
    """``Forecaster`` adapter. ``fit`` does nothing: these models are zero-shot."""

    def __init__(self, name: str) -> None:
        if name not in QUANTILE_FNS:
            raise ValueError(f"unknown foundation model {name}")
        self.name = name

    def fit(self, history: pd.DataFrame) -> None:
        return None

    def predict(self, history: pd.DataFrame) -> Forecast:
        from nifty.data.calendar import next_session

        r = history["ret"].dropna().to_numpy(float)
        made_on = pd.Timestamp(history.index[-1]).date()
        q = QUANTILE_FNS[self.name]([r])[0]
        return to_forecast(str(history["symbol"].iloc[-1]), made_on, next_session(made_on), q)
