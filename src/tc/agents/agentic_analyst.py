"""Agentic Analyst arm (H9): the model chooses its own tool calls in a loop, then scores.

Exploratory, and separate from the fixed Analyst signal. It sees the same documents; the only
difference is the tools. A masked run sets `mask_meta`, takes an already masked document, and must
use `masked_registry()`, whose tools are locked to the event's symbol.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from tc.agents.messages import AnalystOutput
from tc.audit.mask import MaskMeta
from tc.config import AgenticAnalystConfig
from tc.llm.backend import Backend, Message, prompt_hash
from tc.llm.validate import strip_code_fence
from tc.tools.registry import ToolCallRecord, ToolContext, ToolRegistry

FailureReason = Literal["schema", "max_steps", "token_cap", "truncated", "refusal"]

SYSTEM_PROMPT = """\
You are an equity analyst.{as_of}

You are given a company's earnings release. Predict the direction and strength of the stock's \
reaction relative to the market. You may first gather evidence with the tools below, and you \
choose which to call and when. You may make at most {max_tool_calls} tool calls.

Tools:
{tools}

Reply with exactly one JSON object and no other text, in one of these forms.

To call a tool:
{{"action": "tool", "tool": "<name>", "args": {{...}}}}

To finish:
{{"action": "final", "output": {{"score": <-1 to 1>, "confidence": <0 to 1>, \
"eps_actual": <number or null>, "revenue_actual": <number or null>, \
"guidance_change": "raised|maintained|lowered|withdrawn|none", \
"rationale": "<at most 80 words>"}}}}
"""


class AgentEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    decision_ts: datetime
    document: str  # same text the fixed Analyst receives
    mask_meta: MaskMeta | None = None


class ToolAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["tool"]
    tool: str
    args: dict[str, Any]


class FinalAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["final"]
    output: AnalystOutput


_ACTION = TypeAdapter(Annotated[ToolAction | FinalAction, Field(discriminator="action")])


class AgentRun(BaseModel):
    """One event's full audit trail. `output` is None when the run failed; nothing is salvaged."""

    symbol: str
    decision_ts: datetime
    model: str
    model_version: str | None = None
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    prompt_hash: str
    step_hashes: list[str] = Field(default_factory=list)  # the full prompt sent at each step
    output: AnalystOutput | None
    failure: FailureReason | None
    steps: int
    input_tokens: int
    output_tokens: int
    cache_write_tokens: int = 0  # prompt caching; 0 in runs logged before it existed
    cache_read_tokens: int = 0
    tool_calls: list[ToolCallRecord]
    transcript: list[Message]

    @property
    def leak_attempts(self) -> int:
        return sum(c.status == "refused_point_in_time" for c in self.tool_calls)


class HoldoutSealedError(RuntimeError):
    pass


def parse_action(text: str) -> ToolAction | FinalAction:
    return _ACTION.validate_json(strip_code_fence(text))


def build_messages(
    event: AgentEvent, registry: ToolRegistry, cfg: AgenticAnalystConfig
) -> list[Message]:
    as_of = (
        "" if event.mask_meta is not None
        else f" The current time is {event.decision_ts.isoformat()} US Eastern. "
        "Data from after this time is not available to you."
    )
    system = SYSTEM_PROMPT.format(
        as_of=as_of,
        max_tool_calls=cfg.max_tool_calls,
        tools=json.dumps(registry.catalog("data"), indent=1),
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": event.document}]


def run_agentic_analyst(
    event: AgentEvent,
    *,
    backend: Backend,
    registry: ToolRegistry,
    cfg: AgenticAnalystConfig,
    holdout_year: int,
    data_dir: Path,
) -> AgentRun:
    """Run the loop for one event: reply -> tool or final, until final or a limit is hit."""
    if event.decision_ts.year == holdout_year:
        raise HoldoutSealedError(f"{event.symbol} {event.decision_ts} is in the sealed holdout")
    ctx = ToolContext(
        decision_ts=event.decision_ts, holdout_year=holdout_year, data_dir=data_dir,
        max_chars=cfg.tool_max_chars, max_rows=cfg.tool_max_rows,
        event_symbol=event.symbol, mask_meta=event.mask_meta,
    )
    messages = build_messages(event, registry, cfg)
    first_hash = prompt_hash(messages)
    tool_calls: list[ToolCallRecord] = []
    input_tokens = output_tokens = steps = cache_write = cache_read = 0
    retried = False
    step_hashes: list[str] = []
    model_version: str | None = None

    def finish(output: AnalystOutput | None, failure: FailureReason | None) -> AgentRun:
        return AgentRun(
            symbol=event.symbol, decision_ts=event.decision_ts, model=backend.model,
            model_version=model_version, prompt_hash=first_hash, step_hashes=step_hashes,
            output=output, failure=failure, steps=steps,
            input_tokens=input_tokens, output_tokens=output_tokens,
            cache_write_tokens=cache_write, cache_read_tokens=cache_read,
            tool_calls=tool_calls, transcript=messages,
        )

    while steps < cfg.max_steps:
        # the cap counts every input token sent, cached or not
        if input_tokens + cache_write + cache_read >= cfg.max_input_tokens_per_event:
            return finish(None, "token_cap")
        step_hashes.append(prompt_hash(messages))
        completion = backend.complete(messages)
        model_version = completion.model_version
        steps += 1
        input_tokens += completion.input_tokens
        output_tokens += completion.output_tokens
        cache_write += completion.cache_write_tokens
        cache_read += completion.cache_read_tokens
        messages.append({"role": "assistant", "content": completion.text})
        if completion.finish_reason == "length":
            return finish(None, "truncated")  # a cut-off reply is not a schema error to retry
        if completion.finish_reason == "refusal":
            return finish(None, "refusal")
        try:
            action = parse_action(completion.text)
        except ValidationError as exc:
            if retried:
                return finish(None, "schema")
            retried = True
            messages.append({"role": "user", "content": f"Invalid reply: {exc}\nTry again."})
            continue
        if isinstance(action, FinalAction):
            return finish(action.output, None)
        if len(tool_calls) >= cfg.max_tool_calls:
            messages.append({"role": "user", "content": "No tool calls left. Finish now."})
            continue
        payload, record = registry.call(action.tool, action.args, ctx)
        tool_calls.append(record)
        messages.append({"role": "user", "content": f"{action.tool} [{record.status}]: {payload}"})
    return finish(None, "max_steps")


class AgentArmSummary(BaseModel):
    events: int
    scored: int
    failures: dict[str, int]
    events_with_leak_attempt: int
    leak_attempt_rate: float
    mean_tool_calls: float
    input_tokens: int
    output_tokens: int


def summarize(runs: list[AgentRun]) -> AgentArmSummary:
    """Per-arm counts for the H9 report. Failed runs stay in the denominator."""
    if not runs:
        raise ValueError("no runs to summarize")
    with_attempt = sum(r.leak_attempts > 0 for r in runs)
    return AgentArmSummary(
        events=len(runs),
        scored=sum(r.output is not None for r in runs),
        failures=dict(Counter(r.failure for r in runs if r.failure is not None)),
        events_with_leak_attempt=with_attempt,
        leak_attempt_rate=with_attempt / len(runs),
        mean_tool_calls=sum(len(r.tool_calls) for r in runs) / len(runs),
        input_tokens=sum(r.input_tokens for r in runs),
        output_tokens=sum(r.output_tokens for r in runs),
    )
