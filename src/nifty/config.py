"""Typed loader for ``config/settings.yaml``.

Every setting is validated on load, so a typo fails fast instead of silently
changing a backtest.
"""

from __future__ import annotations

from datetime import date, time, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "settings.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProjectSettings(_Strict):
    start_date: date
    random_seed: int
    timezone_market: str
    timezone_storage: str


class DataSettings(_Strict):
    history_start: date
    index_symbol: str
    vix_symbol: str
    raw_dir: Path
    reports_dir: Path
    max_unexplained_move: float = Field(gt=0)
    membership_file: Path
    events_file: Path
    benchmark_symbols: list[str]
    max_unchanged_days: int = Field(gt=1)


class FinalTestSettings(_Strict):
    start: date
    end: date
    used: bool


class WalkForwardSettings(_Strict):
    min_train_days: int = Field(ge=756)  # CLAUDE.md: at least 3 years of training
    refit_every: int = Field(gt=0)


class VolatilitySettings(_Strict):
    ewma_lambda: float = Field(gt=0, lt=1)
    rolling_window: int = Field(gt=1)
    return_scale: float = Field(gt=0)


class RangeSettings(_Strict):
    coverage: float = Field(gt=0, lt=1)


class LiveSettings(_Strict):
    forecast_deadline_ist: str
    job_time_ist: str
    foundation_models: bool

    @field_validator("forecast_deadline_ist", "job_time_ist")
    @classmethod
    def _valid_hhmm(cls, v: str) -> str:
        parts = v.split(":")
        if len(parts) != 2 or not all(len(p) == 2 and p.isdigit() for p in parts):
            raise ValueError(f"expected HH:MM (24-hour), got {v!r}")
        time(int(parts[0]), int(parts[1]))
        return v


class PortfolioSettings(_Strict):
    capital_inr: float = Field(gt=0)
    max_weight: float = Field(gt=0, le=1)
    cost_per_side: float = Field(ge=0)
    rebalance: Literal["weekly"]


class Settings(_Strict):
    project: ProjectSettings
    data: DataSettings
    final_test: FinalTestSettings
    walk_forward: WalkForwardSettings
    volatility: VolatilitySettings
    ranges: RangeSettings
    live: LiveSettings
    portfolio: PortfolioSettings

    @model_validator(mode="after")
    def _final_test_is_last_12_months(self) -> Settings:
        ft, start = self.final_test, self.project.start_date
        if not ft.start < ft.end < start:
            raise ValueError("final_test must satisfy start < end < project.start_date")
        if (start - ft.end) > timedelta(days=7):
            raise ValueError("final_test must end just before project.start_date")
        if not 360 <= (ft.end - ft.start).days <= 370:
            raise ValueError("final_test must span about 12 months")
        return self

    @property
    def development_end(self) -> date:
        """Last calendar day any development/backtest run may use."""
        return self.final_test.start - timedelta(days=1)


def resolve(path: Path) -> Path:
    """Resolve a config-relative path against the project root."""
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_settings(path: Path = DEFAULT_CONFIG_PATH) -> Settings:
    """Read and validate the YAML settings file."""
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return Settings.model_validate(raw)
