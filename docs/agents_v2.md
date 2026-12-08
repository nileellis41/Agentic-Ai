# Agents v2: Bull, Bear, Portfolio Manager on LangGraph (design, 2026-12-06)

Status (2026-12-08): built. Every graph is a LangGraph `StateGraph`; the section 3 regression
tests pass and the old orchestrator is retired; the experiment runner (section 4) and the
universe sleeves (section 10) are built and tested on synthetic data; the sleeves' real data
(Bloomberg) is not on this machine yet (`reports/universe/audit.md`). Approved direction (user
2026-12-06). Read with
`docs/process_map.md` (section 6 points here) and `docs/Project_Proposal_v4.md`, which wins on
conflict. **The research question and H1 to H9 do not change.**

## 1. Why

- The user wants a profitable portfolio first, which the LLM then enhances; the LLM must not curate
  the book on its own. So every new agent starts **quant (rule-based)**; LLM versions of the
  same agents come later, on the NYU cluster, as an ablation against the quant ones.
- Two test beds:
  1. **Equities (S&P 500 earnings).** Markets price most news fast, so the environment where an
     LLM could add value is chosen and frozen *before* any LLM run (section 5).
  2. **High-yield credit.** A static portfolio vs the same portfolio with rule-based risk
     management vs that plus the LLM (section 6).
- The control flow moves from the plain state machine to **LangGraph** (process map section 1
  named it as the upgrade path). Approved by the user 2026-12-06 (CLAUDE.md rule 10).

## 2. Agents after this change

| Agent | Kind now | Role | Later (LLM phase) |
|---|---|---|---|
| Analyst, Agentic Analyst, Investigator, Full-Evidence | LLM | Unchanged; their scores become *evidence* for Bull and Bear | Same |
| **Bull** (new) | Quant | Builds the strongest long / risk-on case from point-in-time evidence | LLM adds text evidence |
| **Bear** (new) | Quant | Builds the strongest short / avoid / risk-off case | LLM adds text evidence |
| **Portfolio Manager** (new) | Quant | Weighs Bull vs Bear, decides direction and requested size, builds the book | LLM may adjust within limits |
| Risk Manager | Rules | Hard sizing limits; may shrink or zero a PM request, never enlarge | Same |
| Auditor | LLM probes + rules | Contamination multiplier; only active when an LLM produced the evidence | Same |

Bull and Bear output the same typed message (pydantic, in `tc.agents.messages`):

```python
class Evidence(BaseModel):        # one input, stored so every case can be broken down
    name: str; value: float; z: float; weight: float; asof: datetime

class Case(BaseModel):
    side: Literal["bull", "bear"]
    score: float                  # >= 0; 0 means "no case"
    evidence: tuple[Evidence, ...]

class PMDecision(BaseModel):
    direction: Literal["long", "short", "flat"]   # HY: "risk_on", "risk_off", "hold"
    net: float                    # bull.score - bear.score
    requested_size: float         # before Risk Manager
    reason: str                   # template text in the quant version
```

Weights and the PM's trade band are fit on `calibration_window` only (rule 9).

## 3. Graph (LangGraph `StateGraph`)

Equity event graph, one pass per event:

```mermaid
flowchart LR
    L[load_event<br/>PIT payload] --> G{high-vol gate}
    G -- fail --> NT[no_trade<br/>reason logged]
    G -- pass --> B[Bull] & R[Bear]
    B --> PM[Portfolio Manager]
    R --> PM
    PM --> RM[Risk Manager]
    RM --> AU{Auditor<br/>LLM evidence only}
    AU --> BK[book: vol target,<br/>gross and sector limits, costs]
```

HY graph, one pass per weekly decision date:

```mermaid
flowchart LR
    L[load_week<br/>PIT macro + prices] --> B[Bull: stay in HY] & R[Bear: de-risk]
    B --> PM[PM: HY weight 0..1,<br/>rest Treasuries]
    R --> PM
    PM --> RM[Risk limits:<br/>max weekly change, bounds]
    RM --> BK[book + costs]
```

- **State:** one typed object per pass. Nodes return new fields; nothing is edited in place.
- **Resume:** each node's output is also written to parquet, as today. The existing
  `RunStateStore` stays until the graph reproduces the current pipeline's saved outputs exactly
  (regression test). Then the old orchestrator is retired.
- **Determinism:** quant nodes are pure functions: same input, same output, tested. LLM nodes
  keep rule 4 (temperature 0, pinned model) but are *not* deterministic; their run-to-run
  agreement is measured, not assumed.

**As built (2026-12-08).** `tc.control.event_graph.build_event_graph` (langgraph 1.1.10,
langchain-core 1.9.1, both pinned): gate -> Bull || Bear -> PM -> Risk Manager -> Auditor ->
book, one pass per event (equity), per week (HY, gate off) or per (date, instrument) (sleeves).
The book node records the signed position and turnover; book construction across passes (vol
target, gross cap, costs) is in `tc.portfolio.engine` and `tc.agents.sleeves`. LLM nodes sit at
`graph.llm_node_position`. Regression: `tests/test_regression_graph.py` reproduces the A0b
baseline (score-only path, 30 events; HY graph, 60 synthetic weeks) field by field, and
`tests/test_pipeline_e2e.py::test_langgraph_reproduces_orchestrator` the v1 pipeline's saved
outputs: both pass. The old orchestrator is retired to `tc.control.legacy`; `RunStateStore`
stays as the run graph's resume store (`graph.run_state_store`, confirm).
`reports/architecture/status.md` has the details.

## 4. Rules: always on vs switchable

| Always on (integrity) | Switchable for the on/off study (decision rules) |
|---|---|
| Point-in-time cutoff (rule 1) | `highvol_gate` |
| 2025 seal (rule 2) | `playbook_no_trade` (Risk Manager skips unclassified scenarios) |
| Caching, logging, schema validation (rules 3, 4, 6) | `size_only_shrinks` (RM can only cut the PM's size) |
| Cost cap, schema breaker | `contam_multiplier` (Auditor) |
| | `pm_limits` (gross, sector, max weekly change) |
| | `investigator_protocol` (corrections loop) |

Switching off an integrity rule would leak future data and make the result meaningless, so the
config refuses it. The study runs: all on; all decision rules off; each one off alone.
Reported: return, Sharpe, deflated Sharpe, drawdown, turnover, trade count.

**Experiment runner (2026-12-08).** `scripts/run_experiment.py experiments/<name>.yaml`
(`tc.experiments.runner`): a base run plus variants of decision-rule switches and register
overrides, each in its own run folder (run ID, register hash, variant), one comparison table
per run (return, vol, Sharpe, deflated Sharpe, max drawdown, turnover, trades, at 10 and 20 bp,
per window). Overrides live in memory for that run only; integrity rules and integrity keys
(`decisions.INTEGRITY_KEYS`) are refused. The deflated Sharpe counts every variant ever run per
family, book and window (`reports/experiments/ledger.jsonl`). `experiments/rule_study.yaml` is
this section's study; `investigator_protocol` has no switch (no Investigator node in the agents
v2 graphs). How to write one: `docs/experiments.md`.

## 5. Test bed 1: equities

**High-vol gate (user 2026-12-06: both conditions).**
1. Market regime: VIX close the day before entry at or above a threshold, fit on
   `calibration_window` (VIX has full history).
2. Name-level: implied move / historical move at or above a ratio. Options data starts
   2024-01-18, so this one is fit on 2024 (documented exception, as in the event-vol arm).

**Environment for the LLM (frozen before any LLM run), candidates:**
- events where text carries more than numbers: guidance changes, mixed (beat + cut),
  `unclassified` scenarios
- the slow windows: day-1 continuation (the only robust finding so far), days 6-20 drift
- less efficient names (smaller cap, low coverage) if the bigger universe has enough
- high-vol periods (gate above)

**Books.** Equity direction book (day-1 gap + quant v4 through Bull/Bear/PM, SPY hedge) and the
options vol book (event-vol structures through the gate). Benchmarks: SPY and the equal-weight
basket of the same names. Windows: fit 2016-2019, test 2020-2024 and 2026, 2025 sealed.

**Note (Nile 2026-12-08):** the equity book of section 10 fits on 2017-2019, not 2016-2019: the
12-1 momentum evidence needs a year of returns from the data's 2015 start (`sleeves.windows.other`,
`book_builder.E.windows`).

## 6. Test bed 2: high-yield credit (decisions confirmed 2026-12-06)

| Version | What | Question |
|---|---|---|
| A | Static: 100% HY (primary); 60/40 HY/Treasury (second baseline); fixed rebalancing | Baseline |
| B | A + quant Bull/Bear/PM (spread level and z-score, VIX/MOVE regime, trend), moving to Treasuries when risk-off | What simple rules add |
| C | B + LLM reading PIT text (FOMC statements, minutes, speeches, Treasury refunding, filings, news) | Does the LLM add beyond rules? |

- Data from the macro dashboard PIT layer (`pip install -e` of `macro_dashboard`): HY bucket
  (Vanguard VWEHX proxy, checked against HYG; Bloomberg LF98TRUU replaces it when exported),
  Treasury buckets, HY spread, VIX, MOVE, Fed and Treasury text.
- Weekly decisions (enough observations post-cutoff). Costs per rebalance set in config.
- A and B have no LLM, so they run on the full history. C runs post-cutoff only: with Llama 3.1
  (cutoff Dec 2023), 2024 and 2026, about 23 months; low power, reported as such.

## 7. Open items

1. **Scope (settled 2026-12-06).** The user is the project's sole lead; this document is approved
   scope and is listed in CLAUDE.md, so it does not count as a conflict with proposal v4.
2. **HY fit window (settled 2026-12-06): 1998-2019** (covers 2001, 2008, 2015-16 stress); test
   2020-2024 and 2026; 2025 sealed. Separate from the earnings `calibration_window`.
3. **FRED HY spread history** is short; LF98OAS from Bloomberg fixes it
   (`VIP/TODO_2026-12-07_bloomberg_terminal.md`). Until then B uses Baa-10y as the spread.
4. **LangGraph version**: pin at install; `langgraph` brings `langchain-core`.

## 8. LLM Risk Manager (user 2026-12-07)

The LLM assists the graph as its Risk Manager, as in a fund: Bull and Bear make the cases, the
PM decides direction and size, and risk reviews that decision. It never picks trades.

```mermaid
flowchart LR
    G{gate:<br/>signal alert} --> B[Bull] & R[Bear]
    B --> PM[Portfolio Manager]
    R --> PM
    PM --> RM[Risk Manager<br/>LLM-assisted:<br/>keep or reduce]
    RM --> AU{Auditor}
    AU --> BK[book]
```

- **Code:** `tc.agents.llm_risk` (the node), `tc.agents.macro_context` (point-in-time macro
  inputs), prompt `docs/prompts/risk_manager_llm.md`, config `config/agentic_risk.yaml`, tests
  `tests/test_llm_risk.py`. The graph now passes Bull's and Bear's cases to the risk node.
- **What it sees:** the PM's decision and reason, both cases item by item, VIX and its 4-week
  change, the macro regime, and Fed documents (statement, minutes from the first policy
  section, press conference, speeches). Rates and macro news: not exported yet, shown as
  unavailable, never filled.
- **What it can do:** keep the PM's size or cut it to one of the allowed fractions. The graph's
  `size_only_shrinks` rule makes enlarging impossible. An invalid answer keeps the PM's size and
  is logged. Every call is recorded (prompt hash, raw answer, parsed answer, tokens).
- **Control:** the quant Risk Manager on the same dates.
- **Not set (the user's decisions; a run refuses until they are):** the allowed fractions, the
  gate's signal alert and thresholds, the book with its Bull/Bear evidence and PM rule, where
  freed weight goes, and how the Auditor treats an LLM cut.
- Earnings are not a trigger. The v1 single-call overlay stays reported as the old reference.

## 9. LLM role v2 (user 2026-12-07)

The LLM answers one narrow question about text per call; rules in `config/decisions.yaml` decide
what the book does. Code: `tc.agents.llm_nodes` (nodes), `tc.control.event_graph` (`LLMNodes`,
wiring), `tc.analysis.text_ic` (IC scorer, not run), prompts `docs/prompts/llm_*.md`, tests
`tests/test_llm_nodes.py`. Every node: fixed input builder, fixed prompt, pydantic schema with an
`evidence` list, a check that every quote appears in the text shown, and a pure action function
that reads the register's action map. Single-name prompts get documents only: no prices,
returns, volatility or VIX (`check_text_only`, tested). A node raises `DecisionPending` when built
while any of its keys is not approved.

| Node | Input (point in time, 2025 refused) | Output | Register keys |
|---|---|---|---|
| `text_features` | latest 10-K/10-Q vs the same form a fiscal year earlier, plus the call transcript when there is one | the fields in `fields`, plus evidence; a (date, ticker, features) table for IC scoring | `llm_roles.text_features.{enabled, documents, fields, change_method, max_input_chars, action_map}`; IC: `.horizon_days, .ic_method, .ic_grouping` |
| `alert_explainer` | runs only if `gate_signal` is in the event's fired signals; 8-K and/or news in the lookback window | one value of `answer_enum`, plus evidence | `llm_roles.alert_explainer.{enabled, gate_signal, answer_enum, documents, lookback_days, max_input_chars, action_map}` |
| `event_classifier` | runs only on an 8-K carrying one of `filing_items` | one value of `answer_enum`, plus evidence | `llm_roles.event_classifier.{enabled, filing_items, answer_enum, max_input_chars, action_map}` |

All three also need `evaluation.sealed_year`; placing them in the graph needs
`graph.llm_node_position` (`pre_cases`: between gate and Bull/Bear; `pre_risk`: between PM and
Risk Manager). The order gate -> Bull/Bear -> PM -> Risk Manager -> Auditor is unchanged; the
Risk Manager receives the nodes' answers and mapped actions under `RISK_LLM_KEY`. How it applies
them depends on the action maps and is not built yet.

Off: the v1 overlay's weekly whole-book call and its pre- and post-earnings triggers.
`scripts/run_overlay.py` drops them unless `--legacy-v1` is given; `overlay.py` and the v1
prompts are frozen (`frozen_C.json`) and unchanged. Open questions:
`docs/open_questions.md`, "2026-12-07 register migration".

**Current rules (2026-12-08), replacing what the table above says where they differ:**
- `change_method` = `cleaned_sentence_diff`: moved sentences, reformatting-only changes and number
  tables are dropped, number-only changes kept, near-duplicate pairs (difflib ratio >= 0.9)
  shown once as an "edited" line with the words that changed; text_features only.
- One token limit, `max_input_tokens` = 31,488 for text_features and event_classifier (replaces
  `max_input_chars`, retired): the whole rendered prompt counted in every served model's
  tokenizer; run or skip decided once per event on the highest count, so every model runs the
  same events; skips counted as over_limit. gpt-oss output limit 4,096 tokens.
- Transcripts are not used (`documents` = Item 1A from 10-Ks, MD&A from 10-Ks and 10-Qs).
- Outcome: entry at the next open after acceptance, exit at the close of trading day 60,
  relative to SPY; a window reaching 2025 has no outcome (`window_in_sealed_year`); a 2026
  window past the price data has none yet (`window_past_data_end`). Months with fewer than 10
  events are skipped from the IC series. The verdict comes from `models.primary`.

**Decisions of 2026-12-07 (Nile), applied:**
- One gate: `alert_explainer` runs only when `graph.gate.signal` fired.
- `event_classifier` runs on 8-K items 4.02, 2.06, 4.01, 2.05, and on 10-K/10-Q text with
  going-concern language (phrase list and excerpt: `going_concern_phrases`, `going_concern_excerpt`).
  Answers severe | moderate | benign map to shares kept 0.0 | 0.5 | hold.
- `text_features` reads the 10-K/10-Q change against the prior year's filing (transcripts later);
  fields guidance_change, customer_concentration_change, tone_change in {-1, 0, 1}, and
  new_risk_factor, impairment_or_restructuring, going_concern true/false; IC horizon 60 days.
  No prior-year filing: skipped and counted as missing.
- Risk Manager (`tc.agents.risk_actions`): actions are shares kept (`risk.cut_fractions` =
  [0.0, 0.5], or hold); when nodes disagree the most severe applies; actions only cut; freed
  weight goes to the trending alternative by `risk.trend_selection_rule` (pending, so the node
  refuses to build until it is set).
- The section 8 LLM Risk Manager is retired to `tc.agents.legacy.llm_risk` (it set size).
- Book builder values live in the register (`book_builder.*`); costs are `evaluation.costs_bp` /
  `costs_bp_stress` for books E and H; book O's costs stay inside its outcome columns.

**Data and HPC plumbing (2026-12-07, mechanical only):**
- `text_features` filings: `scripts/ingest_periodic_filings.py` (`tc.data.periodic`) ->
  `data/parquet/text_features/periodic_filings.parquet`: 10-K/10-Q of the 95 names filed
  2016-2024 and 2026, filing time, form, period of report, prior-year comparable (from the
  filer's own fiscal sequence) and raw Item 1A / MD&A text. No diff (needs `change_method`).
  Coverage: `reports/text_features/periodic_coverage.md`.
- `event_classifier` 8-Ks: `scripts/ingest_trigger_8k.py` ->
  `data/parquet/event_classifier/trigger_8k.parquet` (items 4.02, 2.06, 4.01, 2.05). No
  going-concern search (needs `going_concern_phrases`). Coverage:
  `reports/event_classifier/trigger_8k_coverage.md`.
- vLLM: `tc.llm.vllm` (localhost only; `llm_client.*` from the register; GPU, vLLM version and
  weights fingerprint logged), runner `scripts/run_v2_nodes.py`, job `hpc/v2_nodes.sbatch`,
  bundle `scripts/make_hpc_bundle.py` (fails on any sealed-year date).
- The section 8 LLM Risk Manager and its macro inputs are in `tc.agents.legacy`; their keys
  `llm_risk.*` are `retired`.

**text_features score-only setup (Nile 2026-12-07):** Item 1A from 10-Ks and MD&A from 10-Ks and
10-Qs, shown as sentences added and removed per section against the comparable filing
(prior-year; for 2026 filings the one filed in 2024, `pair_gap = 2y`). Inputs over 60,000
characters are skipped as `over_limit`. `action_map = score_only`: answers are logged, no book
action. Control: TF-IDF cosine change per section (`tc.analysis.text_similarity`). Scoring:
Spearman IC vs the SPY-relative forward return, monthly cross-sections, mean IC, t-stat, hit rate,
and incremental IC (`tc.analysis.text_ic`). Events: `tc.agents.text_events`. event_classifier is a
case study (decisions logged, not scored). APA maps to Apache Corp (CIK 6769) before 2021-03-01.

**Score-only run path (Nile 2026-12-07):** gate bypassed (`gate_bypass = true`) ->
text_features -> logged; Bull/Bear/PM pass through (`tc.agents.score_only`), so no book decision.
Events are decided at the next open after EDGAR acceptance. event_classifier runs on its own
`log_only` branch, outside the book path. Control: TF-IDF fit on 2016-2019 filings, one
vocabulary per section, frozen (`scripts/fit_text_control.py`,
`reports/text_features/control_freeze.json`). IC uses declared signs
(`evaluation.text_features_ic_sign`). Outcome builder: `tc.analysis.text_outcomes` (SPY-relative,
60 trading days; not run on any result).

## 10. Universe sleeves (Nile 2026-12-08)

Approved scope extension (Nile 2026-12-08); the research question and H1 to H9 do not change.
Every sleeve is quant agent books on the same LangGraph graph and node functions: one pass per
decision date (and instrument), gate -> Bull || Bear -> PM -> Risk Manager -> Auditor -> book.
Code: `tc.agents.sleeves`, runner books `tc.experiments.books`, evaluation
`tc.experiments.evaluate`. Data: Bloomberg market prices, survey medians and release times
(raw files never in git, the bundle or reports); macro data stays on ALFRED/Banxico vintages.

| Sleeve | Frequency | Bull evidence (Bear = negated) | PM | Version A |
|---|---|---|---|---|
| Equity | monthly | momentum 12-1, 3-month BEST_EPS revision, latest surprise after its release (`base_book.bull_evidence`) | long-only tilt of the index weight by net vs a fit-window band (`sleeves.equity.tilt`, confirm), name cap 10% | equal-weight (market cap pending): equal weight over the same investable set until CUR_MKT_CAP arrives from Bloomberg (Nile 2026-12-08) |
| HY (section 6) | weekly | book H's lists | HY weight 0..1, rest Treasuries, max weekly change | 100% HY; 60/40 HY/Treasury |
| International bonds | monthly | momentum over vol; carry 10Y-2Y | direction from net vs band, inverse-vol weights | LEGATRUH |
| US rates (Nile 2026-12-08) | monthly | momentum over vol; carry = tenor yield - 3M SOFR OIS (or the shortest available rate) | same | equal-DV01 ladder 2/5/10/30Y |
| FX | monthly | momentum over vol; 1M forward carry | same | (each pair's carry-free benchmark: none set) |
| Commodities | monthly | momentum over vol; first/second contract carry | same | BCOMTR |

- Version A: the benchmark, no agents. Version B: quant agents through the full node order;
  the Auditor is in the graph and inactive (no LLM evidence). Version C (LLM): slots exist; for
  equity it is built: the text_features answers join Bull/Bear as Evidence items (pre_cases),
  signed by `evaluation.text_features_ic_sign`; B vs C on the 95 names
  (`experiments/equity_llm.yaml`); it runs on real answers once `sleeves.equity.llm_answers`
  names a Torch run. The plan for the other sleeves: `docs/llm_universe_plan.md`.
- Combined book: inverse-vol risk parity over the sleeves' trailing year, macro sleeves scaled
  by (1 + net / 4) with net clipped to -2..+2, 10% vol target, gross cap 2.0, monthly, trade at
  the next close (`sleeves.combined.*`).
- US rates: 2Y/5Y/10Y/30Y excess returns from the USGG yields (par-bond duration,
  `tc.data.rates`), implementable via FV1/TY1 (US1 if pulled), futures DV01 unavailable; the HY
  sleeve keeps its own Treasury leg.
- Return series per sleeve: `sleeves.return_series.*`. Windows: HY fit 1998-2019, others fit
  2017-2019; test 2020-2024; 2025 sealed; 2026 reported apart (`sleeves.windows.*`, confirm).
- Every decision rule is a switch of the experiment runner; integrity rules are not.
- **Fit-window mismatch (reported, not changed):** section 5 says the equity fit window is
  2016-2019; `book_builder.E.windows` says fit 2017-2019 (confirm). The sleeves use
  `sleeves.windows.other` (2017-2019, confirm).
