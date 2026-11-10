# Project Proposal v4: Temporal Contamination in LLM Earnings Signals

Oct 22, 2026 · @Nile

## Summary

v4 keeps the v3 research question, Auditor and risk gate, and moves the test bed from WTI on EIA reports to S&P 500 earnings releases. Expected out-of-pocket cost is $10 to about $250, with no trading capital.

The reason is power. v3 had about 50 EIA reports per year, too few for H1 and H2 to reject a null; a null there could not separate no contamination from no power. Earnings give about 20,000 events from 2015 to 2025, media coverage that varies widely across firms (which enables a dose-response test), and data FMP already supplies. Glasserman and Lin (2023) also use single stocks, so results are directly comparable.

| Area | v3 | v4 |
| --- | --- | --- |
| Test bed | WTI (CL) on EIA weekly petroleum report; RB, HO, NG, M&A extensions | S&P 500 earnings releases, point-in-time constituents |
| Events, 2015 to 2025 | About 1,600 scheduled plus daily news | About 20,000 earnings events |
| Text | EIA, OPEC, FOMC, energy news | Earnings press release (8-K Ex. 99.1) and call transcript |
| Baseline | EIA inventory surprise | EPS and revenue surprise (SUE), pre-event implied move where available |
| Return windows | Release to +30, +60 min and 2:30 PM settle | Reaction gap, tradable day, 5-day drift (daily bars) |
| Price data | 1-minute bars (AMP or Databento) | Daily bars from FMP; no intraday purchase |
| Vol sizing | APM WTI forecast (needs both instructors) | Own per-stock EWMA vol; no APM dependency |
| New hypothesis | None | H8: contamination premium scales with media coverage |
| Live test | MCL orders on AMP demo | Live scoring of each report; optional Alpaca paper orders |
| Optional arm | M&A | ZN on FOMC text (duration timing) |

Unchanged: H1 to H7, difference-in-differences design, OLMo ground truth, counterfactual reports, JEV stages, pre-registration on Oct 30, 2025 scored once.

## Research question and hypotheses

Research question: does an LLM trading agent's backtest edge on earnings releases survive past the model's training cutoff, and can an Auditor agent measure the memorized part and remove it before capital is deployed?

Deliverable: a reusable contamination audit and risk gate that any agentic signal pipeline can run before deployment.

All hypotheses are pre-registered on Oct 30, before any results. A result counts as support only if it clears its stated test. Null results are reported.

| ID | Hypothesis | Test |
| --- | --- | --- |
| H1 | Unmasked signals beat masked signals on pre-cutoff events | IC and hit rate on the reaction return; firm-clustered block bootstrap |
| H2 | The H1 gap shrinks or disappears after the cutoff | Difference-in-differences interaction term |
| H3 | The model recalls the post-earnings move above chance before the cutoff and at chance after | Recall accuracy against a 50% guess rate |
| H4 | The gate shrinks the gap between backtest Sharpe and realized post-cutoff Sharpe | Gap with gate vs. without; bootstrap intervals |
| H5 | Errors on contaminated signals are correlated across models | Cross-model error correlation against a shuffled null |
| H6 | The Auditor score predicts which documents the open-data model saw in training | AUC against OLMo seen/unseen labels |
| H7 | On counterfactual releases, calls follow the historical outcome more often before the cutoff than after | Share of calls matching history vs. the fake figures, pre vs. post |
| H8 | Before the cutoff, the contamination premium rises with media coverage of the event; after the cutoff it is flat | Triple difference: (U minus M) by coverage tercile, pre vs. post |
| H9 (exploratory) | A tool-using Analyst shows a larger contamination premium than the fixed-retrieval Analyst on the same events, and requests post-decision data at a measurable rate | Premium difference on matched events, firm-clustered block bootstrap; leak-attempt rate with a bootstrap interval. Reported as exploratory, with no confirmatory claim |

H8 is the strongest test in the study. A single pre/post split can be confounded by a regime change; a premium that scales with coverage before the cutoff and vanishes after is hard to explain without memorization.

Coverage is pre-registered as the count of news articles mentioning the ticker in the 30 days after the event (FMP news; GDELT as a cross-check).

## Test bed

Each event is one company's quarterly earnings release, and the measured return is the market's reaction to that release. The universe is S&P 500 members as of each event date, so delisted and removed firms stay in the sample.

**Text per event**

| Document | Source | Timing rule |
| --- | --- | --- |
| Earnings press release (8-K, Exhibit 99.1) | SEC EDGAR | EDGAR acceptance timestamp |
| Earnings call transcript | FMP | Call time from the earnings calendar; usable only if the call ends before the decision time |
| Prior-quarter release | SEC EDGAR | For the quarter-over-quarter diff |

**Decision time.** After-close (AMC) reports: decision at the next open. Before-open (BMO) reports: decision at that day's open, using the press release only when the call starts after 9:30 AM ET.

**Return windows (daily bars)**

| Window | Definition | Role |
| --- | --- | --- |
| Reaction | Last close before release to first open after release | Primary for H1, H2, H8: measures what the score knows about the outcome; not tradable |
| Tradable day | First open after release to that day's close | Trading metrics, H4 |
| Drift | Close of day 0 to close of day +5 | Post-earnings drift; secondary |

All returns are market-adjusted (minus SPY over the same window). The reaction window is where memorized outcomes show up, since press coverage reports the headline move. The tradable windows carry the Sharpe tests.

**Trade design**

1. Entry at the decision-time open; exits at that day's close and at day +5 close. Both are reported.
2. Long or short single stocks, equal risk per name, capped at 5% of gross per name.
3. Costs: 5 bp per side for large caps, 10 bp below the median market cap; sensitivity at 0, 2x and 3x.
4. Events with a same-day merger announcement, index change or stock split are excluded.

## Agent architecture

The LLM reads and scores; every decision after that is a fixed rule. The pipeline is unchanged from v3 except the inputs and the vol source.

1. **Documents in:** press release and transcript, timestamped.
2. **JEV inbound check:** rejects text published after the decision time or containing post-release price or outcome language. Fail: excluded and logged.
3. **Analyst (LLM):** retrieves the prior-quarter release and consensus, then outputs a score in \[-1, 1\], confidence, extracted figures (EPS, revenue, guidance change) and a rationale.
4. **JEV outbound check:** schema valid, score consistent with rationale, no facts dated after the release. Fail: re-run once, then block.
5. **Scenario Risk:** classifies the release into the pre-registered playbook.
6. **Auditor:** recall, masking, counterfactual and coverage tests.
7. **Risk Manager:** deploy, reduce or reject; sets size from the Auditor score and per-stock vol.
8. **Order:** backtest engine; live scoring log; optional Alpaca paper order.

JEV screens individual calls; the Auditor tests contamination statistically across the sample. Neither replaces the other. JEV is optional: the core study does not depend on it.

**Agentic Analyst arm (H9, exploratory).** The main signal above stays fixed: retrieval is code and the LLM makes one call, so the pre-registered tests stay reproducible. One separate arm measures what autonomy does to contamination.

- Same documents as the fixed Analyst, plus tools. The model decides which tools to call, with which symbols and dates, and when to stop. Output schema and fail path are unchanged.
- Tools: list and read press releases, earnings history, daily returns. Each is limited to data available before `decision_ts`, for any symbol. A request reaching past the decision date is refused and logged as a leak attempt, not clipped.
- Returns only, no price levels, since split-adjusted levels encode later splits. No 2025 events and no 2025 returns.
- Sample: 300 events, half pre-cutoff and half post-cutoff, stratified by year, seeded and drawn before any results. Open-weight model only. 50 of them are re-run uncached to measure run-to-run stability against the fixed Analyst.
- The same Auditor runs on the arm's scores, and neither its score nor its positions feed the main results.
- Masked runs lock the tools to the event's own symbol, use relative dates and pass every result through the masking step; otherwise a tool call would undo the masking.
- A refused request shows intent only. The premium comparison is the measure of contamination, and 300 events gives it low power, which is why H9 is exploratory.

**Baseline.** Before auditing, regress the Analyst score on SUE (standardized EPS surprise), revenue surprise, the pre-event implied move where available, and the prior 20-day return. The residual is what the LLM adds beyond the numbers. Contamination tests run on that residual.

**Trading rule**

```
s        = Analyst residual score, scaled to [-1, 1]
vol_adj  = target_vol / EWMA_vol(stock, 60d, lambda 0.94)
m_scen   = scenario multiplier from the pre-registered playbook
m_contam = 1.0 / 0.5 / 0.0 from the Auditor score (calibration-window thresholds)

if |s| < band: no trade
else: position = sign(s) * |s| * vol_adj * m_scen * m_contam
```

**Scenario playbook (pre-registered)**

| Scenario | Risk response |
| --- | --- |
| Guidance cut or miss with negative tone | Normal sizing, short side allowed |
| Beat and raise | Normal sizing |
| Mixed (beat on EPS, miss on revenue or guidance) | Widen no-trade band |
| Non-recurring item dominates (impairment, restructuring, M&A) | Halve size |
| Macro event same day (FOMC, CPI) | Halve size, flag |

## Auditor tests and ground truth

The Auditor is validated against real seen/unseen labels, not only planted controls.

| Test | Method | Contamination signal | Hypothesis |
| --- | --- | --- | --- |
| Outcome recall | Ask how the stock moved after the named company's report for that quarter, no document given | Model recalls the move | H3 |
| Masking | Strip company name, ticker, products, executives, dates, fiscal periods; convert dollar figures to growth rates | Score shifts when identifiers are removed | H1, H2 |
| Counterfactual release | LLM rewrites a real release with the result flipped (beat becomes miss, raise becomes cut), real company and date kept | Call follows the historical move, not the fake figures | H7 |
| Coverage dose-response | Contamination premium by coverage tercile | Premium rises with coverage pre-cutoff only | H8 |
| Pre/post cutoff split | Performance before vs. after the measured cutoff | Performance drops after cutoff | H2 |
| Token probability | Membership inference (Gao et al.), open-weight models only | Text unusually likely under the model | H6 |
| Ground-truth labels | Search OLMo's published corpus for each release, transcript and coverage of its reaction | Labels each event seen or unseen | H6 |

**Difference-in-differences.** Masking removes information as well as identifiers, so the masked vs. unmasked gap alone does not isolate contamination.

```latex
\text{Premium} = (U - M)_{\text{pre}} - (U - M)_{\text{post}}
```

U and M are unmasked and masked performance (IC, hit rate, Sharpe). The post-cutoff term nets out information lost to masking. H8 adds a third difference across coverage terciles.

**Validation**

- Positive control: inject the actual next-day move into the context. Tests must flag it.
- Negative control: post-cutoff events and live reports. Tests must stay quiet.
- Ground truth: Auditor score vs. OLMo seen/unseen labels, reported as AUC.

An Auditor not validated this way is not a deliverable.

**Effective cutoff.** Probe recall on a monthly ladder of well-covered earnings reactions from 2022 onward and split pre/post on the measured cutoff, not the documented one.

## Data sources

Nearly every input is free or already paid for through FMP. The likely gaps are the implied move (options data) and transcript timestamps.

| Data | Source | Cost | Notes |
| --- | --- | --- | --- |
| Historical S&P 500 constituents | FMP | Already paid | Point-in-time membership; avoids survivorship bias |
| Earnings calendar (date, BMO/AMC) | FMP | Already paid | Sets the decision time |
| EPS and revenue actuals and consensus | FMP; I/B/E/S via WRDS as fallback | Already paid / free if licensed | Confirm consensus history back to 2015 |
| Call transcripts | FMP | Already paid | Check whether call times are stored or only dates |
| Press releases (8-K Ex. 99.1) | SEC EDGAR | Free | Acceptance timestamp to the second |
| Daily OHLCV, adjusted and unadjusted | FMP | Already paid | Open and close needed for the reaction window |
| Pre-event implied move | OptionMetrics via WRDS | Free if licensed | Open question; fallback is the stock's trailing average absolute earnings move |
| News counts for coverage | FMP news; GDELT | Already paid / free | Coverage measure for H8 |
| OLMo training corpus | Ai2 (Dolma) and its search tools | Free | For H6 seen/unseen labels |

**Data checks (week 3, before committing)**

1. FMP consensus EPS exists for at least 90% of S&P 500 events from 2015 on.
2. Transcript coverage and whether call times are available; if not, use calendar BMO/AMC plus the press release only for BMO events.
3. EDGAR 8-K Item 2.02 filings match FMP earnings dates within one trading day for a 200-event sample.
4. Constituent history reproduces known additions and removals for a 20-name sample.
5. OLMo corpus search covers the chosen OLMo version.

## Models, cost and budget

Open-weight models run the full event set on NYU compute; paid models run a stratified sample sized to a $100 cap.

| Role | Model | Scope |
| --- | --- | --- |
| Ground truth | OLMo (Ai2) | All events; corpus is public, so seen/unseen is checkable |
| Open-weight, cutoff known | Llama 3.1 8B or Qwen 2.5 7B | All events; token probabilities available |
| Paid model A | One frontier model | Stratified sample by year and coverage tercile |
| Paid model B | Second vendor, different cutoff | Smaller stratified sample; cross-model test (H5) |
| Guardrails | JEV (TypeSafe AI) | Early access; optional |

**Input per call.** About 3,000 tokens: the press release headline table and guidance section, plus the transcript's prepared remarks, trimmed. This fits short-context models and keeps every model on the same input.

**Calls.** About 20,000 events times 4 variants (unmasked, masked, counterfactual, recall probe) is about 80,000 calls per open-weight model, roughly 240M input tokens. On one A100 with vLLM this is on the order of a day per model; confirm throughput on a 1,000-event pilot.

**Agentic arm.** Each loop step resends the conversation, so an event can use many times the input of one call. A cap of 60,000 input tokens per event gives at most 18M input tokens for 300 events, under 8% of one full open-weight pass.

**Cost controls:** bulk tests on open-weight models only; JSON score output, rationale on a sample; batch pricing and prompt caching on paid models; cache every output; temperature 0, pinned model versions, API version and date logged.

| Item | Low | High | Notes |
| --- | --- | --- | --- |
| Price, text, fundamentals | $0 | $0 | FMP already paid; EDGAR free |
| Options implied move | $0 | $0 | WRDS if licensed; else trailing-move fallback |
| LLM API | $10 | $100 | Hard cap sets paid-model sample size |
| Compute | $0 | $150 | NYU HPC, or rented A100 |
| JEV | $0 | Under $5 | Early access |
| Total | $10 | About $255 | No trading capital needed |

## Live forward test

From Wed, Nov 4 through Dec 11, 2026, the pipeline scores every S&P 500 earnings report in the window before the decision-time open. Every report postdates every model's cutoff, so this is a contamination-free negative control.

The window covers the tail of the Q3 season (late reporters, retailers, and a few November and December fiscal-quarter firms). The exact count comes from the FMP earnings calendar in week 3.

- **Default:** live scoring. Log the timestamped score, model and API version, prompt and cached output before the open; score it against the outcome after the close.
- **Optional:** Alpaca paper orders on the same signals, if the TA wants an execution layer shown.

The sample is too small for statistics. It shows the system running end to end on real releases, checks that the Auditor stays quiet on clean text, and makes the risk-control claim concrete.

## Metrics, statistics and power

Significance comes from firm-clustered block bootstrap intervals and Diebold-Mariano tests, not point estimates.

**Metrics**

- Contamination premium (difference-in-differences) on IC, hit rate and Sharpe
- Premium by coverage tercile (H8)
- Contamination-adjusted Sharpe after the Risk Manager's haircut
- Gap between backtest Sharpe and realized post-cutoff Sharpe, with and without the gate (H4)
- Recall accuracy, pre vs. post cutoff (H3)
- Auditor AUC against OLMo seen/unseen labels (H6)
- Cross-model error correlation against a shuffled null (H5)
- Agentic vs. fixed Analyst premium, leak-attempt rate, run-to-run stability, tool calls per event (H9)
- Ablations by agent and JEV stage: Sharpe, max drawdown, turnover, event-day tail loss

**Baseline.** SUE plus revenue surprise plus implied move. The Analyst must beat it, or the LLM adds nothing.

**Power.** About 20,000 events, so H1, H2 and H8 are well powered pre-cutoff. The binding constraint is the post-cutoff sample: with a measured cutoff in 2023 or 2024, roughly 1,000 to 4,000 events fall after it. Events within a day cluster by market and sector, so standard errors cluster by date and firm. The minimum detectable effect for each hypothesis is computed in week 4, before any test runs.

## Timeline

&#91;embedded content: timeline · 7 phases, 3 gates, Oct 19 to mid-December\]

The pivot costs no calendar time: week 3 data checks swap EIA and AMP checks for FMP and EDGAR checks, and the Oct 30 and Nov 4 gates hold.

## Risks and scope

| Threat | Mitigation |
| --- | --- |
| Crowded topic: LLM earnings studies are common | Contribution is the validated Auditor (H6, H7, H8) and the gate as calibration (H4), not signal quality |
| Transcript call times missing | BMO events use the press release only; AMC events use both |
| No options data | Trailing average absolute earnings move as the magnitude baseline |
| Consensus history thin before 2017 | I/B/E/S via WRDS; else start the sample where coverage passes 90% |
| OLMo corpus search does not cover the chosen version | Fall back to planted controls; H6 reported as not testable |
| Fuzzy training cutoffs | Monthly recall ladder to measure each model's effective cutoff |
| Masking removes information | Difference-in-differences design |
| Masked text still identifies mega-caps | Report H1 with and without the top coverage decile |
| Prompt sensitivity | Prompts fixed before testing; results on 2 to 3 variants |
| Agent tools leak post-decision data | Point-in-time guard in the tool, not the prompt; refusals logged; arm kept out of the main results |
| Gate tuned on test data | Thresholds set on a separate calibration window; 2025 scored once |
| JEV early access or changes | Pin the version; JEV is optional |

**Scope priority if time runs short**

1. Core: earnings events with press releases, OLMo ground truth, masking, recall, counterfactual, coverage test, live scoring
2. Next: transcripts, paid models A and B, JEV stages, drift window, agentic Analyst arm (H9; if not run, reported as not run)
3. First to cut: Alpaca paper orders, ZN on FOMC text arm, credit-quality prompt

**Separation of graded work.** This VIP grades the agentic audit and risk layer. The APM WTI forecast is no longer used, so no cross-instructor approval is needed.

## Open questions for the team and TA

- Does the TA accept the pivot from energy to earnings and the reaction-window primary test?
- Does NYU license OptionMetrics and I/B/E/S through WRDS?
- Does FMP store transcript call times, or dates only?
- Is OLMo's corpus searchable for the version we pick?
- JEV early-access approval
- Agent ownership between partners

## References

- Glasserman, P. and Lin, C. (2023). Assessing Look-Ahead Bias in Stock Return Predictions Generated by GPT Sentiment Analysis
- Look-Ahead-Bench: a Standardized Benchmark of Look-ahead Bias in Point-in-Time LLMs for Finance (2026)
- AI's predictable memory in financial analysis. Economics Letters (2025)
- Gao et al. (2025), Lookahead Propensity test (cited in Look-Ahead-Bench; locate original before citing)
- Groeneveld et al. (2024). OLMo: Accelerating the Science of Language Models
- Li, Miao, Krishnan and Padman (2026). JEV-as-a-Judge (figures cited from news summaries; verify against the paper)
- Bernard, V. and Thomas, J. (1989). Post-Earnings-Announcement Drift: Delayed Price Response or Risk Premium?
- Board of Governors of the Federal Reserve System (2011). SR 11-7: Guidance on Model Risk Management
