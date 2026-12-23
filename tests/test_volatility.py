import itertools
from datetime import date

import numpy as np
import pandas as pd
import pytest

from nifty.data import calendar
from nifty.evaluation.stats import diebold_mariano, kupiec_pof, qlike
from nifty.evaluation.walkforward import walk_forward_sigma
from nifty.features.returns import log_returns_on_grid
from nifty.forecast import Forecast
from nifty.models.volatility import (
    EWMA,
    Garch,
    GarchParams,
    GjrGarch,
    RollingStd,
    VolModel,
    garch_variance_path,
)
from tests.fixtures import garch_returns, price_frame

R = garch_returns(1200, seed=3)


def _fitted(model: VolModel) -> VolModel:
    model._fit(R[:800])
    return model


ALL = [RollingStd(20), EWMA(0.94), Garch(100.0), GjrGarch(100.0)]


@pytest.mark.parametrize("model", ALL, ids=lambda m: m.name)
def test_sigma_path_is_causal(model: VolModel) -> None:
    """Changing returns from position k on must not change any forecast before k."""
    m = _fitted(model)
    k = 900
    base = m.sigma_path(R)
    shocked = R.copy()
    shocked[k:] = shocked[k:] * 5 + 0.03
    after = m.sigma_path(shocked)
    np.testing.assert_array_equal(base[:k], after[:k])
    assert not np.allclose(base[k:], after[k:])


def test_ewma_matches_naive_loop() -> None:
    m = EWMA(0.94, init_window=20)
    fast = m.sigma_path(R)
    var = np.mean(R[:20] ** 2)
    slow = np.full(len(R), np.nan)
    for i in range(19, len(R)):
        var = 0.94 * var + 0.06 * R[i] ** 2
        slow[i] = np.sqrt(var)
    np.testing.assert_allclose(fast, slow, rtol=1e-12)


def test_gjr_recursion_matches_loop() -> None:
    p = GarchParams(mu=0.01, omega=0.02, alpha=0.05, gamma=0.08, beta=0.9, nu=7, h0=1.5)
    eps = R * 100
    fast = garch_variance_path(eps, p)
    h, slow = p.h0, []
    for e in eps:
        h = p.omega + (p.alpha + p.gamma * (e < 0)) * e**2 + p.beta * h
        slow.append(h)
    np.testing.assert_allclose(fast, slow, rtol=1e-10)


def test_garch_recovers_simulated_parameters() -> None:
    m = Garch(100.0)
    m._fit(garch_returns(4000, seed=11))
    assert m.params_ is not None
    assert 0.03 < m.params_.alpha < 0.15
    assert 0.8 < m.params_.beta < 0.97


def test_walk_forward_future_prices_do_not_change_past_forecasts() -> None:
    """The phase-2 guarantee, end to end from prices: edit every price after a cutoff
    and every forecast made before it stays identical."""
    sessions = calendar.sessions(date(2015, 1, 1), date(2020, 12, 31))
    prices = price_frame(date(2015, 1, 1), date(2020, 12, 31), seed=5)["adj_close"]
    cutoff = sessions[1000]
    edited = prices.copy()
    edited[edited.index >= cutoff] *= np.linspace(1, 3, int((edited.index >= cutoff).sum()))
    for factory in (lambda: EWMA(0.94), lambda: GjrGarch(100.0), lambda: RollingStd(20)):
        a = walk_forward_sigma(factory, log_returns_on_grid(prices, sessions), 756, 21, sessions)
        b = walk_forward_sigma(factory, log_returns_on_grid(edited, sessions), 756, 21, sessions)
        past_a = a[a["made_on"] < cutoff].reset_index(drop=True)
        past_b = b[b["made_on"] < cutoff].reset_index(drop=True)
        assert len(past_a) > 100
        pd.testing.assert_frame_equal(
            past_a.drop(columns="ret"), past_b.drop(columns="ret"), check_exact=True
        )


def test_walk_forward_refits_on_schedule_and_targets_next_session() -> None:
    sessions = calendar.sessions(date(2015, 1, 1), date(2019, 12, 31))
    prices = price_frame(date(2015, 1, 1), date(2019, 12, 31), seed=6)["adj_close"]
    out = walk_forward_sigma(
        lambda: EWMA(), log_returns_on_grid(prices, sessions), 756, 21, sessions
    )
    nxt = dict(itertools.pairwise(sessions))
    assert (out["target_date"] == out["made_on"].map(nxt)).all()
    # first forecast is made on the 756th valid return
    assert out["made_on"].iloc[0] == sessions[756]


def test_predict_returns_forecast_for_next_session() -> None:
    sessions = calendar.sessions(date(2020, 1, 1), date(2024, 1, 25))
    hist = pd.DataFrame({"symbol": "X.NS", "ret": garch_returns(len(sessions), 2)}, index=sessions)
    m = GjrGarch(100.0)
    m.fit(hist)
    f = m.predict(hist)
    assert isinstance(f, Forecast)
    assert f.made_on == date(2024, 1, 25)
    assert f.target_date == date(2024, 1, 29)  # skips Republic Day and the weekend
    assert f.lower_80 < f.mean < f.upper_80


def test_qlike_is_minimised_at_true_variance() -> None:
    rng = np.random.default_rng(0)
    r2 = (rng.normal(0, 0.02, 200_000)) ** 2
    grid = np.array([0.5, 0.8, 1.0, 1.25, 2.0]) * 0.02**2
    losses = [qlike(np.full_like(r2, g), r2).mean() for g in grid]
    assert int(np.argmin(losses)) == 2


def test_diebold_mariano() -> None:
    rng = np.random.default_rng(1)
    base = rng.normal(1, 1, 1000)
    assert diebold_mariano(base, base).p_two_sided == 1.0
    better = diebold_mariano(base - 0.3, base + rng.normal(0, 0.1, 1000))
    assert better.p_model_better < 0.001 and better.mean_diff < 0


def test_kupiec() -> None:
    assert kupiec_pof(200, 1000, 0.2).p_value == pytest.approx(1.0)
    assert kupiec_pof(300, 1000, 0.2).p_value < 1e-6


def test_common_rows_ignores_duplicates_and_nans() -> None:
    from nifty.evaluation.vol_backtest import common_rows

    d1, d2 = pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")
    fc = pd.DataFrame(
        {
            "ticker": ["A", "A", "A", "A"],
            "target_date": [d1, d1, d2, d2],
            "model": ["m1", "m1", "m1", "m2"],  # d1 has duplicate m1 and missing m2
            "sigma": [0.01, 0.01, 0.01, 0.02],
        }
    )
    out = common_rows(fc)
    assert list(out["target_date"]) == [d2, d2]
