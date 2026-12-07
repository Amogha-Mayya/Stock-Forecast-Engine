# Volatility backtest (Phase 2)

- Git commit `21192fe9a9bd6ae5c34271b96ebf544c47bdadd3-dirty`, created 2026-12-07T10:12:04+00:00 UTC
- Universe: survivorship-biased (current NIFTY 50 constituents, not point-in-time)
- Period: development only (final test window excluded)
- Loss: QLIKE = ln(sigma^2) + r^2/sigma^2, averaged across stocks per day
- Test: Diebold-Mariano with Newey-West variance and HLN correction, vs EWMA

## NIFTY 50 stocks

49 series, 1928 days (2018-01-25 to 2025-12-05), 89196 forecasts per model.

| model | mean QLIKE | diff vs EWMA | DM stat | p (two-sided) | p (beats EWMA) | stocks beating EWMA |
|---|---|---|---|---|---|---|
| gjr_garch_t | -7.0321 | -0.0234 | -3.55 | 0.0004 | 0.0002 | 84% |
| garch_t | -7.0301 | -0.0214 | -2.70 | 0.0069 | 0.0034 | 86% |
| ewma | -7.0087 | 0.0000 | – | – | – | 0% |
| rolling20 | -6.9340 | 0.0747 | 12.54 | 0.0000 | 1.0000 | 0% |

## NIFTY 50 index

1 series, 1916 days (2018-02-08 to 2025-12-05), 1916 forecasts per model.

| model | mean QLIKE | diff vs EWMA | DM stat | p (two-sided) | p (beats EWMA) | stocks beating EWMA |
|---|---|---|---|---|---|---|
| gjr_garch_t | -8.4586 | -0.0446 | -2.06 | 0.0399 | 0.0199 | 100% |
| garch_t | -8.4380 | -0.0239 | -2.62 | 0.0089 | 0.0044 | 100% |
| ewma | -8.4140 | 0.0000 | – | – | – | 0% |
| rolling20 | -8.3810 | 0.0330 | 2.39 | 0.0171 | 0.9914 | 0% |

QLIKE is shown for returns in decimals, so values are negative; lower is better.
Every model is scored on identical (stock, day) pairs.
