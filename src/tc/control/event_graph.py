"""Agents v2 event graph (docs/agents_v2.md section 3): gate -> Bull || Bear -> PM -> Risk -> Audit
-> book.

The book node (A1, 2026-12-08) is the last node of every pass: a pure function of the pass's
final size and the PM's direction that records the signed position and the turnover against the
event's previous position (`prev_weight` / `prev_position`). Book construction across passes (vol
target, gross cap, costs over a window) needs every pass and stays in tc.portfolio.engine; the
book node never changes a size. It writes its own field (`book`), not the trace, so the
decision path in `trace` is unchanged.

LLM role v2: the text nodes of `tc.agents.llm_nodes` are optional graph nodes, placed where the
register says (graph.llm_node_position): `log_only` on its own branch from the start (logged,
outside the book path; never seen by the Risk Manager), `pre_cases` between the gate and
Bull/Bear, `pre_risk`
between the PM and the Risk Manager. Their results reach the Risk Manager under RISK_LLM_KEY.

The node functions are passed in, so quant agents now and LLM agents later use the same graph.
The graph, not the nodes, enforces the decision rules, so switching one off (the on/off study,
section 4) is a config change. Integrity rules (point-in-time, 2025 seal, caching, schema) are
not in `Rules` at all: they live in the data layer and cannot be switched off from here.
"""

from __future__ import annotations

import functools
import operator
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

import decisions
from tc.agents.messages import Case, PMDecision
from tc.control.graph import require_no_tracing


def _rule(name: str) -> Any:  # noqa: ANN401
    """A rule left out of the constructor is read from the register (graph.rules.<name>)."""
    return Field(default_factory=lambda: decisions.get(f"graph.rules.{name}"))


class Rules(BaseModel):
    """Decision rules only. An unknown name (e.g. `point_in_time`) is refused, not ignored."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    highvol_gate: bool = _rule("highvol_gate")
    size_only_shrinks: bool = _rule("size_only_shrinks")
    pm_limits: bool = _rule("pm_limits")
    playbook_no_trade: bool = _rule("playbook_no_trade")
    contam_multiplier: bool = _rule("contam_multiplier")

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
    book: dict[str, float]
    llm_results: Annotated[list[dict[str, Any]], operator.add]
    trace: Annotated[list[str], operator.add]


RISK_BULL_KEY = "_bull_case"  # keys under which the risk node receives Bull's and Bear's cases
RISK_BEAR_KEY = "_bear_case"
RISK_LLM_KEY = "_llm_results"  # the LLM nodes' results (answer, action), in graph order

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


LLMNodeFn = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class LLMNodes:
    """Built LLM nodes (`tc.agents.llm_nodes.build_*`); None = not in the graph."""

    text_features: LLMNodeFn | None = None
    alert_explainer: LLMNodeFn | None = None
    event_classifier: LLMNodeFn | None = None

    def present(self) -> tuple[str, ...]:
        return tuple(n for n in ("text_features", "alert_explainer", "event_classifier")
                     if getattr(self, n) is not None)


class RuleViolationError(RuntimeError):
    pass


def _llm_node(name: str, fn: LLMNodeFn):  # noqa: ANN202
    def run(s: EventState) -> EventState:
        return {"llm_results": [fn(s["event"])], "trace": [name]}
    return run


SIGN = {"long": 1.0, "short": -1.0, "flat": 0.0, "risk_on": 1.0, "risk_off": 1.0, "hold": 1.0}
PREV_KEYS = ("prev_position", "prev_weight")


def book_entry(event: dict[str, Any], decision: PMDecision | None, size: float
               ) -> dict[str, float]:
    """The book node's output: signed position (equity: + long, - short; HY: the HY weight,
    unsigned) and turnover = |position - previous position| when the event carries one."""
    pos = 0.0 if decision is None else SIGN[decision.direction] * size
    prev = next((event[k] for k in PREV_KEYS if event.get(k) is not None), None)
    out = {"position": pos}
    if prev is not None:
        out["turnover"] = abs(pos - float(prev))
    return out


def build_event_graph(nodes: EventNodes, rules: Rules, llm: LLMNodes | None = None):  # noqa: ANN201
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
        seen = {**s["event"], RISK_BULL_KEY: s["bull"], RISK_BEAR_KEY: s["bear"],
                RISK_LLM_KEY: tuple(r for r in (s.get("llm_results") or ())
                                    if r.get("node") not in log_only)}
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

    def book(s: EventState) -> EventState:
        return {"book": book_entry(s["event"], s.get("decision"), float(s["final_size"]))}

    def no_trade(s: EventState) -> EventState:
        return {"final_size": 0.0, "no_trade": f"gate:{s['gate_reason']}", "trace": ["no_trade"]}

    pre_cases: list[str] = []
    pre_risk: list[str] = []
    log_only: list[str] = []
    g = StateGraph(EventState)
    if llm is not None and llm.present():
        from tc.agents.llm_nodes import node_positions  # noqa: PLC0415  (llm_nodes imports us)
        for name, where in node_positions(llm.present()).items():
            {"pre_cases": pre_cases, "pre_risk": pre_risk, "log_only": log_only}[where].append(name)
            g.add_node(name, _llm_node(name, getattr(llm, name)))
    cases_entry: list[str] = pre_cases[:1] or ["bull", "bear"]

    def after_gate(s: EventState) -> list[str] | Literal["no_trade"]:
        return cases_entry if s["gate_passed"] else "no_trade"

    for name, fn in (("bull", bull), ("bear", bear), ("pm", pm), ("risk", risk), ("audit", audit),
                     ("book", book)):
        g.add_node(name, fn)
    if rules.highvol_gate:
        g.add_node("gate", gate)
        g.add_node("no_trade", no_trade)
        g.add_edge(START, "gate")
        g.add_conditional_edges("gate", after_gate, [*cases_entry, "no_trade"])
        g.add_edge("no_trade", END)
    else:
        for n in cases_entry:
            g.add_edge(START, n)
    for a, b in zip(pre_cases, pre_cases[1:], strict=False):
        g.add_edge(a, b)
    if pre_cases:
        g.add_edge(pre_cases[-1], "bull")
        g.add_edge(pre_cases[-1], "bear")
    g.add_edge(["bull", "bear"], "pm")
    for a, b in zip(["pm", *pre_risk], [*pre_risk, "risk"], strict=False):
        g.add_edge(a, b)
    g.add_edge("risk", "audit")
    g.add_edge("audit", "book")
    g.add_edge("book", END)
    for n in log_only:  # its own branch: runs whatever the gate says, feeds nothing downstream
        g.add_edge(START, n)
        g.add_edge(n, END)
    return g.compile()


@functools.lru_cache(maxsize=64)
def _compiled(nodes: EventNodes, rules: Rules, llm: LLMNodes | None):  # noqa: ANN202
    return build_event_graph(nodes, rules, llm)


def run_event(
    nodes: EventNodes, rules: Rules, event: dict[str, Any], llm: LLMNodes | None = None
) -> EventState:
    """One pass for one event. Signed size = final_size with the PM's direction. The compiled
    graph is reused for the same (nodes, rules, llm): it is immutable and the three are frozen."""
    require_no_tracing()
    return _compiled(nodes, rules, llm).invoke(
        {"event": event, "trace": [], "llm_results": []})
