"""Adaptive conformal prediction for the 80 % range (Gibbs & Candes, 2021).

Idea: a volatility model gives mean m and sigma, but its distribution shape may be
wrong, so a range m +/- 1.28 sigma will not contain the return exactly 80 % of the
time. Conformal prediction learns the multiplier from the model's own past errors:

    score s_i = |r_i - m_i| / sigma_i          (how many sigmas the miss was)
    q_t       = (1 - alpha_t) quantile of the last W realised scores
    range_t   = m_t +/- q_t * sigma_t

The adaptive part: after each day, alpha_{t+1} = alpha_t + gamma * (alpha - miss_t).
If the range missed, alpha_t falls, so the next quantile, and the next range, is
higher. If it covered, the range shrinks slightly. Over time the miss rate is pulled
to alpha, even when the market regime shifts.

Assumption: the recent distribution of scores is a fair guide to tomorrow's. ACI's
long-run coverage guarantee holds even if it is not, but daily coverage can wander.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class ConformalResult:
    lower: np.ndarray
    upper: np.ndarray
    q: np.ndarray  # multiplier applied to sigma
    alpha_t: np.ndarray


def conformal_quantile(past: np.ndarray, level: float) -> float:
    """Finite-sample conformal quantile: the ceil((n+1)*level)-th smallest score.

    ``level`` >= 1 means "wider than anything seen": returns +inf.
    """
    n = len(past)
    k = int(np.ceil((n + 1) * level))
    if k > n:
        return float("inf")
    if k < 1:
        return 0.0
    return float(np.partition(past, k - 1)[k - 1])


def adaptive_conformal(
    mean: np.ndarray,
    sigma: np.ndarray,
    ret: np.ndarray,
    coverage: float = 0.8,
    gamma: float = 0.005,
    window: int = 250,
) -> ConformalResult:
    """Run ACI in time order over one series.

    Row i is a forecast whose realised return ``ret[i]`` is learned only after it is
    made; rows are consecutive, so the scores of rows < i are known at row i.
    The first ``window`` rows have no history and get NaN ranges.
    ``gamma = 0`` gives ordinary rolling (split) conformal with no adaptation.
    """
    mean = np.asarray(mean, dtype=float)
    sigma = np.asarray(sigma, dtype=float)
    ret = np.asarray(ret, dtype=float)
    if not (len(mean) == len(sigma) == len(ret)):
        raise ValueError("mean, sigma and ret must have the same length")
    if not (np.isfinite(mean).all() and np.isfinite(sigma).all() and np.isfinite(ret).all()):
        raise ValueError("mean, sigma and ret must be finite")
    if (sigma <= 0).any():
        raise ValueError("sigma must be positive")
    alpha = 1 - coverage
    n = len(ret)
    scores = np.abs(ret - mean) / sigma
    lower = np.full(n, np.nan)
    upper = np.full(n, np.nan)
    qs = np.full(n, np.nan)
    alphas = np.full(n, np.nan)
    a = alpha
    for i in range(window, n):
        past = scores[i - window : i]
        q = conformal_quantile(past, 1 - a)
        if not np.isfinite(q):
            q = float(past.max()) * 1.5  # alpha_t <= 0: as wide as anything seen, plus
        qs[i], alphas[i] = q, a
        lower[i] = mean[i] - q * sigma[i]
        upper[i] = mean[i] + q * sigma[i]
        miss = float(not lower[i] <= ret[i] <= upper[i])
        a = a + gamma * (alpha - miss)
    return ConformalResult(lower, upper, qs, alphas)


def live_multiplier(
    past_mean: np.ndarray,
    past_sigma: np.ndarray,
    past_ret: np.ndarray,
    coverage: float = 0.8,
    gamma: float = 0.005,
    window: int = 250,
) -> float:
    """Multiplier q for tomorrow, replaying ACI over all realised history."""
    n = len(past_ret)
    if n <= window:
        raise ValueError(f"need more than {window} past forecasts, got {n}")
    alpha = 1 - coverage
    scores = np.abs(past_ret - past_mean) / past_sigma
    res = adaptive_conformal(past_mean, past_sigma, past_ret, coverage, gamma, window)
    last = n - 1
    miss = float(not res.lower[last] <= past_ret[last] <= res.upper[last])
    a_next = res.alpha_t[last] + gamma * (alpha - miss)
    q = conformal_quantile(scores[n - window :], 1 - a_next)
    return q if np.isfinite(q) else float(scores[n - window :].max()) * 1.5
