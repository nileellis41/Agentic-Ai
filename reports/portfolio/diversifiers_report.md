# Would FX or commodities help the portfolio? (diagnostic, 2026-12-07)

A look at the rest of the macro dashboard: which FX and commodity exposures would make the stock
portfolio better, judged against simply holding Treasuries. **Nothing here is fitted or selected,
and no frozen book changes.** Any sleeve worth adding goes into a new, pre-registered book.

- Script: `scripts/diversifier_study.py`. Numbers: `reports/portfolio/diversifiers/results.json`.
- **Data:**
  - the macro dashboard: Yahoo front-month futures, FRED FX spot rates and the short-term interest
    rates of 7 countries (for carry), and the Treasury bucket
  - Alpaca ETF bars, 2016 to 2024: GLD, DBC, PDBC, USO, CPER, DBA, UUP, FXE, FXY, FXA, IEF, DBMF,
    KMLM
- **Seal:** no 2025 data is read, and 2026 stays out (it's every book's final period).
- **Windows:**
  - **2002-2019: the main read.** No book was tested on these years.
  - **2020-2024: already seen** in earlier book tests.
  - **ETFs, 2016-2024:** the investable check.
- **The test:** keep 80% in stocks (SPY, or the enhanced index V1 for 2017-2024) and put 20% in
  the sleeve, held at a constant mix. The bar is the same 80/20 split with Treasuries 7-10y.
- **Every return is before costs.**

## Answer

| | Adds value? | Why |
|---|---|---|
| **Gold** | **Yes, the strongest case** | Near-zero correlation with stocks in every window; rose in the 2008 crisis (+37%) and in Q4 2018 (+7-8%). An 80/20 blend beats 80/20 with Treasuries in all three windows. |
| **Trend-following** (14 futures and currencies) | **Probably yes; the data needs upgrading first** | The only sleeve that made money in both 2008 (+16%) and 2022 (+45%), when Treasuries fell. But in 2002-2019 it only matched Treasuries, and its commodity legs use futures prices that aren't adjusted for rolls. |
| **Long US dollar** | Partly | It rises when stocks fall (correlation about -0.45; +17% in 2008, +18% in 2022) and cuts drawdowns, but it earned -2.3% a year from 2002 to 2019. It works as a hedge, not as a return source. |
| **Broad commodities, oil, copper** | **No** | They fall with stocks in crashes (DBC -25% and USO -55% in COVID; DBC -16% in Q4 2018) and helped only in the 2022 inflation shock. Correlation with stocks is about 0.4. |
| **FX carry, short-dollar basket** | **No** | "Risk-on" exposures: correlation with stocks of +0.5 to +0.65, and they lose in crises (carry -28% in 2008). They make the blend worse than stocks alone. |

## The numbers

**2002-2019, SPY (main read):** 100% stocks has Sharpe 0.47 and a worst drop of -59%. The bar,
80/20 with Treasuries, has 0.54 and -48%.

| Sleeve (20%) | Sleeve Sharpe | Correlation with stocks | Avg return in stocks' worst 10% of months | Blend Sharpe | Blend worst drop |
|---|---|---|---|---|---|
| Treasuries 7-10y (bar) | 0.58 | -0.29 | +2.0% | 0.54 | -48% |
| **Gold** | 0.59 | +0.05 | +2.7% | **0.60** | **-47%** |
| Trend (14 futures + FX) | 0.31 | -0.05 | +0.6% | 0.53 | -49% |
| Long USD (with carry) | -0.30 | -0.48 | +1.8% | 0.44 | -49% |
| Short USD (with carry) | 0.30 | +0.48 | -1.8% | 0.49 | -52% |
| FX carry | 0.35 | +0.55 | -3.0% | 0.49 | -54% |
| Commodities (front-month proxy) | 0.53 | +0.37 | -2.1% | 0.56 | -53% |

**2020-2024, already seen.** Treasuries failed here: Sharpe -0.46, -15% in 2022, and their
correlation with stocks turned positive (+0.32). 80/20 with Treasuries scored 0.56 against 0.60
for stocks alone. Better blends:
- trend: 0.70, worst drop -24%
- gold: 0.72, -28%
- long USD: 0.64, -27%

**ETFs, 2016-2024 (investable):** stocks alone 0.74, worst drop -34%. 80/20 with IEF 0.73, -27%.

| 20% in | Blend Sharpe | Blend worst drop | Note |
|---|---|---|---|
| GLD | **0.84** | -28% | best of all |
| UUP (long dollar) | 0.76 | -27% | +18% in 2022 |
| DBC / PDBC | 0.75 | -32% | -25% in COVID |
| DBA (agriculture) | 0.75 | -30% | |
| CPER (copper) | 0.72 | -31% | |
| USO (oil) | 0.63 | -39% | worse than stocks alone |
| FXE, FXY, FXA (euro, yen, Australian dollar) | 0.65-0.69 | -28% to -30% | worse than stocks alone |

**On the enhanced index V1, 2017-2024** (V1 alone: 0.99 and -30.5%; 80/20 with Treasuries: 0.98
and -23.8%): gold gives 1.07 and -25.4%; the dollar (UUP) gives 1.01 and -24.4%; every commodity
and currency ETF scores at or below V1 alone.

## Caveats

- **Commodity futures from the dashboard aren't adjusted for rolls.** Checked against the
  investable funds over 2016-2024:
  - Gold tracks GLD (monthly correlation 0.98), so it's usable.
  - Crude oil overstates USO by about 12% a year, because the rolls' cost is missing. In April
    2020 the front month went negative, so the oil proxy is unusable for 2020-2024.
  - The broad basket correlates only 0.58 with DBC.
  
  The long-history commodity and trend numbers are therefore indicative only. Conclusions on
  commodities rest on the ETFs.
- **Gold's return history is unusually good** (the 2002-2011 bull market, then 2024). Its case
  rests on its low correlation and crisis behaviour, not on expecting a Sharpe of 0.6.
- **The trend sleeve is a simple version:** 12-month sign, equal risk, monthly rebalancing, with
  no costs and no tuning. The two trend ETFs (DBMF, KMLM) start too late to test.
- **Blends are rebalanced daily at a constant mix, before costs.** The samples are short, and
  crisis results rest on a handful of episodes.
- **FX carry uses monthly interbank rates lagged two months.** It's a simple 7-currency version,
  not a traded index.

## What to do with it

1. **Gold** has the cleanest evidence. It fits as a fixed sleeve next to V1 (for example 10-20%),
   or as an asset in the multi-asset book. It needs a new, pre-registered book: 2020-2024 has
   been seen, so only 2026 would be a clean test.
2. **Trend-following** is the most promising crisis hedge for a world where stocks and bonds fall
   together (2022). Testing it properly needs back-adjusted (continuous) futures, from IBKR or
   Databento (the options vendor already approved), before any pre-registration.
3. **Leave out** broad commodities, oil, copper, FX carry and short-dollar positions as portfolio
   sleeves. They add stock-market risk exactly when it hurts.
4. These series could still serve as **LLM overlay inputs** (dollar and commodity moves as
   risk signals) in a later version. That's a separate question from holding them.
