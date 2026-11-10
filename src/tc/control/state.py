"""Run state machine. A run moves one state at a time and resumes from the last one finished."""

from __future__ import annotations

import json
import os
from enum import StrEnum
from pathlib import Path


class RunState(StrEnum):
    INGESTED = "INGESTED"
    CHECKED = "CHECKED"
    EVENTS_BUILT = "EVENTS_BUILT"
    SCORED = "SCORED"
    AUDITED = "AUDITED"
    SIZED = "SIZED"


ORDER: tuple[RunState, ...] = tuple(RunState)


class TransitionError(RuntimeError):
    pass


def next_state(state: RunState) -> RunState | None:
    i = ORDER.index(state)
    return ORDER[i + 1] if i + 1 < len(ORDER) else None


def check_transition(current: RunState, target: RunState) -> None:
    if next_state(current) != target:
        raise TransitionError(f"cannot move from {current} to {target}")


class RunStateStore:
    """The last completed state, on disk. A missing file means nothing has completed."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> RunState | None:
        if not self.path.exists():
            return None
        return RunState(json.loads(self.path.read_text(encoding="utf-8"))["state"])

    def advance(self, target: RunState) -> None:
        current = self.load()
        if current is None:
            if target != ORDER[0]:
                raise TransitionError(f"a new run must start at {ORDER[0]}, not {target}")
        else:
            check_transition(current, target)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"state": target.value}), encoding="utf-8")
        os.replace(tmp, self.path)
