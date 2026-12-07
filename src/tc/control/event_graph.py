"""Agents v2 event graph (docs/agents_v2.md section 3): gate -> Bull || Bear -> PM -> Risk -> Audit.

The node functions are passed in, so quant agents now and LLM agents later use the same graph.
The graph, not the nodes, enforces the decision rules, so switching one off (the on/off study,
section 4) is a config change. Integrity rules (point-in-time, 2025 seal, caching, schema) are
not in `Rules` at all: they live in the data layer and cannot be switched off from here.
"""

from __future__ import annotations

import operator
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict

from tc.agents.messages import Case, PMDecision
from tc.control.graph import require_no_tracing


class Rules(BaseModel):
    """Decision rules only. An unknown name (e.g. `point_in_time`) is refused, not ignored."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    highvol_gate: bool = True
    size_only_shrinks: bool = True
    pm_limits: bool = True
    playbook_no_trade: bool = True
    contam_multiplier: bool = True

    def off(self) -> tuple[str, ...]:
        return tuple(k for k, v in self.model_dump().items() if not v)


ALL_OFF = Rules(**{k: False for k in Rules.model_fields})


class EventState(TypedDict, total=False):
    event: dict[str, Any]
    gate_passed: bool
    gate_reason: str
    bull: Case
    bear: Case
    decision: PMDecision
    risk_size: float
    m_contam: float
    final_size: float
    no_trade: str | None
    trace: Annotated[list[str], operator.add]


RISK_BULL_KEY = "_bull_case"  # keys under which the risk node receives Bull's and Bear's cases
RISK_BEAR_KEY = "_bear_case"

GateFn = Callable[[dict[str, Any]], tuple[bool, str]]
CaseFn = Callable[[dict[str, Any]], Case]
PMFn = Callable[[dict[str, Any], Case, Case, Rules], PMDecision]
RiskFn = Callable[[dict[str, Any], PMDecision, Rules], tuple[float, str | None]]
AuditFn = Callable[[dict[str, Any]], float]


@dataclass(frozen=True)
class EventNodes:
    gate: GateFn
    bull: CaseFn
    bear: CaseFn
    pm: PMFn
    risk: RiskFn
    audit: AuditFn


class RuleViolationError(RuntimeError):
    pass


def build_event_graph(nodes: EventNodes, rules: Rules):  # noqa: ANN201
    def gate(s: EventState) -> EventState:
        ok, reason = nodes.gate(s["event"])
        return {"gate_passed": ok, "gate_reason": reason, "trace": ["gate"]}

    def bull(s: EventState) -> EventState:
        case = nodes.bull(s["event"])
        if case.side != "bull":
            raise RuleViolationError(f"bull node returned a {case.side} case")
        return {"bull": case, "trace": ["bull"]}

    def bear(s: EventState) -> EventState:
        case = nodes.bear(s["event"])
        if case.side != "bear":
            raise RuleViolationError(f"bear node returned a {case.side} case")
        return {"bear": case, "trace": ["bear"]}

    def pm(s: EventState) -> EventState:
        return {"decision": nodes.pm(s["event"], s["bull"], s["bear"], rules), "trace": ["pm"]}

    def risk(s: EventState) -> EventState:
        decision = s["decision"]
        if decision.direction == "flat":
            return {"risk_size": 0.0, "no_trade": "pm_flat", "trace": ["risk"]}
        if decision.requested_size == 0:  # e.g. HY weight 0 = all Treasuries: a position
            return {"risk_size": 0.0, "no_trade": None, "trace": ["risk"]}
        # The Risk Manager sees what the PM saw: the event plus both cases (reserved keys), as
        # in a fund where risk reviews the analysts' cases behind the PM's trade.
        seen = {**s["event"], RISK_BULL_KEY: s["bull"], RISK_BEAR_KEY: s["bear"]}
        size, reason = nodes.risk(seen, decision, rules)
        if size < 0:
            raise RuleViolationError("risk size is unsigned; direction comes from the PM")
        if rules.size_only_shrinks:
            size = min(size, decision.requested_size)
        return {"risk_size": size, "no_trade": reason if size == 0 else None, "trace": ["risk"]}

    def audit(s: EventState) -> EventState:
        m = nodes.audit(s["event"]) if rules.contam_multiplier else 1.0
        if not 0.0 <= m <= 1.0:
            raise RuleViolationError(f"contamination multiplier {m} outside [0, 1]")
        return {"m_contam": m, "final_size": s["risk_size"] * m, "trace": ["audit"]}

    def no_trade(s: EventState) -> EventState:
        return {"final_size": 0.0, "no_trade": f"gate:{s['gate_reason']}", "trace": ["no_trade"]}

    def after_gate(s: EventState) -> list[str] | Literal["no_trade"]:
        return ["bull", "bear"] if s["gate_passed"] else "no_trade"

    g = StateGraph(EventState)
    for name, fn in (("bull", bull), ("bear", bear), ("pm", pm), ("risk", risk), ("audit", audit)):
        g.add_node(name, fn)
    if rules.highvol_gate:
        g.add_node("gate", gate)
        g.add_node("no_trade", no_trade)
        g.add_edge(START, "gate")
        g.add_conditional_edges("gate", after_gate, ["bull", "bear", "no_trade"])
        g.add_edge("no_trade", END)
    else:
        g.add_edge(START, "bull")
        g.add_edge(START, "bear")
    g.add_edge(["bull", "bear"], "pm")
    g.add_edge("pm", "risk")
    g.add_edge("risk", "audit")
    g.add_edge("audit", END)
    return g.compile()


def run_event(nodes: EventNodes, rules: Rules, event: dict[str, Any]) -> EventState:
    """One pass for one event. Signed size = final_size with the PM's direction."""
    require_no_tracing()
    return build_event_graph(nodes, rules).invoke({"event": event, "trace": []})
