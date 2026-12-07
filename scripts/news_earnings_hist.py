"""Item 2.02 filing times from 2014-10 for the news-arm names -> news_earnings_hist/<SYMBOL>.

    uv run python scripts/news_earnings_hist.py

Book v4 needs each quarter's filing a year earlier to set an expected earnings date that is
known in advance (same quarter last year + 52 weeks). news_earnings starts 2015-11, so this
writes a separate dataset with an earlier start. EDGAR submissions are cached (rule 3); the
same ticker resolution and CIK overrides as news_ingest. Filing dates are not returns, so the
sealed year's filing dates are kept (they set 2026's expected dates); no 2025 price is read.
"""

from __future__ import annotations

from datetime import date

import httpx
import polars as pl

from tc.config import require_env
from tc.data.cache import DiskCache
from tc.data.edgar import EdgarClient, select_earnings_filings
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.data.ingest import resolve_cik
from tc.data.store import symbol_path, write_parquet
from tc.news.config import load_news_config

START = date(2014, 10, 1)
SCHEMA = {"symbol": pl.String, "cik": pl.Int64, "accession": pl.String,
          "acceptance_et": pl.Datetime("us")}


def main() -> None:
    from pathlib import Path
    ncfg, cfg = load_news_config(Path("config/news_arm.yaml"))
    env = require_env("EDGAR_USER_AGENT")
    cache = DiskCache(cfg.paths.cache_dir)
    with httpx.Client(timeout=cfg.edgar.timeout_s, follow_redirects=True, headers={
            "User-Agent": env["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"}) as http:
        edgar = EdgarClient(Fetcher(source="edgar", version=cfg.edgar.api_version, cache=cache,
                                    client=http, limiter=RateLimiter(cfg.edgar.max_rps),
                                    max_retries=cfg.edgar.max_retries, refresh=False))
        ticker_map = edgar.ticker_map()
        missing = []
        for symbol in cfg.universe.symbols:
            try:
                cik, _ = resolve_cik(symbol, ticker_map, ncfg.news.cik_overrides.get(symbol))
            except LookupError:
                missing.append(symbol)
                continue
            hits = select_earnings_filings(edgar.filings(cik), cfg.edgar.earnings_item,
                                           cfg.edgar.forms, START, cfg.date_range.end)
            frame = pl.DataFrame([{"symbol": symbol, "cik": cik, "accession": f.accession,
                                   "acceptance_et": f.acceptance_et} for f in hits],
                                 schema=SCHEMA)
            write_parquet(frame, symbol_path(cfg.paths.data_dir, "news_earnings_hist", symbol))
            print(f"{symbol}: {frame.height}", flush=True)
    print(f"missing CIK: {missing}")


if __name__ == "__main__":
    main()
