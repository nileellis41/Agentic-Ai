# Bloomberg data audit (B0, 2026-12-08)

Files: `C:\Users\naeni\Downloads\Bloomberg Data` (read in place; raw values never copied into
git, the bundle or a report). Per-series counts: `audit_blocks.csv`; per sheet:
`audit_sheets.csv` (derived counts only). Rows dated 2025 are dropped at read
(`tc.data.bloomberg`).

| File | Found | Result | Detail | Sleeve |
|---|---|---|---|---|
| SP500_Universe_Builder2.xlsx + membership_long.csv, universe_tickers.csv | yes | pass (CSVs) | 762 tickers in universe_tickers.csv; membership_long.csv 72,084 rows; the workbook's Snapshots tab did not parse (CSV used) | equity |
| 01_Returns_Regime_v2 | yes | **fail** | only 259 of 762 names have total-return data (the others returned 0 rows); Bench_Regime (SPXT, VIX, USGG2YR, USGG10YR, LF98OAS) empty; no duplicate ticker across chunks; no old-01 chunks present | equity (B blocked; version A SPXT missing) |
| 02_Estimates_v2 | yes | **fail** | 130 of 268 names with data; 6,099 `#N/A` cells; E03 empty | equity (B blocked) |
| 03_Earnings_v2 | yes | pass | all 762 names; announcement dates and times; some implausible surprise values (e.g. 1e13) to filter | equity (not used: B blocked) |
| 04_Options_IV_v2 | yes | pass | 760 of 762 names with data | not used by version B |
| 05_Sentiment_v2 | yes | pass | 762 of 762 | not used by version B |
| 06_HY_Index_Inputs | yes | pass | LF98OAS, LF98TRUU, LF98YW, LUACOAS, LUACTRUU, CDX HY, VIX, MOVE, USGG 2/3/5/7/10/30Y, FV1, TY1, USOSFR1/2/5, FF1-6, SFR1-8, ECO series; Ba/B/Caa OAS blanks (known not pulled) | HY, US rates |
| 07_HY_Issuer_Universe | yes | fail | snapshots mostly `#N/A Field Not Applicable` | not used by version B |
| 07b_HY_ETF_Holdings + hy_membership_long.csv, hy_bond_universe.csv | yes | partial | HYG 2015-2020 tab invalid; JNK fine; hy_bond_universe.csv 5,732 bonds | not used by version B |
| 08_Commodities | yes | pass | 11 contracts x 12 generics with contract tickers; COT empty (known not pulled); BCOMTR not in the file | commodities |
| 09_FX | yes | pass | 22 spot pairs, 1M/3M forwards, vol, RR, 2Y yields (12 of 13), CDS; COT and the FX carry benchmark empty | FX |
| 10_Intl_Bonds | **no** | fail | not in the folder | international bonds (blocked) |
| 11_HY_Bonds | yes | pass | 5,668 of 5,732 bonds with weekly data | not used by version B |
| 12_APM_Addon | no | n/a | report only | none |

Panels built (`scripts/build_universe.py`, data/parquet/universe/, git-ignored):
US rates 4 tenors, FX 9 G10 pairs, commodities 11 contracts: 117 month-ends each
(2016-01..2026-10; 2025 excluded; Dec 2024 dropped because its outcome month is sealed); HY 570
weeks (2015-01..2026-11).
