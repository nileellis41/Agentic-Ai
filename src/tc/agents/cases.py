"""Shared machinery for the quant Bull and Bear agents (docs/portfolio_prereg.md section 0).

Each evidence item is a column with a sign fixed in the pre-registration. Its z-score uses the
fit window's mean and std only (rule 9). An agent's score is the equally weighted mean of
max(sign * z, 0) over the items that are present; a null item is listed in `missing` and left
out of the mean, never imputed (rule 6).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import polars as pl
from pydantic import BaseModel, ConfigDict

import decisions
from tc.agents.messages import Case, Evidence


@dataclass(frozen=True)
class EvidenceSpec:
    column: str
    sign: Literal[1, -1]
    why: str


class Scaler(BaseModel):
    """Fit-window mean and std per column. Saved with the frozen book, never refit on test."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mean: dict[str, float]
    std: dict[str, float]
    n: dict[str, int]
    window: tuple[str, str]

    def z(self, column: str, value: float) -> float:
        return (value - self.mean[column]) / self.std[column]

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Scaler:
        return cls.model_validate(json.loads(path.read_text(encoding="utf-8")))


class ScalerFitError(ValueError):
    pass


def fit_scaler(
    rows: pl.DataFrame, columns: list[str], *, ts_col: str, start: datetime, end: datetime,
    min_obs: int | None = None,
) -> Scaler:
    """Mean and std of each column over rows with start <= ts <= end. Too few rows raises.
    `min_obs` not given: read from the register (cases.scaler_min_obs)."""
    if min_obs is None:
        min_obs = int(decisions.get("cases.scaler_min_obs"))
    fit = rows.filter(pl.col(ts_col).is_between(start, end))
    mean, std, n = {}, {}, {}
    for c in columns:
        s = fit[c].drop_nulls().drop_nans()
        if s.len() < min_obs:
            raise ScalerFitError(f"{c}: {s.len()} fit rows, need {min_obs}")
        sd = float(s.std())
        if not sd > 0:
            raise ScalerFitError(f"{c}: zero std in the fit window")
        mean[c], std[c], n[c] = float(s.mean()), sd, s.len()
    return Scaler(mean=mean, std=std, n=n, window=(start.isoformat(), end.isoformat()))


def _present(value: Any) -> bool:
    return value is not None and not (isinstance(value, float) and math.isnan(value))


def build_case(
    side: Literal["bull", "bear"], row: dict[str, Any], specs: tuple[EvidenceSpec, ...],
    scaler: Scaler, asof: datetime,
) -> Case:
    present = [s for s in specs if _present(row.get(s.column))]
    missing = tuple(s.column for s in specs if not _present(row.get(s.column)))
    if not present:
        return Case(side=side, score=0.0, evidence=(), missing=missing)
    weight = 1.0 / len(present)
    evidence = []
    for s in present:
        value = float(row[s.column])
        z = s.sign * scaler.z(s.column, value)
        evidence.append(Evidence(name=s.column, value=value, z=z, weight=weight, asof=asof))
    score = sum(max(e.z, 0.0) * e.weight for e in evidence)
    return Case(side=side, score=score, evidence=tuple(evidence), missing=missing)
