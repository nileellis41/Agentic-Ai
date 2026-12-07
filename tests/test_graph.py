"""Agents v2 control flow: the LangGraph run graph and the Bull/Bear/PM event graph."""

from datetime import datetime
from pathlib import Path

import pytest

from tc.agents.messages import Case, Evidence, PMDecision
from tc.control.event_graph import ALL_OFF, EventNodes, Rules, RuleViolationError, run_event
from tc.control.graph import TracingEnabledError, require_no_tracing, run_graph
from tc.control.orchestrator import run_pipeline
from tc.control.state import ORDER, RunState, RunStateStore

T0 = datetime(2024, 1, 2, 16, 0)


def _recording_steps(log: list[str], fail_at: RunState | None = None) -> dict:
    def make(state: RunState):
        def step() -> None:
            if state is fail_at:
                raise RuntimeError(f"boom at {state}")
            log.append(state.value)
        return step
    return {s: make(s) for s in ORDER}


@pytest.mark.parametrize("runner", [run_pipeline, run_graph])
def test_runners_agree_and_resume(runner, tmp_path: Path) -> None:
    store = RunStateStore(tmp_path / "s.json")
    log: list[str] = []
    with pytest.raises(RuntimeError, match="boom"):
        runner(store, _recording_steps(log, fail_at=RunState.SCORED), until=RunState.SIZED)
    assert store.load() is RunState.EVENTS_BUILT
    ran = runner(store, _recording_steps(log), until=RunState.SIZED)
    assert ran == [RunState.SCORED, RunState.AUDITED, RunState.SIZED]
    assert log == [s.value for s in ORDER]
    assert runner(store, _recording_steps(log), until=RunState.SIZED) == []


@pytest.mark.parametrize("runner", [run_pipeline, run_graph])
def test_missing_step_raises(runner, tmp_path: Path) -> None:
    steps = _recording_steps([])
    del steps[RunState.CHECKED]
    store = RunStateStore(tmp_path / "s.json")
    with pytest.raises(KeyError, match="CHECKED"):
        runner(store, steps, until=RunState.SIZED)
    assert store.load() is RunState.INGESTED


def test_tracing_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    with pytest.raises(TracingEnabledError):
        require_no_tracing()


# --- event graph with stub agents -------------------------------------------------------------


def _case(side: str, score: float) -> Case:
    return Case(side=side, score=score,
                evidence=(Evidence(name="x", value=score, z=score, weight=1.0, asof=T0),))


def _nodes(*, gate_ok: bool = True, bull: float = 1.0, bear: float = 0.2, risk: float = 0.5,
           m: float = 0.8, seen: dict | None = None) -> EventNodes:
    seen = seen if seen is not None else {}

    def pm(event, b, r, rules):
        seen["pm_rules"] = rules
        net = b.score - r.score
        return PMDecision(direction="long" if net > 0 else "flat", net=net,
                          requested_size=0.3 if net > 0 else 0.0, reason="stub")

    def risk_fn(event, decision, rules):
        seen["risk_rules"] = rules
        return risk, None

    return EventNodes(
        gate=lambda e: (gate_ok, "vix_below" if not gate_ok else "ok"),
        bull=lambda e: _case("bull", bull), bear=lambda e: _case("bear", bear),
        pm=pm, risk=risk_fn, audit=lambda e: m,
    )


def test_full_path_runs_bull_and_bear_in_parallel_then_pm() -> None:
    out = run_event(_nodes(), Rules(), {"symbol": "ACME"})
    assert out["trace"][0] == "gate"
    assert set(out["trace"][1:3]) == {"bull", "bear"}
    assert out["trace"][3:] == ["pm", "risk", "audit"]
    # risk wanted 0.5 but may only shrink the PM's 0.3; audit multiplies by 0.8
    assert out["risk_size"] == pytest.approx(0.3)
    assert out["final_size"] == pytest.approx(0.24)


def test_gate_fail_means_no_trade_and_no_agents() -> None:
    out = run_event(_nodes(gate_ok=False), Rules(), {"symbol": "ACME"})
    assert out["trace"] == ["gate", "no_trade"]
    assert out["final_size"] == 0.0 and out["no_trade"] == "gate:vix_below"


def test_rules_off_skips_gate_lets_risk_enlarge_and_drops_audit() -> None:
    seen: dict = {}
    out = run_event(_nodes(gate_ok=False, seen=seen), ALL_OFF, {"symbol": "ACME"})
    assert "gate" not in out["trace"]
    assert out["risk_size"] == pytest.approx(0.5) and out["m_contam"] == 1.0
    assert out["final_size"] == pytest.approx(0.5)
    assert seen["pm_rules"] == ALL_OFF and seen["risk_rules"] == ALL_OFF


def test_pm_flat_is_no_trade() -> None:
    out = run_event(_nodes(bull=0.1, bear=0.9), Rules(), {"symbol": "ACME"})
    assert out["final_size"] == 0.0 and out["no_trade"] == "pm_flat"


def test_integrity_rules_cannot_be_switched_off() -> None:
    with pytest.raises(ValueError):
        Rules(point_in_time=False)
    with pytest.raises(ValueError):
        Rules(holdout_seal=False)


def test_bad_agent_outputs_are_refused() -> None:
    nodes = _nodes()
    swapped = EventNodes(gate=nodes.gate, bull=lambda e: _case("bear", 1.0), bear=nodes.bear,
                         pm=nodes.pm, risk=nodes.risk, audit=nodes.audit)
    with pytest.raises(RuleViolationError, match="bull node"):
        run_event(swapped, Rules(), {})
    with pytest.raises(RuleViolationError, match="multiplier"):
        run_event(_nodes(m=1.5), Rules(), {})
    with pytest.raises(ValueError):
        Case(side="bull", score=-0.1, evidence=())
