# Bloomberg data audit (B0, 2026-12-08)

**Result: no file found. Every sleeve is blocked.** Searched on this laptop (2026-12-08):
`C:\dev` (all projects), `C:\Users\naeni\Downloads`, `Documents`, `Desktop`, `OneDrive`
(recursive, by file and folder name), and the folder the 2026-12-07 pull note names
(`C:\dev\NYU\Q2\macro engine\macro_dashboard\data\manual\bloomberg\`, which does not exist).
The only Bloomberg files on the machine belong to the separate APM project
(`VIP\APM\12_APM_Addon.xlsx` and `VIP\APM\data\bloomberg\*.csv`); they are not used here (the two
projects stay separate). Raw Bloomberg data is never committed or bundled: `.gitignore` and
`scripts/make_hpc_bundle.py` refuse `data/manual/bloomberg/`, `data/bloomberg/` and
`data/parquet/universe/`.

| File | Expected content | Found | Pass | Sleeve affected |
|---|---|---|---|---|
| SP500_Universe_Builder (membership_long.csv, universe_tickers.csv) | 143 month-ends Jan 2015 - Nov 2026, 502-506 names, 762 unique | no | fail | equity |
| 02_Estimates | 494 names, 8 empty | no | fail | equity |
| 02_Estimates_v2 | BEST_EPS 1BF per name | no | fail | equity |
| 01_Returns_Regime_v2 | total-return index per name, SPXT | no | fail | equity, benchmarks |
| 03_Earnings_v2 | surprises with release times | no | fail | equity |
| 04_Options_IV_v2 | implied vol | no | fail | (equity, not used by version B) |
| 05_Sentiment_v2 | sentiment | no | fail | (not used by version B) |
| 06_HY_Index_Inputs | LF98TRUU, LF98OAS, VIX, MOVE | no | fail | HY |
| 07b_HY_ETF_Holdings (hy_membership_long.csv, hy_bond_universe.csv) | 5,732 bonds, about 1,500 issuers | no | fail | HY (not used by version B) |
| 08_Commodities | 11 contracts, columns 1-12 with contract tickers | no | fail | commodities |
| 09_FX | spot and 1M forward points vs USD | no | fail | FX |
| 10_Intl_Bonds | 10Y and 2Y yields per country, futures, LEGATRUH | no | fail | international bonds |
| USGG2YR / USGG5YR / USGG10YR / USGG30YR, 3M SOFR OIS, FV1 / TY1 / US1 (US rates; source file not named) | daily yields, short rate, futures | no | fail | US rates |
| 11_HY_Bonds | bond-level HY data | no | fail | HY (not used by version B) |
| 12_APM_Addon | report only | found in the APM project only; not read | n/a | none |

Returns check (old 01 file with the tripled ticker list; duplicate ticker-dates): not run, no
file.

Known not pulled (from the prompt), and the sleeve each affects: text (every version C);
COT (commodities, FX); cross-currency basis (international bonds, FX hedging); Udibonos and EM
2Y yields (Mexico in international bonds); FXCT (FX); EIA gas storage (commodities); WIRP and
central-bank dates (FX, bonds; version C); CRPR ratings, HY issuance, Ba/B/Caa and sector OAS
(HY); FV1/TY1 DV01 (international bonds' futures, US rates: recorded as unavailable; the ladder uses par-bond DV01).

What runs without the files: the agent graphs, the experiment runner, the sleeve nodes and the
combined book on synthetic data (tests). What does not: every sleeve's real returns, every A vs
B table, the combined book, the rule study and placebo on real data.
