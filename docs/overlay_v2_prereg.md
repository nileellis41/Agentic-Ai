# Pre-registration (DRAFT): overlay v2, more models, new rules, freed weight to a trend sleeve

Drafted 2026-12-07, after the v1 overlay results (`reports/portfolio/overlay_report.md`).
**Not frozen:** the user reviews it first. It never edits `docs/overlay_prereg.md` (v1 stays
frozen in `frozen_C.json`). Common rules: section 0 of `docs/portfolio_prereg.md`
(point-in-time; 2025 sealed; fit by method, not by search).

User decisions 2026-12-07:
- More equity testing on NYU HPC before the FX book.
- **Different models** and **different rules** (the model and rule lists proposed 2026-12-07,
  approved).
- **Freed weight no longer sits in cash:** it goes to an alternative asset that is trending
  (Bitcoin, gold, WTI or others), chosen with the VIX, an equity index's trend and price
  movement.
- Meta approved Llama access on Hugging Face.

## 0. Status of this test: exploratory on 2024 and 2026, confirmatory only going forward

Every rule below was designed **after** seeing the v1 results on 2024 and 2026. So:
- **Phase 1, exploratory (2024 and 2026):** all model × rule pairs are scored and reported, with
  the trial count in the deflated Sharpe. No pair can "pass" on these years. Phase 1 only picks
  what goes into phase 2.
- **Phase 2, confirmatory (from 2026-11-11 on):** at most **two** model × rule pairs, chosen by
  the stated rule in section 6, are frozen and paper-traded forward. Only phase 2 can pass.

## 1. Base and scoring (unchanged from v1)

- Base: V1, the enhanced index, exactly as frozen (`frozen_F2.json`). Same costs: 10 bp, stress
  20 bp.
- Periods: 2024 and 2026 (to the last bar). 2025 is never read.
- Judged on Sharpe (excess of cash) and max drawdown against V1, plus return given up, turnover,
  placebo percentile and bootstrap p-value (21-day blocks).
- Inputs: the frozen v1 prompts (`reports/portfolio/overlay/inputs/`) for every rule that only
  changes how decisions are applied. New prompts only for R1 and R4.

## 2. Models (open-weight, served by vLLM on NYU Torch, bf16, pinned Hugging Face commit)

Each model's training cutoff is checked on its official model card and written into
`config/overlay_v2.yaml` **before** any call. A model is scored only on years after its cutoff.

| Model | Expected cutoff (to verify) | Scored on | Why |
|---|---|---|---|
| Llama 3.1 70B Instruct | Dec 2023 | 2024, 2026 | v1's primary model; official run |
| Qwen2.5 72B Instruct | not stated | 2026 (2024 flagged) | v1's second model |
| Llama 3.1 8B Instruct | Dec 2023 | 2024, 2026 | does model size matter? |
| Llama 3.3 70B Instruct | Dec 2023 | 2024, 2026 | same cutoff, better training |
| gpt-oss-120b | mid 2024 | 2026 | a reasoning model |
| Llama 4 Scout | Aug 2024 | 2026 | newer architecture (mixture of experts) |

- Temperature 0, fixed seed, max output 600 tokens (more for gpt-oss, which reasons first).
- **Seeds:** 5 seeds per model on the same prompts. The reported result is the median seed, with
  the range across seeds.
- **Confidence:** vLLM returns the log-probability of the action token. It is logged on every call
  and used only by R6.

## 3. Rules (each applied to every model's decisions)

| Rule | What changes from v1 | New calls? |
|---|---|---|
| **R0, v1 as frozen** | nothing (reference) | no |
| **R1, veto only** | the LLM may only block a name at V1's monthly rebalance; no trims, no gross cuts | yes, new prompt |
| **R2, after releases only** | pre-earnings decisions are ignored | no |
| **R3, stress-gated gross cuts** | a weekly gross cut applies only in weeks when C0's VIX rule also fires | no |
| **R4, LLM checks the VIX rule** | C0's VIX rule proposes the gross cut; the LLM confirms or cancels it | yes, new prompt |
| **R6, confidence threshold** | an action applies only if its action-token probability is in the model's top third of action probabilities on 2023 inputs (threshold set on 2023, never on scored years) | no |

R5 from the 2026-12-07 list (cut to SPY) becomes one state of the sleeve in section 4.

## 4. Where freed weight goes: the trend sleeve (S)

Every rule is scored twice: freed weight to **cash** (as in v1) and to the **sleeve S**.

**Candidates:** gold (GLD), Bitcoin (BTC-USD), WTI crude (USO), Treasuries 7-10y (IEF), the US
dollar (UUP), managed futures (DBMF), and SPY.

**Event-driven, not on a calendar (user correction 2026-12-07).** Weight moves out of equities
only when the signals alert, and moves back when the alert clears. There is no weekly
reallocation.

- **Alert to leave equities (checked daily at the close, traded at the next close):** VIX above
  C0's line and SPY below its 200-day average, or a single-name cut by the overlay. The exact
  alert rules are the user's to set before the freeze. This draft does not invent thresholds.
- **Where the weight goes when an alert fires:** the candidates that are trending at that moment
  (price above its 200-day average and a positive 12-month return). When VIX is above the line,
  Bitcoin, WTI and SPY are excluded (they fell with stocks in crashes: diversifier report). Freed
  weight from a single-name cut goes to SPY when SPY is trending and VIX is calm (the stock call
  stays a stock call).
- **Return to equities:** when the alert clears.
- **To set with the user:** alert thresholds, how the weight is split among trending candidates,
  and any Bitcoin cap. If nothing is trending: cash.

**Data:**
- Bitcoin: daily close at 16:00 ET (the market trades 24/7), from a free public source verified
  before the freeze, history from 2016 so the 200-day and 12-month windows are full.
- ETFs: Alpaca, `data/parquet/etf_bars/` (from 2016). VIX: FRED VIXCLS.
- 2025 is dropped. Look-backs across the seal join late 2024 to early 2026, as in V1 (stated).

**Controls for the sleeve (so the LLM gets no credit for the sleeve itself):**
- The **placebo** uses the same sleeve: random cuts, same count, freed weight to S. The LLM is
  then judged on timing alone.
- **S-only:** V1 plus the same total time-weighted amount moved to S evenly across the year, with
  no LLM. It shows what the sleeve adds by itself.
- **C0 + S:** the rules-only control with freed weight to S.

## 5. Other active-management strategies (reported as controls, no LLM, all fixed rules)

| Strategy | Rule |
|---|---|
| **Volatility targeting** | scale V1 to its 2017-2019 average volatility using 20-day realized volatility; cap 100% invested |
| **Index trend filter** | hold V1; move to S when SPY falls below its 200-day average, back when it recovers |
| **Dual momentum** | switch between V1 and S when their 12-month returns cross (absolute momentum: cash if both are negative) |

These answer the question "is active risk management worth it without the LLM?" Each is one
trial in the deflated Sharpe.

## 6. Moving to phase 2 (confirmatory)

- Chosen by a stated rule, not by eye: the two model × rule × destination combinations with the
  highest **median-seed Sharpe gain over V1 averaged over 2024 and 2026**, among those whose
  max drawdown is no worse than V1's in either year and whose placebo percentile is above 50 in
  both years. If none qualifies, phase 2 does not start and that is the finding.
- Phase 2 pass: the v1 pass (Sharpe >= V1 and smaller max drawdown, also at 20 bp) on the forward
  period, assessed at 6 and 12 months. The forward period is stated as short: it needs a
  12-month record before any claim.

## 7. Trials and freeze

- **Trials:** 6 models × 6 rules × 2 destinations = 72, plus controls (C0 + S, S-only, 4
  strategies). The deflated Sharpe uses the full count. This is why phase 1 can only explore.
- **Freeze:** this file, `config/overlay_v2.yaml`, the new prompts (R1, R4), the sleeve code, the
  Bitcoin and ETF data hashes and the model cutoffs go to `reports/portfolio/frozen_C2.json`
  before the first scored call on HPC.

## 8. Open before freezing

1. The GPU check output from the Torch login node (sizes the jobs: 70B needs 2×H200 or 4×80 GB).
2. Each model's cutoff confirmed from its model card.
3. The Bitcoin data source.
4. User review of sections 3-6.
