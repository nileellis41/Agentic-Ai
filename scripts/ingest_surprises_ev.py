"""Book E step 3: FMP earnings history (EPS, revenue: actual vs estimate), event-vol names.

    uv run --env-file ../.env --env-file .env python scripts/ingest_surprises_ev.py [--symbols A B]

Defaults to the 95 names in data/parquet/event_vol/moves.parquet (portfolio_prereg.md section 1).
Writes the dataset `ev_earnings` (same schema as fmp_earnings), NOT fmp_earnings, so the original
13-name event table cannot change. Logs to ev_earnings_log. One cached FMP call per symbol (the
key stops at 250 a day). A restricted (402) or empty symbol is logged and counted, never filled.
No returns are read.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx
import polars as pl

from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.fmp import FmpClient, FmpStatus
from tc.data.http import RateLimiter
from tc.data.ingest import IngestLog, earnings_frame
from tc.data.store import symbol_path, write_parquet

DATASET = "ev_earnings"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--symbols", nargs="*")
    args = p.parse_args()
    cfg, secrets = startup(args.config, "FMP_API_KEY")
    root = cfg.paths.data_dir
    symbols = args.symbols or sorted(
        pl.read_parquet(root / "parquet" / "event_vol" / "moves.parquet")["symbol"]
        .unique()
        .to_list()
    )
    log = IngestLog()
    with httpx.Client(timeout=cfg.fmp.timeout_s) as http:
        fetcher = Fetcher(
            source="fmp",
            version=cfg.fmp.api_version,
            cache=DiskCache(cfg.paths.cache_dir),
            client=http,
            limiter=RateLimiter(cfg.fmp.max_rps),
            max_retries=cfg.fmp.max_retries,
            refresh=False,
            secret_values=(secrets["FMP_API_KEY"],),
        )
        fmp = FmpClient(fetcher, cfg.fmp.base_url, secrets["FMP_API_KEY"])
        for symbol in symbols:
            res = fmp.earnings(symbol)
            log.add_fmp(DATASET, symbol, res)
            if res.status is FmpStatus.OK:
                write_parquet(
                    earnings_frame(symbol, res.records), symbol_path(root, DATASET, symbol)
                )
        print(f"{len(symbols)} symbols; FMP {fetcher.stats}")
    frame = log.frame()
    name = log.run_ts[:19].replace(":", "")
    write_parquet(frame, root / "parquet" / f"{DATASET}_log" / f"{name}.parquet")
    print(frame.group_by("status").agg(pl.len(), pl.col("n_rows").sum()).sort("status"))


if __name__ == "__main__":
    main()
