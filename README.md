# NIFTY 50 Forecasting Engine

> **Research project. Not investment advice.** It forecasts ranges, not prices, and has no
> buy or sell signals. The portfolio uses paper money only.

This project forecasts the **next-day return range and volatility** of NIFTY 50 stocks. It then
grades those forecasts against simple baselines, first on a held-out year and then live, using a
tamper-evident record.

Every number below comes from a saved run in [`reports/`](reports/). All results use **today's
NIFTY 50 list, not point-in-time membership, so they are survivorship-biased.**

## Results

### Final test: 2025-12-07 to 2026-12-06, run once ([report](reports/final_test/final_test.md))

Every choice was frozen during development, and this window was run a single time
([lock file](reports/final_test/LOCK.json), [attempt log](reports/final_test/attempts.jsonl)).

| Question | Result | Target |
|---|---|---|
| Does the best volatility model beat EWMA? | GJR-GARCH-t, QLIKE −7.170 vs −7.109, one-sided Diebold-Mariano **p = 0.013** | p < 0.05 ✓ |
| Do the 80% ranges contain the actual return 80% of the time? | Adaptive conformal **77.5%** (daily CI 75.3–79.6%); in high-volatility days 66.9% | 78–82% ✗ |
| Can the next day's direction be predicted? | LightGBM R² +0.43% vs predicting zero, **not significant** (p = 0.36); direction 52.9% [50.2%, 55.7%] | about 50% expected |
| Paper portfolio, after costs | min-CVaR −2.7%, equal weight +3.1%, NIFTYBEES −0.7% | — |

### Development period, 2018 to 2025 (walk-forward)

- **Volatility** ([report](reports/volatility_backtest.md)): GJR-GARCH-t had the lowest QLIKE.
  It beat EWMA with p = 0.0002, over 1,928 days and 49 stocks, and did better than EWMA on 84%
  of individual stocks. The 20-day rolling standard deviation was clearly worst.
- **Ranges** ([report](reports/range_backtest.md), [chart](reports/calibration.png)): adaptive
  conformal reached 80.2% coverage, and no stock failed a Kupiec test at 5%, versus 33% of
  stocks for the plain ±1.28σ ranges. When India VIX was in its top quartile, coverage fell to
  78.5%.
- **Direction** ([report](reports/ml_backtest.md)): no LightGBM variant beat predicting a zero
  return; every out-of-sample R² was negative. Adding market-wide features (VIX, HMM regime)
  made R² worse. The only signal was a small cross-sectional one: rank IC +0.018 once
  relative-to-index features were added.
- **Foundation models** ([report](reports/model_comparison.md); ⚠ possibly contaminated):
  Chronos-3-mini was well calibrated but not significantly better than EWMA (p = 0.15).
  TimesFM 2.5 was worse than EWMA and covered only 78.2%. Both took about 30–35 ms per forecast
  on CPU, against about 1 ms for GARCH.
- **Portfolio** ([report](reports/portfolio.md), [chart](reports/portfolio.png)), Rs 1,00,000
  over 2016–2025 after 0.20% costs per side:

  | | min-CVaR | equal weight | NIFTYBEES |
  |---|---|---|---|
  | Annual return | 15.1% | 24.8% | 15.1% |
  | Annual volatility | 13.8% | 16.7% | 14.7% |
  | Max drawdown | −32.5% | −38.3% | −36.3% |
  | Daily CVaR 95% | 1.94% | 2.45% | 2.17% |
  | Feb–Mar 2020 | −19.8% | −28.1% | −27.7% |

  Min-CVaR cut risk as designed, but its return was no better than the index ETF.

### Live record

The daily job publishes a salted SHA-256 hash of tomorrow's forecasts before 09:00 IST and
reveals the forecasts after scoring. See [`live/`](live/). **It has not started yet**: it
needs the repository secret described under [Run it live](#run-it-live). Until there are 60
live trading days, the coverage target above is open.

## Method

**Target.** `r[t+1] = ln(adj_close[t+1] / adj_close[t])` on NSE trading days. A forecast made
after the close of day `t` uses only data up to `t`.

**Volatility models** ([`models/volatility.py`](src/nifty/models/volatility.py)):

- **Rolling 20-day sd:** tomorrow is like the last 20 days.
- **EWMA:** `σ²[t+1] = 0.94·σ²[t] + 0.06·r[t]²`. Recent days count more.
- **GARCH(1,1):** `σ²[t+1] = ω + α·ε[t]² + β·σ²[t]`. Shocks raise volatility, which then
  decays back to a long-run level `ω/(1−α−β)`.
- **GJR-GARCH:** adds `γ·ε[t]²` on down days, so falls raise volatility more than rises
  (the leverage effect).

Both GARCH models use Student-t errors for fat tails. They are fitted on returns × 100 with
`arch`, on an expanding window of at least 756 sessions, and refitted every 21 sessions.

**Scoring volatility.** The loss is QLIKE: `ln σ² + r²/σ²`. It is minimised by the true
variance and still ranks models fairly when the noisy `r²` stands in for that variance.
Stocks move together, so the loss is first averaged across stocks for each day. A
Diebold-Mariano test with Newey-West errors then compares the resulting daily series against
EWMA.

**Ranges** ([`models/conformal.py`](src/nifty/models/conformal.py)). Each day has a score
`s = |r − mean| / σ`, the miss measured in sigmas. The range is `mean ± q·σ`, where `q` is a
quantile of the last 250 scores. The quantile level adapts after each day:
`α ← α + 0.005·(0.2 − miss)`. Misses widen the next range and hits narrow it. This is adaptive
conformal inference (Gibbs & Candès, 2021).

**Market mood and ML.** A 3-state Gaussian HMM runs on index returns and volatility. Its
filtered probabilities are computed by running `predict_proba` on data up to `t` and keeping
only the last row. LightGBM is trained across all stocks on past-only features, with fixed
hyperparameters and quarterly refits, and compared against predicting a zero return.

**Portfolio.** Each week's signal comes from the last close of the week, and trades fill at
the next session's close. Weights minimise CVaR at 95% (the Rockafellar-Uryasev linear
program) on 252 days of returns, plus a small Ledoit-Wolf variance term. Long-only, at most
10% per stock. Stress tests are a joint 20-day block bootstrap and a Feb–Mar 2020 replay.

**Guarantees, each enforced by a test:**

- Changing future prices leaves every past forecast unchanged. This is tested for the
  volatility models, features, HMM, LightGBM and ACI.
- Missing days are never filled, so a gap can't become a fake 0% return.
- Live forecasts are append-only: database triggers block UPDATE and DELETE.
- Forecasts recorded after 09:00 IST on their target day are void.
- `nifty verify` recomputes every published hash.

## What failed or surprised us

- **The adaptive ranges under-covered in the final year (77.5%) and in turbulent markets
  (67%).** Adaptation at γ = 0.005 is slow, so after a volatility jump coverage recovers only
  over weeks. The plain parametric range happened to land on 80.1% in that window. These
  settings stay as they are; the final window is not a tuning set.
- **Return direction is not predictable here.** Every development R² was negative.
- **Min-CVaR traded a lot** (4.1× a year, Rs 34,559 in costs), and that ate its edge.
- **Data needed care.** Yahoo had zero-volume "holiday filler" bars, two NIFTYBEES bars at 1/10
  scale, and demergers (Tata Motors, October 2025) that it never adjusted. All are listed in
  [`config/data_events.csv`](config/data_events.csv) and
  [`reports/data_quality.md`](reports/data_quality.md).
- **One bug was caught by its own symptom.** An early portfolio rule required 252 perfectly
  clean days, so a single market-wide data hole froze rebalancing for a year. It now requires
  ≥ 95% valid days.

## Limitations

- **Survivorship bias.** The universe is today's NIFTY 50, so past winners are over-represented;
  this especially flatters equal weight. Point-in-time membership is still to be sourced.
- **Possible contamination.** Chronos and TimesFM may have seen these prices in pretraining.
  Only their live results will be clean.
- **Data source.** Yahoo Finance adjusted closes, which have known errors (above).
- **Simplified execution.** Daily closes only: no intraday data, slippage model or taxes.
- **Short history.** One year of final test is about 244 days, and the live record needs 60
  days before its coverage means much.

## How to run

You need Linux or macOS and an internet connection for the price download. The full setup
takes about 5 minutes.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh      # installs uv (Python manager)
git clone https://github.com/Amogha-Mayya/Stock-Forecast-Agent.git && cd Stock-Forecast-Agent
uv sync                                              # Python 3.12 + dependencies
uv run pytest                                        # 67 tests, offline
uv run nifty ingest                                  # ~30 s: prices -> data/, report -> reports/
uv run nifty backtest                                # ~3 min: volatility, ranges, ML, portfolio
```

Optional steps:

```bash
uv sync --group foundation                           # CPU PyTorch + Chronos + TimesFM (~1 GB)
uv run --group foundation nifty backtest --part foundation   # ~20 min
uv run nifty export-dashboard && (cd web && npm ci && npm run dev)   # dashboard on :5173
uv run nifty serve                                   # API + built dashboard on :8000
```

The final test is already locked. `uv run nifty final-test` refuses to run again.

### Run it live

The workflow [`.github/workflows/live.yml`](.github/workflows/live.yml) runs at 19:30 IST on
weekdays and skips NSE holidays. Each run:

1. ingests prices
2. scores and reveals yesterday's forecasts
3. records tomorrow's forecasts and commits their hash
4. runs `nifty verify`

It needs one repository secret, `LIVE_DB_KEY`: any long random passphrase. The forecasts and
salts live in a SQLite database that is committed only in encrypted form
(`live/state.sqlite.enc`, AES-256), so nothing is readable before it is revealed. To use a
PostgreSQL database instead, set `DATABASE_URL`. To run the same job locally, use
`uv run nifty live`.

### Commands

| Command | What it does |
|---|---|
| `nifty ingest` | Download and validate prices. Safe to rerun. |
| `nifty backtest [--part …]` | Walk-forward backtests on development data → `reports/` |
| `nifty forecast` / `nifty score` | Record tomorrow's forecasts / grade past ones |
| `nifty live` | The daily job: skip holidays, ingest, score, forecast |
| `nifty verify` | Recompute every published hash |
| `nifty export-dashboard`, `nifty serve` | Dashboard data / API and web server |

Quality checks: `uv run ruff check . && uv run mypy src`. CI runs these plus the tests and
the web build.

**Research project. Not investment advice.**
