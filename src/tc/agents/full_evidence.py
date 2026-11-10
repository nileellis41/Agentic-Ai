"""All-tools variant of the agentic Analyst: code calls every tool, then the model scores once.

The agent chooses its evidence; this variant gives every event the same evidence, so the two can
be compared on the same events. Calls go through the same registry, guard and log as the agent's,
but the dates are fixed by config, so this variant cannot measure leak attempts (H9).

Unmasked runs call the four data tools. The document already holds the current and prior
release, so read_release opens the one before those. Masked runs call the three masked tools,
which are locked to the event's company and take offsets, never dates.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from tc.agents.agentic_analyst import AgentEvent, HoldoutSealedError
from tc.agents.messages import AnalystOutput
from tc.config import AgenticAnalystConfig, FullEvidenceConfig
from tc.llm.backend import Backend, Message, prompt_hash
from tc.llm.validate import call_validated
from tc.tools.data_tools import ReleaseList, data_registry
from tc.tools.masked_tools import masked_registry
from tc.tools.registry import ToolCallRecord, ToolContext, ToolRegistry

SYSTEM_PROMPT = """\
You are an equity analyst.{as_of}

You are given a company's earnings release, followed by evidence gathered for you: \
{evidence}. Predict the direction and strength of the stock's reaction relative to the market.

Reply with exactly one JSON object and no other text:
{{"score": <-1 to 1>, "confidence": <0 to 1>, "eps_actual": <number or null>, \
"revenue_actual": <number or null>, \
"guidance_change": "raised|maintained|lowered|withdrawn|none", \
"rationale": "<at most 80 words>"}}
"""

UNMASKED_EVIDENCE = (
    "the company's earlier earnings releases, EPS and revenue history against consensus, "
    "an older release, and recent daily stock returns"
)
MASKED_EVIDENCE = (
    "an older release, past EPS and revenue surprises, and recent daily stock returns, "
    "all anonymized"
)

Call = tuple[str, dict]


class FullEvidenceRun(BaseModel):
    """One event's audit trail. `output` is None when validation failed twice; nothing salvaged."""

    symbol: str
    decision_ts: datetime
    masked: bool
    model: str
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    prompt_hash: str
    output: AnalystOutput | None
    failure: Literal["schema"] | None  # a reply cut off at max tokens also fails as schema
    input_tokens: int
    output_tokens: int
    tool_calls: list[ToolCallRecord]
    raw: list[str]
    messages: list[Message]


def _ctx(
    event: AgentEvent, cfg: AgenticAnalystConfig, holdout_year: int, data_dir: Path
) -> ToolContext:
    return ToolContext(
        decision_ts=event.decision_ts, holdout_year=holdout_year, data_dir=data_dir,
        max_chars=cfg.tool_max_chars, max_rows=cfg.tool_max_rows,
        event_symbol=event.symbol, mask_meta=event.mask_meta,
    )


def _run_calls(
    registry: ToolRegistry, calls: list[Call], ctx: ToolContext
) -> tuple[list[str], list[ToolCallRecord]]:
    blocks, records = [], []
    for name, args in calls:
        payload, record = registry.call(name, args, ctx)
        blocks.append(f"{name} [{record.status}]: {payload}")
        records.append(record)
    return blocks, records


def gather_unmasked(
    event: AgentEvent, ev: FullEvidenceConfig, ctx: ToolContext
) -> tuple[list[str], list[ToolCallRecord]]:
    """Every data tool, windows ending on the decision date (the tools exclude that day)."""
    registry = data_registry()
    end = event.decision_ts.date()
    history = {"symbol": event.symbol, "start": str(end - timedelta(ev.history_days)),
               "end": str(end)}
    returns = {"symbol": event.symbol, "start": str(end - timedelta(ev.return_days)),
               "end": str(end)}
    blocks, records = _run_calls(registry, [("list_releases", history)], ctx)
    # The document holds the latest two releases; read the one before them, if listed.
    listed = blocks[0].split(": ", 1)[1] if records[0].status == "ok" else ""
    older = _third_latest(listed)
    calls: list[Call] = [("earnings_history", history), ("return_history", returns)]
    if older is not None:
        calls.insert(0, ("read_release", {"symbol": event.symbol, "accession": older}))
    more_blocks, more_records = _run_calls(registry, calls, ctx)
    return blocks + more_blocks, records + more_records


def _third_latest(release_list_json: str) -> str | None:
    if not release_list_json:
        return None
    releases = ReleaseList.model_validate_json(release_list_json).releases
    return releases[-3].accession if len(releases) >= 3 else None


def gather_masked(
    ev: FullEvidenceConfig, ctx: ToolContext
) -> tuple[list[str], list[ToolCallRecord]]:
    """Every masked tool. quarters_back=2 skips the prior release already in the document."""
    calls: list[Call] = [
        ("prior_release", {"quarters_back": 2}),
        ("past_surprises", {"quarters_back": ev.masked_quarters}),
        ("recent_returns", {"days": ev.masked_recent_days}),
    ]
    return _run_calls(masked_registry(), calls, ctx)


def build_messages(event: AgentEvent, evidence_blocks: list[str]) -> list[Message]:
    masked = event.mask_meta is not None
    as_of = "" if masked else (
        f" The current time is {event.decision_ts.isoformat()} US Eastern. "
        "Data from after this time is not available to you."
    )
    system = SYSTEM_PROMPT.format(
        as_of=as_of, evidence=MASKED_EVIDENCE if masked else UNMASKED_EVIDENCE,
    )
    user = event.document + "\n\n--- EVIDENCE ---\n" + "\n\n".join(evidence_blocks)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def run_full_evidence(
    event: AgentEvent,
    *,
    backend: Backend,
    cfg: AgenticAnalystConfig,
    evidence: FullEvidenceConfig,
    holdout_year: int,
    data_dir: Path,
) -> FullEvidenceRun:
    """Gather every tool's output, then one scoring call with one schema retry."""
    if event.decision_ts.year == holdout_year:
        raise HoldoutSealedError(f"{event.symbol} {event.decision_ts} is in the sealed holdout")
    ctx = _ctx(event, cfg, holdout_year, data_dir)
    if event.mask_meta is None:
        blocks, records = gather_unmasked(event, evidence, ctx)
    else:
        blocks, records = gather_masked(evidence, ctx)
    messages = build_messages(event, blocks)
    call = call_validated(backend, messages, AnalystOutput)
    return FullEvidenceRun(
        symbol=event.symbol, decision_ts=event.decision_ts, masked=event.mask_meta is not None,
        model=backend.model, prompt_hash=prompt_hash(messages), output=call.output,
        failure=None if call.output is not None else "schema",
        input_tokens=call.input_tokens, output_tokens=call.output_tokens,
        tool_calls=records, raw=call.raw, messages=messages,
    )
