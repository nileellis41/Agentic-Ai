"""Stock-picking v2 (B2): extra EDGAR XBRL facts for the 95 names (no FMP).

    uv run --env-file=../.env --env-file=.env python scripts/ingest_b2_facts.py

Adds what quality, value, market cap and SUE need: total assets, net income, EPS, shares
outstanding (dei cover-page count), and the revenue / cost-of-revenue / gross-profit tags again so
B2 reads one dataset. Writes `b2_facts` (does not touch xbrl_facts, so earlier arms cannot change).
Every fact keeps its EDGAR `filed` date: B2 uses a fact only from the day after it was filed.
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
from tc.data.ingest import IngestLog, resolve_cik
from tc.data.store import symbol_path, write_parquet
from tc.data.xbrl import FACT_SCHEMA

DATASET = "b2_facts"
TAGS = (
    ("us-gaap", "Assets"),
    ("us-gaap", "NetIncomeLoss"),
    ("us-gaap", "ProfitLoss"),
    ("us-gaap", "EarningsPerShareDiluted"),
    ("us-gaap", "EarningsPerShareBasic"),
    ("us-gaap", "GrossProfit"),
    ("us-gaap", "Revenues"),
    ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
    ("us-gaap", "SalesRevenueNet"),
    ("us-gaap", "CostOfRevenue"),
    ("us-gaap", "CostOfGoodsAndServicesSold"),
    ("us-gaap", "CostOfGoodsSold"),
    ("dei", "EntityCommonStockSharesOutstanding"),
    ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"),
)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--symbols", nargs="*")
    args = p.parse_args()
    cfg, secrets = startup(args.config)
    root = cfg.paths.data_dir
    symbols = args.symbols or sorted(
        pl.read_parquet(root / "parquet" / "event_vol" / "moves.parquet")["symbol"]
        .unique()
        .to_list()
    )
    log = IngestLog()
    with httpx.Client(
        timeout=cfg.edgar.timeout_s,
        headers={"User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"},
        follow_redirects=True,
    ) as http:
        fetcher = Fetcher(
            source="edgar",
            version=cfg.edgar.api_version,
            cache=DiskCache(cfg.paths.cache_dir),
            client=http,
            limiter=RateLimiter(cfg.edgar.max_rps),
            max_retries=cfg.edgar.max_retries,
            refresh=False,
        )
        edgar = EdgarClient(fetcher)
        ticker_map = edgar.ticker_map()
        for i, symbol in enumerate(symbols, 1):
            try:
                cik, _ = resolve_cik(symbol, ticker_map, None)
            except LookupError as exc:
                log.add(DATASET, symbol, "missing", 0, "cik", str(exc))
                continue
            rows = []
            for taxonomy, tag in TAGS:
                facts = edgar.concept_facts(cik, tag, symbol, taxonomy=taxonomy)
                log.add(
                    DATASET,
                    symbol,
                    "missing" if facts is None else "ok",
                    len(facts or []),
                    "companyconcept",
                    f"{taxonomy}:{tag}",
                )
                rows.extend(facts or [])
            write_parquet(
                pl.DataFrame(rows, schema=FACT_SCHEMA).sort("tag", "end", "filed"),
                symbol_path(root, DATASET, symbol),
            )
            if i % 10 == 0:
                print(f"[{i}/{len(symbols)}] {symbol}", flush=True)
        print(f"EDGAR {fetcher.stats}")
    frame = log.frame()
    write_parquet(
        frame, root / "parquet" / f"{DATASET}_log" / f"{log.run_ts[:19].replace(':', '')}.parquet"
    )
    print(frame.group_by("status").agg(pl.len(), pl.col("n_rows").sum()))


if __name__ == "__main__":
    main()
