# Market mood and ML (Phase 5)

- Git commit `80116602467cb242c75e2098317decb24049f18c`, created 2026-12-07T11:03:36+00:00 UTC
- Universe: survivorship-biased (current NIFTY 50 constituents, not point-in-time); development only (final test window excluded)
- Predictions 2018-04-30 to 2025-12-04; LightGBM refit every 63 sessions, fixed hyperparameters
- HMM: 3 states (BIC on the first training window only), filtered probabilities only

Target: next-day log return. R² is out-of-sample against predicting zero
(negative = worse than zero). DM p: one-sided, model has lower daily MSE than zero.

| model | OOS R² | ΔR² vs previous row | DM p (beats zero) | rank IC [95% CI] | direction acc. [95% CI] |
|---|---|---|---|---|---|
| zero (baseline) | 0 | – | – | – | share of up days (always-up accuracy): 51.1% [50.1%, 52.2%] |
| lgbm momentum | -0.347% | – | 0.943 | -0.0009 [-0.0083, +0.0065] | 50.2% [49.6%, 50.9%] |
| lgbm +volatility | -0.322% | +0.025% | 0.972 | +0.0018 [-0.0058, +0.0094] | 50.6% [49.9%, 51.3%] |
| lgbm +volume | -0.245% | +0.077% | 0.874 | +0.0073 [-0.0005, +0.0152] | 50.7% [50.0%, 51.5%] |
| lgbm +vix | -2.381% | -2.137% | 0.999 | +0.0030 [-0.0054, +0.0115] | 50.8% [49.8%, 51.7%] |
| lgbm +relative | -1.774% | +0.607% | 0.992 | +0.0180 [+0.0102, +0.0258] | 51.4% [50.5%, 52.3%] |
| lgbm +hmm | -2.836% | -1.061% | 1.000 | +0.0131 [+0.0051, +0.0211] | 50.6% [49.6%, 51.6%] |

- Every row is scored on identical (stock, day) pairs.
- Daily metrics are averaged across stocks first; CIs are Newey-West on daily series.
- Direction accuracy above 55% would be treated as a suspected leak.
