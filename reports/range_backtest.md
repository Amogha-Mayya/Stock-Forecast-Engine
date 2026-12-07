# 80 % ranges (Phase 3)

- Git commit `21192fe9a9bd6ae5c34271b96ebf544c47bdadd3-dirty`, created 2026-12-07T10:12:07+00:00 UTC
- Universe: survivorship-biased (current NIFTY 50 constituents, not point-in-time); development only (final test window excluded)
- Targets 2019-02-01 to 2025-12-05; base model `gjr_garch_t` (best development QLIKE)
- ACI gamma 0.005, window 250 past scores
- High volatility: India VIX on forecast day >= 19.75 (top quartile)

Width and interval score are in percentage points of daily log return; lower is
better. Coverage target 80 %.

## gjr_garch_t: overall

| method | coverage | daily coverage 95% CI | avg width | interval score | Kupiec p (pooled) | stocks rejecting (5%) |
|---|---|---|---|---|---|---|
| parametric | 80.6% | 79.6% – 81.5% | 4.27 | 6.74 | 1.34e-05 | 33% |
| rolling_conformal | 80.7% | 79.8% – 81.5% | 4.34 | 6.73 | 2.85e-06 | 2% |
| adaptive_conformal | 80.2% | 79.4% – 81.1% | 4.33 | 6.74 | 0.0894 | 0% |

## gjr_garch_t: high vol

| method | coverage | daily coverage 95% CI | avg width | interval score | Kupiec p (pooled) | stocks rejecting (5%) |
|---|---|---|---|---|---|---|
| parametric | 75.3% | 73.2% – 77.4% | 5.17 | 9.28 | 1.07e-56 | 60% |
| rolling_conformal | 78.0% | 75.9% – 80.1% | 5.61 | 9.28 | 4.97e-12 | 10% |
| adaptive_conformal | 78.5% | 76.4% – 80.5% | 5.73 | 9.31 | 1.2e-07 | 10% |

## gjr_garch_t: index

| method | coverage | daily coverage 95% CI | avg width | interval score | Kupiec p (pooled) | stocks rejecting (5%) |
|---|---|---|---|---|---|---|
| parametric | 80.7% | 78.8% – 82.6% | 2.29 | 3.45 | 0.491 | 0% |
| rolling_conformal | 80.8% | 78.9% – 82.6% | 2.35 | 3.46 | 0.416 | 0% |
| adaptive_conformal | 80.4% | 78.5% – 82.2% | 2.33 | 3.47 | 0.703 | 0% |

## ewma: overall

| method | coverage | daily coverage 95% CI | avg width | interval score | Kupiec p (pooled) | stocks rejecting (5%) |
|---|---|---|---|---|---|---|
| parametric | 82.4% | 81.5% – 83.3% | 4.68 | 6.81 | 5.75e-66 | 67% |
| rolling_conformal | 80.2% | 79.3% – 81.1% | 4.41 | 6.80 | 0.141 | 0% |
| adaptive_conformal | 80.1% | 79.1% – 80.9% | 4.43 | 6.81 | 0.71 | 0% |

## ewma: high vol

| method | coverage | daily coverage 95% CI | avg width | interval score | Kupiec p (pooled) | stocks rejecting (5%) |
|---|---|---|---|---|---|---|
| parametric | 80.9% | 78.6% – 83.2% | 6.20 | 9.33 | 0.00235 | 2% |
| rolling_conformal | 78.8% | 76.5% – 81.2% | 5.90 | 9.35 | 3.04e-05 | 2% |
| adaptive_conformal | 78.9% | 76.6% – 81.2% | 5.98 | 9.38 | 8.83e-05 | 4% |

## ewma: index

| method | coverage | daily coverage 95% CI | avg width | interval score | Kupiec p (pooled) | stocks rejecting (5%) |
|---|---|---|---|---|---|---|
| parametric | 81.8% | 79.9% – 83.7% | 2.49 | 3.56 | 0.0613 | 0% |
| rolling_conformal | 80.2% | 78.2% – 82.2% | 2.42 | 3.56 | 0.844 | 0% |
| adaptive_conformal | 80.1% | 78.0% – 82.1% | 2.43 | 3.57 | 0.941 | 0% |

![calibration](calibration.png)

**Caveat.** Pooled Kupiec treats every stock-day as independent; stocks move together, so pooled p-values are far too small. Read the daily-coverage CI, the per-stock rejection share and the index test instead.
