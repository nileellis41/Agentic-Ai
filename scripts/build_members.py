"""Survey the S&P 500 membership at a date and write the input for select_universe.py.

    uv run --env-file .env python scripts/build_members.py --components components.csv

Writes reports/universe_members.csv (eligible) and reports/universe_excluded.csv (with reasons).
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import httpx
import polars as pl

from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.edgar import EdgarClient
from tc.data.fetch import Fetcher
from tc.data.fmp import FmpClient
from tc.data.http import RateLimiter
from tc.universe.members import members_at, one_class_per_company, survey_symbol


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--components", type=Path, required=True)
    p.add_argument("--as-of", type=date.fromisoformat, default=date(2015, 1, 2))
    args = p.parse_args()

    cfg, secrets = startup(args.config, "FMP_API_KEY")
    snapshot, symbols = members_at(args.components, args.as_of)
    print(f"snapshot {snapshot}: {len(symbols)} tickers")
    cache = DiskCache(cfg.paths.cache_dir)
    with (
        httpx.Client(timeout=cfg.fmp.timeout_s) as fmp_http,
        httpx.Client(
            timeout=cfg.edgar.timeout_s,
            headers={"User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"},
            follow_redirects=True,
        ) as edgar_http,
    ):
        fmp = FmpClient(
            Fetcher(
                source="fmp", version=cfg.fmp.api_version, cache=cache, client=fmp_http,
                limiter=RateLimiter(cfg.fmp.max_rps), max_retries=cfg.fmp.max_retries,
                refresh=False, secret_values=(secrets["FMP_API_KEY"],),
            ),
            cfg.fmp.base_url, secrets["FMP_API_KEY"],
        )
        edgar = EdgarClient(Fetcher(
            source="edgar", version=cfg.edgar.api_version, cache=cache, client=edgar_http,
            limiter=RateLimiter(cfg.edgar.max_rps), max_retries=cfg.edgar.max_retries,
            refresh=False,
        ))
        ticker_map = edgar.ticker_map()
        items = (cfg.edgar.earnings_item, cfg.edgar.forms)
        rows = []
        for i, symbol in enumerate(symbols, 1):
            rows.append(survey_symbol(symbol, args.as_of, fmp, edgar, ticker_map, items))
            if i % 50 == 0:
                print(f"{i}/{len(symbols)}", flush=True)

    frame = pl.DataFrame(one_class_per_company(rows), infer_schema_length=None)
    reports = cfg.paths.reports_dir
    reports.mkdir(parents=True, exist_ok=True)
    frame.filter(pl.col("reason").is_null()).drop("reason").write_csv(
        reports / "universe_members.csv"
    )
    excluded = frame.filter(pl.col("reason").is_not_null())
    excluded.write_csv(reports / "universe_excluded.csv")
    print(f"eligible {frame.height - excluded.height}, excluded {excluded.height}")
    for reason, n in excluded["reason"].value_counts(sort=True).iter_rows():
        print(f"  {reason}: {n}")


if __name__ == "__main__":
    main()
