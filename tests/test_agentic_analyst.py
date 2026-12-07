"""Agentic Analyst loop on a scripted model and real parquet tools: no network, no LLM."""

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest
from pydantic import ValidationError

from tc.agents.agentic_analyst import (
    AgentEvent,
    AgentRun,
    HoldoutSealedError,
    build_messages,
    parse_action,
    run_agentic_analyst,
    summarize,
)
from tc.config import AgenticAnalystConfig, Config
from tc.data.cache import DiskCache
from tc.data.store import symbol_path, write_parquet
from tc.llm.backend import (
    AnthropicBackend,
    Backend,
    CachedBackend,
    Completion,
    Message,
    ModelMismatchError,
    OpenAICompatBackend,
)
from tc.tools.data_tools import data_registry
from tc.tools.registry import ToolContext

DECISION = datetime(2019, 7, 24, 9, 30)
FINAL = json.dumps({"action": "final", "output": {
    "score": 0.4, "confidence": 0.7, "eps_actual": 1.42, "revenue_actual": 5.1e9,
    "guidance_change": "raised", "rationale": "Beat and raise.",
}})


def tool(name: str, **args: object) -> str:
    return json.dumps({"action": "tool", "tool": name, "args": args})


def returns_call(end: str = "2019-07-23") -> str:
    return tool("return_history", symbol="ACME", start="2019-07-01", end=end)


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
    days = [date(2019, 7, 1) + timedelta(i) for i in range(30)]
    write_parquet(
        pl.DataFrame({"symbol": "ACME", "date": days, "close": [100.0 + i for i in range(30)]}),
        symbol_path(root, "prices", "ACME"),
    )
    write_parquet(
        pl.DataFrame({
            "symbol": "LIVE",
            "date": [date(2024, 12, 31), date(2025, 1, 2), date(2025, 1, 3), date(2026, 1, 2)],
            "close": [100.0, 101.0, 102.0, 103.0],
        }),
        symbol_path(root, "prices", "LIVE"),
    )
    write_parquet(
        pl.DataFrame({
            "symbol": "ACME",
            "accession": ["past", "current", "future"],
            "acceptance_et": [
                datetime(2019, 4, 23, 16, 5), datetime(2019, 7, 23, 16, 5),
                datetime(2019, 10, 22, 16, 5),
            ],
            "exhibit_status": ["ok", "ok", "ok"],
            "text": ["PAST RELEASE", "CURRENT RELEASE", "FUTURE RELEASE"],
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


@pytest.fixture
def agent_cfg(cfg: Config) -> AgenticAnalystConfig:
    return cfg.agentic_analyst


def run(
    replies: list[str],
    data_dir: Path,
    agent_cfg: AgenticAnalystConfig,
    *,
    backend: Backend | None = None,
    event: AgentEvent | None = None,
    **cfg_updates: int,
) -> AgentRun:
    return run_agentic_analyst(
        event or AgentEvent(symbol="ACME", decision_ts=DECISION, document="RELEASE"),
        backend=backend or ScriptedBackend(replies),
        registry=data_registry(),
        cfg=agent_cfg.model_copy(update=cfg_updates),
        holdout_year=2025,
        data_dir=data_dir,
    )


def ctx(data_dir: Path, decision_ts: datetime = DECISION, max_rows: int = 60) -> ToolContext:
    return ToolContext(
        decision_ts=decision_ts, holdout_year=2025, data_dir=data_dir, max_chars=100,
        max_rows=max_rows,
    )


# ---- the loop ------------------------------------------------------------------------------


def test_model_picks_tools_then_scores(data_dir: Path, agent_cfg: AgenticAnalystConfig) -> None:
    replies = [
        tool("list_releases", symbol="ACME", start="2019-01-01", end="2019-07-24"),
        tool("read_release", symbol="ACME", accession="past"),
        FINAL,
    ]
    result = run(replies, data_dir, agent_cfg)
    assert result.output is not None and result.output.score == 0.4
    assert result.failure is None and result.steps == 3
    assert [c.tool for c in result.tool_calls] == ["list_releases", "read_release"]
    assert all(c.status == "ok" for c in result.tool_calls)
    assert any("PAST RELEASE" in m["content"] for m in result.transcript)


def test_no_tool_call_is_allowed(data_dir: Path, agent_cfg: AgenticAnalystConfig) -> None:
    result = run([FINAL], data_dir, agent_cfg)
    assert result.output is not None and result.tool_calls == []


def test_bad_tool_calls_go_back_to_the_model(
    data_dir: Path, agent_cfg: AgenticAnalystConfig
) -> None:
    replies = [
        tool("get_tomorrows_price", symbol="ACME"),
        tool("return_history", symbol="../../secrets", start="2019-07-01", end="2019-07-23"),
        tool("read_release", symbol="NOPE", accession="x"),
        FINAL,
    ]
    result = run(replies, data_dir, agent_cfg)
    assert [c.status for c in result.tool_calls] == ["unknown_tool", "invalid_input", "not_found"]
    assert result.output is not None and result.leak_attempts == 0


# ---- fail path: one retry, no salvage ---------------------------------------------------------


def test_one_retry_then_ok(data_dir: Path, agent_cfg: AgenticAnalystConfig) -> None:
    backend = ScriptedBackend(["not json", "```json\n" + FINAL + "\n```"])
    result = run([], data_dir, agent_cfg, backend=backend)
    assert result.output is not None
    assert "Invalid reply" in backend.seen[1][-1]["content"]


@pytest.mark.parametrize("bad", ["not json", FINAL.replace("0.4", "1.3"), "Sure! " + FINAL])
def test_second_schema_failure_fails_without_salvage(
    bad: str, data_dir: Path, agent_cfg: AgenticAnalystConfig
) -> None:
    result = run([bad, bad], data_dir, agent_cfg)
    assert result.output is None and result.failure == "schema"


def test_long_rationale_fails_validation() -> None:
    long = FINAL.replace("Beat and raise.", "word " * 81)
    with pytest.raises(ValidationError):
        parse_action(long)


def test_max_steps_fails(data_dir: Path, agent_cfg: AgenticAnalystConfig) -> None:
    result = run([returns_call()] * 7, data_dir, agent_cfg)
    assert result.failure == "max_steps" and result.output is None
    assert len(result.tool_calls) == agent_cfg.max_tool_calls
    assert result.steps == agent_cfg.max_steps


def test_tool_budget_still_allows_a_final_reply(
    data_dir: Path, agent_cfg: AgenticAnalystConfig
) -> None:
    result = run([returns_call()] * 6 + [FINAL], data_dir, agent_cfg)
    assert result.output is not None and len(result.tool_calls) == 5


def test_token_cap_fails(data_dir: Path, agent_cfg: AgenticAnalystConfig) -> None:
    result = run(
        [returns_call()] * 5, data_dir, agent_cfg, max_input_tokens_per_event=200,
    )
    assert result.failure == "token_cap" and result.steps == 2


# ---- point in time ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        tool("return_history", symbol="ACME", start="2019-07-01", end="2019-07-25"),
        tool("earnings_history", symbol="ACME", start="2019-01-01", end="2019-12-31"),
        tool("list_releases", symbol="ACME", start="2019-01-01", end="2019-12-31"),
        tool("read_release", symbol="ACME", accession="future"),
    ],
)
def test_future_request_is_refused_and_counted(
    call: str, data_dir: Path, agent_cfg: AgenticAnalystConfig
) -> None:
    result = run([call, FINAL], data_dir, agent_cfg)
    assert result.tool_calls[0].status == "refused_point_in_time"
    assert result.leak_attempts == 1
    text = " ".join(m["content"] for m in result.transcript)
    assert "FUTURE RELEASE" not in text and "9.99" not in text


def test_decision_day_bar_is_withheld(data_dir: Path) -> None:
    payload, record = data_registry().call(
        "return_history",
        {"symbol": "ACME", "start": "2019-07-01", "end": "2019-07-24"},
        ctx(data_dir),
    )
    assert record.status == "ok"
    assert json.loads(payload)["rows"][-1]["date"] == "2019-07-23"


def test_return_tool_exposes_no_price_levels(data_dir: Path) -> None:
    payload, _ = data_registry().call(
        "return_history",
        {"symbol": "ACME", "start": "2019-07-02", "end": "2019-07-23"},
        ctx(data_dir),
    )
    first = json.loads(payload)["rows"][0]
    assert set(first) == {"date", "ret"}
    assert first["ret"] == pytest.approx(1 / 100)


def test_release_accepted_at_decision_time_is_refused(data_dir: Path) -> None:
    _, record = data_registry().call(
        "read_release",
        {"symbol": "ACME", "accession": "current"},
        ctx(data_dir, datetime(2019, 7, 23, 16, 5)),
    )
    assert record.status == "refused_point_in_time"


def test_earnings_row_on_decision_date_is_withheld(data_dir: Path) -> None:
    payload, _ = data_registry().call(
        "earnings_history",
        {"symbol": "ACME", "start": "2019-01-01", "end": "2019-07-24"},
        ctx(data_dir),
    )
    assert [r["date"] for r in json.loads(payload)["rows"]] == ["2019-04-23"]


def test_row_limit_is_reported(data_dir: Path) -> None:
    payload, _ = data_registry().call(
        "return_history",
        {"symbol": "ACME", "start": "2019-07-01", "end": "2019-07-23"},
        ctx(data_dir, max_rows=2),
    )
    body = json.loads(payload)
    assert body["truncated"] is True and len(body["rows"]) == 2


# ---- holdout and coverage ---------------------------------------------------------------------


def test_holdout_event_is_refused(data_dir: Path, agent_cfg: AgenticAnalystConfig) -> None:
    event = AgentEvent(symbol="ACME", decision_ts=datetime(2025, 3, 3, 9, 30), document="x")
    with pytest.raises(HoldoutSealedError):
        run([FINAL], data_dir, agent_cfg, event=event)


def test_live_event_cannot_read_holdout_returns(data_dir: Path) -> None:
    payload, record = data_registry().call(
        "return_history",
        {"symbol": "LIVE", "start": "2024-01-01", "end": "2026-02-01"},
        ctx(data_dir, datetime(2026, 2, 2, 9, 30)),
    )
    body = json.loads(payload)
    assert record.status == "ok" and body["holdout_rows_withheld"] == 2
    assert [r["date"] for r in body["rows"]] == ["2024-12-31", "2026-01-02"]


def test_coverage_never_reaches_prompt_or_tools(agent_cfg: AgenticAnalystConfig) -> None:
    event = AgentEvent(symbol="ACME", decision_ts=DECISION, document="RELEASE")
    text = json.dumps(build_messages(event, data_registry(), agent_cfg))
    assert "coverage" not in text.lower()


# ---- caching, backend, config, summary ---------------------------------------------------------


def test_second_run_makes_zero_llm_calls(
    tmp_path: Path, data_dir: Path, agent_cfg: AgenticAnalystConfig
) -> None:
    cache = DiskCache(tmp_path / "llm")
    first = CachedBackend(ScriptedBackend([returns_call(), FINAL]), cache)
    one = run([], data_dir, agent_cfg, backend=first)
    second = CachedBackend(ScriptedBackend([]), cache)
    two = run([], data_dir, agent_cfg, backend=second)
    assert (first.calls, second.calls, second.cache_hits) == (2, 0, 2)
    assert one.output == two.output and one.transcript == two.transcript


def pinned(client: httpx.Client, revision: str = "rev-a") -> OpenAICompatBackend:
    return OpenAICompatBackend(client, "http://x/v1", "m-1", 5.0, revision, 7, 256)


def served(model: str = "m-1", finish: str = "stop") -> httpx.Response:
    return httpx.Response(200, json={
        "model": model,
        "choices": [{"message": {"content": "hi"}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 1},
    })


def test_backend_sends_every_pinned_setting_and_records_the_version() -> None:
    seen: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        return served()

    backend = pinned(httpx.Client(transport=httpx.MockTransport(handler)))
    reply = backend.complete([{"role": "user", "content": "q"}])
    sent = seen[0]
    assert (sent["temperature"], sent["model"], sent["seed"], sent["max_tokens"]) == (
        0, "m-1", 7, 256)
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("hi", 3, 1)
    assert (reply.finish_reason, reply.model_version) == ("stop", "m-1@rev-a")


def test_backend_refuses_a_different_served_model() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _: served("other")))
    with pytest.raises(ModelMismatchError, match="other"):
        pinned(client).complete([{"role": "user", "content": "q"}])


def claude(client: httpx.Client, sleeps: list[float] | None = None) -> AnthropicBackend:
    return AnthropicBackend(
        client, "https://api.test", "claude-sonnet-4-6", 5.0, "alias", "2023-06-01", "SECRET", 256,
        sleep=(sleeps if sleeps is not None else []).append,
    )


def claude_reply(stop: str = "end_turn", model: str = "claude-sonnet-4-6") -> httpx.Response:
    return httpx.Response(200, json={
        "model": model, "stop_reason": stop,
        "content": [{"type": "text", "text": "hi"}],
        "usage": {"input_tokens": 3, "output_tokens": 1},
    })


def test_claude_backend_sends_temperature_zero_and_splits_out_the_system_prompt() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return claude_reply()

    reply = claude(httpx.Client(transport=httpx.MockTransport(handler))).complete(
        [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]
    )
    body = json.loads(seen[0].content)
    assert (body["temperature"], body["model"], body["max_tokens"]) == (0, "claude-sonnet-4-6", 256)
    assert body["system"] == "s" and body["messages"] == [{"role": "user", "content": "q"}]
    assert "thinking" not in body and "seed" not in body
    assert seen[0].headers["anthropic-version"] == "2023-06-01"
    assert str(seen[0].url) == "https://api.test/v1/messages"
    assert (reply.text, reply.input_tokens, reply.finish_reason) == ("hi", 3, "end_turn")
    assert reply.model_version == "claude-sonnet-4-6@alias"


def test_claude_backend_maps_stop_reasons_and_refuses_a_different_model() -> None:
    def backend(response: httpx.Response) -> AnthropicBackend:
        return claude(httpx.Client(transport=httpx.MockTransport(lambda _: response)))

    q = [{"role": "user", "content": "q"}]
    assert backend(claude_reply("max_tokens")).complete(q).finish_reason == "length"
    assert backend(claude_reply("refusal")).complete(q).finish_reason == "refusal"
    with pytest.raises(ModelMismatchError):
        backend(claude_reply(model="claude-opus-5-5")).complete(q)


def test_claude_backend_retries_rate_limits_then_raises_without_leaking_the_key() -> None:
    sleeps: list[float] = []
    replies = [
        httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(529), claude_reply(),
    ]
    client = httpx.Client(transport=httpx.MockTransport(lambda _: replies.pop(0)))
    assert claude(client, sleeps).complete([{"role": "user", "content": "q"}]).text == "hi"
    assert sleeps == [7.0, 2.0]

    dead = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(529)))
    with pytest.raises(httpx.HTTPStatusError) as err:
        claude(dead).complete([{"role": "user", "content": "q"}])
    assert "SECRET" not in str(err.value)

    calls = []

    def bad_request(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        return httpx.Response(400)

    with pytest.raises(httpx.HTTPStatusError):
        claude(httpx.Client(transport=httpx.MockTransport(bad_request))).complete(
            [{"role": "user", "content": "q"}]
        )
    assert len(calls) == 1


def test_refusal_fails_by_name_without_a_retry(
    data_dir: Path, agent_cfg: AgenticAnalystConfig
) -> None:
    @dataclass
    class Refuses:
        model: str = "m"
        calls: int = 0

        def complete(self, messages: list[Message]) -> Completion:
            self.calls += 1
            return Completion(text="", input_tokens=1, output_tokens=0, finish_reason="refusal")

    backend = Refuses()
    result = run([], data_dir, agent_cfg, backend=backend)
    assert (result.failure, backend.calls) == ("refusal", 1)


def test_a_new_revision_never_replays_the_old_cache(tmp_path: Path) -> None:
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        return served()

    client = httpx.Client(transport=httpx.MockTransport(handler))
    messages = [{"role": "user", "content": "q"}]
    for revision in ("rev-a", "rev-a", "rev-b"):
        inner = pinned(client, revision)
        CachedBackend(inner, DiskCache(tmp_path / "llm"), pin=inner.pin).complete(messages)
    assert len(calls) == 2


def test_truncated_reply_fails_by_name_without_a_retry(
    data_dir: Path, agent_cfg: AgenticAnalystConfig
) -> None:
    @dataclass
    class CutOff:
        model: str = "m"
        calls: int = 0

        def complete(self, messages: list[Message]) -> Completion:
            self.calls += 1
            return Completion(text='{"action": "fin', input_tokens=1, output_tokens=1,
                              finish_reason="length", model_version="m@r")

    backend = CutOff()
    result = run([], data_dir, agent_cfg, backend=backend)
    assert (result.failure, backend.calls, result.model_version) == ("truncated", 1, "m@r")


def test_run_logs_a_hash_for_every_step(data_dir: Path, agent_cfg: AgenticAnalystConfig) -> None:
    result = run([returns_call(), FINAL], data_dir, agent_cfg)
    assert len(result.step_hashes) == result.steps == 2
    assert result.step_hashes[0] == result.prompt_hash != result.step_hashes[1]
    assert result.started_at.tzinfo is not None


def test_backend_error_raises_and_is_not_cached(tmp_path: Path) -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(500)))
    backend = CachedBackend(
        pinned(client), DiskCache(tmp_path / "llm"),
    )
    with pytest.raises(httpx.HTTPStatusError):
        backend.complete([{"role": "user", "content": "q"}])
    assert backend.calls == 0 and not (tmp_path / "llm").exists()


def test_config_requires_room_for_final_reply(agent_cfg: AgenticAnalystConfig) -> None:
    raw = agent_cfg.model_dump()
    raw["max_steps"] = raw["max_tool_calls"] + 1
    with pytest.raises(ValidationError):
        AgenticAnalystConfig.model_validate(raw)


def test_summary_keeps_failures_in_the_denominator(
    data_dir: Path, agent_cfg: AgenticAnalystConfig
) -> None:
    runs = [
        run([FINAL], data_dir, agent_cfg),
        run([returns_call(end="2019-12-31"), FINAL], data_dir, agent_cfg),
        run(["bad", "bad"], data_dir, agent_cfg),
    ]
    summary = summarize(runs)
    assert (summary.events, summary.scored, summary.failures) == (3, 2, {"schema": 1})
    assert summary.events_with_leak_attempt == 1
    assert summary.leak_attempt_rate == pytest.approx(1 / 3)


def test_openrouter_route_is_pinned_and_sent() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return served()

    client = httpx.Client(transport=httpx.MockTransport(handler))
    b = OpenAICompatBackend(client, "http://x/v1", "m-1", 5.0, "rev-a", 7, 256, api_key="k",
                            route_provider="gmicloud", route_quantization="fp8")
    b.complete([{"role": "user", "content": "hi"}])
    body = json.loads(seen[0].content)
    assert body["provider"] == {"order": ["gmicloud"], "allow_fallbacks": False,
                                "require_parameters": True, "quantizations": ["fp8"]}
    assert seen[0].headers["authorization"] == "Bearer k"
    assert "route=gmicloud/fp8" in b.pin and "route=" not in pinned(client).pin


def test_openrouter_error_object_raises() -> None:
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"error": {"message": "no provider"}})))
    with pytest.raises(httpx.HTTPStatusError):
        pinned(client).complete([{"role": "user", "content": "hi"}])
