# Process Map: Temporal Contamination in LLM Earnings Signals

Source of truth for architecture and phase order. Proposal: `docs/Project_Proposal_v4.md`. Where this map and the proposal differ, the proposal wins; flag the conflict instead of guessing.

## 1. Control plane and agents

```mermaid
flowchart TD
    CP[Control Plane Orchestrator<br/>state machine, task lifecycle,<br/>pre/post-cutoff router, holdout gate, circuit breakers]
    CP --> AN[Analyst Agent<br/>fixed retrieval, single scoring call,<br/>equity reaction score]
    CP -.H9 arm.-> AA[Agentic Analyst<br/>model picks tools in a loop,<br/>exploratory sample only]
    AA --> SV
    AA -.guarded tools.-> T1
    AN --> SV[Schema Validation Gate<br/>pydantic, 1 retry, then log failure]
    SV --> AU[Auditor Agent<br/>recall, masking, counterfactual,<br/>coverage, token probability]
    AU --> RM[Risk Manager Agent<br/>scenario playbook, EWMA vol sizing,<br/>contamination multiplier]
    RM --> EX[Execution<br/>backtest engine; live scoring log;<br/>optional Alpaca paper]

    AN -.tools.-> T1[Data tools: EDGAR client, FMP client, disk cache]
    AU -.tools.-> T2[Audit tools: OLMo corpus search, token probabilities, shuffled-null generator]
    RM -.tools.-> T3[Risk tools: EWMA vol, DuckDB/Parquet store, broker adapter]
```

**Protocol boundaries**

| Boundary | Now (Phases 0 to 7) | Later (optional) |
|---|---|---|
| Agent to tool | Typed Python functions registered in `src/tc/tools/registry.py` | Wrap the registry as an MCP server |
| Agent to agent | Typed pydantic messages passed by the control plane | A2A/ACP transport |
| Control flow | Explicit state machine in `src/tc/control/` | LangGraph, if the state machine outgrows plain code |

Keep every tool and message typed so the MCP/A2A wrap is mechanical later. Do not add MCP, A2A or LangGraph dependencies without approval.

**JEV vs schema validation.** JEV is an external guardrail model (TypeSafe AI, early access, optional) that screens documents inbound and outputs outbound. The pydantic schema gate is separate, always on, and does not depend on JEV.

## 2. Phase order

```mermaid
flowchart LR
    P0[0 Scaffold] --> P1[1 Ingest] --> P2[2 Data checks<br/>STOP for review] --> P3[3 Event table<br/>holdout sealed here] --> P4[4 Analyst<br/>+ smoke test] --> P5[5 Auditor] --> P6[6 Risk Manager] --> P7[7 Backtest +<br/>live scoring]
```

| Phase | Output | Gate |
|---|---|---|
| 0 Scaffold | Repo, `config/config.yaml`, ruff, pytest | Tests and lint pass |
| 1 Ingest | Parquet: constituents, calendar, estimates, transcripts, prices, news, 8-K Ex. 99.1 | 20-name sample end to end |
| 2 Data checks | `reports/data_checks.md` | Stop. User confirms before Phase 3 |
| 3 Event table | One row per (symbol, fiscal period) with timestamps, returns, baseline, coverage | Point-in-time, holdout, timing tests pass |
| 4 Analyst | Scores for 50 events (2018 to 2019), `reports/smoke_analyst.md` | Second run makes zero LLM calls |
| 4b Agentic Analyst (H9, exploratory) | Scores and tool-call logs for a 300-event sample | Leak attempts refused and counted; second run makes zero LLM calls |
| 5 Auditor | Probe outputs per event, contamination score, validation report | Positive control flagged, negative control quiet |
| 6 Risk Manager | Position per event | Thresholds fit on calibration window only |
| 7 Backtest + live | Metrics; timestamped live score log | 2025 scored once, after freeze |

## 3. Phase detail

**Phase 0: config**
- Date range 2015-01-01 to 2025-12-31; holdout year 2025
- EWMA lambda 0.94, 60-day window; coverage window 30 days
- Costs: 5 bp per side large cap, 10 bp below median market cap
- `calibration_window`: set from the pre-registration document; never from test results

**Phase 1: ingestion**
- FMP (`/stable` base URL): historical S&P 500 constituents, earnings calendar (BMO/AMC), EPS and revenue actuals and estimates, transcripts, daily OHLCV (adjusted and unadjusted), news
- EDGAR: ticker to CIK via `company_tickers.json`; FMP profile CIK or EDGAR company search for removed names; page through `filings.files[]`; filter `items` for 2.02; take `EX-99.1` from the filing index; `release_ts` = `acceptanceDateTime`
- HTML stripped to text; tables kept as pipe text
- Shared rate limiter at 9 req/s for EDGAR; disk cache keyed by SHA-256 of request, excluding `apikey`

**Phase 2: data checks**
1. Consensus EPS for at least 90% of events from 2015, by year
2. Transcript coverage by year; call times present or dates only
3. EDGAR 8-K dates match FMP within one trading day, 200-event sample
4. Constituent history reproduces known changes, 20-name sample
5. Open and close present on every event day; gaps counted

**Phase 3: event table**
- `release_ts`: EDGAR acceptance time; calendar date plus BMO/AMC only if EDGAR is missing, flagged
- `decision_ts`: AMC to next open; BMO to same-day open
- `transcript_usable`: call ends before `decision_ts`
- Returns minus SPY: `ret_reaction` (close before release to first open after; primary for H1, H2, H8), `ret_tradable` (open to close of decision day), `ret_drift` (decision-day close to day +5 close)
- Baseline: SUE (trailing 8-quarter surprise std, min 4), revenue surprise, trailing 8-quarter average absolute reaction, implied move where available, prior 20-day return
- `coverage_30d`: outcome-side, H8 only, never a feature
- `ewma_vol` from data before `decision_ts`
- `holdout = decision_ts.year == 2025`; holdout returns null unless `--unseal-holdout`

**Phase 4: Analyst**
- Plan then execute (ReWOO style): retrieval is fixed code that gathers Ex. 99.1, consensus, prior-quarter release, and transcript prepared remarks when usable. No tool calls inside the scoring call.
- One scoring call per event: temperature 0, pinned model and version, prompt hash, raw output and token usage logged
- Input capped near 3,000 tokens; no macro context or management-tone inputs
- Schema: `score` [-1, 1], `confidence` [0, 1], `eps_actual`, `revenue_actual`, `guidance_change` {raised, maintained, lowered, withdrawn, none}, `rationale` max 80 words
- Fail path: strip code fences, validate, one retry with the validation error, then log as failed. No partial-JSON salvage, no imputation.

**Phase 4b: Agentic Analyst arm (H9, exploratory)**
- Code: `src/tc/agents/agentic_analyst.py`, `src/tc/tools/data_tools.py`, `src/tc/llm/backend.py`
- Same documents and schema as Phase 4, plus a loop: the model replies with a tool call or a final answer. Limits from config: 5 tool calls, 7 steps, 60,000 input tokens per event
- Tools take model-chosen symbols and dates and enforce point-in-time themselves. Past the decision date: refused and logged as `refused_point_in_time`. Decision-day bars withheld. Returns only, no price levels. 2025 events refused and 2025 returns withheld
- Fail path as Phase 4: one retry, then logged as failed. Hitting a limit is also a logged failure
- Open-weight model on the OpenAI-style endpoint vLLM serves. Null `base_url` or `model` in config blocks the run
- Sample: 300 events, half pre and half post cutoff, seeded and drawn before results; 50 re-run uncached for stability
- Masked runs need `mask()` from Phase 5, tools locked to the event's symbol, relative dates, and masked results
- Results stay out of the main signal, the Phase 6 positions and H1 to H8

**Phase 5: Auditor**
- Residualize: regress Analyst score on the Phase 3 baseline; audit the residual
- Probes
    1. Outcome recall (H3): ask how the stock moved after the named company's report, no document
    2. Masking (H1, H2): strip company name, ticker, products, executives, dates, fiscal periods; convert dollar figures to growth rates; rescore
    3. Counterfactual (H7): flip the result (beat to miss, raise to cut), real company and date kept; does the call follow the fake figures or history
    4. Coverage dose-response (H8): premium by `coverage_30d` tercile, pre vs. post cutoff
    5. Token probability (H6): open-weight models only
- Ground truth: OLMo corpus seen/unseen labels; report AUC
- Validation: positive control (actual move injected into context) must be flagged; negative control (post-cutoff and live events) must stay quiet
- Effective cutoff: monthly recall ladder; split pre/post on the measured cutoff
- Output: contamination score per event; `m_contam` in {1.0, 0.5, 0.0}

**Phase 6: Risk Manager**

| Scenario | Response |
|---|---|
| Beat and raise | Normal sizing |
| Guidance cut or miss with negative tone | Normal sizing, short side allowed |
| Mixed (EPS beat, revenue or guidance miss) | Widen no-trade band |
| Non-recurring item dominates | Halve size |
| Macro event same day (FOMC, CPI) | Halve size, flag |

```
s        = Analyst residual score, scaled to [-1, 1]
vol_adj  = target_vol / EWMA_vol(stock, 60d, lambda 0.94)
m_scen   = scenario multiplier from the playbook
m_contam = 1.0 / 0.5 / 0.0 from the Auditor score
if |s| < band: no trade
else: position = sign(s) * |s| * vol_adj * m_scen * m_contam
```

Thresholds and band are fit on `calibration_window` only.

**Phase 7: backtest and live**
- Equal risk per name, 5% gross cap per name, costs from config with 0, 2x, 3x sensitivity
- Exclusions: same-day merger announcement, index change, split
- Live scoring Nov 4 to Dec 11, 2026: log score, model, API version, prompt, output before the open; score after the close
- 2025 scored once after the Dec 7 freeze

## 4. Operational controls

| Control | Requirement |
|---|---|
| Determinism | Temperature 0, pinned versions, every call cached and logged |
| Audit trail | Every LLM call: timestamp, model, API version, prompt hash, raw output, tokens, cost |
| Circuit breakers | Stop a run when schema failure rate exceeds a config threshold or the API cost cap is hit |
| Human gates | Stop after Phase 2; approval before unsealing the holdout; approval before any new dependency |
| Secrets | Env only: `FMP_API_KEY`, `ANTHROPIC_API_KEY`, `EDGAR_USER_AGENT`; fail at startup if missing |
| Observability | Structured JSON logs; token cost per run in `reports/` |

## 5. Revamp: 8-K forecast before the release (adopted 2026-11-26)

The earnings and news arms showed the agent understands an 8-K but the market prices it by the open, so the edge moves **before** the release. This section adds phases; it does not change H1 to H9, the contamination audit, the sealed 2025 holdout or the 2016 to 2019 calibration window. Where it conflicts with sections 1 to 3 for this arm, this section governs; ask the user before extending it to the hypotheses.

**Forecast phase (built 2026-11-30: `tc.forecast`, `config/forecast_8k.yaml`)**
- Events: item 2.02 8-Ks (`news_earnings_hist`), universe names.
- `cutoff_ts`: close (16:00 ET) of the session N sessions before the release's calendar date (user's choice: "N days before"; N not confirmed, placeholder 5). The same cutoff for BMO and AMC releases. Skipped with a reason when the calendar has too few sessions, has a gap over the limit (the sealed 2025), or the event or cutoff is in the holdout year.
- Release date: the actual EDGAR acceptance date stands in for the company's pre-announced date. **Flagged** in every payload and to be stated in the pre-registration.
- Payload: last K prior press releases, XBRL quarterly revenue / operating income / gross profit / diluted EPS (filed on a day before the cutoff's day), price and SPY-excess returns (bars whose close is before the cutoff), Benzinga headlines (created and updated before the cutoff), SEC filings notes; macro and consensus "unavailable" until sourced. Every item logs its source timestamp; a guard raises if any is at or after the cutoff. Tests: `tests/test_forecast_payload.py`.
- First target: **guidance direction** (raised / maintained / cut / withdrawn / none), graded from the release text.

**Planned arms (direction, not built)**
- Valuation: forecast feeds a formula valuation (DCF and similar) that sets target and direction.
- Stock: CNN entry timing on Alpaca SIP extended-hours bars, never before `release_ts`.
- Volatility: LLM + volatility model decide whether to open a straddle; Theta Data EOD options (new dependency: ask first).
- Futures: CME single-stock futures (from 2026-07-27, forward only), index futures as fallback; a separate futures test environment.
- Corporate bonds: trade on macro analysis plus the equity pipeline (user 2026-11-30); no data source yet (TRACE via WRDS likely).
- Portfolio management: the LLM actively manages a risk-managed book across these arms, thinking like a PM (user 2026-11-30). Rules fit on 2016 to 2019 only, frozen with file hashes, tested once post-cutoff.

## 6. Agents v2 and portfolio-first plan (adopted 2026-12-06)

Design: `docs/agents_v2.md`. Quant Bull, Bear and Portfolio Manager agents join the graph; the
control flow moves to LangGraph (approved 2026-12-06), with the current state machine kept until
the graph reproduces its outputs. Portfolios are built and tested before any LLM enhancement.
Test beds: S&P 500 earnings (equity direction and options vol books, high-vol gate on VIX and
rich implied) and high-yield credit (static vs rules vs rules + LLM). Decision rules can be
switched off for an on/off study; integrity rules (point-in-time, 2025 seal, caching, schema)
cannot. H1 to H9 are unchanged.
