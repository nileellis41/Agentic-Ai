"""Phase 1: ingest FMP + EDGAR data for the configured universe.

    uv run --env-file .env python scripts/ingest.py [--symbols AAPL MSFT] [--refresh]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.edgar import EdgarClient
from tc.data.fetch import Fetcher
from tc.data.fmp import FmpClient
from tc.data.http import RateLimiter
from tc.data.ingest import run_ingest


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # polars tables break the Windows console default
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--symbols", nargs="+", help="subset of the configured universe")
    p.add_argument("--refresh", action="store_true", help="refetch instead of reading the cache")
    args = p.parse_args()

    cfg, secrets = startup(args.config, "FMP_API_KEY")
    symbols = args.symbols or cfg.universe.symbols
    unknown = sorted(set(symbols) - set(cfg.universe.symbols))
    if unknown:
        raise SystemExit(f"not in config universe: {unknown}")

    cache = DiskCache(cfg.paths.cache_dir)
    with (
        httpx.Client(timeout=cfg.fmp.timeout_s) as fmp_http,
        httpx.Client(
            timeout=cfg.edgar.timeout_s,
            headers={"User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"},
            follow_redirects=True,
        ) as edgar_http,
    ):
        fmp_fetch = Fetcher(
            source="fmp", version=cfg.fmp.api_version, cache=cache, client=fmp_http,
            limiter=RateLimiter(cfg.fmp.max_rps), max_retries=cfg.fmp.max_retries,
            refresh=args.refresh, secret_values=(secrets["FMP_API_KEY"],),
        )
        edgar_fetch = Fetcher(
            source="edgar", version=cfg.edgar.api_version, cache=cache, client=edgar_http,
            limiter=RateLimiter(cfg.edgar.max_rps), max_retries=cfg.edgar.max_retries,
            refresh=args.refresh,
        )
        log = run_ingest(
            cfg,
            FmpClient(fmp_fetch, cfg.fmp.base_url, secrets["FMP_API_KEY"]),
            EdgarClient(edgar_fetch),
            symbols,
        )

    print(log.group_by("dataset", "status").len().sort("dataset", "status"))
    for name, f in (("fmp", fmp_fetch), ("edgar", edgar_fetch)):
        print(f"{name}: {f.stats.network} network calls, {f.stats.cache_hits} cache hits")


if __name__ == "__main__":
    main()
