"""LEGACY LLM Risk Manager (docs/agents_v2.md section 8; retired 2026-12-07). Kept so the
retired node's behaviour can still be checked; it is refused in the graph."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import polars as pl
import pytest

import decisions
from tc.agents.legacy.llm_risk import (
    NO_VALID_ANSWER,
    LegacyNodeError,
    RiskConfigError,
    Template,
    check_levels,
    make_llm_risk,
    make_llm_risk_from_register,
    parse,
    require_ready,
    unset_decisions,
)
from tc.agents.legacy.macro_context import MacroInputsCfg, MacroSources, macro_fields, minutes_body
from tc.agents.messages import Case, Evidence, PMDecision
from tc.control.event_graph import RISK_BULL_KEY, EventNodes, Rules, run_event
from tc.llm.backend import Completion

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2024, 8, 2, 16, 0)
LEVELS = [1.0, 0.5, 0.0]  # test values only; the real ones are the user's (config is null)
MACRO_CFG = MacroInputsCfg(fed_doc_max_days=60, fed_doc_chars=500, fed_speech_days=7,
                           fed_speech_chars=200, fed_speech_max=5, vix_change_weeks=4)


class FakeBackend:
    model = "fake/model"

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.seen: list[list[dict]] = []

    def complete(self, messages):  # noqa: ANN001, ANN201
        self.seen.append(messages)
        return Completion(text=self.reply, input_tokens=10, output_tokens=5, finish_reason="stop")


def _case(side: str, score: float) -> Case:
    return Case(side=side, score=score,
                evidence=(Evidence(name=f"{side}_x", value=score, z=score, weight=1.0, asof=T0),))


def _ctx(event: dict) -> dict[str, str]:
    return {"fed_documents": "FOMC text", "regime": "Reflation", "vix": "23.4", "rates": "n/a",
            "macro_news": "n/a"}


def _template() -> Template:
    return Template.load(ROOT / "docs/prompts/risk_manager_llm.md")


def _nodes(risk) -> EventNodes:  # noqa: ANN001
    def pm(event, b, r, rules):  # noqa: ANN001, ANN202
        return PMDecision(direction="risk_on", net=b.score - r.score, requested_size=1.0,
                          reason="net above band")
    return EventNodes(gate=lambda e: (True, "alert"), bull=lambda e: _case("bull", 0.8),
                      bear=lambda e: _case("bear", 0.3), pm=pm, risk=risk, audit=lambda e: 1.0)


def _reply(keep: float) -> str:
    return json.dumps({"keep_fraction": keep, "evidence": ["VIX 23.4"], "reason": "stress"})


def test_llm_risk_can_cut_and_sees_both_cases_and_macro() -> None:
    be, log = FakeBackend(_reply(0.5)), []
    risk = make_llm_risk(be, _template(), _ctx, LEVELS, invalid_keep=1.0, asof_col="asof", record=log.append)
    out = run_event(_nodes(risk), Rules(highvol_gate=False), {"asof": T0})
    assert out["trace"][-3:] == ["pm", "risk", "audit"]
    assert out["final_size"] == pytest.approx(0.5)
    user = be.seen[0][1]["content"]
    assert "bull_x" in user and "bear_x" in user and "FOMC text" in user and "23.4" in user
    assert log[0]["keep_fraction"] == 0.5 and log[0]["parsed"]["evidence"] == ["VIX 23.4"]


def test_llm_risk_can_never_enlarge() -> None:
    risk = make_llm_risk(FakeBackend(_reply(1.0)), _template(), _ctx, LEVELS, invalid_keep=1.0, asof_col="asof",
                         record=lambda r: None)
    out = run_event(_nodes(risk), Rules(highvol_gate=False), {"asof": T0})
    assert out["final_size"] == pytest.approx(1.0)  # keep 1.0 = PM's size, no more


def test_invalid_answer_keeps_pm_size_and_is_logged() -> None:
    log: list = []
    risk = make_llm_risk(FakeBackend("I think we should cut"), _template(), _ctx, LEVELS, invalid_keep=1.0,
                         asof_col="asof", record=log.append)
    out = run_event(_nodes(risk), Rules(highvol_gate=False), {"asof": T0})
    assert out["final_size"] == pytest.approx(1.0) and log[0]["parsed"] is None


def test_full_cut_reports_reason() -> None:
    risk = make_llm_risk(FakeBackend(_reply(0.0)), _template(), _ctx, LEVELS, invalid_keep=1.0, asof_col="asof",
                         record=lambda r: None)
    out = run_event(_nodes(risk), Rules(highvol_gate=False), {"asof": T0})
    assert out["final_size"] == 0.0 and out["no_trade"].startswith("risk_llm")
    assert NO_VALID_ANSWER != out["no_trade"]


def test_quant_risk_still_works_and_gets_cases() -> None:
    seen = {}

    def quant(event, decision, rules):  # noqa: ANN001, ANN202
        seen["has_cases"] = RISK_BULL_KEY in event
        return decision.requested_size, None
    out = run_event(_nodes(quant), Rules(highvol_gate=False), {"asof": T0})
    assert out["final_size"] == pytest.approx(1.0) and seen["has_cases"]


@pytest.mark.parametrize("text,ok", [
    ('{"keep_fraction": 0.5, "evidence": [], "reason": "x"}', True),
    ('```json\n{"keep_fraction": 1, "evidence": ["a"], "reason": "x"}\n```', True),
    ('{"keep_fraction": 0.7, "evidence": [], "reason": "x"}', False),  # not an allowed level
    ('{"keep_fraction": 0.5, "evidence": [], "reason": "x", "extra": 1}', False),
    ('{"keep_fraction": "half", "evidence": [], "reason": "x"}', False),
    ('{"keep_fraction": 0.5, "evidence": "a", "reason": "x"}', False),
])
def test_parse(text: str, ok: bool) -> None:
    assert (parse(text, check_levels(LEVELS)) is not None) is ok


def test_levels_must_be_set_by_user() -> None:
    with pytest.raises(RiskConfigError, match="user"):
        check_levels(None)
    with pytest.raises(RiskConfigError):
        check_levels([0.5, 0.0])  # no 1.0 = could never keep the PM's decision
    with pytest.raises(RiskConfigError):
        check_levels([1.0, 1.5])


def test_register_refuses_until_user_sets_rules() -> None:
    missing = unset_decisions()
    assert "graph.gate.thresholds" in missing and "risk.cut_fractions" not in missing
    assert "risk.freed_weight_destination" not in missing  # approved by Nile 2026-12-07
    with pytest.raises(decisions.DecisionPending):
        require_ready()
    with pytest.raises(LegacyNodeError):  # the LLM may not set size (approved 2026-12-07)
        make_llm_risk_from_register(FakeBackend(_reply(1.0)), _template(), _ctx,
                                    asof_col="asof", record=lambda r: None)


def test_retired_keys_are_refused() -> None:
    """llm_risk.* are status: retired (2026-12-07): the register gives nothing to this node."""
    with pytest.raises(decisions.DecisionPending, match="retired"):
        make_llm_risk(FakeBackend("x"), _template(), _ctx, LEVELS, asof_col="asof",
                      record=lambda r: None)
    with pytest.raises(decisions.DecisionPending, match="retired"):
        MacroInputsCfg.from_register()


def test_template_fields_match() -> None:
    fields = {"decision_date": "d", "pm_direction": "x", "pm_size": "1", "pm_reason": "r",
              "bull_case": "b", "bear_case": "b", "keep_fractions": "1", **_ctx({})}
    msgs = _template().render(fields)
    assert "<<" not in msgs[0]["content"] + msgs[1]["content"]
    with pytest.raises(ValueError):
        _template().render({k: v for k, v in fields.items() if k != "vix"})


# --- macro inputs ------------------------------------------------------------------------------


def _sources() -> MacroSources:
    fed = pl.DataFrame({
        "doc_type": ["minutes", "statement", "speech", "statement"],
        "release_ts_utc": [datetime(2024, 7, 3, 18), datetime(2024, 7, 31, 18),
                           datetime(2024, 8, 1, 15), datetime(2025, 3, 1, 18)],
        "speaker": [None, None, "Waller", None], "title": [None, None, "Outlook", None],
        "text": ["Attendance: A, B, C. Developments in Financial Markets: easing.",
                 "Statement text", "Speech text", "SEALED 2025"],
    })
    regime = pl.DataFrame({"date": [date(2024, 7, 26)], "label": ["Reflation"],
                           "growth": [0.1], "inflation": [1.3], "core_pce_6m": [3.4],
                           "breakeven": [1.9]})
    vix = pl.DataFrame({"date": [date(2024, 7, 5), date(2024, 8, 2)], "vix": [12.5, 23.4]})
    return MacroSources.from_frames(fed, regime, vix)


def test_minutes_skip_attendee_list() -> None:
    assert minutes_body("Names... Developments in Financial Markets x").startswith("Developments")
    assert minutes_body("no marker") == "no marker"


def test_macro_fields_point_in_time_and_sealed() -> None:
    f = macro_fields(_sources(), datetime(2024, 8, 2, 16, 0), MACRO_CFG)
    assert "Attendance" not in f["fed_documents"]
    assert "Developments in Financial Markets" in f["fed_documents"]
    assert "Speech by Waller" in f["fed_documents"] and "SEALED" not in f["fed_documents"]
    assert f["vix"].startswith("23.4") and "Reflation" in f["regime"]
    assert "not available" in f["rates"]
    early = macro_fields(_sources(), datetime(2024, 7, 31, 12, 0), MACRO_CFG)
    assert "Statement text" not in early["fed_documents"]  # released after the decision time
