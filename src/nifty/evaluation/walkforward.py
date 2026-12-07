"""Walk-forward evaluation: expanding window, periodic refits, never shuffled.

At refit point T the model is fitted on returns up to and including T. It then
forecasts every day from T until the next refit, each forecast using returns up to
its own day only.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

from nifty.models.volatility import VolModel


def refit_points(n: int, min_train: int, refit_every: int) -> list[int]:
    """Indices T (last training observation) where the model is refitted."""
    return list(range(min_train - 1, n - 1, refit_every))


def walk_forward_sigma(
    make_model: Callable[[], VolModel],
    r: pd.Series,
    min_train: int,
    refit_every: int,
    sessions: pd.DatetimeIndex,
    include_last: bool = False,
) -> pd.DataFrame:
    """One-step-ahead forecasts for a single return series.

    ``r``: valid (non-NaN) log returns indexed by session date.
    Returns rows: made_on, target_date, mean, sigma, z80, ret (realised r[t+1]).
    A row is kept only if its target is the very next NSE session, so a gap in the
    data never turns a 2-day move into a 1-day forecast target.

    ``include_last=True`` (live use) adds the forecast made on the last day, whose
    target is in the future: its ``ret`` is NaN and its target is the next session.
    """
    r = r.dropna()
    values = r.to_numpy(dtype=float)
    dates = pd.DatetimeIndex(r.index)
    n = len(values)
    rows: list[pd.DataFrame] = []
    for t in refit_points(n, min_train, refit_every):
        model = make_model()
        model._fit(values[: t + 1])
        last = min(t + refit_every - 1, n - 2)  # last forecast day in this block
        path = model.sigma_path(values[: last + 1])
        idx = np.arange(t, last + 1)
        rows.append(
            pd.DataFrame(
                {
                    "made_on": dates[idx],
                    "target_date": dates[idx + 1],
                    "mean": model.mean_,
                    "sigma": path[idx],
                    "z80": model.z80(),
                    "ret": values[idx + 1],
                }
            )
        )
    cols = ["made_on", "target_date", "mean", "sigma", "z80", "ret"]
    out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=cols)
    nxt = pd.Series(sessions[1:], index=sessions[:-1])
    out = out[out["target_date"] == out["made_on"].map(nxt)].reset_index(drop=True)
    if include_last and n >= min_train:
        from nifty.data.calendar import next_session

        t_last = refit_points(n + 1, min_train, refit_every)[-1]  # latest refit <= n-1
        model = make_model()
        model._fit(values[: t_last + 1])
        sigma = float(model.sigma_path(values)[-1])
        last_row = pd.DataFrame(
            {
                "made_on": [dates[-1]],
                "target_date": [pd.Timestamp(next_session(dates[-1].date()))],
                "mean": [model.mean_],
                "sigma": [sigma],
                "z80": [model.z80()],
                "ret": [np.nan],
            }
        )
        out = pd.concat([out, last_row], ignore_index=True)
    return out
