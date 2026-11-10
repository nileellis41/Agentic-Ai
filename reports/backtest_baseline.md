# Backtest: baseline arm

Events in table (ex holdout view): 542. Rows in book: 494. Non-zero positions: 245.

| Slice | Gate | Cost x | Sharpe | Total return | Max DD | Turnover | Trades | Missing return | Worst trade |
|---|---|---|---|---|---|---|---|---|---|
| all (ex holdout) | gated | 0 | 0.25 | 0.0117 | 0.0154 | 22.7325 | 245 | 0 | -0.0034 |
| all (ex holdout) | gated | 1 | -0.11 | -0.0050 | 0.0185 | 22.7325 | 245 | 0 | -0.0035 |
| all (ex holdout) | gated | 2 | -0.45 | -0.0217 | 0.0236 | 22.7325 | 245 | 0 | -0.0036 |
| all (ex holdout) | gated | 3 | -0.79 | -0.0384 | 0.0388 | 22.7325 | 245 | 0 | -0.0037 |
| calibration (in-sample) | gated | 0 | 0.44 | 0.0085 | 0.0063 | 9.5059 | 99 | 0 | -0.0034 |
| calibration (in-sample) | gated | 1 | 0.07 | 0.0014 | 0.0070 | 9.5059 | 99 | 0 | -0.0035 |
| calibration (in-sample) | gated | 2 | -0.29 | -0.0056 | 0.0094 | 9.5059 | 99 | 0 | -0.0036 |
| calibration (in-sample) | gated | 3 | -0.66 | -0.0127 | 0.0147 | 9.5059 | 99 | 0 | -0.0037 |
| outside calibration | gated | 0 | 0.11 | 0.0032 | 0.0154 | 13.2266 | 146 | 0 | -0.0027 |
| outside calibration | gated | 1 | -0.23 | -0.0064 | 0.0185 | 13.2266 | 146 | 0 | -0.0027 |
| outside calibration | gated | 2 | -0.56 | -0.0161 | 0.0217 | 13.2266 | 146 | 0 | -0.0028 |
| outside calibration | gated | 3 | -0.88 | -0.0257 | 0.0262 | 13.2266 | 146 | 0 | -0.0028 |

## Excluded rows

- none

## Notes

- Not applied: Same-day merger and index-change exclusions: no input produces them; only splits are excluded.
- Baseline columns: sue, rev_surprise; fit on 198 calibration rows.
- Dropped for no data: implied_move.
