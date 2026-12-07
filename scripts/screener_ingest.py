"""Screener-arm inputs from EDGAR for the news-arm names (every call cached, rule 3).

    uv run --env-file .env python scripts/screener_ingest.py

Writes, per symbol:
  edgar_filings/<SYM>   every form in the submissions index (form, items, acceptance time)
  screener_xbrl/<SYM>   EPS facts as filed (config stage1.eps_tags, unit USD/shares)
  screener_shares/<SYM> dei:EntityCommonStockSharesOutstanding as filed
and screener_ingest_log. Filing dates and share counts are not returns, so the sealed year's
filings are kept like news_earnings_hist does; no 2025 price is read. A name or tag EDGAR does
not have is logged and counted, never filled in (rule 6).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import polars as pl

from tc.config import require_env
from tc.data.cache import DiskCache
from tc.data.edgar import EdgarClient
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.data.ingest import resolve_cik
from tc.data.store import symbol_path, write_parquet
from tc.data.xbrl import FACT_SCHEMA
from tc.news.config import load_news_config
from tc.screener.config import load_screener

CONFIG = Path("config/screener.yaml")
FILING_SCHEMA = {"symbol": pl.String, "cik": pl.Int64, "accession": pl.String,
                 "form": pl.String, "filing_date": pl.Date, "acceptance_et": pl.Datetime("us"),
                 "items": pl.String, "primary_document": pl.String}
SHARES_SCHEMA = {"symbol": pl.String, "filed": pl.Date, "end": pl.Date, "shares": pl.Float64,
                 "tag": pl.String}
DEI_SHARES = "dei:EntityCommonStockSharesOutstanding"
LOG_SCHEMA = {"run_ts": pl.String, "dataset": pl.String, "symbol": pl.String,
              "status": pl.String, "n_rows": pl.Int64, "endpoint": pl.String,
              "detail": pl.String}


def shares_rows(edgar: EdgarClient, cik: int, symbol: str, tags: list[str], add) -> list[dict]:
    """Share counts from the first tag in priority order that EDGAR has for this company
    (one tag per company, so counts never mix definitions). Each miss is logged."""
    for tag in tags:
        if tag == DEI_SHARES:
            got = edgar.shares_outstanding(cik)
            rows = None if got is None else [{"symbol": symbol, **r, "tag": tag} for r in got]
        else:
            facts = edgar.concept_facts(cik, tag, symbol)
            rows = None if facts is None else [
                {"symbol": symbol, "filed": f["filed"], "end": f["end"], "shares": f["val"],
                 "tag": tag} for f in facts if f["unit"] == "shares"]
        if rows:
            add("screener_shares", symbol, "ok", len(rows), "companyconcept", tag)
            return rows
        add("screener_shares", symbol, "missing_tag", 0, "companyconcept", tag)
    return []


def main() -> None:
    sc = load_screener(CONFIG)
    ncfg, cfg = load_news_config(sc.news_config)
    env = require_env("EDGAR_USER_AGENT")
    root = cfg.paths.data_dir
    run_ts = datetime.now(UTC).isoformat(timespec="seconds")
    log: list[dict] = []
    symbols = [s for s in cfg.universe.symbols if s not in ncfg.panel.drop_symbols]
    with httpx.Client(timeout=cfg.edgar.timeout_s, follow_redirects=True, headers={
            "User-Agent": env["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"}) as http:
        fetcher = Fetcher(source="edgar", version=cfg.edgar.api_version,
                          cache=DiskCache(cfg.paths.cache_dir), client=http,
                          limiter=RateLimiter(cfg.edgar.max_rps),
                          max_retries=cfg.edgar.max_retries, refresh=False)
        edgar = EdgarClient(fetcher)
        ticker_map = edgar.ticker_map()

        def add(dataset: str, symbol: str, status: str, n: int, endpoint: str, detail: str = ""
                ) -> None:
            log.append({"run_ts": run_ts, "dataset": dataset, "symbol": symbol,
                        "status": status, "n_rows": n, "endpoint": endpoint, "detail": detail})

        for symbol in symbols:
            try:
                cik, _ = resolve_cik(symbol, ticker_map, ncfg.news.cik_overrides.get(symbol))
            except LookupError:
                add("edgar_filings", symbol, "missing_cik", 0, "company_tickers")
                continue
            fl = edgar.filings(cik)
            frame = pl.DataFrame([{"symbol": symbol, "cik": cik, "accession": f.accession,
                                   "form": f.form, "filing_date": f.filing_date,
                                   "acceptance_et": f.acceptance_et,
                                   "items": ",".join(f.items),
                                   "primary_document": f.primary_document} for f in fl],
                                 schema=FILING_SCHEMA)
            write_parquet(frame, symbol_path(root, "edgar_filings", symbol))
            add("edgar_filings", symbol, "ok", frame.height, "submissions")

            rows: list[dict] = []
            for tag in sc.stage1.eps_tags:
                facts = edgar.concept_facts(cik, tag, symbol)
                if facts is None:
                    add("screener_xbrl", symbol, "missing_tag", 0, "companyconcept", tag)
                    continue
                rows.extend(facts)
                add("screener_xbrl", symbol, "ok", len(facts), "companyconcept", tag)
            write_parquet(pl.DataFrame(rows, schema=FACT_SCHEMA),
                          symbol_path(root, "screener_xbrl", symbol))

            sh = shares_rows(edgar, cik, symbol, sc.stage1.shares_tags, add)
            write_parquet(pl.DataFrame(sh, schema=SHARES_SCHEMA),
                          symbol_path(root, "screener_shares", symbol))
            print(f"{symbol}: filings {frame.height}, eps facts {len(rows)}, "
                  f"shares {0 if sh is None else len(sh)}", flush=True)
        print(f"EDGAR {fetcher.stats}")
    lf = pl.DataFrame(log, schema=LOG_SCHEMA)
    write_parquet(lf, root / "parquet" / "screener_ingest_log"
                  / f"{run_ts[:19].replace(':', '')}.parquet")
    print(lf.group_by("dataset", "status").agg(pl.len(), pl.col("n_rows").sum())
          .sort("dataset", "status"))


if __name__ == "__main__":
    main()
