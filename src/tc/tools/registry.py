"""Tool registry: name -> typed callable. Agents reach tools only through `call`, which logs."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ValidationError

if TYPE_CHECKING:
    from tc.audit.mask import MaskMeta

ToolStatus = Literal["ok", "refused_point_in_time", "invalid_input", "unknown_tool", "not_found"]


class ToolRefusedError(Exception):
    """The request reaches past the event's decision time."""


class ToolNotFoundError(Exception):
    """The request is valid, but the data does not exist."""


@dataclass(frozen=True)
class ToolContext:
    """Set by the harness per event. Not part of any tool's input, so a model cannot change it."""

    decision_ts: datetime
    holdout_year: int
    data_dir: Path
    max_chars: int
    max_rows: int
    event_symbol: str | None = None  # masked runs only
    mask_meta: MaskMeta | None = None  # masked runs only


@dataclass(frozen=True)
class ToolSpec:
    name: str
    group: Literal["data", "audit", "risk"]
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    fn: Callable[[Any, ToolContext], BaseModel]


class ToolCallRecord(BaseModel):
    tool: str
    input_hash: str
    latency_ms: float
    cache_hit: bool  # False for every parquet tool: they read local files, not the cache
    status: ToolStatus
    detail: str


def _hash_args(args: dict[str, Any]) -> str:
    blob = json.dumps(args, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"tool {spec.name!r} is already registered")
        self._tools[spec.name] = spec

    def catalog(self, group: str) -> list[dict[str, Any]]:
        """Name, description and input schema of each tool in a group, for the system prompt."""
        return [
            {
                "name": s.name,
                "description": s.description,
                "input": s.input_model.model_json_schema(),
            }
            for s in self._tools.values()
            if s.group == group
        ]

    def call(self, name: str, args: dict[str, Any], ctx: ToolContext) -> tuple[str, ToolCallRecord]:
        """Run one tool. A bad call is returned to the agent as a status, never raised."""
        start = time.perf_counter()
        status, payload = self._dispatch(name, args, ctx)
        record = ToolCallRecord(
            tool=name,
            input_hash=_hash_args(args),
            latency_ms=(time.perf_counter() - start) * 1000,
            cache_hit=False,
            status=status,
            detail="" if status == "ok" else payload,
        )
        return payload, record

    def _dispatch(
        self, name: str, args: dict[str, Any], ctx: ToolContext
    ) -> tuple[ToolStatus, str]:
        spec = self._tools.get(name)
        if spec is None:
            return "unknown_tool", f"no tool named {name!r}"
        try:
            parsed = spec.input_model.model_validate(args)
        except ValidationError as exc:
            return "invalid_input", str(exc)
        try:
            output = spec.fn(parsed, ctx)
        except ToolRefusedError as exc:
            return "refused_point_in_time", str(exc)
        except ToolNotFoundError as exc:
            return "not_found", str(exc)
        return "ok", spec.output_model.model_validate(output).model_dump_json()
