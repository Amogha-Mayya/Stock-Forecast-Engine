from datetime import date

import numpy as np
import pandas as pd
import pytest

from nifty.models import foundation
from nifty.models.foundation import FoundationForecaster, to_forecast


def test_quantiles_map_to_forecast() -> None:
    f = to_forecast("X.NS", date(2024, 1, 25), date(2024, 1, 29), np.array([0.02, -0.02, 0.001]))
    assert (f.lower_80, f.mean, f.upper_80) == (-0.02, 0.001, 0.02)  # sorted first
    assert f.sigma == pytest.approx(0.04 / (2 * 1.2816), rel=1e-3)


def test_adapter_uses_interface_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, int] = {}

    def fake(contexts: list[np.ndarray]) -> np.ndarray:
        seen["len"] = len(contexts[0])
        return np.array([[-0.01, 0.0, 0.01]])

    monkeypatch.setitem(foundation.QUANTILE_FNS, "chronos3_mini", fake)
    idx = pd.bdate_range("2023-01-02", periods=600)
    hist = pd.DataFrame({"symbol": "X.NS", "ret": np.r_[np.nan, np.zeros(599)]}, index=idx)
    m = FoundationForecaster("chronos3_mini")
    m.fit(hist)
    f = m.predict(hist)
    assert seen["len"] == 599  # NaN dropped, nothing filled
    assert f.made_on == idx[-1].date() and f.target_date > f.made_on


def test_unknown_model_rejected() -> None:
    with pytest.raises(ValueError):
        FoundationForecaster("gpt")
