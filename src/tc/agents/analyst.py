"""Phase 4 Analyst: fixed retrieval, then one scoring call. The LLM gets no tools here."""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from tc.agents.messages import AnalystOutput
from tc.llm.backend import Backend, Message, prompt_hash
from tc.llm.validate import call_validated

SYSTEM_PROMPT = """\
You are an equity analyst. You are given a company's earnings release, consensus estimates and \
the prior-quarter release. Predict the direction and strength of the stock's reaction relative to \
the market.

Reply with exactly one JSON object and no other text:
{"score": <-1 to 1>, "confidence": <0 to 1>, "eps_actual": <number or null>, \
"revenue_actual": <number or null>, \
"guidance_change": "raised|maintained|lowered|withdrawn|none", \
"rationale": "<at most 80 words>"}
"""


@dataclass(frozen=True)
class Document:
    text: str
    truncated: bool


@dataclass(frozen=True)
class AnalystRun:
    output: AnalystOutput | None
    prompt_hash: str
    model: str
    input_tokens: int
    output_tokens: int
    raw: tuple[str, ...]


def retrieve_releases(filings: pl.DataFrame, event: dict) -> tuple[str, str | None] | None:
    """Fixed retrieval: this release and the latest earlier one. None if this one has no text."""
    rows = filings.filter(
        (pl.col("symbol") == event["symbol"]) & (pl.col("exhibit_status") == "ok")
    ).sort("acceptance_et")
    current = rows.filter(pl.col("accession") == event["accession"])
    if current.is_empty():
        return None
    earlier = rows.filter(pl.col("acceptance_et") < current["acceptance_et"][0])
    prior = None if earlier.is_empty() else earlier["text"][-1]
    return current["text"][0], prior


def build_document(event: dict, current: str, prior: str | None, max_chars: int) -> Document:
    """About 3,000 tokens: two thirds for this release, the rest for the prior quarter."""
    keep_current, keep_prior = max_chars * 2 // 3, max_chars // 3
    parts = [
        f"Consensus EPS: {event['eps_estimated']}",
        f"Consensus revenue: {event['revenue_estimated']}",
        "--- EARNINGS RELEASE ---",
        current[:keep_current],
    ]
    if prior is not None:
        parts += ["--- PRIOR-QUARTER RELEASE ---", prior[:keep_prior]]
    truncated = len(current) > keep_current or (prior is not None and len(prior) > keep_prior)
    return Document("\n".join(parts), truncated)


def analyst_messages(document: str) -> list[Message]:
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": document}]


def score_document(document: str, backend: Backend) -> AnalystRun:
    messages = analyst_messages(document)
    call = call_validated(backend, messages, AnalystOutput)
    return AnalystRun(
        output=call.output, prompt_hash=prompt_hash(messages), model=backend.model,
        input_tokens=call.input_tokens, output_tokens=call.output_tokens, raw=tuple(call.raw),
    )
