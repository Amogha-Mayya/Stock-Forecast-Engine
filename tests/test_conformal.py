import numpy as np

from nifty.evaluation.stats import interval_score
from nifty.models.conformal import adaptive_conformal, conformal_quantile, live_multiplier


def test_conformal_quantile_is_finite_sample_corrected() -> None:
    past = np.arange(1, 10, dtype=float)  # 9 scores
    # ceil(10 * 0.8) = 8th smallest
    assert conformal_quantile(past, 0.8) == 8.0
    assert conformal_quantile(past, 0.95) == float("inf")


def test_aci_fixes_a_badly_scaled_model() -> None:
    rng = np.random.default_rng(0)
    n = 6000
    true_sigma = np.where(np.arange(n) < 3000, 0.01, 0.03)  # regime shift
    r = rng.standard_t(4, n) * true_sigma / np.sqrt(2)
    model_sigma = np.full(n, 0.01)  # model never notices the shift
    res = adaptive_conformal(np.zeros(n), model_sigma, r, 0.8, gamma=0.01, window=250)
    cov = ((res.lower <= r) & (r <= res.upper))[250:].mean()
    naive = (np.abs(r) <= 1.2816 * model_sigma)[250:].mean()
    assert abs(cov - 0.8) < 0.01
    assert naive < 0.7


def test_aci_is_causal() -> None:
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.01, 1000)
    a = adaptive_conformal(np.zeros(1000), np.full(1000, 0.01), r)
    r2 = r.copy()
    r2[700:] *= 10
    b = adaptive_conformal(np.zeros(1000), np.full(1000, 0.01), r2)
    np.testing.assert_array_equal(a.lower[:701], b.lower[:701])  # row 700 uses rows < 700


def test_live_multiplier_matches_next_backtest_step() -> None:
    rng = np.random.default_rng(2)
    r = rng.normal(0, 0.01, 801)
    m, s = np.zeros(801), np.full(801, 0.01)
    full = adaptive_conformal(m, s, r)
    q_live = live_multiplier(m[:800], s[:800], r[:800])
    assert np.isclose(q_live, full.q[800])


def test_interval_score_penalises_misses() -> None:
    lo, hi = np.array([-1.0]), np.array([1.0])
    assert interval_score(lo, hi, np.array([0.0]), 0.2)[0] == 2.0
    assert interval_score(lo, hi, np.array([2.0]), 0.2)[0] == 2.0 + 10 * 1.0


def test_aci_rejects_invalid_inputs() -> None:
    import pytest

    with pytest.raises(ValueError, match="finite"):
        adaptive_conformal(np.array([0.0, np.nan]), np.array([0.01, 0.01]), np.array([0.0, 0.0]))
    with pytest.raises(ValueError, match="positive"):
        adaptive_conformal(np.array([0.0, 0.0]), np.array([0.01, 0.0]), np.array([0.0, 0.0]))
    with pytest.raises(ValueError, match="same length"):
        adaptive_conformal(np.array([0.0]), np.array([0.01, 0.01]), np.array([0.0]))
