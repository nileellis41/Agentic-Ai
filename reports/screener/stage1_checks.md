# Screener Stage 1: data checks

94 names (news-arm universe, XOM and APA dropped), decision sessions from the news bars. Indicators use bars through the previous close; fundamentals use filings dated before the decision day; windows never span the sealed 2025. No returns are read in this report.

Institutional ownership (spec criterion 2b) has no point-in-time source in the project and is **not applied**.

## Coverage: share of symbol-days where each criterion could be computed

| period | sessions | symbol_days | trend | liquidity | atr_band | vcp | rs | range | updown | pocket_pivot | eps | rev | market_cap | earnings_buffer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2016-19 calibration | 1005 | 94470 | 0.882 | 0.951 | 0.980 | 0.980 | 0.902 | 0.750 | 0.951 | 0.982 | 0.814 | 0.918 | 0.989 | 1.000 |
| 2020-24 | 1258 | 118252 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.854 | 0.959 | 0.990 | 1.000 |
| 2026 | 215 | 20142 | 0.596 | 0.771 | 0.907 | 0.907 | 0.598 | 0.000 | 0.771 | 0.915 | 0.886 | 0.950 | 1.000 | 0.924 |

## Pass rate per criterion (missing counts as fail)

| period | trend | liquidity | atr_band | vcp | rs | range | updown | pocket_pivot | eps | rev | market_cap | earnings_buffer | all_pass |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2016-19 calibration | 0.203 | 0.876 | 0.098 | 0.511 | 0.136 | 0.260 | 0.378 | 0.509 | 0.285 | 0.170 | 0.973 | 0.850 | 0.000 |
| 2020-24 | 0.218 | 0.921 | 0.233 | 0.504 | 0.152 | 0.390 | 0.335 | 0.511 | 0.285 | 0.213 | 0.980 | 0.851 | 0.001 |
| 2026 | 0.000 | 0.739 | 0.281 | 0.441 | 0.055 | 0.000 | 0.214 | 0.441 | 0.331 | 0.203 | 0.989 | 0.758 | 0.000 |

## Funnel (criteria applied in spec order)

| period | start | trend | liquidity | atr_band | vcp | rs | range | updown | pocket_pivot | eps | rev | market_cap | earnings_buffer |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2016-19 calibration | 94470 | 19156 | 17946 | 604 | 325 | 260 | 224 | 177 | 70 | 27 | 20 | 19 | 19 |
| 2020-24 | 118252 | 25774 | 23607 | 3779 | 1929 | 1449 | 1331 | 806 | 401 | 161 | 100 | 100 | 65 |
| 2026 | 20142 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Stage 1 passes

| period | pass_rows | sessions_with_pass | names_ever |
|---|---|---|---|
| 2016-19 calibration | 19 | 19 | 3 |
| 2020-24 | 65 | 58 | 12 |
| 2026 | 0 | 0 | 0 |

New setups (first pass day after a non-pass day), i.e. Stage 2 calls if each new setup is evaluated once:

| period | len |
|---|---|
| 2016-19 calibration | 9 |
| 2020-24 | 21 |

First 2026 session with every criterion computable for any name: None.

Most frequent passing names:

| period | symbol | len |
|---|---|---|
| 2016-19 calibration | NFLX | 9 |
| 2016-19 calibration | NVDA | 9 |
| 2016-19 calibration | DE | 1 |
| 2020-24 | NUE | 19 |
| 2020-24 | AMZN | 10 |
| 2020-24 | SLB | 9 |
| 2020-24 | NEM | 7 |
| 2020-24 | BEN | 4 |
| 2020-24 | NVDA | 3 |
| 2020-24 | TSLA | 3 |
| 2020-24 | CCL | 3 |

Fundamentals older than the age limit (set to missing):

| period | stale_fundamentals |
|---|---|
| 2016-19 calibration | 0.023 |
| 2020-24 | 0.019 |
| 2026 | 0.032 |

Growth table rows (symbol x filing date): 6,082.
