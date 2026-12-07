"""Minimum-CVaR portfolio weights.

CVaR (expected shortfall) at 95 %: the average loss on the worst 5 % of days.
Minimising it targets the bad tail directly, not just day-to-day wobble.

Rockafellar-Uryasev (2000) turn it into a linear programme. With scenario returns
R (T x N), weights w and a free variable zeta (which ends up at the 95 % VaR):

    CVaR(w) = min_zeta  zeta + 1 / ((1 - beta) T) * sum_t max(0, -R_t w - zeta)

We add a small ridge lam * w' Sigma w, with Sigma the Ledoit-Wolf covariance.
Ledoit-Wolf shrinks the noisy sample covariance toward a simple target, which keeps
the estimate well-conditioned. With only 252 scenarios the pure CVaR problem has many
near-equal solutions, and the ridge picks a stable, diversified one among them.

Constraints: fully invested, long-only, at most ``max_weight`` per stock.
Assumption: the last year's daily returns are a fair sample of next week's risks.
"""

from __future__ import annotations

import numpy as np


def ledoit_wolf_cov(returns: np.ndarray) -> np.ndarray:
    from sklearn.covariance import LedoitWolf

    return np.asarray(LedoitWolf().fit(returns).covariance_, dtype=float)


def historical_cvar(returns: np.ndarray, beta: float = 0.95) -> float:
    """Average loss on the worst (1 - beta) share of days, as a positive number."""
    r = np.sort(np.asarray(returns, float))
    k = max(1, int(np.ceil((1 - beta) * len(r))))
    return float(-r[:k].mean())


def min_cvar_weights(
    scenarios: np.ndarray,
    max_weight: float,
    beta: float = 0.95,
    ridge: float = 10.0,
) -> np.ndarray:
    import cvxpy as cp

    t, n = scenarios.shape
    if n * max_weight < 1 - 1e-9:
        raise ValueError(f"{n} stocks cannot be fully invested with max weight {max_weight}")
    cov = ledoit_wolf_cov(scenarios)
    w = cp.Variable(n)
    zeta = cp.Variable()
    losses = -scenarios @ w
    cvar = zeta + cp.sum(cp.pos(losses - zeta)) / ((1 - beta) * t)
    objective = cvar + ridge * cp.quad_form(w, cp.psd_wrap(cov))
    problem = cp.Problem(cp.Minimize(objective), [cp.sum(w) == 1, w >= 0, w <= max_weight])
    problem.solve()
    if w.value is None:
        raise RuntimeError(f"optimiser failed: {problem.status}")
    x = np.clip(np.asarray(w.value, dtype=float), 0, max_weight)
    return np.asarray(x / x.sum(), dtype=float)
