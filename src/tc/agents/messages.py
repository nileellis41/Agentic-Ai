"""Typed messages passed between agents by the control plane."""

from __future__ import annotations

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
