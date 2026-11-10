"""The shared fail path: strip one code fence, validate, one retry with the error, then fail."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

from tc.llm.backend import Backend, Message

T = TypeVar("T", bound=BaseModel)
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n?\s*```\s*$", re.DOTALL)


def strip_code_fence(text: str) -> str:
    """Remove one fence wrapping the whole reply. Text around a fence stays and fails validation."""
    match = _FENCE.match(text)
    return match.group(1) if match else text


@dataclass
class ValidatedCall(Generic[T]):  # noqa: UP046 (project targets Python 3.11)
    output: T | None
    input_tokens: int = 0
    output_tokens: int = 0
    raw: list[str] = field(default_factory=list)


def call_validated(backend: Backend, messages: list[Message], model: type[T]) -> ValidatedCall[T]:
    """One call plus at most one retry. `output` is None on failure; nothing is salvaged."""
    convo = list(messages)
    result: ValidatedCall[T] = ValidatedCall(output=None)
    for attempt in range(2):
        completion = backend.complete(convo)
        result.input_tokens += completion.input_tokens
        result.output_tokens += completion.output_tokens
        result.raw.append(completion.text)
        try:
            result.output = model.model_validate_json(strip_code_fence(completion.text))
            return result
        except ValidationError as exc:
            if attempt == 0:
                convo += [
                    {"role": "assistant", "content": completion.text},
                    {"role": "user", "content": f"Invalid reply: {exc}\nTry again."},
                ]
    return result
