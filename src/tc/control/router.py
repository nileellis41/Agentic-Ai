"""Pre/post-cutoff router, on the measured cutoff only. A missing entry is an error (no default)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import yaml


class MissingCutoffError(LookupError):
    pass


def load_cutoff(path: Path, model: str) -> date:
    if not path.exists():
        raise MissingCutoffError(f"{path} does not exist; measure the cutoff first")
    cutoffs = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    value = cutoffs.get(model)
    if value is None:
        raise MissingCutoffError(f"no measured cutoff for {model} in {path}")
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def tag_period(df: pl.DataFrame, cutoff: date) -> pl.DataFrame:
    return df.with_columns(
        pl.when(pl.col("decision_ts").dt.date() <= cutoff)
        .then(pl.lit("pre"))
        .otherwise(pl.lit("post"))
        .alias("period")
    )
