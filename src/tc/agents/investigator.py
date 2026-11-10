"""Investigator variant of the agentic analyst: digest, list what is missing, investigate, score.

Same model, backend, document and data tools as `agentic_analyst`, plus `company_fundamentals`.
The difference is the protocol, enforced by the loop:
1. The first reply must be a digest: what the release says and the open questions it leaves.
2. Every tool call names the open question it is for. The model picks tools, order and when
   to stop; code never calls a tool on its behalf.
3. The final answer marks each open question answered, partly answered or unanswered.
A reply that breaks the protocol is sent back with the reason, up to `max_corrections` times;
the next one ends the run. Nothing is salvaged or silently fixed.
Unmasked only: `company_fundamentals` reveals the industry.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from tc.agents.agentic_analyst import AgentEvent, AgentRun, FailureReason, HoldoutSealedError
from tc.agents.messages import AnalystOutput
from tc.config import AgenticAnalystConfig, InvestigatorConfig
from tc.llm.backend import Backend, Message, prompt_hash
from tc.llm.validate import strip_code_fence
from tc.tools.registry import ToolCallRecord, ToolContext, ToolRegistry

SYSTEM_PROMPT = """\
You are an equity analyst investigating an earnings release.{as_of}

Goal: predict the direction and strength of the stock's reaction relative to the market.

Work in three stages.
1. Digest. Read the release. State the key facts, then list the open questions: what you would \
need to know to judge the reaction that the release does not tell you (for example how results \
compare with expectations, the trend over past quarters, how the stock has moved into the \
release, or the company's underlying fundamentals).
2. Investigate. Call tools to answer those questions. Each call names the question it is for. \
You decide which tools, in what order, and when you have enough. At most {max_tool_calls} calls.
3. Score. Mark each open question answered, partly or unanswered, then give your prediction. \
Mark a question answered or partly only if a tool call you made for it returned data; \
otherwise mark it unanswered.

No tool has conference call transcripts, analyst forward estimates, guidance consensus, \
valuation multiples or news. Questions that need those stay unanswered; judge without them.

One stage per reply. Your first reply is the digest and nothing else; you will then see each \
tool result before your next move. Make at least {min_tool_calls} tool call(s) before you score.

Tools:
{tools}

Reply with exactly one JSON object and no other text, in one of these forms.

Stage 1, your first reply:
{{"action": "digest", "facts": ["<fact>", ... at most {max_facts}], \
"open_questions": ["<question>", ... at most {max_questions}]}}

Stage 2, any number of times:
{{"action": "tool", "question": <index into open_questions, from 0>, "tool": "<name>", \
"args": {{...}}}}

Stage 3, last:
{{"action": "final", "question_status": ["answered|partly|unanswered", ...], \
"output": {{"score": <-1 to 1>, "confidence": <0 to 1>, \
"eps_actual": <number or null>, "revenue_actual": <number or null>, \
"guidance_change": "raised|maintained|lowered|withdrawn|none", \
"rationale": "<at most 80 words>"}}}}
"""

TOOL_LIMITS = {
    "list_releases": "Accession numbers and times only: no text or figures.",
    "read_release": "Only releases accepted before the decision time. Press release text only: "
                    "no call transcript.",
    "earnings_history": "Past reported quarters only: actual and consensus EPS and revenue. "
                        "No forward estimates, no guidance consensus, no analyst ratings.",
    "return_history": "No price levels, valuation, volume, options or news.",
}
MAX_FACTS = 12  # stated in the prompt; the pilot digests ran 8 to 10 facts
MAX_QUESTIONS = 6
QuestionStatus = Literal["answered", "partly", "unanswered"]


class DigestAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["digest"]
    facts: list[str] = Field(min_length=1, max_length=MAX_FACTS)
    open_questions: list[str] = Field(min_length=1, max_length=MAX_QUESTIONS)


class QuestionToolAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["tool"]
    question: int = Field(ge=0)
    tool: str
    args: dict[str, Any]


class InvestigatorFinal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["final"]
    question_status: list[QuestionStatus]
    output: AnalystOutput


Action = DigestAction | QuestionToolAction | InvestigatorFinal
_ACTION = TypeAdapter(Annotated[Action, Field(discriminator="action")])


class InvestigatorRun(AgentRun):
    """AgentRun plus the digest, which tool call served which question, and the end status."""

    digest: DigestAction | None = None
    call_questions: list[int] = Field(default_factory=list)  # parallel to tool_calls
    question_status: list[QuestionStatus] | None = None
    corrections: int = 0  # replies sent back for a format or protocol error


class ProtocolError(ValueError):
    pass


def parse_action(text: str) -> Action:
    return _ACTION.validate_json(strip_code_fence(text))


def backed_questions(calls: list[ToolCallRecord], call_questions: list[int]) -> set[int]:
    """Questions with at least one tool call that returned data."""
    return {q for c, q in zip(calls, call_questions, strict=True) if c.status == "ok"}


def check_protocol(
    action: Action, digest: DigestAction | None, calls_made: int, min_calls: int,
    backed: set[int] | None = None,
) -> None:
    """Digest first and only once; tool calls and the final refer to its questions; at least
    `min_calls` tool calls before the final; answered or partly only with a backing call."""
    if isinstance(action, DigestAction):
        if digest is not None:
            raise ProtocolError("You already gave a digest. Call a tool or finish.")
        return
    if digest is None:
        raise ProtocolError("Start with the digest: facts and open_questions.")
    n = len(digest.open_questions)
    if isinstance(action, QuestionToolAction) and action.question >= n:
        raise ProtocolError(f"question must be an index from 0 to {n - 1}.")
    if isinstance(action, InvestigatorFinal):
        if calls_made < min_calls:
            raise ProtocolError(
                f"Investigate first: make at least {min_calls} tool call(s) before you score."
            )
        if len(action.question_status) != n:
            raise ProtocolError(
                f"question_status needs exactly {n} entries, one per open question."
            )
        claimed = [i for i, s in enumerate(action.question_status) if s != "unanswered"]
        unbacked = [i for i in claimed if i not in (backed or set())]
        if unbacked:
            raise ProtocolError(
                f"Question(s) {unbacked} are marked answered or partly, but no tool call for "
                "them returned data. Mark them unanswered, or call a tool for them."
            )


def correction(exc: Exception, has_digest: bool) -> str:
    """What the model is told after a bad reply. Two JSON objects in one reply is the common
    case (pilot 2026-11-09): digest plus a tool call or the final. Without a digest yet, ask
    for the digest by name, or the model resends only the second object and fails again."""
    if isinstance(exc, ValidationError) and "trailing characters" in str(exc):
        if has_digest:
            return ("Invalid reply: it held more than one JSON object, so none of it was "
                    "recorded. Send exactly one object: the next stage.")
        return ("Invalid reply: it held more than one JSON object, so none of it was recorded, "
                "including your digest. Resend the digest object alone. You will get your "
                "tool calls after it.")
    return f"Invalid reply: {exc}\nTry again."


def build_messages(
    event: AgentEvent, registry: ToolRegistry, max_tool_calls: int, min_tool_calls: int
) -> list[Message]:
    as_of = (
        f" The current time is {event.decision_ts.isoformat()} US Eastern. "
        "Data from after this time is not available to you."
    )
    system = SYSTEM_PROMPT.format(
        as_of=as_of, max_tool_calls=max_tool_calls, min_tool_calls=min_tool_calls,
        max_facts=MAX_FACTS, max_questions=MAX_QUESTIONS,
        tools=json.dumps(registry.catalog("data"), indent=1),
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": event.document}]


def run_investigator(
    event: AgentEvent,
    *,
    backend: Backend,
    registry: ToolRegistry,
    arm: AgenticAnalystConfig,
    cfg: InvestigatorConfig,
    holdout_year: int,
    data_dir: Path,
) -> InvestigatorRun:
    if event.mask_meta is not None:
        raise ValueError("the investigator runs unmasked only")
    if event.decision_ts.year == holdout_year:
        raise HoldoutSealedError(f"{event.symbol} {event.decision_ts} is in the sealed holdout")
    ctx = ToolContext(
        decision_ts=event.decision_ts, holdout_year=holdout_year, data_dir=data_dir,
        max_chars=arm.tool_max_chars, max_rows=arm.tool_max_rows,
    )
    messages = build_messages(event, registry, cfg.max_tool_calls, cfg.min_tool_calls)
    state: dict[str, Any] = {
        "first_hash": prompt_hash(messages), "step_hashes": [], "model_version": None,
        "tokens": [0, 0, 0, 0], "steps": 0, "digest": None,
    }
    tool_calls: list[ToolCallRecord] = []
    call_questions: list[int] = []
    corrections = 0

    def finish(
        output: AnalystOutput | None, failure: FailureReason | None,
        status: list[QuestionStatus] | None = None,
    ) -> InvestigatorRun:
        i, o, w, r = state["tokens"]
        return InvestigatorRun(
            symbol=event.symbol, decision_ts=event.decision_ts, model=backend.model,
            model_version=state["model_version"], started_at=datetime.now(UTC),
            prompt_hash=state["first_hash"], step_hashes=state["step_hashes"],
            output=output, failure=failure, steps=state["steps"],
            input_tokens=i, output_tokens=o, cache_write_tokens=w, cache_read_tokens=r,
            tool_calls=tool_calls, transcript=messages, digest=state["digest"],
            call_questions=call_questions, question_status=status, corrections=corrections,
        )

    while state["steps"] < cfg.max_steps:
        if sum(state["tokens"][i] for i in (0, 2, 3)) >= cfg.max_input_tokens_per_event:
            return finish(None, "token_cap")
        state["step_hashes"].append(prompt_hash(messages))
        c = backend.complete(messages)
        state["model_version"] = c.model_version
        state["steps"] += 1
        for i, n in enumerate((c.input_tokens, c.output_tokens, c.cache_write_tokens,
                               c.cache_read_tokens)):
            state["tokens"][i] += n
        messages.append({"role": "assistant", "content": c.text})
        if c.finish_reason == "length":
            return finish(None, "truncated")
        if c.finish_reason == "refusal":
            return finish(None, "refusal")
        try:
            action = parse_action(c.text)
            check_protocol(action, state["digest"], len(tool_calls), cfg.min_tool_calls,
                           backed_questions(tool_calls, call_questions))
        except (ValidationError, ProtocolError) as exc:
            if corrections >= cfg.max_corrections:
                return finish(None, "schema")
            corrections += 1
            messages.append({"role": "user",
                             "content": correction(exc, state["digest"] is not None)})
            continue
        if isinstance(action, DigestAction):
            state["digest"] = action
            messages.append({"role": "user", "content": (
                "Digest noted. Call a tool for one of your open questions."
                if len(tool_calls) < cfg.min_tool_calls
                else "Digest noted. Investigate or finish.")})
            continue
        if isinstance(action, InvestigatorFinal):
            return finish(action.output, None, action.question_status)
        if len(tool_calls) >= cfg.max_tool_calls:
            messages.append({"role": "user", "content": "No tool calls left. Finish now."})
            continue
        payload, record = registry.call(action.tool, action.args, ctx)
        tool_calls.append(record)
        call_questions.append(action.question)
        messages.append({"role": "user", "content": f"{action.tool} [{record.status}]: {payload}"})
    return finish(None, "max_steps")
