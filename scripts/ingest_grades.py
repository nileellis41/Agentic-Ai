"""Fetch FMP analyst rating actions and monthly rating counts (2 FMP calls per symbol, cached).

    uv run --env-file .env python scripts/ingest_grades.py [--symbols AAPL JPM]

Defaults to the symbols in the event table, not the whole config universe, because this FMP
key stops at 250 calls a day. Writes analyst_grades and analyst_grade_counts, and logs to
fmp_grades_log (not ingest_log, which the data checks read). A restricted (402) or empty
symbol is logged and counted, never filled in.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx
import polars as pl

from tc.config import startup
from tc.control.pipeline import load_events
from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.fmp import FmpClient, FmpStatus
from tc.data.http import RateLimiter
from tc.data.ingest import IngestLog
from tc.data.store import symbol_path, write_parquet

GRADES_SCHEMA = {"symbol": pl.String, "date": pl.Date, "firm": pl.String,
                 "previous_grade": pl.String, "new_grade": pl.String, "action": pl.String}
COUNTS_SCHEMA = {"symbol": pl.String, "date": pl.Date, "strong_buy": pl.Int64, "buy": pl.Int64,
                 "hold": pl.Int64, "sell": pl.Int64, "strong_sell": pl.Int64}


def grades_frame(symbol: str, records: list[dict]) -> pl.DataFrame:
    rows = [{"symbol": symbol, "date": r["date"], "firm": r.get("gradingCompany"),
             "previous_grade": r.get("previousGrade"), "new_grade": r.get("newGrade"),
             "action": r.get("action")} for r in records]
    return pl.DataFrame(rows, schema={**GRADES_SCHEMA, "date": pl.String}).with_columns(
        pl.col("date").str.to_date()).sort("date")


def counts_frame(symbol: str, records: list[dict]) -> pl.DataFrame:
    rows = [{"symbol": symbol, "date": r["date"], "strong_buy": r["analystRatingsStrongBuy"],
             "buy": r["analystRatingsBuy"], "hold": r["analystRatingsHold"],
             "sell": r["analystRatingsSell"], "strong_sell": r["analystRatingsStrongSell"]}
            for r in records]
    return pl.DataFrame(rows, schema={**COUNTS_SCHEMA, "date": pl.String}).with_columns(
        pl.col("date").str.to_date()).sort("date")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--symbols", nargs="*")
    args = p.parse_args()
    cfg, secrets = startup(args.config, "FMP_API_KEY")
    symbols = args.symbols or sorted(load_events(cfg)["symbol"].unique().to_list())
    log = IngestLog()
    root = cfg.paths.data_dir
    with httpx.Client(timeout=cfg.fmp.timeout_s) as http:
        fetcher = Fetcher(
            source="fmp", version=cfg.fmp.api_version, cache=DiskCache(cfg.paths.cache_dir),
            client=http, limiter=RateLimiter(cfg.fmp.max_rps), max_retries=cfg.fmp.max_retries,
            refresh=False, secret_values=(secrets["FMP_API_KEY"],),
        )
        fmp = FmpClient(fetcher, cfg.fmp.base_url, secrets["FMP_API_KEY"])
        for symbol in symbols:
            for dataset, call, build in (
                ("analyst_grades", fmp.grades, grades_frame),
                ("analyst_grade_counts", fmp.grades_historical, counts_frame),
            ):
                res = call(symbol)
                log.add_fmp(dataset, symbol, res)
                if res.status is FmpStatus.OK:
                    write_parquet(build(symbol, res.records), symbol_path(root, dataset, symbol))
        print(f"FMP {fetcher.stats}")
    frame = log.frame()
    name = log.run_ts[:19].replace(":", "")
    write_parquet(frame, root / "parquet" / "fmp_grades_log" / f"{name}.parquet")
    print(frame.group_by("dataset", "status").agg(pl.len(), pl.col("n_rows").sum())
          .sort("dataset", "status"))


if __name__ == "__main__":
    main()
