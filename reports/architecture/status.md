# Architecture status (A0, 2026-12-08, before any change)

Answered from the code at commit `de6ad9f`. Spec: `docs/agents_v2.md` (proposal v4 wins on
conflict).

## 1. Is the event graph built on LangGraph?

Yes.
- Pinned: `pyproject.toml:9` `langgraph>=1.1,<1.2`; `uv.lock` resolves langgraph **1.1.10** and
  langchain-core **1.9.1** (pulled in by langgraph, not pinned in `pyproject.toml`).
- Built in `src/tc/control/event_graph.py:115-200` (`build_event_graph`, a `StateGraph(EventState)`),
  invoked by `run_event` (`event_graph.py:203-209`). State: `EventState`, a `TypedDict`
  (`event_graph.py:53-65`); nodes return new fields, the two list fields (`llm_results`, `trace`)
  are appended by LangGraph reducers (`operator.add`).
- Nodes: `gate`, `no_trade`, `bull`, `bear`, `pm`, `risk`, `audit`, plus the optional LLM nodes
  `text_features`, `alert_explainer`, `event_classifier` (`event_graph.py:162-177`).
- Edges (`event_graph.py:178-199`):
  - `highvol_gate` on: START -> gate; gate -> (first pre_cases LLM node, or bull and bear) when
    it passes, gate -> no_trade -> END when it fails (conditional edge, `after_gate`).
  - `highvol_gate` off: START -> (first pre_cases LLM node, or bull and bear).
  - pre_cases LLM nodes in a chain -> bull and bear; bull + bear -> pm (join);
    pm -> pre_risk LLM nodes -> risk -> audit -> END.
  - log_only LLM nodes: START -> node -> END (own branch, outside the book path).
- A second, separate LangGraph graph runs the v1 earnings pipeline's state machine:
  `src/tc/control/graph.py:57-71` (`build_run_graph`, `run_graph`), a linear graph over
  `RunState`s.

## 2. Which path does scripts/run_v2_nodes.py execute?

LangGraph: `scripts/run_v2_nodes.py:429` calls `run_event` (event graph) for every event. It
does not use `RunStateStore` or `tc.control.orchestrator`.

The old orchestrator is still live elsewhere: `scripts/run_pipeline.py:36` runs the v1 earnings
pipeline with `tc.control.orchestrator.run_pipeline` over `RunStateStore`
(`src/tc/control/state.py:37`).

## 3. Does the section 3 regression test exist and pass?

For the v1 pipeline, yes, and it passes: `tests/test_pipeline_e2e.py:263-281`
(`test_langgraph_reproduces_orchestrator`) runs the old orchestrator, then the LangGraph run
graph, and checks the scores, audits and positions parquet files are equal (plus
`tests/test_graph.py:27-37`, the two runners on synthetic steps). *(Correction, 2026-12-08: the
first version of this report said it did not exist; it was found during A3.)*
For the agents v2 event graphs (score-only path, HY) there was none: A0b/A2 add
`tests/test_regression_graph.py` against the baseline in `tests/regression/`.

## 4. Which section 2 agents exist as graph nodes?

| Agent | Graph node? | Where |
|---|---|---|
| gate (high-vol) | yes | `event_graph.py:116-118`; equity gate `tc/agents/books.py` `make_highvol_gate` |
| Bull | yes | `event_graph.py:120-124`; `tc/agents/bull.py` |
| Bear | yes | `event_graph.py:126-130`; `tc/agents/bear.py` |
| Portfolio Manager | yes | `event_graph.py:132-133`; `tc/agents/pm.py` |
| Risk Manager | yes | `event_graph.py:135-151` (only-shrink enforced at 149-150); `tc/agents/books.py` `quant_risk` |
| Auditor | yes | `event_graph.py:153-157`; quant books use `no_llm_audit` (`books.py:121`) |
| **book** | **no** | book construction runs after the graph in `src/tc/portfolio/engine.py:403` (`trade_pnl`) and `:458` (`book_series`): costs, vol target, gross cap |
| text_features | yes (optional) | `event_graph.py:166-170`, built by `tc/agents/llm_nodes.py` |
| event_classifier | yes (optional, log_only) | same |
| alert_explainer | yes (optional); its keys are pending, so it never builds | same |

The HY book uses the same event graph with the high-vol gate switched off
(`tests/test_agents_v2.py:188`); `engine.decide` (`engine.py:363-402`) carries `prev_weight`
from week to week. There is no separate HY `StateGraph` class; the spec's HY graph is this graph
with book H's nodes.

## 5. Work outside the graph since 2026-12-06

No commit since 2026-12-06 moved graph work out of the graph. Commits since then that touch the
graph or books: `339cae2` (LLM text nodes added as graph nodes), `4f92aa5` (one gate, node keys,
book builder in the register), `3dd6c5c` (score-only path through the graph). But these books
run entirely outside any graph, and arrived in the snapshot commit `7fcd8d8` (2026-12-07, which
bundled uncommitted work since `ddb6a94`, 2026-11-10):
- `src/tc/portfolio/enhanced.py` (`simulate` at :442, `run` at :656): the V1 enhanced index,
  which is `base_book.book` (approved "needed only so the graph builds"). No Bull/Bear/PM nodes.
- `src/tc/portfolio/alloc.py` (`simulate` at :330): the multi-asset allocation book.
- `src/tc/portfolio/overlay.py` (`simulate_overlay` at :548): the v1 LLM overlay (legacy).
Data for book H was never built: `data/parquet/portfolio/panel_H.parquet` does not exist.

## 6. The graph as it runs today

```mermaid
flowchart LR
    S([START]) -->|highvol_gate on| G{gate<br/>rule node}
    G -- fail --> NT[no_trade] --> E([END])
    G -- pass --> TF[text_features<br/>LLM node, pre_cases]
    S -->|highvol_gate off| TF
    TF --> B[Bull] & R[Bear]
    B --> PM[PM]
    R --> PM
    PM --> PR[pre_risk LLM nodes<br/>none placed today]
    PR --> RM[Risk Manager<br/>rule: size_only_shrinks]
    RM --> AU[Auditor<br/>rule: contam_multiplier]
    AU --> E
    S --> EC[event_classifier<br/>LLM node, log_only] --> E
    AU -.-> BK[[book: engine.trade_pnl / book_series<br/>outside the graph]]
```

Rule nodes: the gate (`highvol_gate`), the Risk Manager (`size_only_shrinks`, `pm_limits`,
`playbook_no_trade`) and the Auditor (`contam_multiplier`); `Rules` (`event_graph.py:35-47`)
holds only decision rules and refuses unknown names. LLM nodes: text_features (pre_cases),
event_classifier (log_only), alert_explainer (not built).
