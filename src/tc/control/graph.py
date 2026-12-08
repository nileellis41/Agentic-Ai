"""LangGraph version of the run orchestrator (agents v2, docs/agents_v2.md section 3).

Run every state after the last completed one, through `until`; a step that raises leaves the
state unchanged, so the next run retries it with cached outputs. Graph state carries only the
names of the states run; the data stays in parquet, as before. The old orchestrator was retired
2026-12-08 (`tc.control.legacy`) after this graph reproduced its saved outputs exactly.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from tc.control.state import ORDER, RunState, RunStateStore

Step = Callable[[], None]

TRACING_ENV = ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING")


class TracingEnabledError(RuntimeError):
    pass


def require_no_tracing() -> None:
    """LangGraph ships the LangSmith client. Data stays local: refuse to run if tracing is on."""
    on = [k for k in TRACING_ENV if os.environ.get(k, "").strip().lower() in ("1", "true", "yes")]
    if on:
        raise TracingEnabledError(f"LangSmith tracing is switched on by {on}; unset it")


class RunGraphState(TypedDict):
    ran: list[str]


def _node(
    state: RunState, step: Step | None, store: RunStateStore
) -> Callable[[RunGraphState], RunGraphState]:
    def run(graph_state: RunGraphState) -> RunGraphState:
        if step is None:
            raise KeyError(f"no step registered for {state}")
        step()
        store.advance(state)
        return {"ran": [*graph_state["ran"], state.value]}

    return run


def pending_states(store: RunStateStore, until: RunState) -> tuple[RunState, ...]:
    done = store.load()
    start = 0 if done is None else ORDER.index(done) + 1
    return ORDER[start : ORDER.index(until) + 1]


def build_run_graph(
    store: RunStateStore, steps: Mapping[RunState, Step], *, until: RunState
):  # noqa: ANN201 (LangGraph's compiled type is internal)
    """A linear graph over the pending states. None when nothing is pending."""
    states = pending_states(store, until)
    if not states:
        return None
    graph = StateGraph(RunGraphState)
    for state in states:
        graph.add_node(state.value, _node(state, steps.get(state), store))
    graph.add_edge(START, states[0].value)
    for a, b in zip(states, states[1:], strict=False):
        graph.add_edge(a.value, b.value)
    graph.add_edge(states[-1].value, END)
    return graph.compile()


def run_graph(
    store: RunStateStore, steps: Mapping[RunState, Step], *, until: RunState
) -> list[RunState]:
    """Run the pending pipeline states through the LangGraph run graph. Returns the states run."""
    require_no_tracing()
    compiled = build_run_graph(store, steps, until=until)
    if compiled is None:
        return []
    out = compiled.invoke({"ran": []})
    return [RunState(s) for s in out["ran"]]
