"""Investigator variant on a scripted model and real parquet tools: no network, no LLM."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from tc.agents.agentic_analyst import AgentEvent, HoldoutSealedError, build_messages
from tc.agents.investigator import TOOL_LIMITS, InvestigatorRun, run_investigator
from tc.audit.mask import MaskMeta
from tc.config import Config
from tc.data.ingest import COMPANY_SIC, XBRL_FACTS
from tc.data.store import symbol_path, write_parquet
from tc.data.xbrl import FACT_SCHEMA
from tc.tools.data_tools import data_registry
from tc.tools.fundamentals_tool import register_fundamentals
from tc.tools.registry import ToolContext
from tests.test_agentic_analyst import ScriptedBackend

DECISION = datetime(2024, 7, 25, 9, 30)
DIGEST = json.dumps({"action": "digest", "facts": ["EPS beat"],
                     "open_questions": ["How did the stock trade into it?", "Fundamentals?"]})


def final(status: list[str]) -> str:
    return json.dumps({"action": "final", "question_status": status, "output": {
        "score": 0.3, "confidence": 0.6, "eps_actual": 1.0, "revenue_actual": None,
        "guidance_change": "none", "rationale": "Beat into weak tape.",
    }})


FINAL = final(["unanswered", "partly"])  # backed by FUND, the usual single call
FINAL_BOTH = final(["answered", "partly"])


def tool(question: int, name: str, **args: object) -> str:
    return json.dumps({"action": "tool", "question": question, "tool": name, "args": args})


FUND = tool(1, "company_fundamentals", symbol="ACME")
RETURNS = tool(0, "return_history", symbol="ACME", start="2024-07-01", end="2024-07-24")


def _fact(tag: str, end: date, val: float, filed: date, start: date | None) -> dict:
    return {"symbol": "ACME", "cik": 1, "taxonomy": "us-gaap", "tag": tag, "unit": "USD",
            "start": start, "end": end, "val": val, "form": "10-Q", "filed": filed, "accn": "a"}


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    days = [date(2024, 7, 1) + timedelta(i) for i in range(30)]
    write_parquet(pl.DataFrame({"symbol": "ACME", "date": days,
                                "close": [100.0 + i for i in range(30)]}),
                  symbol_path(root, "prices", "ACME"))
    write_parquet(pl.DataFrame([{"symbol": "ACME", "cik": 1, "sic": 5331,
                                 "sic_description": "Retail"}]),
                  symbol_path(root, COMPANY_SIC, "ACME"))
    q1, q2 = (date(2023, 1, 1), date(2023, 3, 31)), (date(2024, 1, 1), date(2024, 3, 31))
    rows = [
        _fact("Revenues", q1[1], 100.0, date(2023, 4, 30), q1[0]),
        _fact("Revenues", q2[1], 110.0, date(2024, 4, 30), q2[0]),
        # The reported quarter, filed on the decision date: must not appear.
        _fact("Revenues", date(2024, 6, 30), 999.0, DECISION.date(), date(2024, 4, 1)),
        _fact("Revenues", date(2023, 6, 30), 100.0, date(2023, 7, 30), date(2023, 4, 1)),
    ]
    write_parquet(pl.DataFrame(rows, schema=FACT_SCHEMA), symbol_path(root, XBRL_FACTS, "ACME"))
    return root


def _registry(cfg: Config):  # noqa: ANN202
    return register_fundamentals(data_registry(TOOL_LIMITS), cfg.financials)


def _run(cfg: Config, data_dir: Path, replies: list[str]) -> tuple[InvestigatorRun,
                                                                     ScriptedBackend]:
    backend = ScriptedBackend(replies)
    run = run_investigator(
        AgentEvent(symbol="ACME", decision_ts=DECISION, document="ACME beat."),
        backend=backend, registry=_registry(cfg), arm=cfg.agentic_analyst, cfg=cfg.investigator,
        holdout_year=cfg.holdout_year, data_dir=data_dir,
    )
    return run, backend


def _last_note(backend: ScriptedBackend, step: int) -> str:
    """The user message the model saw at `step` (0-based)."""
    return backend.seen[step][-1]["content"]


def test_digest_then_model_chosen_tools_then_score(cfg: Config, data_dir: Path) -> None:
    run, backend = _run(cfg, data_dir, [DIGEST, RETURNS, FUND, FINAL_BOTH])
    assert run.output is not None and run.output.score == 0.3
    assert run.digest is not None and len(run.digest.open_questions) == 2
    assert [c.tool for c in run.tool_calls] == ["return_history", "company_fundamentals"]
    assert [c.status for c in run.tool_calls] == ["ok", "ok"]
    assert run.call_questions == [0, 1]
    assert run.question_status == ["answered", "partly"] and run.corrections == 0
    assert "company_fundamentals" in backend.seen[0][0]["content"]  # offered in the prompt


def test_prompt_states_what_tools_cannot_answer(cfg: Config, data_dir: Path) -> None:
    _, backend = _run(cfg, data_dir, [DIGEST, FUND, FINAL])
    system = backend.seen[0][0]["content"]
    assert "No forward estimates, no guidance consensus" in system
    assert "No tool has conference call transcripts" in system


def test_plain_agent_tool_descriptions_are_unchanged(cfg: Config) -> None:
    event = AgentEvent(symbol="ACME", decision_ts=DECISION, document="x")
    text = json.dumps(build_messages(event, data_registry(), cfg.agentic_analyst))
    assert "No forward estimates" not in text


def test_unknown_tool_limit_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown tools"):
        data_registry({"no_such_tool": "x"})


def test_answered_without_a_backing_call_is_sent_back(cfg: Config, data_dir: Path) -> None:
    """The pilot's over-claim: a question marked answered that no tool call served."""
    run, backend = _run(cfg, data_dir, [DIGEST, FUND, FINAL_BOTH, FINAL])
    assert run.output is not None and run.question_status == ["unanswered", "partly"]
    assert "Question(s) [0]" in _last_note(backend, 3) and run.corrections == 1


def test_failed_tool_call_does_not_back_a_question(cfg: Config, data_dir: Path) -> None:
    missing = tool(0, "company_fundamentals", symbol="NOPE")  # not_found
    run, backend = _run(cfg, data_dir, [DIGEST, missing, FUND, FINAL_BOTH, FINAL])
    assert run.tool_calls[0].status == "not_found"
    assert "Question(s) [0]" in _last_note(backend, 4) and run.output is not None


def test_fundamentals_tool_is_point_in_time(cfg: Config, data_dir: Path) -> None:
    run, _ = _run(cfg, data_dir, [DIGEST, FUND, FINAL])
    payload = json.loads(run.transcript[-2]["content"].split(": ", 1)[1])
    assert payload["industry"] == "retail"
    assert payload["quarter_end"] == "2024-03-31"  # not the quarter filed on decision day
    rev = next(k for k in payload["kpis"] if k["name"] == "rev_growth")
    assert rev["value"] == pytest.approx(0.10) and rev["direction"] == "higher is better"


def test_tool_before_digest_is_corrected(cfg: Config, data_dir: Path) -> None:
    run, backend = _run(cfg, data_dir, [FUND, DIGEST, FUND, FINAL])
    assert run.output is not None and len(run.tool_calls) == 1  # the pre-digest call never ran
    assert "Start with the digest" in _last_note(backend, 1)


def test_run_fails_after_max_corrections(cfg: Config, data_dir: Path) -> None:
    n = cfg.investigator.max_corrections
    run, _ = _run(cfg, data_dir, [FUND] * (n + 1))
    assert run.output is None and run.failure == "schema" and run.corrections == n


def test_final_must_cover_every_question(cfg: Config, data_dir: Path) -> None:
    short = final(["partly"])
    n = cfg.investigator.max_corrections
    run, backend = _run(cfg, data_dir, [DIGEST, FUND, *[short] * (n + 1)])
    assert run.output is None and run.failure == "schema"
    assert "exactly 2 entries" in _last_note(backend, 3)


def test_bad_question_index_is_rejected(cfg: Config, data_dir: Path) -> None:
    bad = tool(5, "company_fundamentals", symbol="ACME")
    run, backend = _run(cfg, data_dir, [DIGEST, bad, FUND, FINAL])
    assert run.output is not None and run.call_questions == [1]
    assert "index from 0 to 1" in _last_note(backend, 2)


def test_tool_budget_is_enforced(cfg: Config, data_dir: Path) -> None:
    n = cfg.investigator.max_tool_calls
    run, backend = _run(cfg, data_dir, [DIGEST, *[FUND] * (n + 1), FINAL])
    assert len(run.tool_calls) == n and run.output is not None
    assert "No tool calls left" in backend.seen[-1][-1]["content"]


def test_two_objects_in_one_reply_get_a_specific_correction(cfg: Config, data_dir: Path) -> None:
    """The first live pilot: digest and final in one reply, skipping the investigation."""
    run, backend = _run(cfg, data_dir, [DIGEST + "\n" + FINAL, DIGEST, FUND, FINAL])
    assert run.output is not None and len(run.tool_calls) == 1
    assert "more than one JSON object" in _last_note(backend, 1)


def test_digest_plus_tool_in_one_reply_is_asked_for_the_digest(cfg: Config, data_dir: Path) -> None:
    """Pilot failure (CSCO, ADBE): digest and first tool call together."""
    run, backend = _run(cfg, data_dir, [DIGEST + "\n\n" + FUND, DIGEST, FUND, FINAL])
    assert run.output is not None and len(run.tool_calls) == 1
    assert "Resend the digest object alone" in _last_note(backend, 1)


def test_final_before_any_tool_call_is_refused(cfg: Config, data_dir: Path) -> None:
    assert cfg.investigator.min_tool_calls >= 1
    run, backend = _run(cfg, data_dir, [DIGEST, FINAL, FUND, FINAL])
    assert run.output is not None and len(run.tool_calls) == 1
    assert "Investigate first" in _last_note(backend, 2)


def test_refuses_masked_and_holdout(cfg: Config, data_dir: Path) -> None:
    common = {"backend": ScriptedBackend([]), "registry": _registry(cfg),
              "arm": cfg.agentic_analyst, "cfg": cfg.investigator,
              "holdout_year": cfg.holdout_year, "data_dir": data_dir}
    meta = MaskMeta(ticker="ACME", names=("Acme",), products=(), executives=())
    with pytest.raises(ValueError, match="unmasked only"):
        run_investigator(AgentEvent(symbol="ACME", decision_ts=DECISION, document="x",
                                    mask_meta=meta), **common)
    with pytest.raises(HoldoutSealedError):
        run_investigator(AgentEvent(symbol="ACME", decision_ts=datetime(2025, 1, 30, 9, 30),
                                    document="x"), **common)


def test_tool_context_has_no_symbol_lock() -> None:
    """Unmasked: the agent may look at peers, as the plain agent can."""
    ctx = ToolContext(decision_ts=DECISION, holdout_year=2025, data_dir=Path("."),
                      max_chars=10, max_rows=10)
    assert ctx.event_symbol is None
