# Paper portfolio and crash tests (Phase 7)

Virtual Rs 1,00,000. Paper money only. Research project. Not investment advice.

- Git commit `1d16558ae34141b9f846307550dc584bfc551b21-dirty`, created 2026-12-07T10:51:46+00:00 UTC
- Universe: survivorship-biased (current NIFTY 50 constituents, not point-in-time); development only (final test window excluded)
- 2016-01-18 to 2025-12-05; all figures after costs
- capital_inr: 100000.0
- long_only: True
- max_weight: 0.1
- rebalance: signal at last close of each week, filled at next session's close
- cost_per_side: 0.002
- optimiser: min CVaR(95%) on 252 days of returns + 10 x Ledoit-Wolf variance ridge
- benchmark: NIFTYBEES.NS buy-and-hold (Yahoo adjusted close, dividends included)
- sharpe: risk-free rate 0

| metric | min_cvar | equal_weight | niftybees |
|---|---|---|---|
| Final value (Rs) | 388,584 | 849,962 | 391,251 |
| CAGR | 15.1% | 24.8% | 15.1% |
| Volatility (ann.) | 13.8% | 16.7% | 14.7% |
| Sharpe (rf 0) | 1.09 | 1.41 | 1.03 |
| Max drawdown | -32.5% | -38.3% | -36.3% |
| CVaR 95% (daily) | 1.94% | 2.45% | 2.17% |
| Turnover / year (one-way) | 4.12x | 0.75x | 0.05x |
| Costs paid (Rs) | 34,565 | 9,354 | 200 |

## Monte Carlo (circular block bootstrap, 20-day blocks, 5000 one-year paths)

| | min_cvar | equal_weight | niftybees |
|---|---|---|---|
| median 1-year return | 16.2% | 26.5% | 16.7% |
| 5th percentile 1-year return | -11.9% | -10.1% | -14.3% |
| average of worst 5% of years | -21.5% | -21.0% | -24.0% |
| P(lose > 20% in a year) | 2.4% | 2.2% | 2.9% |
| median max drawdown | -9.1% | -10.0% | -10.1% |
| 5th percentile max drawdown | -30.4% | -33.6% | -31.8% |

## Feb-Mar 2020 replay

| | return | max drawdown | worst day |
|---|---|---|---|
| min_cvar (actual path) | -19.8% | -32.5% | -10.2% |
| equal_weight (actual path) | -28.1% | -37.8% | -12.9% |
| niftybees (actual path) | -27.7% | -35.4% | -10.2% |
| min_cvar weights of 2025-12-01, held | -16.8% | -28.8% | -10.1% |
| equal weight over the same stocks, held | -26.5% | -36.3% | -12.1% |

![portfolio](portfolio.png)
