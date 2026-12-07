"""LEGACY (retired 2026-12-07, Nile): kept only to reproduce earlier results; not in the graph.
The LLM chose the share of the PM's size to keep, i.e. it set size, which the approved
architecture.llm_sets_size_or_timing = false rules out. `make_llm_risk_from_register` refuses.

LLM Risk Manager: the Risk node of the agents v2 graph, assisted by an LLM (docs/agents_v2.md
section 8, user 2026-12-07).

Its place is a fund's risk manager, not a second PM: Bull and Bear make the cases, the PM
decides direction and size, and this node reviews that decision against point-in-time macro
text. It may keep the PM's size or cut it to one of the allowed fractions; the graph already
enforces that it can never enlarge it (`size_only_shrinks`). It never picks trades.

Decision rules are not set here. They live in the decision register (config/decisions.yaml);
`make_llm_risk_from_register` refuses to build the node while any of them is not approved.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

import decisions
from tc.agents.llm_nodes import Template
from tc.agents.messages import Case, PMDecision
from tc.control.event_graph import RISK_BEAR_KEY, RISK_BULL_KEY, Rules
from tc.llm.backend import Backend, prompt_hash

_FENCE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL)
NO_VALID_ANSWER = "no_valid_answer"

RiskFn = Callable[[dict[str, Any], PMDecision, Rules], tuple[float, str | None]]
ContextFn = Callable[[dict[str, Any]], dict[str, str]]
Recorder = Callable[[dict[str, Any]], None]


class RiskConfigError(ValueError):
    """A decision rule the user has not set yet."""


class LegacyNodeError(RuntimeError):
    """A retired node was asked for in the graph."""


def check_levels(levels: list[float] | None) -> tuple[float, ...]:
    """Allowed fractions of the PM's size. Must be set, include 1.0 (keep) and lie in [0, 1]."""
    if not levels:
        raise RiskConfigError("risk_manager.keep_fractions is not set: the user sets it")
    out = tuple(sorted({float(x) for x in levels}, reverse=True))
    if out[0] != 1.0 or not all(0.0 <= x <= 1.0 for x in out):
        raise RiskConfigError(f"keep_fractions must include 1.0 and lie in [0, 1]: {out}")
    return out


def case_text(case: Case) -> str:
    if not case.evidence:
        return f"no case (score 0); missing inputs: {', '.join(case.missing) or 'none'}"
    lines = [f"score {case.score:.2f}"]
    lines += [f"- {e.name}: value {e.value:.4g}, z {e.z:+.2f}, weight {e.weight:.2f}"
              for e in case.evidence]
    if case.missing:
        lines.append(f"- missing (not filled): {', '.join(case.missing)}")
    return "\n".join(lines)


def parse(text: str, levels: tuple[float, ...]) -> dict[str, Any] | None:
    """One JSON object (a single ``` fence allowed). Anything else is None: no action, counted."""
    s = text.strip()
    m = _FENCE.match(s)
    if m:
        s = m.group(1).strip()
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict) or set(obj) != {"keep_fraction", "evidence", "reason"}:
        return None
    try:
        k = float(obj["keep_fraction"])
    except (TypeError, ValueError):
        return None
    if not any(abs(k - lv) < 1e-9 for lv in levels):
        return None
    ev = obj["evidence"]
    if not isinstance(ev, list) or not all(isinstance(x, str) for x in ev):
        return None
    if not isinstance(obj["reason"], str):
        return None
    return {"keep_fraction": k, "evidence": ev, "reason": obj["reason"]}


# Register keys a scored run of this node needs (they were the nulls of config/agentic_risk.yaml).
REQUIRED_KEYS = (
    "risk.cut_fractions",
    "llm_risk.invalid_answer_keep_fraction",
    "graph.gate.signal",
    "graph.gate.thresholds",
    "base_book.book",
    "base_book.bull_evidence",
    "base_book.bear_evidence",
    "base_book.pm_rule",
    "risk.freed_weight_destination",
    "auditor.role_for_llm_cuts",
)


def unset_decisions() -> list[str]:
    """Every register key this node needs that is not approved yet."""
    out = []
    for k in REQUIRED_KEYS:
        try:
            decisions.get(k)
        except decisions.DecisionPending:
            out.append(k)
    return out


def require_ready() -> None:
    """Refuse to build a scored run while any key is not approved (raises DecisionPending)."""
    for k in REQUIRED_KEYS:
        decisions.get(k)


def make_llm_risk_from_register(
    backend: Backend, template: Template, context: ContextFn, *, asof_col: str, record: Recorder,
) -> RiskFn:
    """Refuses while architecture.llm_sets_size_or_timing is false (approved 2026-12-07)."""
    if not decisions.get("architecture.llm_sets_size_or_timing"):
        raise LegacyNodeError("the LLM Risk Manager sets size; architecture.llm_sets_size_or_timing"
                              " is false, so it stays out of the graph")
    require_ready()
    return make_llm_risk(backend, template, context, decisions.get("risk.cut_fractions"),
                         asof_col=asof_col, record=record,
                         invalid_keep=decisions.get("llm_risk.invalid_answer_keep_fraction"))


def make_llm_risk(
    backend: Backend, template: Template, context: ContextFn, levels: list[float] | None,
    *, asof_col: str, record: Recorder, invalid_keep: float | None = None,
) -> RiskFn:
    """Build the LLM Risk Manager node. `context(event)` returns the point-in-time macro fields;
    `record` receives every call (prompt hash, raw text, parsed answer, tokens) for the audit.
    `invalid_keep` not given: read from the register (llm_risk.invalid_answer_keep_fraction)."""
    allowed = check_levels(levels)
    if invalid_keep is None:
        invalid_keep = float(decisions.get("llm_risk.invalid_answer_keep_fraction"))
    shown = ", ".join(f"{x:g}" for x in allowed)

    def risk(event: dict[str, Any], decision: PMDecision, rules: Rules) -> tuple[float, str | None]:
        asof: datetime = event[asof_col]
        fields = {
            "decision_date": f"{asof:%Y-%m-%d}",
            "pm_direction": decision.direction,
            "pm_size": f"{decision.requested_size:.4g}",
            "pm_reason": decision.reason,
            "bull_case": case_text(event[RISK_BULL_KEY]),
            "bear_case": case_text(event[RISK_BEAR_KEY]),
            "keep_fractions": shown,
            **context(event),
        }
        messages = template.render(fields)
        out = backend.complete(messages)
        parsed = parse(out.text, allowed)
        keep = parsed["keep_fraction"] if parsed else invalid_keep  # no valid answer, counted
        record({
            "asof": asof.isoformat(), "model": backend.model, "prompt_hash": prompt_hash(messages),
            "raw": out.text, "parsed": parsed, "finish_reason": out.finish_reason,
            "input_tokens": out.input_tokens, "output_tokens": out.output_tokens,
            "pm_size": decision.requested_size, "keep_fraction": keep,
        })
        size = decision.requested_size * keep
        if parsed is None:
            return size, None if size > 0 else NO_VALID_ANSWER
        return size, (f"risk_llm: {parsed['reason']}" if size == 0 else None)

    return risk
