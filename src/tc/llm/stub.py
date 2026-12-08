"""Stub LLM backend for dry runs (no model): random answers that fit each node's schema, with a
fixed seed, and invalid and cut-off replies at set rates.

The reply depends only on the seed and the prompt (its hash), so an interrupted run replays the
same answers. Each answer quotes evidence from the documents in the prompt, so a valid answer
passes the node's quote check. Rates: with probability `invalid_rate` the reply is not JSON
(finish_reason stop); with probability `cutoff_rate` it is cut off (finish_reason length,
truncated JSON). Answers carry no information: every feature's IC should be near zero.
"""

from __future__ import annotations

import json
import random
import typing
from dataclasses import dataclass, field

from pydantic import StrictBool

from tc.llm.backend import Completion, Message, prompt_hash

DOCS_MARK = "Documents:\n"


def sample_answer(schema: type, rng: random.Random, quote: str) -> dict:
    out: dict = {}
    for name, f in schema.model_fields.items():
        if name == "evidence":
            continue
        ann = f.annotation
        if typing.get_origin(ann) is typing.Literal:
            out[name] = rng.choice(typing.get_args(ann))
        elif ann is StrictBool or ann is bool:
            out[name] = rng.random() < 0.5
        else:  # number with bounds
            lo = next((m.ge for m in f.metadata if hasattr(m, "ge")), -1.0)
            hi = next((m.le for m in f.metadata if hasattr(m, "le")), 1.0)
            out[name] = rng.uniform(lo, hi)
    out["evidence"] = [quote]
    return out


def pick_quote(messages: list[Message], rng: random.Random) -> str:
    """A short exact piece of one non-empty document line of the prompt."""
    user = messages[-1]["content"]
    docs = user.split(DOCS_MARK, 1)[-1]
    lines = [ln for ln in docs.splitlines() if ln.strip() and not ln.startswith("[")]
    if not lines:
        lines = [docs.strip() or "x"]
    line = rng.choice(lines).strip()
    return line[:60].strip() or line


@dataclass
class StubBackend:
    """schemas: (marker in the system message, answer schema) per node."""

    schemas: list[tuple[str, type]]
    seed: int
    invalid_rate: float = 0.0
    cutoff_rate: float = 0.0
    model: str = "stub/random"
    calls: list[str] = field(default_factory=list)  # prompt hashes, in call order

    @property
    def pin(self) -> str:
        return (f"{self.model}|seed={self.seed}|invalid={self.invalid_rate:g}"
                f"|cutoff={self.cutoff_rate:g}")

    def complete(self, messages: list[Message]) -> Completion:
        h = prompt_hash(messages)
        self.calls.append(h)
        rng = random.Random(f"{self.seed}|{h}")
        schema = next((s for mark, s in self.schemas if mark in messages[0]["content"]), None)
        if schema is None:
            raise ValueError("stub: no schema for this prompt")
        text = json.dumps(sample_answer(schema, rng, pick_quote(messages, rng)))
        u = rng.random()
        finish = "stop"
        if u < self.invalid_rate:
            text = "I cannot answer that in JSON."
        elif u < self.invalid_rate + self.cutoff_rate:
            text, finish = text[: len(text) // 2], "length"
        return Completion(text=text, input_tokens=sum(len(m["content"]) for m in messages) // 4,
                          output_tokens=len(text) // 4, finish_reason=finish,
                          model_version=self.pin)
