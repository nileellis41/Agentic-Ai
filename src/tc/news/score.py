"""Stage 1 scorer: one LLM call per (symbol, trading day) with that day's pre-open stories.

The prompt carries the ticker and the stories (newest first) with times relative to the
decision time, never calendar dates (config `include_dates: false`), so the model is not
handed the date it would need to recall what the stock did. It asks whether the news is good
or bad for the share price; the evaluation, not the prompt, decides whether that predicts.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from tc.llm.backend import Backend, Message, prompt_hash
from tc.llm.validate import call_validated
from tc.news.config import LlmSettings

PROMPT_VERSION = "news-sentiment-v1"

SYSTEM = (
    "You are an equity research analyst. You read news stories about one US-listed company, "
    "all published before today's market open, and judge whether, taken together, they are "
    "good or bad news for the company's share price over the coming trading day.\n"
    "Ignore stories that are not really about this company (index or sector roundups, "
    "lists). Market-wide news counts only through its effect on this company.\n"
    "Reply with one JSON object and nothing else:\n"
    '{"sentiment": number from -1 (clearly bad) to 1 (clearly good), 0 if neutral or not '
    'material, "materiality": number from 0 (irrelevant) to 1 (major, price-moving), '
    '"confidence": number from 0 to 1, "reason": "one sentence, at most 25 words"}'
)


class NewsScore(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentiment: float = Field(ge=-1, le=1)
    materiality: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(max_length=400)


def select_stories(assigned: pl.DataFrame, symbol: str, day: date, k: int) -> list[dict]:
    """The day's stories for one symbol, newest first, at most k (the rest are counted)."""
    return (assigned.filter((pl.col("symbol") == symbol) & (pl.col("date") == day))
            .sort("created_at_et", descending=True).head(k).to_dicts())


def _hours_before(created: datetime, decision: datetime) -> str:
    h = (decision - created).total_seconds() / 3600
    return f"{h:.0f}h" if h >= 1 else f"{h * 60:.0f}min"


def story_line(row: dict, s: LlmSettings) -> str:
    text = row["headline"].strip()
    summary = (row.get("summary") or "").strip()
    if summary and summary != text:
        text = f"{text}. {summary}"
    text = " ".join(text.split())[: s.max_chars_per_story]
    when = (f"{row['created_at_et']:%Y-%m-%d %H:%M} ET" if s.include_dates
            else f"{_hours_before(row['created_at_et'], row['decision_ts'])} before the open")
    return f"- [{when}] {text}"


def build_messages(symbol: str, rows: list[dict], s: LlmSettings,
                   n_total: int | None = None) -> list[Message]:
    n_total = len(rows) if n_total is None else n_total
    lines = "\n".join(story_line(r, s) for r in rows)
    user = (f"Company ticker: {symbol}\n"
            f"Stories since the previous pre-open cutoff, newest first "
            f"({len(rows)} shown of {n_total}):\n{lines}")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def score_day(backend: Backend, symbol: str, day: date, rows: list[dict], n_total: int,
              s: LlmSettings) -> dict[str, Any]:
    """One scored record. A failed reply keeps its raw text and null scores (no salvage)."""
    msgs = build_messages(symbol, rows, s, n_total)
    res = call_validated(backend, msgs, NewsScore)
    out = res.output
    return {
        "symbol": symbol, "date": day, "model": backend.model, "prompt_version": PROMPT_VERSION,
        "prompt_hash": prompt_hash(msgs), "n_stories": n_total, "n_sent": len(rows),
        "story_ids": [r["id"] for r in rows], "ok": out is not None,
        "sentiment": out.sentiment if out else None,
        "materiality": out.materiality if out else None,
        "confidence": out.confidence if out else None,
        "reason": out.reason if out else None,
        "input_tokens": res.input_tokens, "output_tokens": res.output_tokens,
        "attempts": len(res.raw), "raw": res.raw,
    }
