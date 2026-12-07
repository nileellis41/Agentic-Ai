# Testing report: can an LLM risk manager improve a profitable portfolio? (2026-12-07)

## The question

Can an LLM, used **only as a risk manager**, raise the Sharpe ratio of a portfolio that is
already profitable on its own? And is any gain real reasoning, or memory of its training data?

Every portfolio is tested in three versions, in order. Each version is judged against the one
before it, not against zero:

| Version | What it is | Judged against |
|---|---|---|
| **A, static** | the simplest holding of the assets | SPY, the market |
| **B, quant rules** | A plus quantitative signals | A and SPY |
| **C, B plus the LLM** | the LLM reads earnings releases, filings and news about B's holdings and may **cut, veto or trim**. It can never add, enlarge or flip a position. | **B**, on Sharpe and worst drop |

All rules were written and frozen (hashed) before any result was computed. 2025 is sealed:
never read, never scored. The LLM is scored only on years after its training cutoff (2024 and
2026), so it cannot "remember" the outcome.

## Why the returns look great but the LLM still failed

The returns in the overlay table belong to **V1, the base portfolio**, not to the LLM. V1 is a
cap-weighted portfolio of 95 large S&P stocks with small tilts. In 2024 those stocks (Apple,
Microsoft, Nvidia and others) rose strongly, so V1 made 38.4%.

The LLM can only **take risk out**: cut a stock to cash, or trim the whole book. So it can never
add return on its own. Its job was to make V1's ride *smoother*: a higher Sharpe or a smaller
worst drop. Every LLM row is below V1:

| 2024 | Return | Sharpe | Worst drop |
|---|---|---|---|
| V1 alone | 38.4% | 1.80 | -11.5% |
| V1 + LLM (Llama) | 36.0% | 1.72 | -11.2% |
| Change from the LLM | **-2.4 points** | **-0.08** | +0.3 points (about the same) |

The 36% is "V1's 38% minus what the LLM cost". The LLM gave up return and got almost no risk
reduction in exchange. That is a fail.

## Results, step by step

### Step 1: the base portfolio (V1, enhanced index) vs the market

Test period 2020-2024, after costs:

| | Return / yr | Sharpe | Worst drop |
|---|---|---|---|
| **V1, enhanced index** | 24.0% | 0.93 | -30.5% |
| Cap-weighted 95, no signals (control) | 24.2% | 0.94 | -30.4% |
| SPY | 14.5% | 0.63 | -33.8% |

- **V1 beats SPY,** also at double costs, so it passes the bar to be the LLM's base.
- **But the control does just as well without any signals.** The edge comes from the 95-stock
  list itself: today's index members, picked with hindsight (survivorship bias). The quant
  signals added nothing (information ratio -0.11 vs the control).
- A fair test of stock selection needs a survivorship-free universe (the S&P 500 including past
  members), which needs paid data.

### Step 2: the LLM overlay (version C) on V1

| | Return | Sharpe | Worst drop | Share invested | Pass |
|---|---|---|---|---|---|
| **2024** | | | | | |
| V1 (base) | 38.4% | 1.80 | -11.5% | 100% | |
| V1 + Llama 3.1 70B (preview) | 36.0% | 1.72 | -11.2% | 97.7% | no |
| V1 + Qwen2.5 72B (flagged) | 35.5% | 1.70 | -11.3% | 97.7% | no |
| V1 + VIX rule only (control) | 30.1% | 1.49 | -11.4% | 94.1% | (control) |
| **2026 (to 11-10)** | | | | | |
| V1 (base) | 10.0% | 0.46 | -10.6% | 100% | |
| V1 + Llama (preview) | 7.4% | 0.30 | -10.6% | 97.2% | no |
| V1 + Qwen (official) | 9.0% | 0.41 | -9.9% | 96.5% | no |
| V1 + VIX rule only (control) | 9.1% | 0.47 | -7.4% | 84.9% | (control) |

- **The pass required both** a Sharpe at least V1's and a smaller worst drop, in both years, also
  at double costs. Neither model met the Sharpe condition in either year.
- **Timing was no better than chance.** Against 1,000 random portfolios making the same number
  of cuts on random dates and stocks, the LLMs ranked between the 10th and 47th percentile.
- **No statistical evidence of improvement:** bootstrap p-values 0.71-1.00.
- **The cost:** 1.0-2.9 points of return a year, and turnover up from about 1-2x to 4-6x a year.
- **A simple VIX rule did better in 2026:** same Sharpe as V1, with the worst drop cut from
  -10.6% to -7.4%. But it cost 0.31 of Sharpe in 2024, so it fails too.

### Where the LLM went wrong

- **It trimmed too often:** 12-19% of earnings decisions, about 120-155 trims a year.
- **Its stock calls were a coin flip.** In 2024 the stocks it cut went on to *beat* the rest. In
  2026 they lagged slightly, but cash lagged them even more in a rising market.
- **The weekly whole-book trims came just before rises.**
- **Filing-triggered cuts were neutral.** They were rare, and none was a real blow-up.

In a fully invested portfolio during a rising market, every cut is a bet against the market.
Without real timing skill, that bet loses.

## Caveats

- **The Llama result is a preview.** The OpenRouter provider doesn't publish its quantization and
  ignores the seed. The official run (full precision on NYU HPC) is still to come. A reversal is
  unlikely, because Qwen agrees.
- **Qwen's 2024 result is flagged:** 2024 may be in its training data. Its 2026 result is clean.
- **Two scored years** of one portfolio is a small sample.
- **The base portfolio uses 95 hindsight-picked names,** so its returns overstate what was
  achievable. This doesn't affect the LLM test, which is judged against that same base.

## Conclusions

1. **As designed, the LLM risk manager does not add value.** This was the pre-registered test,
   and the result stands as reported.
2. **The high returns come from the base portfolio,** and mostly from its stock list (survivorship),
   not from the quant signals or the LLM.
3. **Next versions** need new pre-registrations, testable only on data after 2026-11-10:
   - fewer, stronger actions (veto only, no trims)
   - cuts only after a release, not before
   - whole-book cuts only together with a market-stress signal like the VIX rule
4. **A proposed next direction is emerging-market FX** (not yet decided), where most
   central-bank and government information is not in English. A model that reads Portuguese, Spanish or Thai could have an
   edge there that it lacks on heavily covered US stocks.

Sources: `reports/portfolio/overlay_report.md`, `reports/portfolio/enhanced_index_report.md`,
`docs/overlay_prereg.md`, `docs/portfolio_prereg.md` section 11, `docs/testing_map.md`.
