"""State machine, gates, router, orchestrator and the fixed Analyst."""

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import polars as pl
import pytest

from tc.agents.analyst import build_document, retrieve_releases, score_document
from tc.config import Config, UnsetConfigError, require_set
from tc.control.gates import (
    CostMeter,
    GateError,
    SchemaBreaker,
    require_phase2_confirmed,
    require_sealed_holdout,
)
from tc.control.orchestrator import run_pipeline
from tc.control.pipeline import score_events
from tc.control.router import MissingCutoffError, load_cutoff, tag_period
from tc.control.state import ORDER, RunState, RunStateStore, TransitionError
from tc.data.cache import DiskCache
from tc.llm.backend import CachedBackend, Completion, Message

GOOD = json.dumps({"score": 0.3, "confidence": 0.6, "eps_actual": 1.1, "revenue_actual": None,
                   "guidance_change": "none", "rationale": "ok"})


@dataclass
class Fixed:
    reply: str = GOOD
    model: str = "fixed-v1"
    calls: list[list[Message]] = field(default_factory=list)

    def complete(self, messages: list[Message]) -> Completion:
        self.calls.append(list(messages))
        return Completion(text=self.reply, input_tokens=1000, output_tokens=100)


def test_transitions(tmp_path: Path) -> None:
    store = RunStateStore(tmp_path / "s.json")
    assert store.load() is None
    with pytest.raises(TransitionError):
        store.advance(RunState.CHECKED)
    store.advance(RunState.INGESTED)
    store.advance(RunState.CHECKED)
    with pytest.raises(TransitionError):
        store.advance(RunState.SCORED)
    with pytest.raises(TransitionError):
        store.advance(RunState.INGESTED)
    assert store.load() is RunState.CHECKED


def test_orchestrator_resumes_after_failure(tmp_path: Path) -> None:
    store = RunStateStore(tmp_path / "s.json")
    ran: list[str] = []
    fail = {"on": True}

    def boom() -> None:
        if fail["on"]:
            raise GateError("stop")
        ran.append("EVENTS_BUILT")

    steps = {s: (lambda s=s: ran.append(s.value)) for s in ORDER}
    steps[RunState.EVENTS_BUILT] = boom
    with pytest.raises(GateError):
        run_pipeline(store, steps, until=RunState.SIZED)
    assert store.load() is RunState.CHECKED
    fail["on"] = False
    ran.clear()
    assert run_pipeline(store, steps, until=RunState.SCORED) == [
        RunState.EVENTS_BUILT, RunState.SCORED,
    ]
    assert ran == ["EVENTS_BUILT", "SCORED"]


@pytest.mark.parametrize(
    "text", ["", "no front matter", "---\nconfirmed: false\n---\n", "---\nother: 1\n---\n",
             "---\n---\nconfirmed: true\n"],
)
def test_phase2_gate_blocks(tmp_path: Path, text: str) -> None:
    report = tmp_path / "data_checks.md"
    report.write_text(text, encoding="utf-8")
    with pytest.raises(GateError):
        require_phase2_confirmed(report)


def test_phase2_gate_blocks_missing_and_passes_confirmed(tmp_path: Path) -> None:
    report = tmp_path / "data_checks.md"
    with pytest.raises(GateError):
        require_phase2_confirmed(report)
    report.write_text("---\nconfirmed: true\n---\nbody\n", encoding="utf-8")
    require_phase2_confirmed(report)


def test_holdout_gate() -> None:
    df = pl.DataFrame({"holdout": [True], "ret_reaction": [0.1], "ret_tradable": [None],
                       "ret_drift": [None]}, schema_overrides={"ret_tradable": pl.Float64,
                                                               "ret_drift": pl.Float64})
    with pytest.raises(GateError):
        require_sealed_holdout(df, unsealed=False)
    require_sealed_holdout(df, unsealed=True)


def test_cost_cap_and_null_prices() -> None:
    meter = CostMeter(1.0, 1.0, 1.0, 1.25, 0.1)
    meter.add(100_000, 0)
    with pytest.raises(GateError, match="cap"):
        meter.add(1_000_000, 0)
    with pytest.raises(GateError, match="null"):
        CostMeter(1.0, None, None, 1.25, 0.1).add(1, 1)


def test_schema_breaker_waits_for_min_events() -> None:
    breaker = SchemaBreaker(threshold=0.1, min_events=3)
    breaker.record(False)
    breaker.record(True)
    with pytest.raises(GateError):
        breaker.record(True)


def test_router_fails_on_missing_cutoff(tmp_path: Path) -> None:
    path = tmp_path / "cutoffs.yaml"
    with pytest.raises(MissingCutoffError):
        load_cutoff(path, "m")
    path.write_text("other: 2023-10-01\n", encoding="utf-8")
    with pytest.raises(MissingCutoffError):
        load_cutoff(path, "m")
    path.write_text("m: 2023-10-01\n", encoding="utf-8")
    cutoff = load_cutoff(path, "m")
    assert cutoff == date(2023, 10, 1)
    df = pl.DataFrame({"decision_ts": [datetime(2023, 10, 1, 9, 30), datetime(2023, 10, 2, 9, 30)]})
    assert tag_period(df, cutoff)["period"].to_list() == ["pre", "post"]


def test_require_set_names_the_field() -> None:
    with pytest.raises(UnsetConfigError, match="risk.target_vol"):
        require_set(None, "risk.target_vol")
    assert require_set(0, "x") == 0


def _filings() -> pl.DataFrame:
    return pl.DataFrame({
        "symbol": ["A", "A", "A"], "accession": ["q1", "q2", "q3"],
        "acceptance_et": [datetime(2019, 1, 1), datetime(2019, 4, 1), datetime(2019, 7, 1)],
        "exhibit_status": ["ok"] * 3, "text": ["ONE", "TWO", "THREE"],
    })


def test_retrieval_never_returns_a_later_release() -> None:
    current, prior = retrieve_releases(_filings(), {"symbol": "A", "accession": "q2"})
    assert (current, prior) == ("TWO", "ONE")
    assert retrieve_releases(_filings(), {"symbol": "A", "accession": "zz"}) is None


def test_document_records_truncation() -> None:
    event = {"eps_estimated": 1.0, "revenue_estimated": 2.0}
    doc = build_document(event, "x" * 100, None, 60)
    assert doc.truncated and "Consensus EPS: 1.0" in doc.text
    assert not build_document(event, "x", "y", 60).truncated


def test_analyst_has_no_tools_and_one_call() -> None:
    backend = Fixed()
    run = score_document("release", backend)
    assert len(backend.calls) == 1 and run.output is not None and run.output.score == 0.3
    assert "tool" not in backend.calls[0][0]["content"].lower()
    assert "coverage" not in backend.calls[0][0]["content"].lower()


def test_analyst_fails_after_one_retry() -> None:
    backend = Fixed(reply="nope")
    run = score_document("release", backend)
    assert run.output is None and len(backend.calls) == 2 and len(run.raw) == 2


def _priced(cfg: Config) -> Config:
    return cfg.model_copy(update={"control": cfg.control.model_copy(
        update={"input_usd_per_mtok": 0.0, "output_usd_per_mtok": 0.0})})


def _events() -> pl.DataFrame:
    return pl.DataFrame({
        "symbol": ["A", "A"], "accession": ["q2", "missing"], "eps_estimated": [1.0, 1.0],
        "revenue_estimated": [2.0, 2.0],
    })


def test_second_scoring_run_makes_zero_calls(tmp_path: Path, cfg: Config) -> None:
    priced, cache = _priced(cfg), DiskCache(tmp_path / "llm")
    first = CachedBackend(Fixed(), cache)
    one = score_events(_events(), _filings(), first, priced)
    second = CachedBackend(Fixed(), cache)
    two = score_events(_events(), _filings(), second, priced)
    assert (first.calls, second.calls, second.cache_hits) == (1, 0, 1)
    assert one.equals(two)
    assert one["status"].to_list() == ["ok", "no_document"]


def test_scoring_stops_when_prices_are_unset(tmp_path: Path, cfg: Config) -> None:
    backend = CachedBackend(Fixed(), DiskCache(tmp_path / "llm"))
    control = cfg.control.model_copy(update={"input_usd_per_mtok": None})
    with pytest.raises(GateError, match="null"):
        score_events(_events(), _filings(), backend, cfg.model_copy(update={"control": control}))
