"""Typed messages passed between agents by the control plane."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

GuidanceChange = Literal["raised", "maintained", "lowered", "withdrawn", "none"]
MAX_RATIONALE_WORDS = 80


class AnalystOutput(BaseModel):
    """Phase 4 schema. Out-of-range values fail validation; they are never clipped (rule 6)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    score: float = Field(ge=-1, le=1)
    confidence: float = Field(ge=0, le=1)
    eps_actual: float | None
    revenue_actual: float | None
    guidance_change: GuidanceChange
    rationale: str

    @field_validator("rationale")
    @classmethod
    def _short(cls, value: str) -> str:
        n = len(value.split())
        if n > MAX_RATIONALE_WORDS:
            raise ValueError(f"rationale has {n} words, max {MAX_RATIONALE_WORDS}")
        return value


# Agents v2 (docs/agents_v2.md): Bull, Bear and Portfolio Manager messages.


class Evidence(BaseModel):
    """One input to a case, kept so every case can be broken down item by item."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    value: float
    z: float
    weight: float = Field(ge=0)
    asof: datetime


class Case(BaseModel):
    """Bull's or Bear's case. score 0 means no case; it is never negative."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    side: Literal["bull", "bear"]
    score: float = Field(ge=0)
    evidence: tuple[Evidence, ...]
    missing: tuple[str, ...] = ()  # inputs that were null for this row (rule 6: counted)


Direction = Literal["long", "short", "flat", "risk_on", "risk_off", "hold"]


class PMDecision(BaseModel):
    """The Portfolio Manager's conclusion from Bull and Bear, before the Risk Manager."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    direction: Direction
    net: float
    requested_size: float = Field(ge=0)
    reason: str
