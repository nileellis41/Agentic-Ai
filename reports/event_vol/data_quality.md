# Event-vol panel: data quality

Generated 2026-12-02 01:20. Rows 1102, usable 473. Look-ahead guard checked 4407 feature timestamps, none after entry. API calls: 0 network, 4258 cache hits. Adjusted (non-OCC) contracts dropped: 567.

## Coverage by entry quarter

| quarter | events | usable |
|---|---|---|
| 2024Q1 | 86 | 52 |
| 2024Q2 | 93 | 66 |
| 2024Q3 | 93 | 68 |
| 2024Q4 | 92 | 65 |
| 2025Q1 | 90 | 0 |
| 2025Q2 | 92 | 0 |
| 2025Q3 | 93 | 0 |
| 2025Q4 | 94 | 0 |
| 2026Q1 | 90 | 62 |
| 2026Q2 | 92 | 59 |
| 2026Q3 | 92 | 59 |
| 2026Q4 | 80 | 42 |

## Exclusions

| exclude_reason | len |
|---|---|
| (usable) | 473 |
| holdout | 369 |
| illiquid_atm | 166 |
| no_synchronous_atm_bar | 79 |
| timing_ambiguous | 15 |

## Timing label (EDGAR vs gap check)

| timing_flag | len |
|---|---|
| ok | 667 |
| gap_unverified | 369 |
| gap_disagrees_kept | 49 |
| ambiguous | 15 |
| intraday_resolved | 2 |

## By sector

| sector | events | usable | names_usable |
|---|---|---|---|
| Communication Services | 94 | 46 | 8 |
| Consumer Discretionary | 104 | 54 | 8 |
| Consumer Staples | 103 | 62 | 9 |
| Energy | 82 | 46 | 8 |
| Financials | 114 | 45 | 9 |
| Health Care | 118 | 46 | 7 |
| Industrials | 106 | 46 | 8 |
| Information Technology | 115 | 65 | 10 |
| Materials | 92 | 26 | 8 |
| Real Estate | 82 | 14 | 4 |
| Utilities | 92 | 23 | 6 |

## Calendar check

Listed holidays vs SPY bars (2024 and 2026): 0 mismatched days []

## Implied vs realized (usable events)

| metric | value |
|---|---|
| implied_move (median) | 0.044 |
| straddle move (median) | 0.049 |
| event move (median) | 0.044 |
| corr(event, straddle) | 0.938 |
| event/straddle (median) | 0.952 |
| event var clipped | 3.000 |
| method=realized | 417.000 |
| method=two_expiry | 48.000 |
| rr25 available | 448.000 |
| T3 IV available | 434.000 |
| ex-div inside window | 24.000 |
| ATM > 5% from spot | 0.000 |
| realized_close (median) | 0.039 |
| share realized_close > implied | 0.440 |
| share realized_open15 > implied | 0.370 |

## Option exit prices

| exit_method_close | events | both_legs | open15_both_legs | stale_min_median |
|---|---|---|---|---|
| expiry_intrinsic | 100 | 100 | 94 | 0.000 |
| last_trade | 373 | 302 | 360 | 0.000 |
