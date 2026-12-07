# Event-vol panel: data quality

Generated 2026-12-01 18:45. Rows 23, usable 15. Look-ahead guard checked 105 feature timestamps, none after entry. API calls: 15 network, 87 cache hits.

## Coverage by entry quarter

| quarter | events | usable |
|---|---|---|
| 2024Q1 | 1 | 1 |
| 2024Q2 | 2 | 2 |
| 2024Q3 | 2 | 2 |
| 2024Q4 | 2 | 2 |
| 2025Q1 | 2 | 0 |
| 2025Q2 | 2 | 0 |
| 2025Q3 | 2 | 0 |
| 2025Q4 | 2 | 0 |
| 2026Q1 | 2 | 2 |
| 2026Q2 | 2 | 2 |
| 2026Q3 | 2 | 2 |
| 2026Q4 | 2 | 2 |

## Exclusions

| exclude_reason | len |
|---|---|
| (usable) | 15 |
| holdout | 8 |

## Timing label (EDGAR vs gap check)

| timing_flag | len |
|---|---|
| ok | 13 |
| gap_unverified | 8 |
| gap_disagrees_kept | 2 |

## By sector

| sector | events | usable | names_usable |
|---|---|---|---|
| Financials | 11 | 7 | 1 |
| Information Technology | 12 | 8 | 1 |

## Calendar check

Listed holidays vs SPY bars (2024 and 2026): 0 mismatched days []

## Implied vs realized (usable events)

| metric | value |
|---|---|
| implied_move (median) | 0.036 |
| straddle move (median) | 0.036 |
| event move (median) | 0.036 |
| corr(event, straddle) | 0.914 |
| event/straddle (median) | 0.998 |
| event var clipped | 0.000 |
| method=realized | 13.000 |
| method=two_expiry | 2.000 |
| rr25 available | 15.000 |
| T3 IV available | 15.000 |
| ex-div inside window | 0.000 |
| ATM > 5% from spot | 0.000 |
| realized_close (median) | 0.022 |
| share realized_close > implied | 0.333 |
| share realized_open15 > implied | 0.333 |
