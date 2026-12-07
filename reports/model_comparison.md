# Model comparison (Phase 6)

- Git commit `1d16558ae34141b9f846307550dc584bfc551b21-dirty`, created 2026-12-07T10:55:50+00:00 UTC
- Universe: survivorship-biased (current NIFTY 50 constituents, not point-in-time); development only (final test window excluded)
- Sampling: every 5th trading day, all stocks; identical rows for all models; 336 dates (2019-01-31 to 2025-12-02), 15383 forecasts per model
- Foundation models (zero-shot, 512-day context): `amazon/chronos-3-mini`, `google/timesfm-2.5-200m-pytorch`
- **Chronos and TimesFM rows are possibly contaminated**: their pretraining data may include these prices. Only their live results count as clean.

Sorted by interval score (lower is better). QLIKE lower is better.

| model | mean QLIKE | DM p (beats EWMA) | 80% coverage | avg width | interval score | ms / forecast |
|---|---|---|---|---|---|---|
| gjr_garch_t | -7.0648 | 0.156 | 80.4% | 4.27 | 6.66 | 1.22 |
| gjr_garch_t+aci | -7.0648 | – | 80.2% | 4.33 | 6.66 | 1.22 |
| garch_t | -7.0669 | 0.128 | 80.5% | 4.27 | 6.67 | 1.20 |
| chronos3_mini ⚠ | -7.0709 | 0.147 | 80.4% | 4.25 | 6.70 | 34.05 |
| ewma | -7.0516 | – | 82.6% | 4.68 | 6.73 | 0.01 |
| ewma+aci | -7.0516 | – | 80.1% | 4.43 | 6.74 | 0.01 |
| rolling20 | -6.9782 | 1.000 | 81.0% | 4.58 | 6.82 | 0.01 |
| timesfm2p5_200m ⚠ | -6.9822 | 0.941 | 78.2% | 4.05 | 6.84 | 40.56 |

⚠ possibly contaminated.

- Foundation-model sigma is implied from the q10-q90 spread: (q90 - q10) / 2.563.
- Foundation-model 80% ranges are their raw q10-q90 quantiles (no conformal step).
- Classical timings are amortised over a full walk-forward on one stock, refits included.
- Foundation timings are CPU, batched by day across stocks.
