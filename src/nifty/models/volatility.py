"""Volatility models: two baselines and two GARCH models.

Every model exposes ``sigma_path(r)``: for each position ``i`` it returns the
forecast of tomorrow's standard deviation, sigma for ``r[i+1]``, built only from
``r[0..i]``. That single causal function is used by both the backtest and the live
forecast, so they cannot disagree.

Units: ``r`` is daily log return in decimals (0.01 = about 1 %).
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
from scipy import stats
from scipy.signal import lfilter

from nifty.forecast import Forecast

Z80_NORMAL = float(stats.norm.ppf(0.9))  # 1.2816: central 80 % of a normal


class VolModel(ABC):
    """Base class. Subclasses set ``name`` and implement ``_fit`` and ``sigma_path``."""

    name: str = "base"
    min_obs: int = 20

    def __init__(self) -> None:
        self.mean_: float = 0.0

    # ----- the maths: subclasses ------------------------------------------------
    @abstractmethod
    def _fit(self, r: np.ndarray) -> None: ...

    @abstractmethod
    def sigma_path(self, r: np.ndarray) -> np.ndarray:
        """Causal one-step-ahead sigma: element ``i`` forecasts the sd of ``r[i+1]``."""

    def z80(self) -> float:
        """Multiplier for the central 80 % range of the standardised error."""
        return Z80_NORMAL

    # ----- Forecaster interface -------------------------------------------------
    def fit(self, history: pd.DataFrame) -> None:
        r = _returns(history)
        if len(r) < self.min_obs:
            raise ValueError(f"{self.name} needs at least {self.min_obs} returns, got {len(r)}")
        self._fit(r)

    def predict(self, history: pd.DataFrame) -> Forecast:
        """Forecast for the session after the last row of ``history``.

        ``history`` columns: ``symbol``, ``ret``; index: session dates (last = day t).
        """
        from nifty.data.calendar import next_session

        r = _returns(history)
        sigma = float(self.sigma_path(r)[-1])
        made_on: date = pd.Timestamp(history.index[-1]).date()
        half = self.z80() * sigma
        return Forecast(
            symbol=str(history["symbol"].iloc[-1]),
            made_on=made_on,
            target_date=next_session(made_on),
            mean=self.mean_,
            sigma=sigma,
            lower_80=self.mean_ - half,
            upper_80=self.mean_ + half,
        )


def _returns(history: pd.DataFrame) -> np.ndarray:
    r = history["ret"].to_numpy(dtype=float)
    if np.isnan(r).any():
        r = r[~np.isnan(r)]
    return r


# =============================================================================
# Baselines
# =============================================================================
class RollingStd(VolModel):
    """Rolling standard deviation (baseline).

    Idea: tomorrow's volatility is about the same as the last ``window`` days'.
    Formula: sigma[t+1] = sd(r[t-window+1], ..., r[t]).
    Assumption: volatility is constant inside the window, and every day in it counts
    equally.
    """

    name = "rolling20"

    def __init__(self, window: int = 20) -> None:
        super().__init__()
        self.window = window
        self.min_obs = window

    def _fit(self, r: np.ndarray) -> None:
        pass  # nothing to estimate

    def sigma_path(self, r: np.ndarray) -> np.ndarray:
        s = pd.Series(r).rolling(self.window).std(ddof=1).to_numpy()
        return np.asarray(s, dtype=float)


class EWMA(VolModel):
    """Exponentially weighted moving average variance (RiskMetrics baseline).

    Idea: recent days matter more; weights fall by a factor ``lam`` per day.
    Formula: var[t+1] = lam * var[t] + (1 - lam) * r[t]^2, with lam = 0.94.
    Assumption: zero mean, and no long-run level that volatility returns to (unlike
    GARCH, which has a constant term omega pulling it back).
    """

    name = "ewma"

    def __init__(self, lam: float = 0.94, init_window: int = 20) -> None:
        super().__init__()
        self.lam = lam
        self.init_window = init_window
        self.min_obs = init_window

    def _fit(self, r: np.ndarray) -> None:
        pass  # lam is fixed by RiskMetrics convention, not estimated

    def sigma_path(self, r: np.ndarray) -> np.ndarray:
        n, w = len(r), self.init_window
        out = np.full(n, np.nan)
        if n < w:
            return out
        v0 = float(np.mean(r[:w] ** 2))  # start-up value from the first w days only
        # var[i] = lam*var[i-1] + (1-lam)*r[i]^2, for i >= w-1, as a linear filter.
        x = (1 - self.lam) * r[w - 1 :] ** 2
        var, _ = lfilter([1.0], [1.0, -self.lam], x, zi=[self.lam * v0])
        out[w - 1 :] = np.sqrt(var)
        return out


# =============================================================================
# GARCH family
# =============================================================================
@dataclass(frozen=True)
class GarchParams:
    mu: float  # mean return, in percent units
    omega: float
    alpha: float
    gamma: float  # 0 for plain GARCH
    beta: float
    nu: float  # Student-t degrees of freedom
    h0: float  # starting variance (percent^2), from training data

    @property
    def persistence(self) -> float:
        return self.alpha + self.gamma / 2 + self.beta


def garch_variance_path(eps: np.ndarray, p: GarchParams) -> np.ndarray:
    """h[i] = variance forecast for eps[i+1], using eps[0..i].

    GJR recursion: h[t+1] = omega + (alpha + gamma * 1[eps_t < 0]) * eps_t^2 + beta * h[t].
    It is linear in h, so it runs as one ``lfilter`` call instead of a Python loop.
    """
    shock = (p.alpha + p.gamma * (eps < 0)) * eps**2
    h, _ = lfilter([1.0], [1.0, -p.beta], p.omega + shock, zi=[p.beta * p.h0])
    return np.asarray(h, dtype=float)


class Garch(VolModel):
    """GARCH(1,1) with Student-t errors.

    Idea: volatility clusters. A big shock today raises tomorrow's variance, and
    variance drifts back toward a long-run level.
    Formula (returns in percent, eps = 100*r - mu):
        h[t+1] = omega + alpha * eps[t]^2 + beta * h[t]
        long-run variance = omega / (1 - alpha - beta)
    Errors are Student-t with nu degrees of freedom (fat tails), fitted by maximum
    likelihood with ``arch``.
    Assumption: the parameters are constant between refits, and good and bad news of
    the same size move volatility equally.
    """

    name = "garch_t"
    asymmetric = False

    def __init__(self, scale: float = 100.0) -> None:
        super().__init__()
        self.scale = scale
        self.min_obs = 250
        self.params_: GarchParams | None = None

    def _fit(self, r: np.ndarray) -> None:
        from arch import arch_model

        y = r * self.scale
        am = arch_model(
            y,
            mean="constant",
            vol="garch",
            p=1,
            o=1 if self.asymmetric else 0,
            q=1,
            dist="t",
            rescale=False,
        )
        res = am.fit(disp="off", show_warning=False)
        pr = res.params
        mu = float(pr["mu"])
        self.params_ = GarchParams(
            mu=mu,
            omega=float(pr["omega"]),
            alpha=float(pr["alpha[1]"]),
            gamma=float(pr["gamma[1]"]) if self.asymmetric else 0.0,
            beta=float(pr["beta[1]"]),
            nu=float(pr["nu"]),
            h0=float(np.var(y - mu)),
        )
        self.mean_ = mu / self.scale

    def sigma_path(self, r: np.ndarray) -> np.ndarray:
        if self.params_ is None:
            raise RuntimeError("fit before forecasting")
        p = self.params_
        eps = r * self.scale - p.mu
        return np.sqrt(garch_variance_path(eps, p)) / self.scale

    def z80(self) -> float:
        """Central 80 % of a unit-variance Student-t: t quantile * sqrt((nu-2)/nu)."""
        if self.params_ is None:
            return Z80_NORMAL
        nu = self.params_.nu
        if not math.isfinite(nu) or nu <= 2:
            return Z80_NORMAL
        return float(stats.t.ppf(0.9, nu) * math.sqrt((nu - 2) / nu))


class GjrGarch(Garch):
    """GJR-GARCH(1,1,1) with Student-t errors.

    Idea: as GARCH, plus the leverage effect: falls raise volatility more than rises
    of the same size.
    Formula: h[t+1] = omega + (alpha + gamma * 1[eps_t < 0]) * eps_t^2 + beta * h[t].
    Assumption: the extra response to bad news (gamma) is constant.
    """

    name = "gjr_garch_t"
    asymmetric = True


def make_models(ewma_lambda: float, window: int, scale: float) -> list[VolModel]:
    return [RollingStd(window), EWMA(ewma_lambda), Garch(scale), GjrGarch(scale)]
