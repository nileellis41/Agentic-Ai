"""Bear agent (agents v2): the strongest short / short-vol / de-risk case from fixed evidence.

Its evidence list may differ from Bull's (the HY Bear adds VIX and MOVE levels), so it is a
separate agent, not Bull with the signs flipped.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from tc.agents.cases import EvidenceSpec, Scaler, build_case
from tc.agents.messages import Case


def make_bear(
    specs: tuple[EvidenceSpec, ...], scaler: Scaler, *, asof_col: str
) -> Callable[[dict[str, Any]], Case]:
    def bear(event: dict[str, Any]) -> Case:
        asof: datetime = event[asof_col]
        return build_case("bear", event, specs, scaler, asof)

    return bear
