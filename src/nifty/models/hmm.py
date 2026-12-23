"""Market mood: a Gaussian hidden Markov model on the NIFTY 50 index.

Idea: the market switches between a few hidden regimes (calm, normal, stressed),
each with its own mean and spread of daily returns and volatility. Today's regime
cannot be seen, but the HMM gives a probability for each one.

Model: hidden state S_t follows a Markov chain with transition matrix A; given
S_t = k, the observation x_t ~ Normal(mu_k, Sigma_k). Fitted by EM (Baum-Welch).

No look-ahead: ``predict_proba`` on a whole series runs forward *and backward*, so
yesterday's probability would use tomorrow's data. We therefore call it on data up
to day t and keep only the last row. On the last row the backward pass has nothing
to look at, so that row is the pure filtered probability P(S_t | x_1..x_t).

Assumption: the regime parameters are constant between refits; a regime's returns
are Gaussian.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from hmmlearn.hmm import GaussianHMM


def hmm_observations(index_ret: pd.Series) -> pd.DataFrame:
    """x_t = [daily return in %, log of 10-day realised volatility in %]; past-only."""
    r = index_ret * 100
    vol10 = r.rolling(10, min_periods=10).std()
    return pd.DataFrame({"ret": r, "logvol": np.log(vol10.where(vol10 > 0))}).dropna()


def fit_hmm(x: np.ndarray, n_states: int, seed: int) -> GaussianHMM:
    model = GaussianHMM(
        n_components=n_states, covariance_type="full", n_iter=200, random_state=seed, tol=1e-4
    )
    model.fit(x)
    return model


def state_order(model: GaussianHMM) -> np.ndarray:
    """Indices that sort states from calmest to most volatile (by mean log-vol), so
    'state 0 = calm' means the same thing after every refit."""
    return np.argsort(model.means_[:, 1])


def bic(model: GaussianHMM, x: np.ndarray) -> float:
    k, d = model.n_components, x.shape[1]
    n_params = (k - 1) + k * (k - 1) + k * d + k * d * (d + 1) / 2
    return float(-2 * model.score(x) + n_params * np.log(len(x)))


def choose_n_states(x: np.ndarray, seed: int, options: tuple[int, ...] = (2, 3)) -> int:
    """Pick 2 or 3 states by BIC on training data only."""
    scores = {k: bic(fit_hmm(x, k, seed), x) for k in options}
    return min(scores, key=lambda k: scores[k])


def filtered_probabilities(
    obs: pd.DataFrame,
    min_train: int,
    refit_every: int,
    n_states: int,
    seed: int,
) -> pd.DataFrame:
    """Walk-forward filtered state probabilities, one row per day from ``min_train``.

    Column ``p{k}`` = P(state k | data up to that day), states ordered calm -> volatile.
    """
    x = obs.to_numpy(float)
    n = len(x)
    out = np.full((n, n_states), np.nan)
    for t0 in range(min_train - 1, n, refit_every):
        model = fit_hmm(x[: t0 + 1], n_states, seed)
        order = state_order(model)
        for t in range(t0, min(t0 + refit_every, n)):
            out[t] = model.predict_proba(x[: t + 1])[-1][order]
    cols = [f"p{k}" for k in range(n_states)]
    return pd.DataFrame(out, index=obs.index, columns=cols).dropna()
