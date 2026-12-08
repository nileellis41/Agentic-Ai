"""Spec compliance checks (docs/agents_v2.md sections 2-4; C1, 2026-12-08)."""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from tc.agents.books import columns, make_highvol_gate, make_nodes, no_llm_audit
from tc.agents.cases import Scaler
from tc.agents.messages import PMDecision
from tc.agents.pm import PMParams
from tc.control.event_graph import EventNodes, Rules, run_event

T = datetime(2018, 6, 1, 16, 0)


def _nodes() -> EventNodes:
    cols = columns("equity")
    sc = Scaler(mean=dict.fromkeys(cols, 0.0), std=dict.fromkeys(cols, 1.0),
                n=dict.fromkeys(cols, 100), window=("2017-01-01", "2019-12-31"))
    return make_nodes("equity", sc, PMParams(book="equity", band=0.5), make_highvol_gate(18.0),
                      asof_col="decision_ts")


def _event() -> dict:
    return {"symbol": "ACME", "decision_ts": T, "vix": 25.0, "rv_20": 0.02, "react_norm": 1.5,
            "ret_20d_pre": 1.5, "nested": {"a": [1, 2]}}


def test_nodes_do_not_edit_the_event_in_place() -> None:
    e = _event()
    before = copy.deepcopy(e)
    run_event(_nodes(), Rules(), e)
    assert e == before


def test_node_order_gate_cases_pm_risk_audit_book() -> None:
    out = run_event(_nodes(), Rules(), _event())
    t = out["trace"]
    assert t[0] == "gate" and set(t[1:3]) == {"bull", "bear"} and t[3:] == ["pm", "risk", "audit"]
    assert "book" in out  # the book node ran last (it writes its own field)


def test_risk_manager_cannot_enlarge_even_if_its_rule_function_tries() -> None:
    n = _nodes()
    greedy = EventNodes(gate=n.gate, bull=n.bull, bear=n.bear, pm=n.pm,
                        risk=lambda e, d, r: (d.requested_size * 10, None), audit=n.audit)
    out = run_event(greedy, Rules(), _event())
    assert out["final_size"] <= out["decision"].requested_size


def test_auditor_is_inactive_without_llm_evidence() -> None:
    assert no_llm_audit(_event()) == 1.0
    out = run_event(_nodes(), Rules(), _event())
    assert out["m_contam"] == 1.0


def test_pm_decision_is_typed() -> None:
    out = run_event(_nodes(), Rules(), _event())
    assert isinstance(out["decision"], PMDecision)
    with pytest.raises(ValueError):
        PMDecision(direction="sideways", net=0.0, requested_size=0.0, reason="x")
