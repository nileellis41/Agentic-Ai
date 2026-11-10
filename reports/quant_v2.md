# Quant arms v1 to v4+ (no LLM)

v4 = v3's information fit carefully: target ret_reaction, ranked inputs (calibration percentiles), beat/miss merged into rev_miss, ridge penalty by leave-one-year-out, centred. v4+ adds prior 20-day return, mean past reaction size and the previous quarter's SUE. All fit on calibration_window only.

v3 = v2 plus the four EPS/revenue beat-miss cases (double beat is the base) and a gross-margin trend KPI (trailing 4 quarters vs the 4 before) for revenue-anchored industries. v2 is unchanged. Fundamentals scores and examples below are v3's.

Each industry (by SIC) has its own KPIs, each with a sign fixed in config before any fit. KPIs are z-scored within the industry on calibration_window rows, signed, clipped at +/-3.0, and averaged (at least 2 usable KPIs). One pooled OLS: ret_tradable on SUE, revenue surprise and the score, calibration_window only. v1 = the 2-input sleeve. IC is Spearman against ret_reaction, as in the agentic arm report.

Financials come from 10-Q/10-K filed before the release date, so always the prior quarter or earlier, compared with the same quarter a year earlier. Anchor-quarter lag at release: median 115.000 days, max 151.000.

Universe: the 13 interim names (survivors picked with today's knowledge). Several industries have one company, so their z-scores are that company's own history. Plumbing check, not a hypothesis test.

## IC with 95% bootstrap intervals

Spearman IC against ret_reaction; brackets are the 2.5th to 97.5th percentile of 2000 event resamples. An interval that includes 0 is not distinguishable from no signal. v1 to v3 are fit on ret_tradable, v4 on ret_reaction.

| Period | v1 | v2 | v3 | v4 | v4+ |
|---|---|---|---|---|---|
| Calibration (in-sample) | -0.105 [-0.25, +0.05] n=198 | +0.083 [-0.06, +0.22] n=198 | +0.077 [-0.06, +0.21] n=198 | +0.430 [+0.33, +0.53] n=198 | +0.478 [+0.36, +0.59] n=188 |
| 2015 (before calibration) | +0.065 [-0.23, +0.35] n=48 | +0.016 [-0.26, +0.28] n=48 | +0.176 [-0.12, +0.43] n=48 | +0.411 [+0.13, +0.65] n=48 | n/a |
| 2020-2023 | -0.157 [-0.29, -0.02] n=191 | -0.047 [-0.19, +0.09] n=191 | +0.031 [-0.12, +0.17] n=191 | +0.251 [+0.12, +0.37] n=191 | +0.315 [+0.18, +0.44] n=181 |
| 2024 | +0.195 [-0.11, +0.48] n=48 | +0.032 [-0.26, +0.30] n=48 | +0.197 [-0.04, +0.41] n=48 | +0.055 [-0.20, +0.28] n=48 | +0.093 [-0.16, +0.33] n=48 |
| All test years (pooled) | -0.066 [-0.18, +0.05] n=287 | -0.008 [-0.12, +0.11] n=287 | +0.093 [-0.02, +0.21] n=287 | +0.265 [+0.16, +0.37] n=287 | +0.278 [+0.16, +0.39] n=229 |

Same, against ret_tradable (the return the backtest trades):

| Period | v1 | v2 | v3 | v4 | v4+ |
|---|---|---|---|---|---|
| Calibration (in-sample) | +0.041 [-0.11, +0.18] n=198 | +0.092 [-0.05, +0.23] n=198 | +0.148 [+0.00, +0.28] n=198 | -0.008 [-0.15, +0.14] n=198 | -0.000 [-0.15, +0.15] n=188 |
| 2015 (before calibration) | -0.072 [-0.34, +0.20] n=48 | +0.025 [-0.26, +0.30] n=48 | +0.063 [-0.25, +0.32] n=48 | +0.184 [-0.09, +0.44] n=48 | n/a |
| 2020-2023 | -0.086 [-0.22, +0.05] n=191 | +0.024 [-0.12, +0.17] n=191 | +0.023 [-0.13, +0.18] n=191 | -0.001 [-0.14, +0.15] n=191 | +0.006 [-0.15, +0.15] n=181 |
| 2024 | +0.104 [-0.18, +0.38] n=48 | -0.090 [-0.35, +0.19] n=48 | -0.109 [-0.42, +0.20] n=48 | -0.027 [-0.33, +0.27] n=48 | -0.066 [-0.34, +0.21] n=48 |
| All test years (pooled) | -0.056 [-0.17, +0.06] n=287 | +0.007 [-0.11, +0.13] n=287 | +0.007 [-0.11, +0.13] n=287 | +0.032 [-0.09, +0.16] n=287 | -0.002 [-0.13, +0.13] n=229 |

## Signal quality by period (IC and hit rate)

| Period | Events | v1 n | v1 IC | v1 hit | v2 n | v2 IC | v2 hit | v3 n | v3 IC | v3 hit | v4 n | v4 IC | v4 hit | v4+ n | v4+ IC | v4+ hit |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Calibration (in-sample) | 200 | 198 | -0.105 | 40.9% | 198 | 0.083 | 42.9% | 198 | 0.077 | 48.0% | 198 | 0.430 | 65.7% | 188 | 0.478 | 66.5% |
| 2015 (before calibration) | 51 | 48 | 0.065 | 54.2% | 48 | 0.016 | 47.9% | 48 | 0.176 | 52.1% | 48 | 0.411 | 68.8% | 0 | n/a | n/a |
| 2020-2023 | 195 | 191 | -0.157 | 47.6% | 191 | -0.047 | 48.7% | 191 | 0.031 | 44.0% | 191 | 0.251 | 57.1% | 181 | 0.315 | 60.8% |
| 2024 | 48 | 48 | 0.195 | 41.7% | 48 | 0.032 | 41.7% | 48 | 0.197 | 47.9% | 48 | 0.055 | 52.1% | 48 | 0.093 | 47.9% |

## Industries

| Industry | Names | Events | Scored | KPIs (sign) |
|---|---|---|---|---|
| bank | BAC C JPM | 107 | 107 | loan_growth (+), dep_growth (+), nii_growth (+), prov_chg (-) |
| software_internet | ADBE MSFT | 79 | 79 | rev_growth (+), margin_chg (+), rec_vs_sales (-), deferred_rev_growth (+) |
| tech_hardware | AAPL CSCO | 80 | 80 | rev_growth (+), margin_chg (+), inv_vs_sales (-), rec_vs_sales (-) |
| retail | AMZN COST | 76 | 76 | rev_growth (+), margin_chg (+), inv_vs_sales (-) |
| energy | CVX | 40 | 40 | rev_growth (+), margin_chg (+), inv_vs_sales (-) |
| pharma_biotech | ABBV | 40 | 40 | rev_growth (+), margin_chg (+), inv_vs_sales (-), rec_vs_sales (-) |
| aerospace_industrial | BA | 40 | 40 | rev_growth (+), margin_chg (+), inv_vs_sales (-), backlog_growth (+) |
| travel_leisure | CCL | 32 | 32 | rev_growth (+), margin_chg (+), customer_deposit_growth (+) |

## KPIs: does the fixed sign hold?

IC of sign x KPI against the reaction. Positive = the data agree with the sign.

| Industry | KPI | Sign | Why | Calib n | Calib IC | After-calib n | After-calib IC |
|---|---|---|---|---|---|---|---|
| bank | loan_growth | + | loan growth drives future interest income | 46 | 0.085 | 38 | -0.131 |
| bank | dep_growth | + | deposit growth is cheap funding | 46 | -0.125 | 49 | -0.405 |
| bank | nii_growth | + | net interest income is the core bank earnings line | 46 | -0.061 | 49 | 0.381 |
| bank | prov_chg | - | rising loan-loss provisions relative to loans signal credit stress | 46 | -0.321 | 37 | -0.095 |
| software_internet | rev_growth | + | faster sales growth into the quarter carries momentum | 31 | -0.232 | 40 | 0.041 |
| software_internet | margin_chg | + | expanding operating margin signals pricing power and cost control | 31 | 0.364 | 40 | 0.047 |
| software_internet | rec_vs_sales | - | receivables outgrowing sales means looser credit or pulled-forward sales | 31 | -0.301 | 40 | -0.150 |
| software_internet | deferred_rev_growth | + | deferred revenue is billed but unearned: future revenue already booked | 28 | 0.074 | 37 | 0.197 |
| software_internet | gross_margin_trend | + | trailing-4-quarter gross margin rising vs a year earlier signals scaling and pricing power | 31 | -0.100 | 40 | -0.134 |
| tech_hardware | rev_growth | + | faster sales growth into the quarter carries momentum | 32 | -0.068 | 40 | -0.134 |
| tech_hardware | margin_chg | + | expanding operating margin signals pricing power and cost control | 32 | -0.141 | 40 | -0.036 |
| tech_hardware | inv_vs_sales | - | inventory growing faster than sales means unsold goods and markdowns | 32 | -0.154 | 40 | 0.037 |
| tech_hardware | rec_vs_sales | - | receivables outgrowing sales means looser credit or pulled-forward sales | 32 | -0.143 | 40 | -0.276 |
| tech_hardware | gross_margin_trend | + | trailing-4-quarter gross margin rising vs a year earlier signals scaling and pricing power | 26 | -0.214 | 40 | 0.039 |
| retail | rev_growth | + | faster sales growth into the quarter carries momentum | 30 | -0.027 | 38 | 0.062 |
| retail | margin_chg | + | expanding operating margin signals pricing power and cost control | 30 | -0.298 | 38 | 0.157 |
| retail | inv_vs_sales | - | inventory growing faster than sales means unsold goods and markdowns | 30 | -0.025 | 38 | 0.166 |
| retail | gross_margin_trend | + | trailing-4-quarter gross margin rising vs a year earlier signals scaling and pricing power | 29 | -0.102 | 38 | 0.129 |
| energy | rev_growth | + | faster sales growth into the quarter carries momentum | 16 | 0.538 | 20 | 0.200 |
| energy | margin_chg | + | expanding operating margin signals pricing power and cost control | 16 | 0.335 | 20 | -0.008 |
| energy | inv_vs_sales | - | inventory growing faster than sales means unsold goods and markdowns | 16 | 0.353 | 20 | 0.230 |
| energy | gross_margin_trend (unused: too few rows) | + | trailing-4-quarter gross margin rising vs a year earlier signals scaling and pricing power | 2 | n/a | 20 | -0.188 |
| pharma_biotech | rev_growth | + | faster sales growth into the quarter carries momentum | 16 | -0.321 | 20 | 0.290 |
| pharma_biotech | margin_chg | + | expanding operating margin signals pricing power and cost control | 16 | -0.494 | 20 | -0.265 |
| pharma_biotech | inv_vs_sales | - | inventory growing faster than sales means unsold goods and markdowns | 16 | 0.138 | 20 | -0.214 |
| pharma_biotech | rec_vs_sales | - | receivables outgrowing sales means looser credit or pulled-forward sales | 13 | 0.659 | 20 | 0.274 |
| pharma_biotech | gross_margin_trend (unused: too few rows) | + | trailing-4-quarter gross margin rising vs a year earlier signals scaling and pricing power | 5 | -0.700 | 20 | -0.346 |
| aerospace_industrial | rev_growth | + | faster sales growth into the quarter carries momentum | 16 | -0.035 | 20 | 0.265 |
| aerospace_industrial | margin_chg | + | expanding operating margin signals pricing power and cost control | 16 | -0.132 | 20 | 0.302 |
| aerospace_industrial | inv_vs_sales | - | inventory growing faster than sales means unsold goods and markdowns | 16 | -0.250 | 20 | 0.268 |
| aerospace_industrial | backlog_growth (unused: too few rows) | + | remaining performance obligations lead revenue for long-cycle makers | 2 | n/a | 20 | 0.238 |
| aerospace_industrial | gross_margin_trend | + | trailing-4-quarter gross margin rising vs a year earlier signals scaling and pricing power | 16 | 0.226 | 20 | 0.171 |
| travel_leisure | rev_growth | + | faster sales growth into the quarter carries momentum | 13 | -0.077 | 16 | -0.528 |
| travel_leisure | margin_chg | + | expanding operating margin signals pricing power and cost control | 13 | -0.181 | 16 | -0.536 |
| travel_leisure | customer_deposit_growth | + | advance bookings lead revenue for cruise and travel | 10 | 0.139 | 16 | -0.579 |
| travel_leisure | gross_margin_trend | + | trailing-4-quarter gross margin rising vs a year earlier signals scaling and pricing power | 8 | -0.262 | 6 | 0.029 |

## Beat/miss cases by period

| Period | Case | Events | Mean reaction | Share up |
|---|---|---|---|---|
| Calibration (in-sample) | EPS miss, revenue beat | 3 | 3.9% | 66.7% |
| Calibration (in-sample) | double beat | 165 | 0.9% | 67.3% |
| Calibration (in-sample) | EPS beat, revenue miss | 4 | -1.2% | 25.0% |
| Calibration (in-sample) | double miss | 26 | -2.4% | 19.2% |
| 2015 (before calibration) | double beat | 40 | 2.0% | 57.5% |
| 2015 (before calibration) | double miss | 5 | 0.5% | 20.0% |
| 2015 (before calibration) | EPS miss, revenue beat | 1 | -1.2% | 0.0% |
| 2015 (before calibration) | EPS beat, revenue miss | 2 | -5.3% | 0.0% |
| 2020-2023 | double beat | 123 | 0.5% | 59.3% |
| 2020-2023 | EPS miss, revenue beat | 15 | -0.2% | 40.0% |
| 2020-2023 | EPS beat, revenue miss | 27 | -1.1% | 48.1% |
| 2020-2023 | double miss | 26 | -1.8% | 23.1% |
| 2024 | double beat | 38 | 0.6% | 63.2% |
| 2024 | EPS miss, revenue beat | 1 | 0.4% | 100.0% |
| 2024 | double miss | 2 | 0.3% | 100.0% |
| 2024 | EPS beat, revenue miss | 7 | -2.6% | 14.3% |

## Models

v2. Rows fit: 198.

| Term | Coefficient |
|---|---|
| intercept | -0.00104 |
| sue | -0.00030 |
| rev_surprise | 0.00207 |
| fund_score | -0.00155 |

v3. Rows fit: 198.

| Term | Coefficient |
|---|---|
| intercept | -0.00061 |
| sue | -0.00030 |
| rev_surprise | 0.00198 |
| fund_score | -0.00128 |
| bm_eps_beat_rev_miss | -0.01370 |
| bm_eps_miss_rev_beat | -0.00406 |
| bm_double_miss | 0.00048 |
| ana_net_rev | 0.00574 |

v4. Rows fit: 198. Ridge lambda chosen: 3 (leave-one-year-out MSE x1e4 by lambda: 0: 12.063, 1: 12.040, 3: 12.031, 10: 12.129, 30: 12.503, 100: 13.179). Centring offset: +0.00485.

| Input (percentile - 0.5; flag 0/1) | Coefficient |
|---|---|
| intercept | +0.00616 |
| sue | +0.01283 |
| rev_surprise | +0.02481 |
| rev_miss | -0.01261 |
| fund_score | -0.01506 |
| ana_net_rev | +0.00481 |

v4+ (adds prior_20d_ret, trailing_abs_reaction, prior_sue). Rows fit: 188. Ridge lambda chosen: 10 (leave-one-year-out MSE x1e4 by lambda: 0: 12.609, 1: 12.466, 3: 12.329, 10: 12.324, 30: 12.752, 100: 13.521). Centring offset: +0.00485.

| Input (percentile - 0.5; flag 0/1) | Coefficient |
|---|---|
| intercept | +0.00664 |
| sue | +0.01286 |
| rev_surprise | +0.01791 |
| rev_miss | -0.01343 |
| fund_score | -0.01007 |
| ana_net_rev | +0.00213 |
| prior_20d_ret | +0.00811 |
| trailing_abs_reaction | +0.00305 |
| prior_sue | -0.01382 |

## 2024 examples: lowest and highest scores

| Event | Industry | Score | Parts (signed z) | Reaction |
|---|---|---|---|---|
| ABBV 2024-02-02 | pharma_biotech | -1.63 | rev_growth=-2.52 margin_chg=-0.85 inv_vs_sales=-1.05 rec_vs_sales=-2.10 | 1.0% |
| ABBV 2024-04-26 | pharma_biotech | -1.23 | rev_growth=-2.44 margin_chg=-0.82 inv_vs_sales=-0.64 rec_vs_sales=-1.00 | -0.7% |
| COST 2024-12-13 | retail | -1.20 | rev_growth=-1.46 margin_chg=-0.24 inv_vs_sales=-2.39 gross_margin_trend=-0.69 | -1.1% |
| BAC 2024-04-16 | bank | -0.94 | loan_growth=-0.77 dep_growth=-1.27 nii_growth=-1.54 prov_chg=-0.20 | 0.3% |
| BA 2024-01-31 | aerospace_industrial | +1.72 | rev_growth=+1.28 margin_chg=+1.52 inv_vs_sales=+1.10 gross_margin_trend=+3.00 | 2.7% |
| CCL 2024-09-30 | travel_leisure | +2.57 | rev_growth=+3.00 margin_chg=+2.65 customer_deposit_growth=+1.62 gross_margin_trend=+3.00 | 0.9% |
| CCL 2024-03-27 | travel_leisure | +3.00 | rev_growth=+3.00 margin_chg=+3.00 customer_deposit_growth=+3.00 gross_margin_trend=+3.00 | -3.0% |
| CCL 2024-06-25 | travel_leisure | +3.00 | rev_growth=+3.00 margin_chg=+3.00 customer_deposit_growth=+3.00 gross_margin_trend=+3.00 | 3.6% |

## Missing, counted not imputed

| Industry | Missing | Events | Names |
|---|---|---|---|
| aerospace_industrial | backlog_growth | 18 | BA |
| energy | gross_margin_trend | 18 | CVX |
| travel_leisure | gross_margin_trend | 12 | CCL |
| bank | loan_growth,prov_chg | 11 | BAC C JPM |
| pharma_biotech | gross_margin_trend | 9 | ABBV |
| tech_hardware | gross_margin_trend | 6 | AAPL CSCO |
| software_internet | deferred_rev_growth | 6 | ADBE MSFT |
| travel_leisure | customer_deposit_growth,gross_margin_trend | 3 | CCL |
| pharma_biotech | rec_vs_sales,gross_margin_trend | 3 | ABBV |
| bank | prov_chg | 1 | BAC |
| retail | gross_margin_trend | 1 | AMZN |
