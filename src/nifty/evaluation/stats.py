"""Losses and statistical tests. Small pure functions."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import stats


def qlike(sigma2: np.ndarray, r2: np.ndarray) -> np.ndarray:
    """QLIKE loss of a variance forecast against the squared return.

    L = ln(sigma2) + r2 / sigma2.
    It is minimised in expectation by the true variance, and it stays a fair ranking
    even though r2 is a very noisy stand-in for true variance (Patton 2011). It
    punishes under-prediction more than over-prediction.
    """
    return np.asarray(np.log(sigma2) + r2 / sigma2, dtype=float)


def newey_west_variance(x: np.ndarray, lags: int | None = None) -> float:
    """Long-run variance of the mean of ``x`` (HAC, Bartlett weights)."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n == 0:
        raise ValueError("newey_west_variance requires at least one observation")
    if lags is None:
        lags = math.floor(4 * (n / 100) ** (2 / 9))
    lags = min(lags, n - 1)
    u = x - x.mean()
    lrv = float(u @ u) / n
    for k in range(1, lags + 1):
        w = 1 - k / (lags + 1)
        lrv += 2 * w * float(u[k:] @ u[:-k]) / n
    return lrv


@dataclass(frozen=True)
class DMResult:
    mean_diff: float  # mean of loss_model - loss_baseline; negative = model better
    stat: float
    p_two_sided: float
    p_model_better: float
    n: int


def diebold_mariano(loss_model: np.ndarray, loss_base: np.ndarray, h: int = 1) -> DMResult:
    """Diebold-Mariano test of equal forecast accuracy.

    d_t = loss_model_t - loss_base_t. Under H0, E[d] = 0. DM = mean(d) / sqrt(LRV/n),
    with a Newey-West long-run variance because daily losses are autocorrelated, and
    the Harvey-Leybourne-Newbold small-sample correction with Student-t p-values.
    """
    d = np.asarray(loss_model, float) - np.asarray(loss_base, float)
    n = len(d)
    lrv = newey_west_variance(d)
    if lrv <= 0 or np.allclose(d, 0, atol=1e-12):  # identical forecasts: no evidence
        return DMResult(float(d.mean()), 0.0, 1.0, 0.5, n)
    dm = d.mean() / math.sqrt(lrv / n)
    hln = math.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    stat = dm * hln
    return DMResult(
        mean_diff=float(d.mean()),
        stat=float(stat),
        p_two_sided=float(2 * stats.t.sf(abs(stat), df=n - 1)),
        p_model_better=float(stats.t.cdf(stat, df=n - 1)),
        n=n,
    )


@dataclass(frozen=True)
class KupiecResult:
    n: int
    misses: int
    expected_rate: float
    observed_rate: float
    lr: float
    p_value: float


def kupiec_pof(misses: int, n: int, expected_rate: float) -> KupiecResult:
    """Kupiec proportion-of-failures test.

    H0: the miss rate equals ``expected_rate`` (0.2 for an 80 % range).
    LR = -2 ln[ L(p0) / L(p_hat) ] ~ chi2(1). Assumes misses are independent.
    """
    if n == 0:
        raise ValueError("kupiec_pof requires n > 0")
    p0, x = expected_rate, misses
    ph = x / n

    def ll(p: float) -> float:
        a = (n - x) * math.log(1 - p) if x < n else 0.0
        b = x * math.log(p) if x > 0 else 0.0
        return a + b

    lr = -2 * (ll(p0) - ll(ph)) if 0 < ph < 1 else -2 * ll(p0)
    return KupiecResult(n, x, p0, ph, float(lr), float(stats.chi2.sf(lr, 1)))


def interval_score(lower: np.ndarray, upper: np.ndarray, y: np.ndarray, alpha: float) -> np.ndarray:
    """Winkler / interval score (Gneiting & Raftery 2007), lower is better.

    IS = (u - l) + (2/alpha)(l - y)1[y < l] + (2/alpha)(y - u)1[y > u].
    Rewards narrow ranges, and penalises misses in proportion to how far they miss.
    """
    width = upper - lower
    below = (2 / alpha) * (lower - y) * (y < lower)
    above = (2 / alpha) * (y - upper) * (y > upper)
    return np.asarray(width + below + above, dtype=float)


def mean_ci_hac(x: np.ndarray, level: float = 0.95) -> tuple[float, float, float]:
    """Mean with a HAC (Newey-West) confidence interval, for autocorrelated daily series."""
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    n = len(x)
    se = math.sqrt(max(newey_west_variance(x), 0.0) / n)
    z = float(stats.norm.ppf(0.5 + level / 2))
    m = float(x.mean())
    return m, m - z * se, m + z * se
