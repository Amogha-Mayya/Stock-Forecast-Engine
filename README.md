# NIFTY 50 Forecasting Engine

> **Research project. Not investment advice.**

Forecasts the next-day return range and volatility of NIFTY 50 stocks, then grades itself live
against simple baselines. It is a probabilistic forecasting and risk system, judged on calibration
and honest evaluation. It is not a price predictor or a trading system.

**Status:** Phase 0 (setup). No results yet. Every number published here will come from a saved
run in `reports/`.

## Run it

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh   # if uv is not installed
uv sync
uv run pytest
uv run ruff check . && uv run mypy src
uv run nifty --help
```
