"""Fetch EDGAR XBRL facts and SIC codes for the quant arm v2. EDGAR only: no FMP calls.

    uv run --env-file .env python scripts/ingest_financials.py [--symbols MSFT JPM]

Writes the xbrl_facts and company_sic datasets. Its log goes to xbrl_ingest_log, not
ingest_log, because the data checks read the latest ingest_log run as the full ingest.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx
import polars as pl

from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.edgar import EdgarClient
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.data.ingest import IngestLog, ingest_financials, resolve_cik
from tc.data.store import read_dataset, write_parquet


def fmp_cik(data_dir: Path, symbol: str) -> int | None:
    profile = read_dataset(data_dir, "profile")
    if profile is None:
        return None
    hit = profile.filter(pl.col("symbol") == symbol)["cik_fmp"].drop_nulls()
    return int(hit[0]) if hit.len() else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    parser.add_argument("--symbols", nargs="*")
    args = parser.parse_args()
    cfg, secrets = startup(args.config)
    symbols = args.symbols or cfg.universe.symbols
    unknown = sorted(set(symbols) - set(cfg.universe.symbols))
    if unknown:
        raise SystemExit(f"not in config universe: {unknown}")

    log = IngestLog()
    with httpx.Client(
        timeout=cfg.edgar.timeout_s,
        headers={"User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"},
        follow_redirects=True,
    ) as http:
        fetcher = Fetcher(
            source="edgar", version=cfg.edgar.api_version, cache=DiskCache(cfg.paths.cache_dir),
            client=http, limiter=RateLimiter(cfg.edgar.max_rps),
            max_retries=cfg.edgar.max_retries, refresh=False,
        )
        edgar = EdgarClient(fetcher)
        ticker_map = edgar.ticker_map()
        for i, symbol in enumerate(symbols, 1):
            print(f"[{i}/{len(symbols)}] {symbol}", flush=True)
            try:
                cik, source = resolve_cik(symbol, ticker_map, fmp_cik(cfg.paths.data_dir, symbol))
            except LookupError as exc:
                log.add("cik", symbol, "missing", 0, "company_tickers+profile", str(exc))
                continue
            log.add("cik", symbol, "ok", 1, source, str(cik))
            ingest_financials(cfg, edgar, symbol, cik, log)
        print(f"EDGAR {fetcher.stats}")

    frame = log.frame()
    name = log.run_ts[:19].replace(":", "")
    write_parquet(frame, cfg.paths.data_dir / "parquet" / "xbrl_ingest_log" / f"{name}.parquet")
    print(frame.group_by("dataset", "status").agg(pl.len(), pl.col("n_rows").sum())
          .sort("dataset", "status"))


if __name__ == "__main__":
    main()
