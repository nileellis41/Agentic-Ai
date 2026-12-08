"""Risk Manager actions from the LLM nodes (rules: Nile 2026-12-07): the most severe action
applies, actions only cut, freed weight goes to the trend sleeve (rule still pending)."""

from __future__ import annotations

import pytest

import decisions
from tc.agents.messages import PMDecision
from tc.agents.risk_actions import (
    ActionNotAllowedError,
    keep_share,
    make_action_risk,
    most_severe,
)
from tc.control.event_graph import RISK_LLM_KEY, Rules

ALLOWED = [0.0, 0.5]  # the approved risk.cut_fractions (shares kept)
PM = PMDecision(direction="long", net=0.4, requested_size=0.08, reason="test")


def _res(node: str, action: object) -> dict:
    return {"node": node, "action": action}


def _base(event, decision, rules):  # noqa: ANN001, ANN202
    return decision.requested_size, None


@pytest.fixture
def trend(register):  # noqa: ANN001, ANN201
    register.set({"risk.trend_asset_set": "test assets", "risk.trend_selection_rule": "test rule"})
    return register


def test_keep_share() -> None:
    assert keep_share("hold", ALLOWED) == 1.0
    assert keep_share(0.5, ALLOWED) == 0.5 and keep_share(0.0, ALLOWED) == 0.0
    for bad in (0.7, 1.5, "cut", True, None):
        with pytest.raises(ActionNotAllowedError):
            keep_share(bad, ALLOWED)


def test_most_severe_action_wins() -> None:
    res = [_res("alert_explainer", "hold"), _res("event_classifier", 0.5),
           _res("text_features", {"going_concern": 0.0, "tone_change": "hold"})]
    assert most_severe(res, ALLOWED) == (0.0, "text_features.going_concern")
    assert most_severe([_res("a", "hold"), _res("b", 0.5)], ALLOWED) == (0.5, "b")


def test_no_action_keeps_the_pm_size() -> None:
    res = [_res("alert_explainer", None), {"node": "event_classifier", "action": None}]
    assert most_severe(res, ALLOWED) == (1.0, None)
    assert most_severe([], ALLOWED) == (1.0, None)


def test_risk_node_only_cuts_and_records_freed_weight(trend) -> None:  # noqa: ANN001
    log: list = []
    risk = make_action_risk(_base, record=log.append)
    size, why = risk({RISK_LLM_KEY: (_res("event_classifier", 0.5),)}, PM, Rules())
    assert size == pytest.approx(0.04) and why is None
    assert log[0]["freed_weight"] == pytest.approx(0.04)
    assert log[0]["freed_to"] == "trending_alternative"
    size, why = risk({RISK_LLM_KEY: (_res("event_classifier", 0.0),)}, PM, Rules())
    assert size == 0.0 and why.startswith("llm_action")
    size, _ = risk({RISK_LLM_KEY: (_res("alert_explainer", "hold"),)}, PM, Rules())
    assert size == pytest.approx(0.08) and log[-1]["freed_to"] is None


def test_risk_node_blocked_while_trend_rule_pending(register) -> None:  # noqa: ANN001
    # risk.trend_selection_rule is approved since 2026-12-08: the guard is tested on a register
    # where it is pending again
    register.make_pending("risk.trend_selection_rule")
    with pytest.raises(decisions.DecisionPending, match="trend"):
        make_action_risk(_base, record=lambda r: None)


def test_cut_fractions_are_nile_approved_shares_kept() -> None:
    import yaml

    from tests.conftest import SHIPPED_REGISTER
    e = yaml.safe_load(SHIPPED_REGISTER.read_text(encoding="utf-8"))["risk"]["cut_fractions"]
    assert e["status"] == "approved" and e["by"] == "nile" and e["value"] == ALLOWED
