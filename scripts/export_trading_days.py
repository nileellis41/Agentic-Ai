"""Trading calendar for the v2 node events (HPC has no price data): the dates of SPY's daily
bars, sealed year dropped at the scan, no prices.

    uv run python scripts/export_trading_days.py
    -> data/parquet/text_features/trading_days.parquet (date)
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

import decisions

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "parquet" / "text_features" / "trading_days.parquet"


def main() -> None:
    sealed = int(decisions.get("evaluation.sealed_year"))
    days = (pl.scan_parquet(ROOT / "data" / "parquet" / "prices" / "SPY.parquet")
            .filter(pl.col("date").dt.year() != sealed).select("date").unique().sort("date")
            .collect())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    days.write_parquet(OUT)
    print(f"{days.height} trading days {days['date'].min()}..{days['date'].max()} -> {OUT}")


if __name__ == "__main__":
    main()
