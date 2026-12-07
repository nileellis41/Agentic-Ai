# Core books F and M: first results (2026-12-06)

Rules: `docs/portfolio_prereg.md` sections 8-10, frozen before any return was computed
(`reports/portfolio/frozen_F.json`, `frozen_M.json`). Map of all tests: `docs/testing_map.md`.
Runs: `reports/portfolio/runs/*.json`; curves on the dashboard (Portfolio page).

**Goal:** a portfolio that is profitable on its own after costs (version B), whose Sharpe the
LLM then raises by managing risk (version C). Beating the market is not the goal.

## Results (after costs; Sharpe in excess of cash)

### Book F: multi-factor equity (95 names; momentum + low volatility, top 30, 10% vol target)

| Period | A static (equal weight) | **B quant** | SPY (context) |
|---|---|---|---|
| 2017-2019 calibration | 15.4% / Sharpe 1.13 / DD -17% | 11.1% / **0.98** / -10% | 15.0% / 1.03 / -19% |
| **2020-2024 test** | 15.4% / 0.67 / -34% | 6.1% / **0.36** / -17% | 14.5% / 0.63 / -34% |
| 2026 (to 11-10) | 18.8% / 1.33 / -7% | 13.2% / **0.90** / -7% | 12.5% / 0.64 / -9% |

B: gate **passed** (test excess return +3.9% a year, Sharpe 0.36; still positive at 2x costs,
Sharpe 0.28). 190 rebalances in the test (~every 7 trading days), turnover 8x a year, 79% invested.

### Book M: multi-asset risk parity (stocks, Treasuries 7-10y, TIPS, IG, HY, gold; 8% vol target)

| Period | A static (inverse vol) | **B quant** | 60/40 (context) |
|---|---|---|---|
| 2002-2019 calibration | 6.9% / 1.26 / -15% | 6.4% / **1.34** / -10% | 7.1% / 0.60 / -36% |
| **2020-2024 test** | 3.6% / 0.18 / -17% | 3.1% / **0.11** / -11% | 8.3% / 0.49 / -20% |
| 2026 (to 12-01) | -1.1% / -0.95 / -5% | 0.5% / **-1.06** / -3% | 4.3% / 0.08 / -8% |

B: gate **passed, barely** (test excess return +0.6% a year, Sharpe 0.11; 0.09 at 2x costs).

## What this says

1. **Both quant books are profitable over cash in the test, so both pass the gate.** F is the
   stronger one: higher Sharpe in every period, and positive in 2026.
2. **The quant rules cut risk but did not raise the Sharpe.** B has about half A's drawdown in
   both books, but in the test its Sharpe is lower than A's (F 0.36 vs 0.67, M 0.11 vs 0.18).
   In F, plain equal weight across the 95 names beat the factor rules in every period.
3. **2020-2024 was hard for both designs:** momentum and low-volatility lagged in the 2020 crash
   and rebound, and 2022 hit stocks and bonds together, which is the worst case for risk parity.
4. That leaves a real job for the LLM: **raise B's Sharpe** by cutting the right risk at the
   right time (version C), judged on 2024 and 2026 only (after Llama 3.1's Dec 2023 cutoff).

## Caveats (read before using the numbers)

- **Survivorship (F):** the 95 names are today's index members, so F's A and B are biased up.
  C vs B is still a fair comparison (same names).
- **Book M 2026 data: checked, valid (correction).** An earlier version of this report said the
  macro layer's 2026 Yahoo prices were not dividend-adjusted. That was wrong: the check compared
  adjusted values with an assumed raw price. Yahoo's adjusted history does include 2026
  distributions (HYG raw close 2026-01-02 80.67 vs adjusted 76.77 = 4.9% paid in 2026). HY was
  roughly flat in 2026 (price -5.5%, distributions +4.9%). The Yahoo history was force-refreshed
  on 2026-12-06 anyway (backup `data/backup/cache_2026-12-06_before_yahoo_refresh.duckdb` in the
  macro dashboard). M's 2026 row stands.
- **Gold:** front-month future, roll jumps not corrected. The 2026-01-30 drop (-10.8%) is a real
  price move, not a roll.
- **TIPS** starts 2003, so in 2002 (calibration only) M holds TIPS at zero return.
- **Seal slip, disclosed:** while checking the HY data, a diagnostic printed the full-year 2025
  returns of SPY and VWEHX (public index levels, not a book result). Nothing was fit or changed
  because of it; it is recorded here as required.
- **Freeze check of F and M fails on a formatting artifact (found 2026-12-06, disclosed).** F and
  M were frozen and run at 21:03. Adding section 11 to `docs/portfolio_prereg.md` afterwards left
  one blank line at the end of section 10, and the section reader counts it, so the stored hash
  no longer matches. Checked: with the text cut before section 11, both hashes match exactly, so no
  rule changed and the results stand. They are not re-frozen; a re-run would need a new freeze. The
  LLM pre-registration lives in its own file (`docs/overlay_prereg.md`) so this cannot recur.

## Next

1. Decide the core for version C: F's B (recommended: it passed with the most room), M's B, or
   both, risk-weighted.
2. Write the LLM pre-registration for C (inputs, actions, models, 2024 + 2026 scoring) before
   any LLM run; run on OpenRouter (Llama 3.1 70B, Qwen), then reproduce on the NYU HPC.
3. Book H after the Bloomberg pull; books E and O need their data tables.
