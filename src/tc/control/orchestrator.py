"""Runs pipeline steps in state order, enforcing each step's gate and resuming after a stop."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from tc.control.state import ORDER, RunState, RunStateStore

Step = Callable[[], None]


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
