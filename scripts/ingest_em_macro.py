"""Emerging-market data layer (FX arm and EM bonds): BIS daily policy rates and exchange rates.

    uv run python scripts/ingest_em_macro.py

Countries: Brazil, Mexico, Chile, Colombia, India, Thailand (user 2026-12-07), plus the US
policy rate for carry. Source: BIS statistics API (stats.bis.org, SDMX v1, CSV), free and public.
- WS_CBPOL D.<country>: central bank policy rate, daily (the rate in force that day).
- WS_XRU D.<country>.<ccy>.A: units of local currency per USD, daily average of observations.
Writes data/parquet/em_macro/{policy_rates,fx_usd}.parquet (long: country, date, value).
2025 rows are dropped before writing (rule 2). Every response is cached on disk (rule 3).
No return or strategy statistic is computed here.
"""

from __future__ import annotations

import io
from pathlib import Path

import httpx
import polars as pl

from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.data.store import write_parquet

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://stats.bis.org/api/v1/data"
COUNTRIES = {"BR": "BRL", "MX": "MXN", "CL": "CLP", "CO": "COP", "IN": "INR", "TH": "THB"}
START, END = "1995-01-01", "2026-12-31"
SEALED_YEAR = 2025


def fetch_csv(f: Fetcher, flow: str, key: str) -> pl.DataFrame:
    url = f"{BASE}/{flow}/{key}"
    resp = f.get(flow, url, {"format": "csv", "startPeriod": START, "endPeriod": END})
    if resp.status != 200:
        raise RuntimeError(f"BIS {flow}/{key}: HTTP {resp.status}")
    df = pl.read_csv(io.StringIO(resp.body), infer_schema_length=0)
    return df.select(
        pl.col("REF_AREA").alias("country"),
        pl.col("TIME_PERIOD").str.to_date().alias("date"),
        pl.col("OBS_VALUE").cast(pl.Float64, strict=False).alias("value"),
    ).filter(pl.col("value").is_not_nan() & pl.col("value").is_not_null())


def main() -> None:
    with httpx.Client(timeout=120, follow_redirects=True) as http:
        f = Fetcher(source="bis", version="sdmx-v1", cache=DiskCache(ROOT / "data" / "cache"),
                    client=http, limiter=RateLimiter(1.0), max_retries=3, refresh=False)
        pol = pl.concat([fetch_csv(f, "WS_CBPOL", f"D.{c}") for c in [*COUNTRIES, "US"]])
        fx = pl.concat([fetch_csv(f, "WS_XRU", f"D.{c}.{k}.A").with_columns(
            pl.lit(k).alias("currency")) for c, k in COUNTRIES.items()])
    out = ROOT / "data" / "parquet" / "em_macro"
    for name, df in (("policy_rates", pol), ("fx_usd", fx)):
        df = df.filter(pl.col("date").dt.year() != SEALED_YEAR).sort("country", "date")
        write_parquet(df, out / f"{name}.parquet")
        cov = df.group_by("country").agg(pl.col("date").min().alias("from"),
                                         pl.col("date").max().alias("to"), pl.len().alias("n"))
        print(name)
        for r in cov.sort("country").iter_rows():
            print("  ", *r)


if __name__ == "__main__":
    main()
