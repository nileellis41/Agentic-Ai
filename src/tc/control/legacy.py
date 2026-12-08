"""RETIRED 2026-12-08 (agents v2 section 3, A3): the old orchestrator. The LangGraph run graph
(`tc.control.graph.run_graph`) reproduces its saved outputs exactly
(tests/test_pipeline_e2e.py::test_langgraph_reproduces_orchestrator), so no live code runs it;
it is kept only as that test's reference. `RunStateStore` stays: it is the run graph's resume
store.
"""

from __future__ import annotations

from collections.abc import Mapping

from tc.control.graph import Step
from tc.control.state import ORDER, RunState, RunStateStore


def run_pipeline(
    store: RunStateStore, steps: Mapping[RunState, Step], *, until: RunState
) -> list[RunState]:
    """Run every state after the last completed one, through `until`. Returns the states run.

    A step that raises leaves the state unchanged, so the next run retries it with cached outputs.
    """
    done = store.load()
    start = 0 if done is None else ORDER.index(done) + 1
    ran: list[RunState] = []
    for state in ORDER[start : ORDER.index(until) + 1]:
        step = steps.get(state)
        if step is None:
            raise KeyError(f"no step registered for {state}")
        step()
        store.advance(state)
        ran.append(state)
    return ran
