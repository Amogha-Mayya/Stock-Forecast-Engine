# NIFTY 50 Forecasting Engine

Forecasts the **next-day return range and volatility** of NIFTY 50 stocks, then grades itself live against simple baselines. Portfolio project for AI/ML interviews.

- **It is:** a probabilistic forecasting and risk system, judged on calibration and honest evaluation.
- **It is not:** an exact-price predictor, a trading bot, or investment advice.

## How to work on this project

1. Work on **one phase at a time**, in order. Find the first unticked phase under "Build plan".
2. Before coding a phase, state a short plan. Write tests alongside the code.
3. A phase is done only when every "Done when" item is verified by running it. Then tick it and **stop for my review**.
4. Explain the maths in plain language as you go. I must be able to defend it in an interview.
5. Never invent results. Numbers in the README must come from a saved run in `reports/`.
6. If a model fails to beat its baseline, report that. Do not tune on the test period until it wins.
7. Check current docs before using an external API, package or model ID.

## Rules that must never be broken

**No looking into the future**
- A forecast made on day `t` uses only data available after the close of day `t`.
- Target: `r[t+1] = ln(adj_close[t+1] / adj_close[t])`.
- Evaluate with walk-forward splits only. Never shuffle or use random K-fold.
- Fit scalers, feature selection and hyperparameters on training data only.
- HMM: `predict_proba` on a full series uses future data. Run it on data up to `t` and keep only the last row.
- Use NSE trading days, not calendar days. Never forward-fill a missing price into a fake 0% return.

**Honest evaluation**
- Final test period: the most recent 12 months before the project starts. Record its dates in config and run it once, in Phase 8.
- Use point-in-time NIFTY 50 membership. Until that exists, label every result "survivorship-biased".
- Chronos and TimesFM may have seen historical prices in pretraining. Label their backtests "possibly contaminated"; only live results count as clean.
- Stocks move together, so 50 stocks x 60 days is not 3,000 independent tests. Average the loss across stocks per day, then test on the daily series.

**Live record**
- Forecasts are append-only. Never edit, delete or backfill one.
- A forecast not recorded before 09:00 IST on its target day is marked `void`.

**Safety and legal**
- Paper money only. No order-placement code.
- No "buy", "sell" or price-target language. Show "Research project. Not investment advice." in the UI and README.
- Secrets live in `.env`. Never commit secrets or raw market data.

## Stack

| Area | Choice |
|---|---|
| Language | Python 3.12, managed with `uv` |
| Data | `yfinance` first; Angel One SmartAPI later, behind the same interface |
| Storage | Parquet for prices; SQLAlchemy for forecasts (SQLite locally, PostgreSQL deployed) |
| Stats and ML | `arch`, `hmmlearn`, `lightgbm`, `scikit-learn`, `scipy` |
| Open AI models | Chronos (Amazon), TimesFM (Google) |
| Portfolio | `cvxpy` |
| App | FastAPI + React (Vite, TypeScript) |
| Quality | `pytest`, `ruff`, `mypy`, GitHub Actions |

## Folder structure

```
config/settings.yaml      # dates, tickers, costs, model settings
src/nifty/
  data/                   # providers, validation, trading calendar
  features/               # past-only features
  models/                 # one file per model, same interface
  evaluation/             # walk-forward, metrics, statistical tests
  live/                   # daily forecast, scoring, commit-reveal
  portfolio/              # optimiser, costs, stress tests
  api/                    # FastAPI
web/                      # React dashboard
tests/
reports/                  # saved metrics and charts
data/                     # git-ignored
```

Every model implements:

```python
class Forecaster(Protocol):
    name: str

    def fit(self, history: pd.DataFrame) -> None: ...
    def predict(self, history: pd.DataFrame) -> Forecast: ...

    # Forecast: symbol, made_on, target_date, mean, sigma, lower_80, upper_80
```

## Commands (create these in Phase 0)

```
uv sync
uv run pytest
uv run ruff check . && uv run mypy src
uv run nifty ingest      # download and validate prices
uv run nifty backtest    # walk-forward, writes to reports/
uv run nifty forecast    # record forecasts for the next trading day
uv run nifty score       # grade past forecasts
```

## Build plan

### [ ] Phase 0: Setup
Project skeleton, config, CLI, CI.
**Done when:** tests, lint and type checks pass locally and in CI.
Status 2026-12-08: passes locally (ruff, mypy strict, 67 tests, web build); CI unverified until pushed.

### [x] Phase 1: Data
Daily adjusted OHLCV from 2015 for NIFTY 50 stocks (`.NS` tickers), the index (`^NSEI`) and India VIX (`^INDIAVIX`). Checks for duplicates, gaps, non-positive prices and unexplained moves over 25%. Start an `index_membership.csv` (symbol, start, end, source).
**Done when:** `ingest` can be rerun safely, writes a data-quality report, and lists any missing symbols.

### [x] Phase 2: Volatility (first working version)
Baselines: 20-day rolling standard deviation, EWMA (lambda 0.94). Models: GARCH(1,1) and GJR-GARCH with Student-t errors. Walk-forward: at least 3 years of training, refit every 21 trading days. Fit on returns x 100 and convert back.
**Done when:** `backtest` reports QLIKE loss per model against squared returns, plus a Diebold-Mariano test against EWMA. A test proves that changing future prices does not change past forecasts.

### [x] Phase 3: Honest ranges
80% ranges using adaptive conformal prediction on `|return - mean| / sigma`.
**Done when:** the report shows coverage, average width and interval score, overall and in high-volatility periods, with a Kupiec coverage test and a calibration chart.

### [ ] Phase 4: Live scoreboard (start early, it needs 60 trading days)
A scheduled job runs around 19:30 IST: score past forecasts, then record new ones.
Commit-reveal: before the market opens, publish only a salted SHA-256 hash of the forecast file. Reveal the file and salt after scoring. This proves the forecast came first without publishing stock tips. Use a GitHub Actions run as the third-party timestamp.
**Done when:** it runs 3 trading days unattended, skips holidays, voids late forecasts, and a script verifies every hash.
Status 2026-12-08: code and tests done; needs the DATABASE_URL secret and 3 unattended trading days.

### [x] Phase 5: Market mood and ML
A 2-3 state HMM on index returns and volatility. LightGBM across all stocks with past-only features: 1/5/20-day returns, volatility, volume change, VIX, return relative to the index, HMM state. Baseline: predict zero return.
**Done when:** an ablation table shows what each addition changed. Report daily rank correlation and directional accuracy with confidence intervals. Expect about 50% direction; treat anything above 55% as a suspected leak and investigate.

### [ ] Phase 6: Open AI models
Run Chronos and TimesFM zero-shot through the same interface. Use small versions that run on CPU or free Colab.
**Done when:** one table compares all models on identical dates, with inference time. Both join the live scoreboard as new versions.
Status 2026-12-08: comparison table done; live versions not yet run.

### [x] Phase 7: Portfolio and crash tests
Virtual Rs 1,00,000. Long-only, max 10% per stock, weekly rebalance. Ledoit-Wolf covariance, minimum-CVaR weights. Costs configurable, default 0.20% per side. Trade at the next day's price, never the signal-day close. Compare with equal weight and NIFTYBEES (dividend-adjusted).
Stress: block-bootstrap Monte Carlo and a Feb-Mar 2020 replay.
**Done when:** the report shows return, volatility, Sharpe, max drawdown, CVaR and turnover, after costs, against both benchmarks.

### [ ] Phase 8: Dashboard and write-up
Pages: Scoreboard, Stock detail (past ranges vs actual), Model comparison, Portfolio and crash tests. Run the final test period once. README: result first, then method, failures, limitations, how to run.
**Done when:** it is deployed, works on mobile, and a newcomer can run it from the README in 10 minutes.
Status 2026-12-08: final test run once, README and dashboard built; not deployed, newcomer check not done.

## Success targets

Goals, not results. Report the real numbers even if they miss.

- 80% ranges contain the actual return 78-82% of the time over 60 live trading days.
- The best volatility model beats EWMA on QLIKE, with p < 0.05.
- Every published number can be reproduced with one command.

## Code style

- Type hints on public functions. Small, pure functions for all maths.
- Docstrings on models: the idea, the formula, the main assumption.
- Log returns for modelling, simple returns for portfolio profit and loss.
- Store timestamps in UTC; market logic uses `Asia/Kolkata`.
- Fixed random seeds. Each run saves its config and git commit.
- Tests never touch the network; use small fixtures.

## Out of scope

Intraday trading, options, real orders, news sentiment, user accounts, deep learning from scratch. Ask before adding anything here.

## Decisions log

Add one line per important choice: date, decision, reason.

- 2026-12-07: Final test period = 2025-12-07 to 2026-12-06 (12 months before project start); development data ends 2025-12-06. Config validator enforces this.
- 2026-12-07: Dependencies added per phase, not all up front, to keep installs and CI fast.
- 2026-12-07: CLI commands for unbuilt phases exit with code 2 and say "not built yet", so a stub can never be mistaken for a result.
- 2026-12-07: mypy runs in strict mode; ruff also checks formatting in CI.
- 2026-12-07: Trading calendar = exchange-calendars XBOM (BSE), which shares NSE's holiday list; off-calendar bars (Muhurat sessions, Yahoo holiday fillers) are dropped and reported.
- 2026-12-07: Zero-volume bars with an unchanged close are treated as Yahoo fillers and dropped (they would be fake 0% returns). Index tickers are exempt (no reliable volume).
- 2026-12-07: Reviewed bad bars and event days live in config/data_events.csv (drop_row / drop_return / keep, with reasons). Only deletions; nothing is ever filled.
- 2026-12-07: Universe = current NIFTY 50 list from NSE (2026-12-07); start dates not sourced, so all results are labelled survivorship-biased.
- 2026-12-07: QLIKE = ln(sigma^2) + r^2/sigma^2 (Patton's robust form); averaged across stocks per day before Diebold-Mariano (Newey-West + HLN).
- 2026-12-07: Range base model = best development QLIKE (GJR-GARCH-t); ACI gamma 0.005, window 250, fixed before evaluation.
- 2026-12-07: HMM: 3 states chosen by BIC on the first training window; refit every 63 sessions; features = index return and log 10-day vol.
- 2026-12-07: LightGBM hyperparameters fixed in advance, not tuned; quarterly refits; training rows need a target known by the refit date.
- 2026-12-07: Foundation models: amazon/chronos-3-mini and google/timesfm-2.5-200m-pytorch (timesfm 3.0 needs a separate package not on PyPI); CPU, zero-shot, 512-day context; evaluated on every 5th development day for cost.
- 2026-12-07: Portfolio: min-CVaR(95%) on 252 days + 10 x Ledoit-Wolf variance ridge; stocks need >= 95% valid days (a 100% rule froze rebalancing for a year after market-wide data holes).
- 2026-12-07: Dashboard JSON (forecast ranges + realised daily log returns for the last 250 dev days, weekly portfolio values) is committed under reports/dashboard; no raw OHLCV is committed.
- 2026-12-07: Live job runs on GitHub Actions (19:30 IST) with a private PostgreSQL (DATABASE_URL secret) holding forecasts and salts; only hashes and post-scoring reveals are committed.
- 2026-12-08: Final test run once at commit 80788d4; ACI coverage 77.5% missed the 78-82% target; settings kept unchanged.
- 2026-12-09: Live DB defaults to SQLite committed only as AES-256 ciphertext (live/state.sqlite.enc, key in the LIVE_DB_KEY secret); DATABASE_URL (Postgres) still overrides. Avoids an external DB account; salts stay private until reveal.
- 2026-12-09: .gitignore anchored to /data/; the bare `data/` rule had also hidden src/nifty/data/ from git. Ruff isort pins nifty as first-party so CI and local agree.
