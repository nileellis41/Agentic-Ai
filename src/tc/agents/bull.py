"""Bull agent (agents v2): the strongest long / long-vol / stay-in-HY case from fixed evidence.

Quant now. In the LLM phase an LLM Bull gets the same evidence plus text, and is compared
against this one on the same events.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from tc.agents.cases import EvidenceSpec, Scaler, build_case
from tc.agents.messages import Case


def make_bull(
    specs: tuple[EvidenceSpec, ...], scaler: Scaler, *, asof_col: str
) -> Callable[[dict[str, Any]], Case]:
    def bull(event: dict[str, Any]) -> Case:
        asof: datetime = event[asof_col]
        return build_case("bull", event, specs, scaler, asof)

    return bull
