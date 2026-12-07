# Market mood and ML (Phase 5)

- Git commit `76c1fdbe45e438a785d9dfebb19f882dbc118eda`, created 2026-12-07T10:28:51+00:00 UTC
- Universe: survivorship-biased (current NIFTY 50 constituents, not point-in-time); development only (final test window excluded)
- Predictions 2018-04-30 to 2025-12-04; LightGBM refit every 63 sessions, fixed hyperparameters
- HMM: 3 states (BIC on the first training window only), filtered probabilities only

Target: next-day log return. R² is out-of-sample against predicting zero
(negative = worse than zero). DM p: one-sided, model has lower daily MSE than zero.

| model | OOS R² | ΔR² vs previous row | DM p (beats zero) | rank IC [95% CI] | direction acc. [95% CI] |
|---|---|---|---|---|---|
| zero (baseline) | 0 | – | – | – | share of up days (always-up accuracy): 51.1% [50.1%, 52.2%] |
| lgbm momentum | -0.351% | – | 0.944 | -0.0012 [-0.0085, +0.0062] | 50.3% [49.6%, 51.0%] |
| lgbm +volatility | -0.310% | +0.042% | 0.969 | +0.0037 [-0.0040, +0.0113] | 50.6% [49.9%, 51.4%] |
| lgbm +volume | -0.258% | +0.052% | 0.883 | +0.0068 [-0.0011, +0.0147] | 50.8% [50.1%, 51.5%] |
| lgbm +vix | -2.397% | -2.139% | 0.999 | +0.0027 [-0.0058, +0.0112] | 50.8% [49.8%, 51.8%] |
| lgbm +relative | -1.770% | +0.626% | 0.992 | +0.0155 [+0.0078, +0.0232] | 51.3% [50.4%, 52.2%] |
| lgbm +hmm | -2.824% | -1.053% | 1.000 | +0.0128 [+0.0048, +0.0209] | 50.6% [49.6%, 51.6%] |

- Every row is scored on identical (stock, day) pairs.
- Daily metrics are averaged across stocks first; CIs are Newey-West on the daily series.
- Direction accuracy above 55% would be treated as a suspected leak.
