# How the portfolios pick and size their holdings (2026-12-06)

Purpose: explain every quantitative step in the two core portfolios, what each step did to the
results, and the options for improving stock selection, so you can decide the next version.
The rules are frozen in `docs/portfolio_prereg.md` (sections 8-10); results in
`reports/portfolio/core_books_report.md`.

**Bar for the next version (your decision, 2026-12-06):** before any LLM, the quant portfolio
must beat SPY on **return**, on **Sharpe**, and on **both together**. Then the LLM is tested on
whether it truly reduces risk.

---

## 1. Stock-picking portfolio (file letter F)

### The steps, in order

| Step | What it does now | Why (research basis) |
|---|---|---|
| 1. Universe | 95 large US stocks, about 9 per sector across 11 sectors | Chosen earlier for liquid options and earnings coverage |
| 2. Momentum signal | Return over the past 12 months, **skipping the latest month** | Winners keep winning over 3-12 months (Jegadeesh & Titman 1993); the last month tends to reverse, so it is skipped |
| 3. Low-volatility signal | Standard deviation of daily returns over the past year (lower = better) | Calm stocks have earned as much as volatile ones with less risk (Ang et al. 2006; Frazzini & Pedersen 2014) |
| 4. Combine | Each signal turned into a z-score across stocks; score = momentum z minus volatility z, equal weights | Simple, no fitting |
| 5. Select | Top 30 scores | Concentrated enough to differ from the index |
| 6. Weight | Proportional to 1 / volatility (calmer stocks get more money) | Equalizes each holding's risk |
| 7. Risk target | Scale the whole book so expected risk is at most 10% a year; the rest goes to cash | Keeps risk steady across calm and stormy markets (Moreira & Muir 2017) |
| 8. Rebalance | When holdings drift more than 10% (one way) from targets, trade at the next close | Avoids calendar trading; trades only when needed |
| 9. Costs | 10 bp per unit traded (20 bp stress test) | Realistic for large US stocks |

### What actually happened in the 2020-2024 test

| | Return / yr | Sharpe | Beats SPY on return? | on Sharpe? | both? |
|---|---|---|---|---|---|
| Static (equal weight, all 95) | 15.4% | 0.67 | yes | yes | **yes** |
| Quant rules | 6.1% | 0.36 | no | no | no |
| S&P 500 (SPY) | 14.5% | 0.63 | | | |

(2026 so far: static 18.8% / 1.33, quant 13.2% / 0.90, SPY 12.5% / 0.64. Quant beats SPY on both in
2026, but not in the test years.) The static portfolio's edge over SPY is partly **survivorship**:
the 95 names are today's members, so past losers that left the index are missing.

### Where the quant version lost about 10 points a year vs static (test years)

| Cause | Size (approx.) | Evidence |
|---|---|---|
| **Cash drag** from the 10% risk target | ~2.5 pts / yr | On average only 79% invested; stocks beat cash by ~13% a year |
| **Trading costs** | ~0.8 pts / yr | Traded ~8x its value per year; base vs stress cost results differ by 0.8 pts |
| **What it chose to hold** | ~6-7 pts / yr | A strongly **defensive tilt** (below) |

**The defensive tilt.** Low volatility dominated the score, and 1/volatility weighting doubled it:

| Sector (test years) | Quant rules weight | Equal-weight share |
|---|---|---|
| Consumer Staples | 18% | 9% |
| Health Care | 11% | 11% |
| Utilities | 8% | 8% |
| Information Technology | 7% | 11% |
| Energy | 1% | 7% |

Most-held names: P&G, Colgate, J&J, Coca-Cola, Costco, McDonald's, PepsiCo, Walmart, Southern
Co., AbbVie. In 2026 the tilt went further into utilities (21%) and REITs (14%). That is a
low-risk book by design; it lags in years led by technology (2020-21, 2023-24) and energy (2022).

---

## 2. Balanced multi-asset portfolio (file letter M)

| Step | What it does now | Why |
|---|---|---|
| Assets | US stocks, Treasuries 7-10y, inflation-linked Treasuries, investment-grade and high-yield corporate bonds, gold | Different economic exposures |
| Weight | 1 / (63-day volatility) each, so each asset contributes similar risk | Risk parity (Qian 2005; Asness, Frazzini & Pedersen 2012) |
| Trend filter | Asset below its 200-day average gets half weight | Trend-following cuts deep losses (Faber 2007; Moskowitz, Ooi & Pedersen 2012) |
| Risk target | At most 8% a year, rest in cash; **no leverage** | Steady risk |
| Rebalance / costs | Same drift rule; 5 bp per unit traded | |

Test 2020-2024: quant 3.1% / Sharpe 0.11 vs SPY 14.5% / 0.63. Without leverage, a risk-parity
book is mostly bonds, and 2022 hit bonds and stocks together. Risk parity is designed to be run
**with leverage** at stock-like risk; without it, it cannot beat SPY on return.

---

## 3. Options for stock selection (your research list)

Everything below can be built from data we already have unless marked. **Point-in-time** means a
number is used only after the date it was filed with the SEC.

| Idea | Measure | Data | Notes |
|---|---|---|---|
| **Quality: profitability** | Gross profit / total assets (Novy-Marx 2013); return on equity | EDGAR XBRL, as filed | Strong record; pairs well with value |
| **Quality: earnings quality** | Accruals (Sloan 1996); stable earnings | EDGAR XBRL | |
| **Value** | Earnings yield (E/P), book-to-market (B/M), free-cash-flow yield | EDGAR XBRL + prices | Value lagged 2017-2020, recovered 2021-22 |
| Momentum variants | 6-month, 12-1, industry-neutral momentum | prices | Industry-neutral avoids sector bets |
| Low volatility (keep or drop) | as now, or **beta** instead of volatility | prices | The main cause of the defensive tilt |
| Size / breadth | hold 30 vs 50, equal weight vs 1/vol vs market cap | prices | Equal weight beat SPY in the test |
| Sector neutrality | pick the best names **within** each sector | sector map (have) | Stops the book drifting into staples/utilities |
| Risk target | none, market-level (~16-18%), or 10% | prices | 10% caused the cash drag |
| Turnover control | rank buffer (hold until rank > 45), wider drift band | prices | Cuts the ~8x turnover |
| Bigger, survivorship-free universe | full S&P 500 with past members | **needs** IBKR / paid FMP index history | Removes the upward bias |
| Longer history | data before 2016 | **needs** IBKR or another source | More calibration years |

## 4. How to give me instructions

Copy and fill in; anything left blank keeps the current choice:

```
Universe:          (95 names | full S&P 500 incl. past members | other)
Signals + sign:    (e.g. momentum 12-1 +, gross profitability +, earnings yield +)
Combine:           (equal-weight z-scores | weights ... | sector-neutral yes/no)
Holdings:          (number, e.g. 30 / 50)
Weighting:         (equal | 1/volatility | market cap)
Risk target:       (none | X% a year | match SPY)
Rebalance:         (drift band X% | rank buffer to N)
Costs:             (10 bp default)
```

Each instruction becomes a new, dated pre-registration written **before** any run. Because
2020-2024 has already been seen, the new version's 2020-2024 result is labelled a second look, and
the deflated Sharpe counts every version tried.
