import numpy as np
import pandas as pd
import pytest

from nifty.portfolio.backtest import (
    max_drawdown,
    simple_returns_marked,
    simulate,
    weekly_signal_days,
)
from nifty.portfolio.optimiser import historical_cvar, min_cvar_weights
from nifty.portfolio.stress import block_bootstrap_paths

DATES = pd.bdate_range("2024-01-01", periods=30)


def test_min_cvar_constraints_and_lower_tail_risk() -> None:
    rng = np.random.default_rng(0)
    n = 20
    scale = np.linspace(0.005, 0.04, n)  # some stocks far riskier
    x = rng.standard_t(4, (500, n)) * scale
    w = min_cvar_weights(x, max_weight=0.1)
    assert w.sum() == pytest.approx(1)
    assert (w >= -1e-9).all() and (w <= 0.1 + 1e-9).all()
    assert historical_cvar(x @ w) < historical_cvar(x @ np.full(n, 1 / n))


def test_infeasible_cap_is_rejected() -> None:
    with pytest.raises(ValueError):
        min_cvar_weights(np.zeros((100, 5)), max_weight=0.1)


def _rets(jump_day: int) -> pd.DataFrame:
    r = pd.DataFrame(0.0, index=DATES, columns=["A", "B"])
    r.iloc[jump_day, 0] = 0.5  # A jumps 50 %
    return r


def test_trades_fill_at_next_close_never_signal_close() -> None:
    signal = DATES[5]
    w = pd.Series({"A": 1.0})
    # A jumps on the fill day (t+1): we buy at the t+1 close, after the jump, so we
    # must not earn it.
    res = simulate(_rets(6), pd.DatetimeIndex([signal]), lambda t: w, 100_000, 0.0, DATES[0])
    assert res.weights.index[0] == DATES[6]
    assert res.nav.iloc[-1] == pytest.approx(100_000)
    # A jumps the day after the fill: now we do earn it.
    res2 = simulate(_rets(7), pd.DatetimeIndex([signal]), lambda t: w, 100_000, 0.0, DATES[0])
    assert res2.nav.iloc[-1] == pytest.approx(150_000)


def test_costs_charged_per_side() -> None:
    w = pd.Series({"A": 0.5, "B": 0.5})
    res = simulate(_rets(20), pd.DatetimeIndex([DATES[2]]), lambda t: w, 100_000, 0.002, DATES[0])
    assert res.costs.iloc[0] == pytest.approx(200.0)  # bought Rs 1 lakh, 0.20 %


def test_marked_returns_preserve_total_pnl() -> None:
    p = pd.DataFrame({"A": [100.0, np.nan, 121.0, 110.0]})
    r = simple_returns_marked(p)["A"]
    assert r.iloc[1] == 0.0
    assert (1 + r).prod() == pytest.approx(1.10)


def test_weekly_signal_is_last_session_of_week() -> None:
    sessions = pd.DatetimeIndex(["2024-01-22", "2024-01-23", "2024-01-25", "2024-01-29"])
    out = weekly_signal_days(sessions)
    assert list(out) == [pd.Timestamp("2024-01-25"), pd.Timestamp("2024-01-29")]


def test_block_bootstrap_shares_blocks_across_strategies() -> None:
    daily = pd.DataFrame({"a": np.arange(100.0), "b": np.arange(100.0) * 2})
    paths = block_bootstrap_paths(daily, block=10, horizon=25, n_paths=7, seed=1)
    assert paths.shape == (7, 25, 2)
    np.testing.assert_array_equal(paths[:, :, 1], paths[:, :, 0] * 2)
    # inside a block, consecutive days stay consecutive
    assert ((np.diff(paths[:, :10, 0], axis=1) % 100) == 1).all()


def test_max_drawdown() -> None:
    assert max_drawdown(pd.Series([100, 120, 60, 130])) == pytest.approx(-0.5)


def test_rebase_at_first_index_has_no_nans() -> None:
    from nifty.portfolio.run import _rebase

    res = simulate(
        _rets(10),
        pd.DatetimeIndex([DATES[5]]),
        lambda t: pd.Series({"A": 1.0}),
        100.0,
        0.0,
        DATES[0],
    )
    rebased = _rebase(res, DATES[0], 100.0)
    assert rebased.nav.notna().all()
    assert rebased.nav.iloc[0] == pytest.approx(100.0)
