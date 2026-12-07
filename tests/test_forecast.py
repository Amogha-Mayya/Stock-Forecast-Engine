from datetime import date

import pandas as pd
import pytest

from nifty.forecast import Forecast, Forecaster


def _ok(**overrides: object) -> Forecast:
    kwargs: dict[str, object] = dict(
        symbol="RELIANCE.NS",
        made_on=date(2024, 1, 1),
        target_date=date(2024, 1, 2),
        mean=0.0,
        sigma=0.015,
        lower_80=-0.02,
        upper_80=0.02,
    )
    kwargs.update(overrides)
    return Forecast(**kwargs)  # type: ignore[arg-type]


def test_valid_forecast() -> None:
    f = _ok()
    assert f.width_80 == pytest.approx(0.04)
    assert f.contains(0.01)
    assert not f.contains(0.03)


@pytest.mark.parametrize(
    "overrides",
    [
        {"target_date": date(2024, 1, 1)},  # same day: would look into the future
        {"sigma": 0.0},
        {"sigma": float("nan")},
        {"lower_80": 0.01},  # lower above mean
        {"symbol": ""},
    ],
)
def test_invalid_forecasts_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _ok(**overrides)


class _ZeroModel:
    name = "zero"

    def fit(self, history: pd.DataFrame) -> None:
        pass

    def predict(self, history: pd.DataFrame) -> Forecast:
        return _ok()


def test_protocol_is_structural() -> None:
    assert isinstance(_ZeroModel(), Forecaster)
