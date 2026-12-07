---
confirmed: false
generated_at: 2026-11-12T01:02:32+00:00
ingest_run_ts: 2026-11-11T22:27:48.308862+00:00
universe: [MSFT, AAPL, NVDA, ORCL, ADBE, TXN, AKAM, FFIV, NTAP, GOOGL, META, NFLX, CMCSA, VZ, EA, OMC, NWSA, AMZN, TSLA, HD, MCD, NKE, BBY, HAS, GPC, WMT, PG, KO, PEP, CL, CLX, HRL, CPB, LLY, JNJ, UNH, ABT, AMGN, BMY, HSIC, DVA, MTD, JPM, BAC, WFC, GS, AXP, CB, IVZ, BEN, CINF, GE, CAT, HON, UNP, LMT, DE, SNA, MAS, XOM, CVX, COP, EOG, SLB, HAL, DVN, APA, SHW, APD, ECL, NEM, NUE, VMC, MOS, AVY, NEE, DUK, SO, AEP, EXC, PNW, AES, NI, PLD, AMT, EQIX, SPG, PSA, FRT, KIM, ABBV, BA, C, CCL, COST, CSCO]
---

# Phase 2 data checks

Set `confirmed: true` above only after review; Phase 3 waits for it.

Universe is the configured target list, not point-in-time S&P 500 membership (see check 4).

| # | Check | Status | Summary |
|---|---|---|---|
| 1 | Consensus EPS coverage by year | PASS | lowest yearly share 98.1% (threshold 90%) |
| 2 | Transcript coverage and call times | FAIL | FMP plan restricts transcript endpoints (HTTP 402); coverage and call times unknown |
| 3 | EDGAR 8-K Item 2.02 vs FMP earnings dates | PASS | 96.5% within tolerance on 200 events |
| 4 | Constituent history vs known index changes | FAIL | FMP plan restricts historical constituents (HTTP 402); no point-in-time universe |
| 5 | Open and close present around every event | PASS | 0 events with gaps, 0 outside the price range, of 620 |

## Ingest summary (latest run)

| dataset | status | symbols | n_rows |
|---|---|---|---|
| cik | ok | 13 | 13 |
| company_sic | ok | 13 | 13 |
| constituents | restricted | 1 | 0 |
| edgar_8k | ok | 13 | 779 |
| fmp_earnings | ok | 13 | 1944 |
| news | restricted | 13 | 0 |
| prices | ok | 14 | 48804 |
| prices_unadjusted | ok | 14 | 48804 |
| profile | ok | 13 | 13 |
| shares_outstanding | ok | 13 | 892 |
| splits | empty | 1 | 0 |
| splits | ok | 12 | 70 |
| transcripts | restricted | 13 | 0 |
| xbrl_facts | missing | 267 | 0 |
| xbrl_facts | ok | 175 | 22044 |

## 1. Consensus EPS coverage by year: PASS

lowest yearly share 98.1% (threshold 90%)

| year | events | with_estimate | with_rev_estimate | share |
|---|---|---|---|---|
| 2015 | 52 | 52 | 49 | 1.000 |
| 2016 | 52 | 52 | 50 | 1.000 |
| 2017 | 52 | 51 | 51 | 0.981 |
| 2018 | 52 | 52 | 52 | 1.000 |
| 2019 | 52 | 52 | 52 | 1.000 |
| 2020 | 51 | 51 | 51 | 1.000 |
| 2021 | 53 | 53 | 49 | 1.000 |
| 2022 | 52 | 52 | 52 | 1.000 |
| 2023 | 52 | 52 | 52 | 1.000 |
| 2024 | 52 | 52 | 52 | 1.000 |
| 2025 | 52 | 52 | 52 | 1.000 |
| 2026 | 48 | 48 | 48 | 1.000 |

## 2. Transcript coverage and call times: FAIL

FMP plan restricts transcript endpoints (HTTP 402); coverage and call times unknown

| status | symbols |
|---|---|
| restricted | 13 |

## 3. EDGAR 8-K Item 2.02 vs FMP earnings dates: PASS

96.5% within tolerance on 200 events

Sample: 200 of 620 reported events (seed 20261028). Within 1 trading day: 193 (96.5%); threshold 95%.

| outcome | events |
|---|---|
| within | 193 |
| too_far | 5 |
| no_filing | 2 |

**Mismatches**

| symbol | fmp_date | outcome | trading_days | acceptance_et |
|---|---|---|---|---|
| ADBE | 2017-09-27 | matched | -6 | 2017-09-19 16:07:53 |
| C | 2021-04-15 | no_filing |  |  |
| C | 2026-01-21 | matched | -4 | 2026-01-14 10:21:44 |
| CCL | 2020-04-03 | matched | -3 | 2020-03-31 06:48:54 |
| CCL | 2021-01-26 | no_filing |  |  |
| CCL | 2021-06-28 | matched | -2 | 2021-06-24 09:15:08 |
| CCL | 2021-09-30 | matched | -4 | 2021-09-24 09:16:14 |

**Acceptance time of day, Eastern (all 8-K 2.02 filings).** `acceptanceDateTime` is read as UTC and converted, so nearly all filings should fall pre-open or post-close; a large share in 09:30-16:00 would mean the conversion is wrong.

| acceptance_time_et | filings |
|---|---|
| b. 06:00-09:30 (pre-open) | 390 |
| c. 09:30-16:00 (session) | 32 |
| d. 16:00-17:30 (post-close) | 343 |
| e. 17:30-24:00 | 14 |

**Press-release exhibit status**

| exhibit_status | filings |
|---|---|
| no_press_release | 7 |
| ok | 772 |

## 4. Constituent history vs known index changes: FAIL

FMP plan restricts historical constituents (HTTP 402); no point-in-time universe

| symbol | change | date |
|---|---|---|
| TSLA | added | 2020-12-21 |
| ABNB | added | 2023-09-18 |
| BX | added | 2023-09-18 |
| UBER | added | 2023-12-18 |
| JBL | added | 2023-12-18 |
| BLDR | added | 2023-12-18 |
| CRWD | added | 2024-06-24 |
| KKR | added | 2024-06-24 |
| GDDY | added | 2024-06-24 |
| RHI | removed | 2024-06-24 |
| CMA | removed | 2024-06-24 |
| ILMN | removed | 2024-06-24 |
| PLTR | added | 2024-09-23 |
| DELL | added | 2024-09-23 |
| ERIE | added | 2024-09-23 |
| AAL | removed | 2024-09-23 |
| ETSY | removed | 2024-09-23 |
| BIO | removed | 2024-09-23 |
| DASH | added | 2025-03-24 |
| WSM | added | 2025-03-24 |

_The known-change list in config is unverified (from memory); confirm it._

## 5. Open and close present around every event: PASS

0 events with gaps, 0 outside the price range, of 620

_(no gaps)_
