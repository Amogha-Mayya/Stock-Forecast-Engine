# NIFTY 50 Forecasting Engine

[![CI](https://github.com/Amogha-Mayya/Stock-Forecast-Engine/actions/workflows/ci.yml/badge.svg)](https://github.com/Amogha-Mayya/Stock-Forecast-Engine/actions/workflows/ci.yml)
[![Dashboard](https://github.com/Amogha-Mayya/Stock-Forecast-Engine/actions/workflows/pages.yml/badge.svg)](https://amogha-mayya.github.io/Stock-Forecast-Engine/)
[![Live record](https://github.com/Amogha-Mayya/Stock-Forecast-Engine/actions/workflows/live.yml/badge.svg)](https://github.com/Amogha-Mayya/Stock-Forecast-Engine/actions/workflows/live.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)

**Live dashboard: https://amogha-mayya.github.io/Stock-Forecast-Engine/**

> **Research project. Not investment advice.** It forecasts ranges, not prices, and has no
> buy or sell signals. The portfolio uses paper money only.

This engine answers one question for each NIFTY 50 stock: **how far is it likely to move
tomorrow?** It forecasts tomorrow's volatility and an 80% range for tomorrow's return. It then
grades itself against simple baselines: first on a held-out year it saw only once, and now
live, every trading day, using a tamper-evident record.

It is judged on **calibration and honest evaluation**, not on how good the results look. Where
a model failed, this README says so.

## At a glance

| | |
|---|---|
| **Forecasts** | Next-day volatility and 80% return range for 50 stocks |
| **Models** | EWMA, GARCH, GJR-GARCH, adaptive conformal ranges, HMM regimes, LightGBM, Chronos, TimesFM |
| **Evaluation** | Walk-forward only. Losses averaged across stocks per day before any significance test. |
| **Held-out test** | 2025-12-07 to 2026-12-06, run exactly once ([lock file](reports/final_test/LOCK.json)) |
| **Live record** | Daily at 19:30 IST. A salted SHA-256 hash is published before the market opens, and the forecasts are revealed after scoring. |
| **Stack** | Python 3.12 · `arch` · `hmmlearn` · LightGBM · cvxpy · FastAPI · React + TypeScript · GitHub Actions |

Every number below comes from a saved run in [`reports/`](reports/). All results use
**today's NIFTY 50 list rather than point-in-time membership, so they are
survivorship-biased.**

## Results

### Final test: run once, on a year the models never saw ([full report](reports/final_test/final_test.md))

| Question | Answer | Target |
|---|---|---|
| Does the best volatility model beat the EWMA baseline? | **Yes.** GJR-GARCH-t QLIKE −7.170 vs −7.109, one-sided Diebold-Mariano **p = 0.013** | p < 0.05 ✅ |
| Do the 80% ranges hold the actual return 80% of the time? | **Not quite: 77.5%** (daily CI 75.3–79.6%). On high-volatility days, 66.9%. | 78–82% ❌ |
| Can tomorrow's direction be predicted? | **No.** LightGBM R² +0.43% vs predicting zero, not significant (p = 0.36). Direction 52.9% [50.2, 55.7]. | ~50% expected |
| Paper portfolio over the year, after costs | min-CVaR −2.7% · equal weight +3.1% · NIFTYBEES −0.7% | — |

### Development period (2018–2025, walk-forward)

**Volatility** ([report](reports/volatility_backtest.md)). GJR-GARCH with Student-t errors
had the lowest loss of the four models. It beat EWMA with p = 0.0002 over 1,928 days, and
did better on 84% of individual stocks.

**Ranges** ([report](reports/range_backtest.md)). Adaptive conformal ranges covered 80.2%,
and no stock failed a Kupiec coverage test, against 33% of stocks for plain ±1.28σ ranges.
In the most volatile quarter of days (top quartile of India VIX), coverage fell to 78.5%.

<p align="center"><img src="reports/calibration.png" alt="Calibration chart: share of returns inside the range at each nominal level" width="640"></p>

**Direction** ([report](reports/ml_backtest.md)). No LightGBM variant beat predicting a zero
return, and every out-of-sample R² was negative. The only trace of signal was a small
cross-sectional one: rank IC +0.018 once features relative to the index were added.

**Foundation models** ([report](reports/model_comparison.md), ⚠ possibly contaminated).
Chronos-3-mini was well calibrated but not significantly better than EWMA (p = 0.15).
TimesFM 2.5 was worse than EWMA. Each took about 30–35 ms per forecast on CPU, against about
1 ms for GARCH.

**Portfolio** ([report](reports/portfolio.md)). Rs 1,00,000 of paper money from 2016 to
2025, after 0.20% costs per side:

| | min-CVaR | equal weight | NIFTYBEES |
|---|---|---|---|
| Annual return | 15.1% | 24.8% | 15.1% |
| Annual volatility | 13.8% | 16.7% | 14.7% |
| Max drawdown | −32.5% | −38.3% | −36.3% |
| Daily CVaR 95% | 1.94% | 2.45% | 2.17% |
| Feb–Mar 2020 replay | −19.8% | −28.1% | −27.7% |

<p align="center"><img src="reports/portfolio.png" alt="Portfolio value over time for min-CVaR, equal weight and NIFTYBEES" width="640"></p>

Min-CVaR cut risk as designed, losing about 8 points less than NIFTYBEES in the 2020 crash, but it earned no
more than the index ETF.

### Live record

Each evening the job publishes a hash of tomorrow's forecasts. The forecasts themselves are
revealed only after they have been scored, so the hash proves they came first without
publishing tips. The record lives in [`live/`](live/), and its scoreboard is on the
[dashboard](https://amogha-mayya.github.io/Stock-Forecast-Engine/). The coverage target is
judged over the first 60 live trading days.

## How it works

```
 prices (Yahoo, from 2015)
   │  validate: duplicates, gaps, bad prices, >25% moves, holiday fillers
   ▼
 log returns on NSE trading days (gaps stay gaps, never fake 0% returns)
   │
   ├─► volatility models ──► σ for tomorrow
   │                           │
   │                           ▼
   │                     adaptive conformal ──► 80% range
   │
   ├─► HMM market regime + features ──► LightGBM (return; checked against zero)
   │
   └─► min-CVaR weights ──► paper portfolio, costs, crash tests
```

**Target.** `r[t+1] = ln(adj_close[t+1] / adj_close[t])`. A forecast made after the close of
day `t` uses only data up to `t`.

**Volatility** ([`models/volatility.py`](src/nifty/models/volatility.py)):

- **20-day rolling sd:** assumes tomorrow is like the last month.
- **EWMA:** `σ²[t+1] = 0.94·σ²[t] + 0.06·r[t]²`. Recent days count more.
- **GARCH(1,1):** `σ²[t+1] = ω + α·ε[t]² + β·σ²[t]`. A shock raises volatility, which then
  decays back to a long-run level.
- **GJR-GARCH:** adds `γ·ε[t]²` on down days only, because falls raise volatility more than
  rises do (the leverage effect).

Both GARCH models use Student-t errors for fat tails. They are refitted every 21 sessions on
at least 3 years of history.

**Scoring volatility.** The loss is QLIKE: `ln σ² + r²/σ²`. It ranks models fairly even
though the realised `r²` is a noisy stand-in for the true variance. Stocks move together, so
the loss is averaged across stocks for each day first. A Diebold-Mariano test (Newey-West
errors) then compares the resulting daily series against EWMA.

**Ranges** ([`models/conformal.py`](src/nifty/models/conformal.py)). Each day's miss is
measured in sigmas: `s = |r − mean| / σ`. The range is `mean ± q·σ`, where `q` is a quantile
of the last 250 misses. That quantile adapts after every day,
`α ← α + 0.005·(0.2 − miss)`, so misses widen the next range and hits narrow it. This is
adaptive conformal inference (Gibbs & Candès, 2021).

**Regimes and ML.** A 3-state HMM runs on index returns and volatility. It is run only on
data up to each day, and only the last row is kept, so no future data leaks in. LightGBM is
trained across all stocks with fixed hyperparameters and quarterly refits.

**Portfolio.** Weekly rebalancing that fills at the next session's close, never at the
signal-day close. Weights minimise 95% CVaR (Rockafellar-Uryasev) over 252 days, with a
Ledoit-Wolf term. Long-only, at most 10% per stock. The crash tests are a block-bootstrap
Monte Carlo and a replay of Feb–Mar 2020.

### Guarantees, each enforced by a test

- **No look-ahead:** changing future prices never changes a past forecast. This is tested for
  every model, the features, the HMM and the conformal ranges.
- **No invented data:** missing days stay missing, and nothing is forward-filled.
- **Append-only record:** database triggers block edits and deletes of live forecasts.
- **Late means void:** a forecast recorded after 09:00 IST on its target day doesn't count.
- **Verifiable:** `nifty verify` recomputes every published hash.

## What failed or surprised us

- **Ranges under-covered in the final year (77.5%), and badly in turbulent weeks (67%).** The
  adaptation step is small, so after a volatility jump the ranges take weeks to catch up. The
  settings were not changed afterwards, because the final window is not a tuning set.
- **Direction is not predictable here.** That is the expected answer, and the pipeline was
  built to show a leak if it ever claimed otherwise.
- **Min-CVaR traded a lot** (4.1× a year, Rs 34,559 in costs), which ate its edge.
- **Free data is messy.** Yahoo had holiday filler bars, two ETF bars at 1/10 scale, and a
  demerger it never adjusted. Every fix is listed with a reason in
  [`config/data_events.csv`](config/data_events.csv).
- **A bug caught by its own symptom.** An early rule needed 252 perfectly clean days per
  stock, and one market-wide data hole froze rebalancing for a year. It now needs ≥ 95%.

## Limitations

- **Survivorship bias:** today's index members are over-represented winners. This
  especially flatters equal weight.
- **Possible contamination:** Chronos and TimesFM may have seen these prices in
  pretraining. Only their live results are clean.
- **Data:** Yahoo Finance adjusted closes, which have known errors.
- **Execution:** daily closes only. No slippage model, no taxes.
- **Sample size:** one test year (about 244 days). The live record needs 60 days before its
  coverage figure means much.

## Run it yourself

You need Linux or macOS and internet access for the price download. Setup takes about
5 minutes.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh      # installs uv (Python manager)
git clone https://github.com/Amogha-Mayya/Stock-Forecast-Engine.git && cd Stock-Forecast-Engine
uv sync                                              # Python 3.12 + dependencies
uv run pytest                                        # 67 tests, offline
uv run nifty ingest                                  # ~30 s: prices -> data/, report -> reports/
uv run nifty backtest                                # ~3 min: volatility, ranges, ML, portfolio
```

Optional:

```bash
uv sync --group foundation                                   # CPU PyTorch + Chronos + TimesFM (~1 GB)
uv run --group foundation nifty backtest --part foundation   # ~20 min
uv run nifty export-dashboard && (cd web && npm ci && npm run dev)   # dashboard on :5173
uv run nifty serve                                           # API + built dashboard on :8000
```

The final test is locked: `uv run nifty final-test` refuses to run a second time.

### Commands

| Command | What it does |
|---|---|
| `nifty ingest` | Download and validate prices. Safe to rerun. |
| `nifty backtest [--part …]` | Walk-forward backtests on development data → `reports/` |
| `nifty forecast` / `nifty score` | Record tomorrow's forecasts / grade past ones |
| `nifty live` | The daily job: skip holidays, ingest, score, forecast |
| `nifty verify` | Recompute every published hash |
| `nifty export-dashboard` / `nifty serve` | Dashboard data / API and web server |

### Run your own live record

The [`live` workflow](.github/workflows/live.yml) runs at 19:30 IST on weekdays and skips NSE
holidays. Each run scores and reveals yesterday's forecasts, records tomorrow's, commits
their hash, verifies every hash, and redeploys the dashboard.

It needs one repository secret, `LIVE_DB_KEY`, which can be any long random passphrase
(`openssl rand -base64 32`). Forecasts and salts are kept in a SQLite database that is
committed only as AES-256 ciphertext (`live/state.sqlite.enc`), so nothing is readable
before it is revealed. Set `DATABASE_URL` to use PostgreSQL instead.

## Project layout

```
config/          settings, index membership, reviewed data events
src/nifty/
  data/          providers, validation, NSE trading calendar
  features/      past-only features
  models/        one file per model, one shared interface
  evaluation/    walk-forward, metrics, statistical tests, final test
  live/          daily job, scoring, commit-reveal
  portfolio/     optimiser, costs, stress tests
  api/           FastAPI and dashboard export
web/             React + TypeScript dashboard
reports/         every saved result quoted above
live/            the public live record (hashes, reveals, scoreboard)
```

---

**Research project. Not investment advice.** No order-placement code exists in this
repository.
