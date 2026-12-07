# News arm: $100,000 portfolio, post-cutoff 2026-2026

Model deepseek-v3-0324 (released 2025-03; 2025 sealed, so 2026 is unseen). Rule frozen on calibration 2016-2019: trade `sent_x_mat` when |signal| > 0.5. Intraday only (open to close), SPY-hedged, inverse-vol x conviction sizing, 10% vol target, max 10% per name, gross <= 100%, drawdown brake 10% -> x0.5. Costs 5.0 bp/side stocks, 1.0 bp/side hedge. Scores used: 6,595.

## Result

| book | end_equity | total_return | ann_return | ann_vol | sharpe | t_stat | max_drawdown | hit_rate | names_per_day | gross | costs_usd_approx | days_traded | days_braked |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LLM news book (test) | 82,047.0464 | -0.1795 | -0.2295 | 0.0504 | -4.5526 | -4.2149 | -0.2047 | 0.3692 | 9.1949 | 0.5155 | 10,726.1770 | 195 | 137 |
| Same rule, calibration 2016-19 (fit) | 77,693.0406 | -0.2231 | -0.0628 | 0.0278 | -2.2577 | -4.5109 | -0.2337 | 0.4374 | 6.0767 | 0.3662 | 32,914.3757 | 887 | 755 |
| Baseline: long every news name, hedged | 81,485.5767 | -0.1851 | -0.2377 | 0.0462 | -5.1483 | -4.7664 | -0.2103 | 0.3590 | 30.1692 | 0.6513 | 13,844.6539 | 195 | 136 |

SPY buy and hold, same days: end equity $109,364, total return 9.36%, max drawdown -9.13% (not hedged; a market benchmark, not a like-for-like book).

Candidates skipped: {'below_threshold': 4601, 'no_vol': 201, 'no_return': 0}.

## Monthly

| m | pnl | end_equity | names |
|---|---|---|---|
| 2026-01 | 0.0000 | 100,000.0000 | 0.0000 |
| 2026-02 | -0.0042 | 99,575.1715 | 9.3684 |
| 2026-03 | -0.0348 | 96,106.2252 | 9.2273 |
| 2026-04 | -0.0566 | 90,669.4730 | 9.5714 |
| 2026-05 | -0.0202 | 88,837.3966 | 9.3000 |
| 2026-06 | -0.0080 | 88,129.0748 | 9.5238 |
| 2026-07 | -0.0228 | 86,121.8801 | 11.0455 |
| 2026-08 | -0.0154 | 84,798.7175 | 6.9048 |
| 2026-09 | -0.0325 | 82,040.1355 | 8.0476 |
| 2026-10 | -0.0072 | 81,446.7789 | 9.5455 |
| 2026-11 | 0.0074 | 82,047.0464 | 8.2857 |

## Calibration grid (the only fitted choices)

| signal | threshold | sharpe | t_stat | total_return | max_drawdown | names_per_day |
|---|---|---|---|---|---|---|
| sentiment | 0.0000 | -4.0761 | -8.1441 | -0.3545 | -0.3551 | 15.2650 |
| sentiment | 0.2500 | -3.7281 | -7.4488 | -0.3388 | -0.3394 | 13.3496 |
| sentiment | 0.5000 | -2.4363 | -4.8678 | -0.2379 | -0.2436 | 6.5298 |
| sent_x_mat | 0.0000 | -3.9605 | -7.9132 | -0.3525 | -0.3530 | 15.2650 |
| sent_x_mat | 0.2500 | -3.6745 | -7.3416 | -0.3459 | -0.3464 | 11.1551 |
| sent_x_mat | 0.5000 | -2.2577 | -4.5109 | -0.2231 | -0.2337 | 6.0767 |