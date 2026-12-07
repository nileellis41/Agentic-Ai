"""Risk Manager actions from the LLM role v2 nodes (rules: Nile 2026-12-07).

The LLM nodes' answers reach the Risk node already mapped to actions by the register's action
maps (`tc.agents.llm_nodes`). This module turns them into the position kept:

- an action is a share of the position kept, one of risk.cut_fractions, or "hold" (unchanged);
- when nodes disagree, the most severe action applies: the smallest share kept;
- actions only cut (architecture.llm_may_only_cut); the graph's size_only_shrinks also holds;
- freed weight goes to risk.freed_weight_destination (trending_alternative), chosen by
  risk.trend_selection_rule over risk.trend_asset_set. Both are pending, so building the node
  raises DecisionPending; the allocation itself is the book builder's and is not built yet.

Skipped and invalid LLM answers carry no action and change nothing; they are counted in the
nodes' records.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import decisions
from tc.agents.messages import PMDecision
from tc.control.event_graph import RISK_LLM_KEY, Rules

HOLD = "hold"

RiskFn = Callable[[dict[str, Any], PMDecision, Rules], tuple[float, str | None]]
Recorder = Callable[[dict[str, Any]], None]


class ActionNotAllowedError(ValueError):
    """An action that is neither 'hold' nor one of risk.cut_fractions."""


def keep_share(action: Any, allowed: Iterable[float]) -> float:  # noqa: ANN401
    """The share of the position an action keeps."""
    if action == HOLD:
        return 1.0
    if isinstance(action, bool) or not isinstance(action, (int, float)):
        raise ActionNotAllowedError(f"action {action!r} is not 'hold' or a share kept")
    x = float(action)
    if not any(abs(x - a) < 1e-12 for a in allowed):
        raise ActionNotAllowedError(f"share kept {x} is not in risk.cut_fractions {list(allowed)}")
    return x


def node_actions(results: Iterable[dict[str, Any]]) -> list[tuple[str, Any]]:
    """(node, action) for every action the nodes produced; a per-field dict is flattened."""
    out: list[tuple[str, Any]] = []
    for r in results:
        a = r.get("action")
        if a is None:
            continue
        if isinstance(a, dict):
            out += [(f"{r['node']}.{k}", v) for k, v in a.items()]
        else:
            out.append((r["node"], a))
    return out


def most_severe(results: Iterable[dict[str, Any]], allowed: Iterable[float]
                ) -> tuple[float, str | None]:
    """(smallest share kept, the node that set it). No action: (1.0, None), the PM size stands."""
    allowed = list(allowed)
    best, who = 1.0, None
    for node, action in node_actions(results):
        k = keep_share(action, allowed)
        if k < best:
            best, who = k, node
    return best, who


def make_action_risk(base: RiskFn, *, record: Recorder) -> RiskFn:
    """The Risk node: `base` (the quant Risk Manager's hard bounds), then the most severe LLM node
    action. `record` gets the PM size, the share kept and the freed weight of every decision."""
    allowed = [float(x) for x in decisions.get("risk.cut_fractions")]
    if decisions.get("architecture.llm_may_only_cut") is not True:
        raise NotImplementedError("only cut-only actions are built")
    if any(not 0.0 <= x <= 1.0 for x in allowed):
        raise ActionNotAllowedError(f"risk.cut_fractions must lie in [0, 1]: {allowed}")
    destination = decisions.get("risk.freed_weight_destination")
    decisions.get("risk.trend_asset_set")
    decisions.get("risk.trend_selection_rule")

    def risk(event: dict[str, Any], decision: PMDecision, rules: Rules
             ) -> tuple[float, str | None]:
        size, reason = base(event, decision, rules)
        keep, node = most_severe(event.get(RISK_LLM_KEY, ()), allowed)
        new = min(size * keep, size)  # only cuts
        record({"pm_size": decision.requested_size, "base_size": size, "keep": keep,
                "set_by": node, "size": new, "freed_weight": size - new,
                "freed_to": destination if new < size else None})
        if new == 0 and size > 0:
            return 0.0, f"llm_action: {node} keeps 0"
        return new, reason

    return risk
