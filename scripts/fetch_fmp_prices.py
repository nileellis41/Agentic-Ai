r"""FMP historical prices for point-in-time S&P 500 names that have neither valid 01 total-return
data nor Alpaca bars (Nile 2026-12-08, item 7: delisted names). Split-adjusted closes (FMP's
dividend-adjusted series is not available: sleeves.equity.fmp_adjustment, confirm). Writes
data/parquet/universe_fmp/<ticker>.parquet. 2025 is never requested.

    uv run --env-file=../.env --env-file=.env python scripts/fetch_fmp_prices.py <bloomberg folder>
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

import httpx
import polars as pl

from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.fmp import FmpClient
from tc.data.http import RateLimiter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "parquet" / "universe_fmp"
RANGES = ((date(2014, 1, 1), date(2024, 12, 31)), (date(2026, 1, 1), date(2026, 11, 30)))


def main() -> None:
    folder = Path(sys.argv[1])
    cfg, secrets = startup(ROOT / "config" / "config.yaml", "FMP_API_KEY")
    blocks = pl.read_csv(ROOT / "reports/universe/audit_blocks.csv", infer_schema_length=0)
    ok01 = set(blocks.filter((pl.col("file") == "01_Returns_Regime_v2.xlsx")
                             & (pl.col("rows").cast(pl.Int64) > 0))["ticker"]
               .str.replace(" US Equity", "").to_list())
    tick = [t.replace(" US Equity", "") for t in
            pl.read_csv(folder / "universe_tickers.csv")["ticker"].to_list()]
    need = []
    for t in tick:
        if re.match(r"^\d+D$", t) or t in ok01:
            continue
        f = ROOT / "data/parquet/universe_bars" / f"{t.replace('/', '.')}.parquet"
        if not f.is_file() or pl.read_parquet(f).height == 0:
            need.append(t)
    print(f"{len(need)} names need FMP")
    OUT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=cfg.fmp.timeout_s) as http:
        fmp = FmpClient(Fetcher(source="fmp", version=cfg.fmp.api_version,
                                cache=DiskCache(cfg.paths.cache_dir), client=http,
                                limiter=RateLimiter(cfg.fmp.max_rps),
                                max_retries=cfg.fmp.max_retries, refresh=False,
                                secret_values=(secrets["FMP_API_KEY"],)),
                        cfg.fmp.base_url, secrets["FMP_API_KEY"])
        got = 0
        for t in need:
            recs = []
            for a, b in RANGES:
                res = fmp.prices(t.replace("/", "-"), "split_adjusted", a, b)
                recs += res.records
            rows = [{"date": date.fromisoformat(r["date"][:10]), "close": float(r["close"])}
                    for r in recs if r.get("close") is not None]
            df = pl.DataFrame(rows, schema={"date": pl.Date, "close": pl.Float64}).unique("date")
            df = df.filter(pl.col("date").dt.year() != 2025).sort("date")
            if df.height:
                df.write_parquet(OUT / f"{t.replace('/', '.')}.parquet")
                got += 1
        print(f"FMP: {got} of {len(need)} names with prices")


if __name__ == "__main__":
    main()
