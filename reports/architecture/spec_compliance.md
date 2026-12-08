# Spec compliance (C1, 2026-12-08)

Spec: `docs/agents_v2.md` (proposal v4 wins on conflict). Line numbers at the commit of this
report.

| # | Item | Result | Where |
|---|---|---|---|
| 1 | Every graph is a LangGraph StateGraph | pass for the agent graphs | event graph `src/tc/control/event_graph.py:141` (`build_event_graph`); v1 run graph `src/tc/control/graph.py` (`build_run_graph`); sleeves and HY run through `run_event` (`src/tc/agents/sleeves.py:165`, `src/tc/portfolio/engine.py:381`) |
| 1b | Nothing runs outside a graph | **fail** (pre-existing books) | `src/tc/portfolio/enhanced.py` (V1 enhanced index, `simulate` :442), `src/tc/portfolio/alloc.py` (:330), `src/tc/portfolio/overlay.py` (:548, v1 LLM overlay, legacy) run without the graph. The equity version B sleeve (section 10) replaces the V1 book on the graph; these three were not migrated (out of this prompt's scope beyond A1) |
| 1c | Book construction across passes | outside the graph by design | the book node (`event_graph.py:226`) records position and turnover per pass; vol target, gross cap, costs across passes: `tc.portfolio.engine` (`trade_pnl` :403, `book_series` :458), `tc.agents.sleeves` (`sleeve_returns`, `combine`) |
| 2 | Node order gate -> Bull/Bear -> PM -> Risk Manager -> Auditor -> book in every agent graph | pass | `event_graph.py:202-230`; test `tests/test_spec_compliance.py::test_node_order_gate_cases_pm_risk_audit_book`. The v1 run graph is a pipeline-state graph, not an agent graph |
| 3 | Typed state and messages; no in-place edits | pass | `EventState` TypedDict (`event_graph.py:62`); `Evidence`, `Case`, `PMDecision` (`src/tc/agents/messages.py`); test `test_nodes_do_not_edit_the_event_in_place`, `test_pm_decision_is_typed` |
| 4 | Quant nodes are pure | pass | tests `tests/test_agents_v2.py::test_equity_book_end_to_end_and_deterministic`, `tests/test_sleeves.py::test_macro_sleeve_runs_through_the_graph_and_is_pure` |
| 5 | The Risk Manager can never enlarge a size | pass with the rule on; **spec conflict** | enforced by the graph, not the node: `event_graph.py:175` (`size_only_shrinks`); test `test_risk_manager_cannot_enlarge_even_if_its_rule_function_tries`. Section 4 makes `size_only_shrinks` switchable, so with it off the cap is gone; section 2 says "never enlarge". Followed section 4 (the study needs the switch); recorded below |
| 6 | The Auditor acts only on LLM evidence | pass | quant books `no_llm_audit` (`src/tc/agents/books.py:105`), sleeves `sleeves.py:153`; test `test_auditor_is_inactive_without_llm_evidence`. Version C's active Auditor needs `llm_roles.auditor` and `auditor.role_for_llm_cuts` (both pending) |
| 7 | LLM nodes where graph.llm_node_position says; score-only and log_only paths | pass | `event_graph.py:197`; regression `tests/test_regression_graph.py` (score-only path with text_features pre_cases and event_classifier log_only) |
| 8 | Integrity rules always on, cannot be switched off, also through the runner | pass | `Rules` refuses unknown names (`event_graph.py:44-47`, `extra="forbid"`); `decisions.INTEGRITY_KEYS` (`src/decisions.py:18`) refused by `decisions.overrides` (:92); test `tests/test_experiments.py::test_integrity_rules_and_keys_are_refused` |
| 9 | Every decision rule switchable through the runner | pass | `src/tc/experiments/runner.py:72` (`rules_for`); test `test_every_decision_rule_is_switchable`. `investigator_protocol` (section 4) has no switch: no Investigator node in the agents v2 graphs |
| 10 | Deflated Sharpe uses the full variant count | pass | `runner.py:137` (ledger per family, book, window); test `test_deflated_sharpe_counts_every_variant_ever_run` |
| 11 | Every value from the register, no literals | pass for the new code after the fix in this commit (sleeve bounds and the combined book's net clip and divisor moved to the register); not audited line by line for the pre-existing code | `src/tc/agents/sleeves.py`, `src/tc/experiments/*` |
| 12 | The regression test passes | pass | `tests/test_regression_graph.py` (3 tests), `tests/test_pipeline_e2e.py::test_langgraph_reproduces_orchestrator` |
| 13 | Every change traces to the spec, a register decision, or the prompt | pass, with the exceptions listed | see below |

## Changes not traced to the spec, a register decision or the prompt

- `decisions` caches the parsed register (by file mtime and size) and returns deep copies;
  `run_event` caches compiled graphs. Performance only (every `get` re-parsed the YAML, 0.31 s);
  no output changes (regression tests pass).
- `decisions.status` and `decisions.get(dry_run=True)`: status reads for rendering job files
  and stub dry runs that may read `confirm` keys.

## Spec conflicts found

1. Section 2 ("Risk Manager ... never enlarge") vs section 4 (`size_only_shrinks` switchable):
   followed section 4; with the switch on (the default) the graph caps every size.
2. Prompt "retire RunStateStore per section 3" vs section 3 ("the old orchestrator is
   retired"; the run graph resumes through `RunStateStore`): followed the spec
   (`graph.run_state_store`, confirm).
3. Section 5 equity fit window 2016-2019 vs `book_builder.E.windows` fit 2017-2019: reported,
   not changed.
