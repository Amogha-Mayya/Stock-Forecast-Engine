"""Cross-sectional LightGBM forecast of tomorrow's return.

Idea: pool all stocks and learn whether recent returns, volatility, volume, VIX,
moves relative to the index and the market regime say anything about r[t+1].
Formula: gradient-boosted regression trees, y = r[t+1], squared-error loss.
Assumption: the relationship is stable enough between quarterly refits to survive
out of sample. Daily stock returns are close to unpredictable, so the honest
expectation is a tiny edge or none.

Hyperparameters are fixed in advance (shallow trees, heavy regularisation), not
tuned, so nothing about them is learned from the evaluation period.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

PARAMS: dict[str, Any] = {
    "objective": "regression",
    "learning_rate": 0.03,
    "n_estimators": 300,
    "num_leaves": 15,
    "min_child_samples": 500,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 10.0,
    "random_state": 42,
    "deterministic": True,
    "force_row_wise": True,
    "n_jobs": 4,
    "verbose": -1,
}


def clip_bounds(y: np.ndarray, q: float = 0.01) -> tuple[float, float]:
    """Winsorisation bounds learned from training targets only."""
    return float(np.quantile(y, q)), float(np.quantile(y, 1 - q))


def walk_forward_ml(
    panel: pd.DataFrame,
    features: list[str],
    min_train_days: int,
    refit_every: int,
    seed: int = 42,
) -> pd.Series:
    """Out-of-sample predictions indexed like ``panel`` rows that were predicted.

    At refit day T we train on rows whose *target* was known by T, i.e. rows dated
    before T (their target is r at a day <= T). We then predict rows dated T up to
    the next refit.
    """
    from lightgbm import LGBMRegressor

    dates = panel.index.get_level_values("date").unique().sort_values()
    preds: list[pd.Series] = []
    for i in range(min_train_days, len(dates), refit_every):
        t_refit = dates[i]
        block_end = dates[min(i + refit_every, len(dates)) - 1]
        d = panel.index.get_level_values("date")
        train = panel[(d < t_refit)].dropna(subset=[*features, "target"])
        test = panel[(d >= t_refit) & (d <= block_end)].dropna(subset=features)
        if train.empty or test.empty:
            continue
        lo, hi = clip_bounds(train["target"].to_numpy())
        y = train["target"].clip(lo, hi)
        model = LGBMRegressor(**{**PARAMS, "random_state": seed})
        model.fit(train[features], y)
        preds.append(pd.Series(model.predict(test[features]), index=test.index))
    return pd.concat(preds).rename("pred") if preds else pd.Series(dtype=float, name="pred")
