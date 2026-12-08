# Final test: 2025-12-07 to 2026-12-06 (run once)

- Git commit `80788d4fb2a6607e2d5d15e153d781270761e0c7`, created 2026-12-08T08:47:06+00:00 UTC
- Universe: survivorship-biased (current NIFTY 50 constituents, not point-in-time)
- All model choices frozen from the development period.

## Volatility (QLIKE, Diebold-Mariano vs EWMA)

Frozen choice `gjr_garch_t`: one-sided p (beats EWMA) = 0.0126. 50 stocks, 244 days.

| model | mean QLIKE | diff vs EWMA | p (beats EWMA) |
|---|---|---|---|
| gjr_garch_t | -7.1701 | -0.0611 | 0.0126 |
| garch_t | -7.1671 | -0.0580 | 0.0162 |
| ewma | -7.1090 | +0.0000 | – |
| rolling20 | -7.0364 | +0.0727 | 1.0000 |

## 80% ranges (gjr_garch_t)

| method | coverage | daily CI | width | interval score | Kupiec rejects | high-vol coverage |
|---|---|---|---|---|---|---|
| parametric | 80.1% | 78.0%–82.2% | 3.93 | 6.12 | 12% | 69.8% |
| rolling_conformal | 77.2% | 75.1%–79.4% | 3.67 | 6.13 | 14% | 66.9% |
| adaptive_conformal | 77.5% | 75.3%–79.6% | 3.73 | 6.15 | 4% | 66.9% |

## Direction model (LightGBM, all features) vs zero

OOS R² +0.428%, DM p (beats zero) 0.358, rank IC +0.0233, direction 52.9% [50.2%, 55.7%].

## Paper portfolio over the window (after costs)

| strategy | return | volatility | Sharpe | max drawdown | CVaR 95% |
|---|---|---|---|---|---|
| min_cvar | -2.7% | 11.9% | -0.18 | -13.3% | 1.72% |
| equal_weight | 3.1% | 14.7% | 0.28 | -12.5% | 2.07% |
| niftybees | -0.7% | 14.0% | 0.02 | -14.8% | 1.90% |

## Foundation models (possibly contaminated (pretraining may include these prices))

| model | mean QLIKE | p (beats EWMA) | coverage | width | interval score |
|---|---|---|---|---|---|
| chronos3_mini | -7.1203 | 0.336 | 78.3% | 3.74 | 6.13 |
| ewma | -7.1090 | – | 80.8% | 4.15 | 6.18 |
| gjr_garch_t | -7.1701 | 0.013 | 80.1% | 3.93 | 6.12 |
| timesfm2p5_200m | -7.0042 | 0.998 | 74.1% | 3.44 | 6.27 |
