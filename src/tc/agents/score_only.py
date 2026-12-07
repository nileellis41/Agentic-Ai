"""Score-only graph path (Nile 2026-12-07, register graph.score_only_path): gate bypass ->
text_features -> log; Bull, Bear and PM pass through. No book decision is made: Bull and Bear
return no case, the PM returns flat with size 0, so the Risk Manager and the Auditor change
nothing. The base book's own Bull/Bear evidence and PM rule stay pending and are not used."""

from __future__ import annotations

from typing import Any

import decisions
from tc.agents.messages import Case, PMDecision
from tc.control.event_graph import EventNodes, Rules

REASON = "score_only pass-through"


def score_only_nodes() -> EventNodes:
    """Pass-through quant nodes; refuses unless the register sets the score-only path and
    text_features is in score_only mode."""
    decisions.get("graph.score_only_path")
    if decisions.get("llm_roles.text_features.action_map") != "score_only":
        raise ValueError("score-only nodes need llm_roles.text_features.action_map = score_only")

    def gate(event: dict[str, Any]) -> tuple[bool, str]:
        return True, REASON

    def case(side: str):  # noqa: ANN202
        return lambda event: Case(side=side, score=0.0, evidence=())

    def pm(event: dict[str, Any], bull: Case, bear: Case, rules: Rules) -> PMDecision:
        return PMDecision(direction="flat", net=0.0, requested_size=0.0, reason=REASON)

    def risk(event: dict[str, Any], decision: PMDecision, rules: Rules
             ) -> tuple[float, str | None]:
        return 0.0, REASON

    return EventNodes(gate=gate, bull=case("bull"), bear=case("bear"), pm=pm, risk=risk,
                      audit=lambda event: 1.0)
