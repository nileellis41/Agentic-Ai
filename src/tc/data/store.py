"""Parquet storage, one file per (dataset, symbol), with DuckDB views over each dataset."""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import polars as pl


def dataset_dir(data_dir: Path, dataset: str) -> Path:
    return data_dir / "parquet" / dataset


def symbol_path(data_dir: Path, dataset: str, symbol: str) -> Path:
    return dataset_dir(data_dir, dataset) / f"{symbol}.parquet"


def write_parquet(df: pl.DataFrame, path: Path) -> None:
    """Atomic overwrite, so a re-run never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.write_parquet(tmp)
    os.replace(tmp, path)


def read_dataset(data_dir: Path, dataset: str) -> pl.DataFrame | None:
    files = sorted(dataset_dir(data_dir, dataset).glob("*.parquet"))
    if not files:
        return None
    return pl.concat([pl.read_parquet(f) for f in files], how="diagonal_relaxed")


def connect(data_dir: Path) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with one view per dataset directory."""
    con = duckdb.connect()
    root = data_dir / "parquet"
    if root.exists():
        for d in sorted(p for p in root.iterdir() if p.is_dir() and any(p.glob("*.parquet"))):
            pattern = (d / "*.parquet").as_posix()
            con.execute(
                f"CREATE VIEW {d.name} AS "
                f"SELECT * FROM read_parquet('{pattern}', union_by_name = true)"
            )
    return con
