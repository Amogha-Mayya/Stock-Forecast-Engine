from datetime import date
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from nifty.config import DEFAULT_CONFIG_PATH, Settings, load_settings


def _raw() -> dict:  # type: ignore[type-arg]
    with DEFAULT_CONFIG_PATH.open() as fh:
        return yaml.safe_load(fh)  # type: ignore[no-any-return]


def test_repo_config_loads() -> None:
    s = load_settings()
    assert s.volatility.ewma_lambda == 0.94
    assert s.walk_forward.min_train_days >= 756
    assert s.final_test.used is True  # final test has been run (reports/final_test/LOCK.json)


def test_development_data_stops_before_final_test() -> None:
    s = load_settings()
    assert s.development_end < s.final_test.start
    assert s.final_test.end < s.project.start_date


def test_final_test_must_precede_project_start() -> None:
    raw = _raw()
    raw["final_test"]["end"] = date(2027, 1, 1)
    with pytest.raises(ValidationError):
        Settings.model_validate(raw)


def test_final_test_must_be_about_12_months() -> None:
    raw = _raw()
    raw["final_test"]["start"] = date(2026, 6, 1)
    with pytest.raises(ValidationError):
        Settings.model_validate(raw)


def test_unknown_keys_are_rejected(tmp_path: Path) -> None:
    raw = _raw()
    raw["volatility"]["ewma_lamda"] = 0.9  # typo
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValidationError):
        load_settings(path)


def test_training_window_cannot_drop_below_three_years() -> None:
    raw = _raw()
    raw["walk_forward"]["min_train_days"] = 500
    with pytest.raises(ValidationError):
        Settings.model_validate(raw)


def test_invalid_live_times_are_rejected() -> None:
    for bad in ("9:00", "25:00", "09:60", "abc"):
        raw = _raw()
        raw["live"]["forecast_deadline_ist"] = bad
        with pytest.raises((ValidationError, ValueError)):
            Settings.model_validate(raw)
