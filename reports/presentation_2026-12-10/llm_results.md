# LLM results so far (2026-12-10, preliminary)

## 1. Equities: does the LLM's reading of 10-K/10-Q changes predict returns?

Llama 3.3 70B on Torch, **preliminary snapshot**: 2,723 of 3,920 events recorded (the run is
still going). Events run in ticker order, so this covers roughly the first two thirds of tickers
alphabetically, not a random sample. Frozen before scoring (`reports/v2_nodes/frozen_v2.json`,
amendment 1). Only 2024 and 2026 count (training cutoff Dec 2023; 2025 sealed): 10 monthly
cross-sections. **No verdict** (partial run; the primary models Llama 3.1 70B and Qwen are
still running).

| | value |
|---|---|
| Filings the model read | 2,088 (491 more skipped as over the token limit) |
| Valid answers (loose rules / strict) | 76% / 51% |
| Replies cut off | 0.6% |
| Valid answers with an outcome, all years | 1,496 |

Signed IC with the 60-day return vs SPY (sign declared before scoring), 2024 + 2026:

| feature | months | mean IC | t-stat | hit rate |
|---|---|---|---|---|
| impairment or restructuring | 10 | +0.115 | 1.13 | 50% |
| customer concentration change | 4 | +0.115 | 1.59 | 75% |
| new risk factor | 10 | +0.074 | 0.77 | 60% |
| guidance change | 10 | +0.062 | 0.91 | 80% |
| tone change | 10 | +0.035 | 0.39 | 50% |
| going concern | 0 | (never flagged) | | |
| *TF-IDF control: MD&A change* | 10 | -0.084 | -1.39 | 50% |

**Reading:** every LLM feature points the way we predicted, and the non-LLM control does not;
but none is statistically significant on 10 months, and all fail the pre-registered pass rule
(IC > 0 with t > 2 in each post-cutoff year, plus incremental IC). Encouraging direction, not
evidence yet. Full report: `reports/v2_report_llama33_snapshot/index.md`.

## 2. Version C: can the LLM manage the bond, FX and HY sleeves by overriding the rules?

Llama 3.3 70B via OpenRouter. Each month (HY weekly) it reads the latest FOMC statement, the
rule's proposed positions with their momentum and carry, and two years of trailing returns, then
picks a stance for the whole sleeve (follow the rule / long / half / flat / short) with quoted
evidence. 2020-2023 are inside the model's training data (it knows how 2022 ended), so they are
shown but labelled **contaminated**; 2024 and 2026 are the evidence.

Annual return, after costs: A = hold the asset, B = rules, C = LLM override.

| sleeve | period | A hold | B rules | C LLM |
|---|---|---|---|---|
| US rates | 2020-23 (contaminated) | -2.6% | +1.0% | +1.2% |
| | **2024** | -3.2% | +3.3% | +3.2% |
| | **2026** | -4.0% | -0.2% | -1.0% |
| Intl bonds | 2020-23 (contaminated) | -3.9% | +1.5% | +1.1% |
| | **2024** | -0.9% | +0.6% | +0.5% |
| | **2026** | -9.3% | -0.6% | **+0.6%** |
| FX | 2020-23 (contaminated) | -2.5% | -0.9% | -2.2% |
| | **2024** | -7.6% | -3.5% | -3.4% |
| | **2026** | -8.4% | 0.0% | -0.5% |
| HY | 2020-23 (contaminated) | +1.0% | +0.6% | -0.5% |
| | **2024** | +4.1% | -3.4% | -3.4% |
| | **2026** | -3.5% | -4.1% | -4.1% |

What the LLM chose: mostly defensive. US rates short or flat in 36 of 69 months, intl bonds short
or flat in 45 of 66, FX flat in 31 of 69, HY out of HY (all Treasuries) in 177 of 309 weeks.
Invalid answers (kept the rule): 2-9%.

**Reading:** the LLM behaves like a cautious manager (cuts duration, steps out of risk), but it
does not beat the rules: about the same in 2024, better only in intl bonds 2026, worse in US
rates 2026. Even in the contaminated years, where it could lean on memory, it did not add much.
Both the rules and the LLM beat holding bonds and FX; neither makes HY work.

## What this means for the talk

- The pipeline works end to end with real models: pre-registered rules, freeze before scoring,
  cutoff-aware years, strict vs loose validity, sealed 2025.
- First LLM signal on filings: right direction, too little data yet (10 months, partial run).
- LLM as portfolio manager for bonds/FX/HY: plausible, defensive behaviour, no edge over the
  rules so far.
- Next: complete the six Torch runs (Llama 3.3 70B finishes today; Llama 3.1 70B and Qwen need
  one resubmit), hide dates in the version C prompts to test memory vs logic, and score version
  C on Torch with all models.
