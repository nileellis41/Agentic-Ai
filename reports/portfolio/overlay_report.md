# LLM risk overlay on the enhanced index (version C): first results (2026-12-07)

Design: `docs/overlay_prereg.md`, frozen before any scored call (`reports/portfolio/frozen_C.json`).
Runs: `reports/portfolio/overlay/runs/C_{model}_{period}_openrouter.json`. Every decision, with
the model's quoted evidence and reason, is in `reports/portfolio/overlay/decisions/`.

**Which runs count:**
- **Llama 3.1 70B:** the Amazon Bedrock run on OpenRouter is a **preview**. Bedrock doesn't
  publish its quantization and ignores the seed. The official Llama result is the NYU HPC run,
  still to come.
- **Qwen2.5 72B:** the OpenRouter run (DeepInfra, 8-bit, seeded) is official. Its 2024 result is
  flagged, because 2024 may be in its training data.

## Headline

**The LLM overlay did not pass. In both years and with both models, it lowered Sharpe and barely
changed the worst drop.** A simple VIX rule (the rules-only control C0) did better than the LLM in
2026.

| | Return | Sharpe | Max drop | Share invested | Pass |
|---|---|---|---|---|---|
| **2024** | | | | | |
| V1 (base) | 38.4% | 1.80 | -11.5% | 100% | |
| V1 + Llama (preview) | 36.0% | 1.72 | -11.2% | 97.7% | no |
| V1 + Qwen (flagged) | 35.5% | 1.70 | -11.3% | 97.7% | no |
| V1 + rules only (C0) | 30.1% | 1.49 | -11.4% | 94.1% | (control) |
| **2026 (to 11-10)** | | | | | |
| V1 (base) | 10.0% | 0.46 | -10.6% | 100% | |
| V1 + Llama (preview) | 7.4% | 0.30 | -10.6% | 97.2% | no |
| V1 + Qwen (official) | 9.0% | 0.41 | -9.9% | 96.5% | no |
| V1 + rules only (C0) | 9.1% | 0.47 | **-7.4%** | 84.9% | (control) |

- **The pass needed both:** Sharpe at least V1's and a smaller worst drop, in both years, also at
  double costs. Neither model met the Sharpe half in either year.
- **Against the placebo** (the same number of cuts at random dates and names, 1,000 draws), the
  LLMs' Sharpe ranked at the 10th-47th percentile. Their timing was no better than chance, and for
  Llama in 2026 it was worse.
- **The bootstrap p-value** that the overlay's Sharpe is not above V1's was 0.71-1.00: no evidence
  of improvement.
- **Return given up:** 1.0-2.9 points a year. Turnover rose from 0.8-1.7x a year to 4-6x, from
  cutting and restoring.

## Where it went wrong

| Decision type (Sharpe change vs V1 if only that type is applied) | Llama 2024 | Llama 2026 | Qwen 2024 | Qwen 2026 |
|---|---|---|---|---|
| After bad filings (5-10 a year) | +0.01 | -0.01 | +0.01 | -0.01 |
| Before earnings | **-0.10** | -0.03 | -0.08 | +0.01 |
| After earnings | -0.02 | -0.05 | -0.02 | -0.05 |
| Weekly whole-book check | -0.06 | **-0.10** | -0.06 | 0.00 |

- **The models trim often:** 12-19% of earnings decisions (about 120-155 trims a year). The cut
  names' next 20 days:
  - **2024:** they *beat* the other names by 0.6-0.9 points, and half underperformed (a coin
    flip).
  - **2026:** they lagged by 0.8-1.2 points, so the stock calls were mildly right. But a cut moves
    money to cash, and in a rising market cash still lagged the names that were cut.
- **Weekly cuts to 85%** (2-4 a year) happened ahead of rises.
- **Filing triggers were neutral.** They are rare, and none was a real blow-up.
- **C0's VIX rule** cut the 2026 worst drop from -10.6% to -7.4% at the same Sharpe, so it would
  have passed 2026 on its own. But it cost 0.31 of Sharpe in 2024, so it fails the bar too.

## What it means

1. **As frozen, the LLM risk manager does not add value on this book.** It cuts too often and
   with no timing skill, and in a fully invested index any cut is a bet against the market. This
   is the pre-registered outcome and stays reported as it is.
2. **This is a preview for Llama.** The HPC run (full precision, exact weights) is the official
   result. It may differ in detail, but a reversal is unlikely, given Bedrock and Qwen agree.
3. **Ideas for a next version** (a new pre-registration, never edits to this one):
   - fewer, stronger actions: veto only, no trims
   - single-name cuts only after a release, not before
   - a gross cut only together with a market-stress signal like C0's
   
   These come from looking at 2024 and 2026, so a new version could only be tested cleanly on
   data after 2026-11-10.
4. **Tokens:** about 11.7M input and 0.4M output in total; cost about $6.
