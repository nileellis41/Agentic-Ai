"""Gates and circuit breakers. Each one raises and stops the run; none of them can be skipped."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import polars as pl

from tc.events.build import RETURN_COLUMNS


class GateError(RuntimeError):
    pass


def require_phase2_confirmed(report: Path) -> None:
    """CHECKED needs `confirmed: true` in the report's front matter, set by the user."""
    if not report.exists():
        raise GateError(f"{report} does not exist; run the Phase 2 data checks first")
    lines = report.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        raise GateError(f"{report} has no front matter")
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, _, value = line.partition(":")
        if key.strip() == "confirmed" and value.strip() == "true":
            return
    raise GateError(f"{report} is not confirmed; review it and set `confirmed: true`")


def require_sealed_holdout(df: pl.DataFrame, *, unsealed: bool) -> None:
    """Every read of returns goes through here: sealed holdout rows must hold no returns."""
    if unsealed:
        return
    leaked = df.filter(
        pl.col("holdout") & pl.any_horizontal(pl.col(c).is_not_null() for c in RETURN_COLUMNS)
    )
    if not leaked.is_empty():
        raise GateError(f"{leaked.height} sealed holdout rows hold returns")


@dataclass
class CostMeter:
    """Stops the run at the API cost cap. Unset prices block the run instead of assuming free."""

    cap_usd: float
    input_usd_per_mtok: float | None
    output_usd_per_mtok: float | None
    cache_write_multiplier: float
    cache_read_multiplier: float
    spent_usd: float = 0.0

    def add(
        self, input_tokens: int, output_tokens: int, cache_write: int = 0, cache_read: int = 0
    ) -> None:
        """Cache tokens are separate from input_tokens and priced as multiples of the input."""
        if self.input_usd_per_mtok is None or self.output_usd_per_mtok is None:
            raise GateError("LLM prices are null in config; set them before any LLM run")
        cached = cache_write * self.cache_write_multiplier + cache_read * self.cache_read_multiplier
        self.spent_usd += (
            (input_tokens + cached) * self.input_usd_per_mtok
            + output_tokens * self.output_usd_per_mtok
        ) / 1e6
        if self.spent_usd >= self.cap_usd:
            raise GateError(f"cost ${self.spent_usd:.2f} reached the ${self.cap_usd:.2f} cap")


@dataclass
class SchemaBreaker:
    """Stops the run once the schema-failure rate passes the threshold after a minimum sample."""

    threshold: float
    min_events: int
    events: int = 0
    failures: int = 0

    def record(self, ok: bool) -> None:
        self.events += 1
        self.failures += not ok
        if self.events >= self.min_events and self.failures / self.events > self.threshold:
            raise GateError(
                f"schema failures {self.failures}/{self.events} exceed {self.threshold:.0%}"
            )
