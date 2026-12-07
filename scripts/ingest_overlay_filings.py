"""Filing texts for the LLM overlay (docs/overlay_prereg.md), the 95 names, 2023, 2024 and 2026.

    uv run --env-file=../.env --env-file=.env python scripts/ingest_overlay_filings.py

From the `edgar_filings` index (8-K and 8-K/A, filed in 2023, 2024 or 2026; never 2025):
- earnings releases: item 2.02 filings, the press-release exhibit (EX-99.1, EX-99.01, EX-99);
- trigger filings: items 4.02, 2.06, 4.01 or 2.05, the primary document.
Writes dataset `overlay_filings` (one parquet): symbol, accession, form, items, filing_date,
acceptance_et, kind (earnings | trigger), status, text. Responses are cached on disk.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx
import polars as pl

from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.edgar import ARCHIVES_ROOT, EdgarClient, Filing
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.data.store import write_parquet

DATASET = "overlay_filings"
YEARS = (2023, 2024, 2026)
TRIGGER_ITEMS = ("4.02", "2.06", "4.01", "2.05")
EARNINGS_ITEM = "2.02"


def has_item(items: str | None, codes: tuple[str, ...]) -> bool:
    return bool(items) and any(c in items.split(",") for c in codes)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()
    cfg, secrets = startup(args.config)
    root = cfg.paths.data_dir
    names = set(pl.read_parquet(root / "parquet" / "event_vol" / "moves.parquet")["symbol"])
    idx = pl.read_parquet(root / "parquet" / "edgar_filings" / "**" / "*.parquet").filter(
        pl.col("symbol").is_in(list(names))
        & pl.col("form").is_in(["8-K", "8-K/A"])
        & pl.col("filing_date").dt.year().is_in(YEARS)
    )
    idx = idx.with_columns(
        pl.col("items").map_elements(lambda s: has_item(s, (EARNINGS_ITEM,)),
                                     return_dtype=pl.Boolean).alias("is_earn"),
        pl.col("items").map_elements(lambda s: has_item(s, TRIGGER_ITEMS),
                                     return_dtype=pl.Boolean).alias("is_trig"),
    ).filter(pl.col("is_earn") | pl.col("is_trig"))
    print(f"filings to fetch: {idx.height} (earnings {idx['is_earn'].sum()}, "
          f"trigger {idx['is_trig'].sum()})", flush=True)
    rows = []
    with httpx.Client(
        timeout=cfg.edgar.timeout_s,
        headers={"User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"},
        follow_redirects=True,
    ) as http:
        fetcher = Fetcher(source="edgar", version=cfg.edgar.api_version,
                          cache=DiskCache(cfg.paths.cache_dir), client=http,
                          limiter=RateLimiter(cfg.edgar.max_rps),
                          max_retries=cfg.edgar.max_retries, refresh=False)
        edgar = EdgarClient(fetcher)
        for i, r in enumerate(idx.iter_rows(named=True), 1):
            f = Filing(cik=r["cik"], accession=r["accession"], form=r["form"],
                       filing_date=r["filing_date"], acceptance_et=r["acceptance_et"],
                       items=(r["items"] or "").split(","), primary_document=r["primary_document"])
            base = {k: r[k] for k in ("symbol", "accession", "form", "items", "filing_date",
                                      "acceptance_et")}
            if r["is_earn"]:
                status, _, text = edgar.press_release(f, cfg.edgar.press_release_types)
                rows.append({**base, "kind": "earnings", "status": status, "text": text})
            if r["is_trig"]:
                url = (f"{ARCHIVES_ROOT}/Archives/edgar/data/{r['cik']}/"
                       f"{r['accession'].replace('-', '')}/{r['primary_document']}")
                text = edgar.document_text(url)
                rows.append({**base, "kind": "trigger",
                             "status": "ok" if text else "missing_document", "text": text})
            if i % 100 == 0:
                print(f"[{i}/{idx.height}]", flush=True)
        print(f"EDGAR {fetcher.stats}")
    out = pl.DataFrame(rows).sort("acceptance_et", "symbol")
    write_parquet(out, root / "parquet" / DATASET / "filings.parquet")
    print(out.group_by("kind", "status").len().sort("kind", "status"))


if __name__ == "__main__":
    main()
