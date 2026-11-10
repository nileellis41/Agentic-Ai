# Agentic AI for Risk Management VIP Fall 2026: Project Scope

**Owner:** Nile Ellis (group project; team roles TBD)
**Course:** VIP Agentic AI for Risk Management
**Theme:** Trade risk management
**Status as of 10/8/2026:** Proposal accepted by TA (10/1 presentation); refining scope

---

## 1. Objective

Study a risk that AI agents create in trading: **temporal contamination**. LLM-generated trading signals can look profitable in backtests because the model was trained on data from after the backtest period. The backtest shows alpha; the source is memory.

**Research question:** How much of an LLM text signal's backtest performance is memorized outcome rather than inference, and can an agentic system detect it and haircut or block the signal before capital is deployed?

**Deliverable:** a reusable contamination audit and risk gate any agentic signal pipeline can run before deployment.

---

## 2. Fit with the VIP mandate

The VIP asks two questions: how agentic AI can manage risk in dynamic systems, and what new risks AI introduces (limited transparency, unexpected collective behavior, systemic risk). This project covers both:

| VIP concern | How the project addresses it |
|---|---|
| AI-created risk | Contaminated signals overstate expected performance |
| Transparency | Contamination is invisible in a standard backtest |
| Systemic risk | Firms using similar models may share the same contaminated errors and fail together |
| Agentic risk management | Auditor and Risk Manager agents detect and act on it |

---

## 3. Literature position

| Work | Contribution | Gap this project fills |
|---|---|---|
| Glasserman and Lin (2023) | Entity anonymization on GPT-3.5 headline sentiment; distraction effect outweighed look-ahead bias | Single-stock headlines; measurement only |
| Gao et al. (2025) | Lookahead Propensity test using membership inference | Individual prediction tasks, not end-to-end trading |
| Look-Ahead-Bench (2026) | Benchmark for point-in-time LLMs | Benchmark, not a deployed risk control |
| "AI's predictable memory" (2025) | Look-ahead bias larger at index level than single stocks | Equities; no risk-gate design |

**Differentiators:**
1. Macro and commodity text (EIA, OPEC, Fed) on an aggregate target (WTI), where index-level evidence suggests contamination is larger.
2. Contamination treated as a **pre-trade risk control**, not only a measurement.
3. Cross-model correlation of contaminated errors as a systemic risk measure.

Literature review is part one of the VIP structure; extend this table as reading progresses.

---

## 4. Test bed

**Primary:** the APM VIP WTI pipeline (common WTI file, 2025 test year, LLM text features from EIA, OPEC, Fed). The APM project produces the signals; this project audits them.

Why it fits:
- APM requires no leakage and a 2025 test year. Contamination is leakage. The audit doubles as APM's leakage evidence.
- EIA weekly reports give ~52 documents per year, enough for statistical power after a model's cutoff.

**Secondary (optional):** the Stat Arb fixed income book (Treasury curve and HY/IG spreads). Only the Scenario Risk overlay applies there; its signals are statistical, so there is nothing for the Auditor to test. Caveat: SA's focus periods (2008, 2020, 2022) are inside every current LLM's training data, so any text overlay there is contaminated by design. Report that, do not hide it.

**Separation of graded work:** each course grades a different contribution. APM grades the forecast and strategy; this VIP grades the agentic audit and risk layer. Confirm with both instructors and both teams before sharing code.

---

## 5. Agent architecture

```
Documents (EIA / OPEC / Fed)
        |
   [Analyst agent] --> signal + rationale
        |
   [Scenario Risk agent] --> scenario probabilities
        |
   [Auditor agent] --> contamination score
        |
   [Risk Manager agent] --> deploy / reduce / reject
        |
   Strategy (APM position rule)
```

| Agent | Inputs | Tools | Output |
|---|---|---|---|
| Analyst | Release document, point-in-time context | Document retrieval, price history up to t | Calibrated score (bullish/bearish supply, hawkish/dovish) with rationale |
| Scenario Risk | Analyst output | Pre-registered scenario playbook | Scenario probabilities |
| Auditor | Analyst signals, raw documents | Four contamination tests (Section 6) | Contamination score per signal and in aggregate |
| Risk Manager | Signal, scenario, contamination score | Fixed response rules | Size multiplier or block; contamination-adjusted Sharpe |

The Analyst must be a real agent (retrieval, context assembly, structured output), not a single prompt, or the "agentic" claim is thin.

### Scenario playbook (pre-register before backtesting)

| Scenario | Risk response (deterministic) |
|---|---|
| Hawkish surprise / bearish supply shock | Cut vol target, widen no-trade band |
| Dovish pivot / bullish supply shock | Normal sizing |
| Neutral / as expected | No change |
| Liquidity or balance sheet shift | Reduce gross exposure, tighten stops |

The LLM outputs probabilities; responses are fixed rules. That keeps decisions auditable.

---

## 6. Auditor tests

| Test | Method | Contamination signal |
|---|---|---|
| Outcome recall probe | Ask the model what WTI or rates did after the event, no document given | Model recalls the outcome |
| Masking | Strip dates, entity names, figures; rescore | Score shifts materially when identifiers removed |
| Pre/post cutoff split | Compare signal performance before vs. after the model's training cutoff | Performance drops after cutoff |
| Date shift | Same text with a false date | Score moves with the date, not the text |

If an open-weight model is used, add token-probability tests (membership-inference style, per Gao et al.).

---

## 7. Metrics

- **Contamination premium:** unmasked or pre-cutoff performance minus masked or post-cutoff performance (IC, hit rate, Sharpe)
- **Contamination-adjusted Sharpe:** backtest Sharpe after the Risk Manager's haircut
- **Recall accuracy:** share of events where the model recalls the outcome
- **Cross-model error correlation:** correlation of contaminated errors across 2 to 3 models (systemic risk measure)
- **Ablations:** strategy with vs. without each agent; Sharpe, max drawdown, turnover, event-day tail loss

---

## 8. Design constraints

- **Model cutoffs:** at least one model with a documented training cutoff before 2025, so the APM 2025 test year is clean. Use 2 to 3 models with different cutoffs for the pre/post comparison and the systemic test.
- **Reproducibility:** temperature 0, pinned model versions, cache every output.
- **Timestamps:** every document stamped at public release; usable only if released before that day's close.
- **Pre-registration:** scenario definitions and risk responses written before running any backtest.
- **Sample size:** FOMC gives ~8 documents per year; too few post-cutoff. EIA weekly is the primary corpus. Earnings call transcripts are a fallback for cross-sectional power (available via FMP).
- **Cost:** a few hundred to low thousands of LLM calls across the backtest. Manageable.

---

## 9. Considered and deprioritized

| Idea | Decision | Reason |
|---|---|---|
| Agent supervising SA trade lifecycle (hold, scale, exit spreads) | Optional, choose from pre-specified actions only | Free-form LLM exits are not reproducible and are contaminated in SA test periods |
| Agent choosing deterministic vs. probabilistic models | Only if core is done | A quantitative selector likely beats LLM reasoning; must beat a static ensemble and a simple switching rule |
| Bull/bear debate committee | Skip | Low evidence, costly, noisy |
| Red Team agent (synthetic surprise text) | Stretch goal | Novel robustness test |
| Event Calendar | Engineering support | Rule-based; no LLM needed |
| Post-trade Review | Engineering support | Low risk, useful for reporting |

---

## 10. Deliverables

1. Literature review on look-ahead bias and contamination in LLM financial prediction
2. Agent pipeline (Analyst, Scenario Risk, Auditor, Risk Manager) with cached, reproducible outputs
3. Contamination audit results: premium, recall, pre/post cutoff, cross-model correlation
4. Ablation table: strategy with and without the risk gate
5. Written report framing contamination as a trade risk management problem
6. Reusable audit framework (code + documentation)

---

## 11. Timeline

| Week | Milestone |
|---|---|
| Week of 10/5 | Scope refined; corpus, target, models proposed to team |
| Week of 10/12 | Lock corpus (EIA/WTI), models, agent ownership; begin literature review |
| Weeks 3 to 4 | Document ingestion with release timestamps; Analyst agent |
| Weeks 5 to 6 | Auditor tests; first contamination results |
| Week 7 | Scenario playbook pre-registered; Risk Manager agent |
| Weeks 8 to 9 | Ablations on APM strategy; cross-model test |
| Week 10 | Optional: SA overlay, Red Team |
| Weeks 11 to 12 | Report and framework write-up |

---

## 12. Open questions for the team and TA

1. Does the team accept the APM WTI pipeline as the test bed?
2. Which LLMs (with documented cutoffs) are available and affordable?
3. Agent ownership: who builds which agent?
4. Should the M&A domain appear as an extension (deal-outcome contamination), or stay out?
5. Is the SA overlay in scope or dropped?

---

## References

- Glasserman, P. and Lin, C. (2023). Assessing Look-Ahead Bias in Stock Return Predictions Generated by GPT Sentiment Analysis. https://arxiv.org/abs/2309.17322
- Look-Ahead-Bench: a Standardized Benchmark of Look-ahead Bias in Point-in-Time LLMs for Finance. https://arxiv.org/abs/2601.13770
- AI's predictable memory in financial analysis. Economics Letters. https://www.sciencedirect.com/science/article/pii/S0165176525004392
- Gao et al. (2025), Lookahead Propensity test (cited in Look-Ahead-Bench; locate original before citing)
