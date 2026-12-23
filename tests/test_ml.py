from datetime import date

import numpy as np
import pandas as pd

from nifty.data import calendar
from nifty.features.panel import build_panel, feature_columns
from nifty.models.hmm import filtered_probabilities, fit_hmm, hmm_observations, state_order
from nifty.models.ml import walk_forward_ml
from tests.fixtures import garch_returns

SESS = calendar.sessions(date(2016, 1, 1), date(2021, 12, 31))
N = len(SESS)


def _inputs(seed: int = 0) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    rng = np.random.default_rng(seed)
    rets = pd.DataFrame({f"S{i}.NS": garch_returns(N, seed + i) for i in range(12)}, index=SESS)
    volume = pd.DataFrame(
        rng.integers(1e5, 1e6, (N, 12)).astype(float), index=SESS, columns=rets.columns
    )
    index_ret = rets.mean(axis=1)
    vix = pd.Series(15 * np.exp(np.cumsum(rng.normal(0, 0.03, N)) * 0.1), index=SESS)
    return rets, volume, index_ret, vix


def test_features_do_not_see_the_future() -> None:
    rets, volume, index_ret, vix = _inputs()
    cut = SESS[900]
    a = build_panel(rets, volume, index_ret, vix)
    r2, v2, i2, x2 = rets.copy(), volume.copy(), index_ret.copy(), vix.copy()
    r2.loc[cut:] *= 7
    v2.loc[cut:] *= 3
    i2.loc[cut:] *= 7
    x2.loc[cut:] *= 2
    b = build_panel(r2, v2, i2, x2)
    feats = [c for c in a.columns if c != "target"]
    before = a.index.get_level_values("date") < cut
    pd.testing.assert_frame_equal(a.loc[before, feats], b.loc[before, feats])
    # target is the only column that looks ahead: r[t+1]
    t0 = SESS[100]
    assert a.loc[(t0, "S0.NS"), "target"] == rets.loc[SESS[101], "S0.NS"]


def test_hmm_filtered_probs_are_causal_but_smoothed_are_not() -> None:
    r = pd.Series(garch_returns(1400, 4), index=SESS[:1400])
    obs = hmm_observations(r)
    obs2 = obs.copy()
    obs2.iloc[1200:] = obs2.iloc[1200:] * 3
    a = filtered_probabilities(obs, 800, 200, 2, 0)
    b = filtered_probabilities(obs2, 800, 200, 2, 0)
    cut = obs.index[1200]
    pd.testing.assert_frame_equal(a[a.index < cut], b[b.index < cut])
    # The rule exists for a reason: predict_proba on the full series uses the future.
    m = fit_hmm(obs.to_numpy()[:800], 2, 0)
    day = obs.index.get_loc(cut) - 1  # the day before the change
    full_a = m.predict_proba(obs.to_numpy())[day]
    full_b = m.predict_proba(obs2.to_numpy())[day]
    assert not np.array_equal(full_a, full_b)  # any change proves the future leaked in


def test_states_sorted_calm_to_volatile() -> None:
    r = pd.Series(garch_returns(1400, 5), index=SESS[:1400])
    obs = hmm_observations(r)
    m = fit_hmm(obs.to_numpy(), 2, 0)
    means = m.means_[state_order(m), 1]
    assert means[0] < means[1]


def test_ml_walk_forward_trains_only_on_known_targets() -> None:
    rets, volume, index_ret, vix = _inputs(1)
    panel = build_panel(rets, volume, index_ret, vix)
    feats = feature_columns(["momentum", "volatility"], panel)
    a = walk_forward_ml(panel, feats, 756, 126)
    cut = SESS[1100]
    p2 = panel.copy()
    later = p2.index.get_level_values("date") >= cut
    p2.loc[later, "target"] = 0.5  # absurd future targets
    b = walk_forward_ml(p2, feats, 756, 126)
    da = a.index.get_level_values("date")
    assert da.min() == SESS[756]
    pd.testing.assert_series_equal(a[da < cut], b[b.index.get_level_values("date") < cut])


def test_hmm_observations_drops_zero_vol_rows() -> None:
    r = pd.Series(0.0, index=SESS[:30])
    obs = hmm_observations(r)
    assert obs.empty
