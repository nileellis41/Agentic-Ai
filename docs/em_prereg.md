# Pre-registration (DRAFT): emerging-market FX book, built like the bond book (H)

Drafted 2026-12-07, **before any EM currency return or statistic was computed**. Not frozen:
the user reviews it first. Kept in its own file so the frozen hashes of
`docs/portfolio_prereg.md` never change. Common rules: section 0 of that file (point-in-time;
2025 sealed; fit by method, not by search).

User decisions 2026-12-07:
- Build an FX arm "like the bond portfolio": held asset A, quant timing B, LLM C.
- Target emerging markets whose information is mostly not in English, so the LLM adds value.
- Countries: **Brazil, Mexico, Chile, Colombia, India, Thailand.**
- The same data layer later serves EM bonds (dollar and local currency), as separate books.

## 1. Data

- **Exchange rates:** BIS WS_XRU, local currency per USD, daily **average** of observations (not
  a closing price; stated). Rows from 1995 (Thailand's policy rate from 2000).
- **Policy rates:** BIS WS_CBPOL, daily, the rate in force that day, for the six countries and
  the US.
- **Script and files:** `scripts/ingest_em_macro.py` writes `data/parquet/em_macro/`. 2025 is
  dropped before writing.
- **Return of holding currency k for one day, in USD:** spot change (yesterday's rate / today's
  - 1) + carry (local policy rate - US policy rate) x calendar days / 365, using the rates in
  force at yesterday's close.
- **Carry caveat:** policy rates stand in for forward-implied yields. Brazil, Chile, Colombia and
  India trade offshore through non-deliverable forwards, whose implied yields can differ from
  onshore rates (stated in every report).
- **VIX:** FRED VIXCLS. **Dollar:** the macro dashboard's DXY (Yahoo).
- **Investable check (reported only, never fitted):** the CEW ETF (Alpaca, 2016+).

## 2. Windows

- Fit 2001-2019 (Thailand's policy rate starts 2000-05; one year of history is needed).
- Test 2020-2024.
- 2026 scored once, after the test.
- **Not seen before:** the diversifier diagnostic (`reports/portfolio/diversifiers_report.md`)
  looked at G10 currencies only. No EM currency return has been computed.

## 3. Versions

- **Decisions:** weekly, at Friday's close (or the week's last trading day), with data known by
  then. Trades fill at the next trading day's close.
- **A1 (primary baseline):** equal-weight basket of the six currencies against USD, held and
  reset to equal weights at each month-end.
- **A2 (second baseline):** 50% basket, 50% USD cash (3-month bill).
- **B (rules):** the bond book's structure, unchanged.
  - Bull evidence (stay in the basket):
    1. basket carry (mean policy-rate gap) z-score
    2. basket trend (basket total-return index vs its 40-week average)
    3. 4-week change in VIX (falling)
    4. 4-week change in the dollar index (falling)
  - Bear evidence: the negatives of the four, plus the VIX level z-score.
  - z-scores use fit-window mean and standard deviation.
  - PM: basket weight 1.0 if net >= 0; 0.5 if -band < net < 0; 0.0 if net <= -band. The rest is
    held in USD cash. band = median |net| over the 2001-2019 weeks. The weight moves at most 0.5
    a week.
- **C (rules + LLM):** a separate pre-registration, written after the central-bank text archive
  exists. Same rules as the stock overlay:
  - The LLM may cut or drop one currency (for example after a central-bank speech or a fiscal
    shock), or cut the basket. It never adds or flips.
  - Scored on 2024 and 2026 only, after the models' training cutoffs.
  - Inputs: local-language central-bank and government text, translated by the model, with the
    original logged next to the translation.

## 4. Costs and pass

- **Costs:** 10 bp per unit of turnover, stressed at 25 bp. EM forward and NDF spreads are wider
  than in G10.
- **Pass:** on 2020-2024, B's Sharpe > A1's and B's max drawdown < A1's, at 10 bp and still at
  25 bp. Block bootstrap (13-week blocks) p < 0.10 for the Sharpe difference.
- **Also reported:**
  - A1 and A2
  - each currency's contribution
  - correlation with SPY and with the enhanced index V1
  - the CEW check
  - the effect of the basket as a 20% sleeve next to V1 (diagnostic)
- **Deflated Sharpe trials:** B = 1.

## 5. Later books on the same data (each pre-registered on its own)

- **EM dollar sovereign bonds:** structure as book H. Needs the Bloomberg EMBI history (or EMB's
  Yahoo history from 2008) for the fit window; Alpaca's EMB starts only in 2016.
- **EM local-currency bonds, currency-hedged:** needs local 10-year yields (Bloomberg), so that
  the FX book carries the currency risk and this book carries the rates risk.

## 6. Freeze (when approved)

This file, the `em_fx` config block, the code (`src/tc/portfolio/emfx.py`) and the BIS data
files' hashes go to `reports/portfolio/frozen_EMFX.json` before the first return is computed.
