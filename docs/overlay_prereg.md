# Pre-registration: version C, LLM risk overlay on the enhanced index (V1)

Written 2026-12-06, before any LLM call on a scored period. Kept in its own file so the frozen
hashes of `docs/portfolio_prereg.md` (books F, M, F2) stay unchanged. Common rules: that file's
section 0 (point-in-time, 2025 sealed). The base is that file's section 11, V1, as frozen.

## 1. Design

User decisions 2026-12-06: C sits on **V1** (section 11, frozen `frozen_F2.json`). The LLM only
manages risk: it may cut, veto, trim or call an early rebalance; it never adds a name, enlarges a
weight above V1's target, shorts, or levers. C is judged on **Sharpe and max drawdown against
V1, not on return** (any cut costs return in a strong year such as 2024). The universe stays the
95 names; survivorship affects V1 and C equally, so C vs V1 is a fair comparison (stated).
The goal line in section 0 of `docs/portfolio_prereg.md` predates this; for C the goal is
this paragraph.

**Base.** V1 exactly as frozen, same code, same costs. Two scored periods: **2024**
(2024-01-02 to 2024-12-31, V1 restarted holding its target on 2024-01-02) and **2026**
(2026-01-02 to the last bar, 2026-11-10). Both are after Llama 3.1's training cutoff (December
2023). Nothing from 2025 is read: no 2025 filing, news item or Fed document enters any prompt.

**Models (two, run separately; each is its own version C):**
- **Primary: Llama 3.1 70B Instruct** (cutoff December 2023; clean for 2024 and 2026).
- **Second: Qwen2.5 72B Instruct.** Its training data likely reaches into 2024, so its 2024
  result is flagged "possibly seen"; its 2026 result is clean.
- Temperature 0, fixed seed where the server allows, max output 600 tokens. One call per
  decision, no retries on content (a transport error is retried; a malformed answer = no action,
  counted).
- **Compute:** the OpenRouter run (provider and quantization pinned and logged) is the primary
  result. The NYU HPC run (vLLM, logged weights hash and dtype) reproduces it from the same
  frozen inputs; the decision agreement rate is reported. Disagreements are reported, never
  resolved by picking one.

**Decision times and inputs (point-in-time; every item timestamped before the decision).**
A decision at the close of day t sees only items timestamped before 16:00 ET on day t; its action
trades at the close of day t+1 (same lag as the drift rule).

1. *Filing trigger (single name):* any 8-K of a held name with item 4.02 (non-reliance), 2.06
   (impairment), 4.01 (auditor change), or 2.05 (exit or restructuring costs); also any 10-K or
   10-Q whose text contains "substantial doubt" with "going concern". Inputs: the filing's item
   list and text (first 12,000 characters), the name's last earnings release (EX-99.1, first
   8,000 characters), and its news headlines and summaries from the prior 5 trading days (at most
   20, newest first).
2. *Pre-earnings check (single name):* the close before each earnings release (8-K item 2.02).
   The release date is taken from the actual filing; companies announce it weeks ahead, so this
   is treated as known (stated). Inputs: the previous release, the previous quarter's guidance
   language within it, news from the prior 10 trading days (at most 20 items), and the name's
   20-day return and volatility.
3. *Weekly gross check (whole book):* each Friday close (or the last trading day of the week).
   Inputs: the latest FOMC statement and minutes, Fed speeches released in the prior 7 days
   (first 3,000 characters each, at most 5), the macro dashboard's point-in-time regime output as
   of that day, VIX level and its 4-week change, and the book's drawdown from its peak.

**Allowed actions (the only ones; the JSON answer must name one and cite the evidence used):**
- Single-name triggers: `hold`, `trim` (weight to 50% of V1's target), `veto` (weight to 0).
  The cut lasts 20 trading days or until the next trigger for that name, whichever comes first,
  then the name returns to V1's target. Freed weight goes to cash, never to other names.
- Weekly check: gross exposure of 100%, 85%, 70% or 50% of V1's target (the rest in cash; floor
  50%); `rebalance` = trade now to V1's target times the current gross level. A gross level
  holds until the next weekly check.
- Single-name and gross cuts combine by multiplication.

**Controls (run on the same dates and costs):**
- **C0, rules only (no LLM):** veto for 20 days on any item 4.02, 4.01 or going-concern filing;
  trim on 2.06 and 2.05; gross = 70% when the regime output is its worst state or VIX is above
  its 2017-2019 80th percentile, else 100%. It shows what the LLM adds over simple rules.
- **Placebo:** the LLM's own count of trims, vetoes and gross cuts, placed at random dates and
  names (1,000 draws). It shows whether the timing mattered or just being lighter did.

**Costs:** 10 bp per unit traded, 20 bp stress, on every trade including cuts and restores.

**Pass (per model; Llama is the primary result):** in **both** 2024 and 2026, C's Sharpe (excess
of cash) >= V1's and C's max drawdown is smaller than V1's, at 10 bp, and still on both at 20 bp.
Also reported: return given up, beating C0, the placebo percentile, block-bootstrap p-value of
the Sharpe difference (21-day blocks), number of actions by type, and every action with its
cited evidence on the dashboard. Power is low (two periods, few events); a pass is supportive,
not proof (stated).

**Prompt development without peeking:** prompts and the JSON schema are written and checked only
on 2023 inputs (format and parsing, no return is computed; 2023 is inside Llama's training data,
so it is never scored). The prompt files `docs/prompts/overlay_*.md` are part of the freeze.

**Deflated Sharpe trials:** Llama C, Qwen C, C0 (3), added to the count in section 11 of `docs/portfolio_prereg.md`.

**Freeze:** this file, sections 0 and 11 of `docs/portfolio_prereg.md`, the `overlay` config block, the prompt files and the overlay
code are hashed to `reports/portfolio/frozen_C.json` before the first scored call. Scoring
refuses to run if any hash changes. A change after the freeze is a new pre-registration.

## 2. Changes made while building, 2026-12-07 (before the freeze and before any scored call)

These replace the matching text in section 1. No return of 2024 or 2026 had been computed for C.

- **Post-earnings check added** (it carries the "guidance cut" veto of the user's design): at the
  first close after each earnings release, the LLM reads the release (first 8,000 characters),
  the previous release if filed within 120 days, news of the prior 10 trading days and the
  20-day return and volatility, and answers `hold`, `trim` or `veto`. Prompt
  `docs/prompts/overlay_post_earnings.md`.
- **Going-concern trigger on 10-K/10-Q dropped:** the project holds no 10-K/10-Q text, and for
  these 95 large caps such a filing is near-impossible. Going-concern language is still named in
  the filing and post-earnings prompts. C0's veto list is items 4.02 and 4.01.
- **Weekly inputs are fixed in advance:** the prompt shows the drawdown (from its 1-year peak) and
  20-day return of **V1 fully invested**, not of C itself, and each weekly answer stands on its
  own (no "current level" input). So every prompt can be built and hashed before any call, and
  the HPC replays the same prompts. Statements and minutes are shown only if released in the prior
  60 days; with 2025 sealed, the first weeks of 2026 show no FOMC document (stated).
- **Regime:** the macro dashboard's quadrant is "Reflation" in every week of 2023, 2024 and 2026
  (growth and inflation scores both positive throughout). C0's "worst state" (Stagflation)
  therefore never fires, so **C0's gross rule is VIX alone** in practice. The LLM sees the
  growth and inflation scores, core PCE and breakevens, which do vary. The regime and VIX use
  macro releases and index levels dated 2025 inside their look-back windows; these are not 2025
  returns (rule 2), stated.
- **News:** Alpaca/Benzinga headlines tagged with the name and at most 3 names in total (wider
  tags are market wraps). Headlines only (summaries are mostly empty).
- **Timing:** an item stamped before 16:00 ET on a trading day is acted on at that close, else at
  the next trading day's close. The pre-earnings decision is the last close before the release
  (the same day's close for a release after 16:00).
- **Same-day decisions for one name** (for example an 8-K with items 2.02 and 2.05) take the
  deepest cut. A later `hold` for a name ends its cut.
- **Answer format:** one JSON object; a single ``` fence around it is accepted. Anything else is
  no action, counted (rule 6: no partial-JSON salvage).
- **Data window:** inputs come from `overlay_filings` (EDGAR, fetched 2026-12-07),
  `news_stories`, and `data/reference/macro_overlay/` (exported from the macro dashboard
  2026-12-07 by `scripts/export_macro_overlay.py`). Nothing dated 2025 is read into any prompt.
- **Freeze contents:** also the built prompt files `reports/portfolio/overlay/inputs/
  inputs_y2024.jsonl` and `inputs_y2026.jsonl`; the code `src/tc/portfolio/overlay.py`; and
  `config/overlay.yaml` (the `overlay` config). Frozen file: `reports/portfolio/frozen_C.json`.
- **Primary model pin:** the OpenRouter provider and quantization are chosen before the freeze
  (the 2023 format pilot shows which providers serve both models at full or 8-bit precision)
  and written in `config/overlay.yaml`.
- **Earnings release = any item 2.02 8-K** (it includes some interim results, e.g. Tesla's
  quarterly delivery figures). Filing and release text is cleaned before cutting: unbroken strings
  over 60 characters (inline-XBRL tags, URLs) are removed.
- **Look-backs across the seal:** 20-day stock returns and volatility, VIX 4 weeks back and V1's
  drawdown in early 2026 are computed on the series with 2025 removed, so they join late 2024 to
  early 2026 (as in V1 itself); a missing value is shown as "n/a".
- **Which run is the result (user go-ahead 2026-12-07):** OpenRouter serves Llama 3.1 70B only
  through Amazon Bedrock, which publishes no quantization and ignores the seed. So the **official
  Llama result is the NYU HPC run** (vLLM, bf16, pinned Hugging Face commit); the Bedrock run is
  a preview, and its agreement with the HPC run is reported. **Qwen's official result is the
  OpenRouter run** pinned to DeepInfra fp8 with a seed; the HPC run reproduces it. Pins are in
  `config/overlay.yaml` (`primary`, `route_provider`, `require_parameters`).
