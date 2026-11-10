"""All-tools variant and prompt-cache accounting: scripted model, real parquet tools, no network."""

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest

from tc.agents.agentic_analyst import AgentEvent, HoldoutSealedError
from tc.agents.full_evidence import FullEvidenceRun, run_full_evidence
from tc.audit.mask import MaskMeta
from tc.config import Config
from tc.control.gates import CostMeter
from tc.control.pipeline import _charge
from tc.data.cache import DiskCache
from tc.data.store import symbol_path, write_parquet
from tc.llm.backend import AnthropicBackend, CachedBackend, Completion, Message

DECISION = datetime(2019, 7, 24, 9, 30)
SCORE = json.dumps({
    "score": -0.3, "confidence": 0.6, "eps_actual": 1.42, "revenue_actual": 5.1e9,
    "guidance_change": "lowered", "rationale": "Miss and cut.",
})


@dataclass
class ScriptedBackend:
    replies: list[str]
    model: str = "scripted-v1"
    seen: list[list[Message]] = field(default_factory=list)

    def complete(self, messages: list[Message]) -> Completion:
        self.seen.append(list(messages))
        return Completion(text=self.replies[len(self.seen) - 1], input_tokens=100, output_tokens=10)


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    days = [date(2019, 5, 1) + timedelta(i) for i in range(100)]  # runs past the decision date
    write_parquet(
        pl.DataFrame({"symbol": "ACME", "date": days, "close": [100.0 + i for i in range(100)]}),
        symbol_path(root, "prices", "ACME"),
    )
    accepted = [datetime(2018, 10, 23, 16, 5), datetime(2019, 1, 22, 16, 5),
                datetime(2019, 4, 23, 16, 5), datetime(2019, 7, 23, 16, 5),
                datetime(2019, 10, 22, 16, 5)]
    write_parquet(
        pl.DataFrame({
            "symbol": "ACME",
            "accession": ["q3-18", "q4-18", "q1", "current", "future"],
            "acceptance_et": accepted,
            "exhibit_status": ["ok"] * 5,
            "text": ["Q3 2018 RELEASE", "Q4 2018 RELEASE ACME Corp", "Q1 RELEASE",
                     "CURRENT RELEASE", "FUTURE RELEASE"],
        }),
        symbol_path(root, "edgar_8k", "ACME"),
    )
    write_parquet(
        pl.DataFrame({
            "symbol": "ACME",
            "date": [date(2019, 4, 23), date(2019, 7, 24), date(2019, 10, 22)],
            "fiscal_period": ["Q1", "Q2", "Q3"], "fiscal_year": [2019, 2019, 2019],
            "eps_actual": [1.0, 1.42, 9.99], "eps_estimated": [1.0, 1.3, 1.5],
            "revenue_actual": [4e9, 5.1e9, 9e9], "revenue_estimated": [4e9, 5e9, 6e9],
        }),
        symbol_path(root, "fmp_earnings", "ACME"),
    )
    return root


def go(cfg: Config, data_dir: Path, backend: ScriptedBackend, *, masked: bool = False,
       decision: datetime = DECISION) -> FullEvidenceRun:
    meta = MaskMeta(ticker="ACME", names=("ACME Corp",), products=(), executives=())
    event = AgentEvent(symbol="ACME", decision_ts=decision, document="THE RELEASE",
                       mask_meta=meta if masked else None)
    return run_full_evidence(
        event, backend=backend, cfg=cfg.agentic_analyst, evidence=cfg.full_evidence,
        holdout_year=2025, data_dir=data_dir,
    )


def test_unmasked_calls_every_data_tool_then_scores_once(cfg: Config, data_dir: Path) -> None:
    backend = ScriptedBackend([SCORE])
    run = go(cfg, data_dir, backend)
    assert [c.tool for c in run.tool_calls] == [
        "list_releases", "read_release", "earnings_history", "return_history"]
    assert all(c.status == "ok" for c in run.tool_calls)
    assert len(backend.seen) == 1 and run.output is not None and run.output.score == -0.3
    user = backend.seen[0][1]["content"]
    # the older release is the one before the two the document already holds
    assert "Q4 2018 RELEASE" in user and "Q1 RELEASE" not in user
    assert "FUTURE RELEASE" not in user and "9.99" not in user and "2019-07-24" not in user
    assert "current time is 2019-07-24" in backend.seen[0][0]["content"]


def test_masked_uses_only_masked_tools_and_no_dates(cfg: Config, data_dir: Path) -> None:
    backend = ScriptedBackend([SCORE])
    run = go(cfg, data_dir, backend, masked=True)
    assert [c.tool for c in run.tool_calls] == ["prior_release", "past_surprises", "recent_returns"]
    assert run.masked and run.output is not None
    system, user = backend.seen[0][0]["content"], backend.seen[0][1]["content"]
    assert "current time" not in system
    assert "ACME" not in user and "2019" not in user and "2018" not in user


def test_short_history_skips_read_release(cfg: Config, data_dir: Path) -> None:
    run = go(cfg, data_dir, ScriptedBackend([SCORE]), decision=datetime(2019, 1, 23, 9, 30))
    assert "read_release" not in [c.tool for c in run.tool_calls]


def test_two_bad_replies_fail_without_salvage(cfg: Config, data_dir: Path) -> None:
    run = go(cfg, data_dir, ScriptedBackend(["not json", '{"score": 2}']))
    assert run.output is None and run.failure == "schema" and len(run.raw) == 2


def test_holdout_event_is_refused(cfg: Config, data_dir: Path) -> None:
    with pytest.raises(HoldoutSealedError):
        go(cfg, data_dir, ScriptedBackend([SCORE]), decision=datetime(2025, 2, 3, 9, 30))


# ---- prompt caching ---------------------------------------------------------------------------


def test_claude_backend_marks_the_cache_and_reports_cache_tokens() -> None:
    seen: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={
            "model": "claude-sonnet-4-6", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "hi"}],
            "usage": {"input_tokens": 5, "output_tokens": 1,
                      "cache_creation_input_tokens": 2000, "cache_read_input_tokens": 3000},
        })

    def backend(on: bool) -> AnthropicBackend:
        return AnthropicBackend(
            httpx.Client(transport=httpx.MockTransport(handler)), "https://api.test",
            "claude-sonnet-4-6", 5.0, "alias", "2023-06-01", "SECRET", 256, prompt_cache=on,
        )

    reply = backend(True).complete([{"role": "user", "content": "q"}])
    assert seen[0]["cache_control"] == {"type": "ephemeral"} and seen[0]["temperature"] == 0
    assert (reply.cache_write_tokens, reply.cache_read_tokens) == (2000, 3000)
    backend(False).complete([{"role": "user", "content": "q"}])
    assert "cache_control" not in seen[1]
    assert backend(True).pin == backend(False).pin  # caching never changes the replayed output


def test_meter_prices_cache_tokens_from_the_input_price() -> None:
    meter = CostMeter(100.0, 3.0, 15.0, 1.25, 0.1)
    meter.add(0, 0, cache_write=1_000_000, cache_read=1_000_000)
    assert meter.spent_usd == pytest.approx(3.0 * 1.25 + 3.0 * 0.1)


def test_charge_passes_cache_tokens_once(tmp_path: Path) -> None:
    @dataclass
    class Cached:
        model: str = "m"

        def complete(self, messages: list[Message]) -> Completion:
            return Completion(text="x", input_tokens=10, output_tokens=0,
                              cache_write_tokens=1_000_000, cache_read_tokens=0)

    backend = CachedBackend(Cached(), DiskCache(tmp_path))
    meter, seen = CostMeter(100.0, 3.0, 15.0, 1.25, 0.1), [0, 0]
    backend.complete([{"role": "user", "content": "a"}])
    _charge(meter, backend, seen)
    _charge(meter, backend, seen)  # nothing new: no second charge
    assert meter.spent_usd == pytest.approx((10 + 1_250_000) * 3.0 / 1e6)
