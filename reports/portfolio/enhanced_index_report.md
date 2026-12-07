# Stock-picking v2 (enhanced index): results (2026-12-06)

Design: your instruction block of 2026-12-06, pre-registered as `docs/portfolio_prereg.md`
section 11 and frozen before any run (`reports/portfolio/frozen_F2.json`). Runs:
`reports/portfolio/runs/F2_{calibration,test,final}.json`. 2020-2024 is a **second look**
(those years were seen for v1).

## Headline

**On paper, the primary version passes the bar. But the signals added nothing: the whole edge
over SPY comes from the 95-stock universe itself, not from stock selection.**

Test 2020-2024 (after costs; Sharpe in excess of cash):

| | Return / yr | Sharpe | Max fall | vs SPY: alpha, TE, IR | vs cap-weighted 95: alpha, IR |
|---|---|---|---|---|---|
| **Enhanced index (V1, primary)** | **24.0%** | **0.93** | -30.5% | +8.0%, 8.8%, 0.97 | **-0.2%, -0.11** |
| Concentrated 40 (V2) | 14.3% | 0.61 | -33.3% | +0.1%, 6.5%, 0.01 | -5.0%, -0.83 |
| Enhanced + earnings surprise (V3) | 23.2% | 0.91 | -30.3% | +7.4%, 8.6%, 0.91 | -0.8%, -0.44 |
| **Cap-weighted 95, no signals (A2)** | **24.2%** | **0.94** | -30.4% | +8.3%, 9.1%, 0.96 | |
| Equal weight 95 (A) | 15.4% | 0.67 | -34.1% | +1.5%, 6.9%, 0.13 | -2.7%, -0.64 |
| SPY | 14.5% | 0.63 | -33.8% | | |

- **Bar (V1 beats SPY on return and Sharpe, also at 20 bp costs): passed.** Deflated Sharpe
  0.93 (4 trials), just under the usual 0.95.
- **The control fails it:** the cap-weighted 95 with no signals does the same (24.2%, 0.94).
  V1 vs that control: alpha -0.2% a year, information ratio -0.11. This is exactly the case your
  design flagged: beating SPY but not the cap-weighted 95 means the edge is the universe.
- **Why the universe wins:** the 95 names are today's index members, chosen with hindsight.
  Cap-weighted, they are a mega-cap growth basket: V1's top 10 averaged 57% of the book (Apple
  14%, Microsoft 10%, Amazon 8%, Nvidia 5%, Meta 5%, Tesla 3%). SPY holds 500 names, including
  the ones that later shrank or left.
- **Factor regression (FF5 + momentum, daily):** V1 alpha +6.8%/yr (t 1.97) vs cap-weighted 95
  +7.3% (t 1.98): the same. Both lean to large, growth, profitable stocks (SMB -0.10, HML
  -0.10, RMW +0.13); V1 adds only a little momentum (+0.07 vs +0.05).
- **Turnover:** V1 1.3x a year (target under 1.5x met); V2 1.6x; V3 1.5x.

Other periods:

| | Calibration 2017-19 | 2026 (to 11-10) |
|---|---|---|
| Enhanced index (V1) | 20.0% / 1.28 | 10.0% / 0.46 |
| Concentrated 40 (V2) | 13.4% / 0.85 | 23.3% / 1.25 |
| Enhanced + surprise (V3) | 19.8% / 1.27 | 10.2% / 0.47 |
| Cap-weighted 95 (A2) | 19.7% / 1.28 | 11.1% / 0.54 |
| Equal weight 95 (A) | 15.4% / 1.13 | 18.8% / 1.32 |
| SPY | 15.0% / 1.03 | 12.5% / 0.64 |

In 2026 V1 trails SPY. V2 does well, but it was the worst version in the test, so that is not
evidence for it (one year, noisy).

## What it means

1. **The bar as stated can be passed through the universe alone.** Any book on these 95 names
   at cap weight "beats SPY" in 2020-2024. So passing it says nothing about the quant
   techniques. The bar only measures skill on a **survivorship-free universe** (the S&P 500
   with its past members), which needs the IBKR or paid FMP index history.
2. **Within the 95, the signals did not add value** (V1 vs cap-weighted: IR -0.11). With ~4%
   tracking error vs the control, five years gives little power either way, as expected.
3. **For the LLM test (version C):** V1 is a fine base, because C is judged on Sharpe and
   drawdown against V1, and V1 runs at full market risk (max fall -30.5% in 2020), so there is
   risk to remove.

## Design issues found (fix in the next version, not in this frozen run)

- **Sector rescaling breaks the 3x clip.** When the tilt cuts a sector's mega-caps, rescaling
  back to the sector total spreads their weight over the rest. Carnival (market cap ~0.1% of
  the 95) averaged 2.7% in V1. Fix: clip and rescale iteratively until both hold.
- **Gross profitability is missing for 28-42 of 95 names** (banks, insurers, REITs, and firms
  without four contiguous quarters of gross profit or revenue minus cost); the composite uses the
  other signals for them.
- **2026 signals use 2024 fundamentals** (the 2025 seal drops 2025 filings), so they are stale.

## Next

1. **Survivorship-free universe** (IBKR or paid FMP: S&P 500 membership history and delisted
   prices). This is the only way the beat-SPY bar can test the quant techniques.
2. Your call on which version C sits on: V1 (recommended: primary, full market risk, low
   turnover) or the cap-weighted 95.
3. Then the LLM pre-registration (inputs, actions, Llama 3.1 70B + Qwen, 2024 and 2026, judged on
   Sharpe and max drawdown vs the base).
