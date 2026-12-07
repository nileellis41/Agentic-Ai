"""8-K table for the event_classifier node: the 95 names, filed 2016-2024 and 2026.

    uv run --env-file=.env python scripts/ingest_trigger_8k.py

Every 8-K and 8-K/A carrying item 4.02, 2.06, 4.01 or 2.05 (the item codes of
llm_roles.event_classifier.filing_items), with its acceptance timestamp and the raw text of the
primary document. Going-concern text is not searched (that needs going_concern_phrases).
Filings dated in the sealed year are dropped before anything else and never requested. Missing
documents are counted, never filled.

Writes data/parquet/event_classifier/trigger_8k.parquet and
reports/event_classifier/trigger_8k_coverage.md. Responses are cached on disk (rule 3).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx
import polars as pl

import decisions
from tc.agents.llm_nodes import filing_items
from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.edgar import ARCHIVES_ROOT, EdgarClient
from tc.data.fetch import Fetcher
from tc.data.filing_index import index_rows, names
from tc.data.http import RateLimiter
from tc.data.store import write_parquet

YEARS = (*range(2016, 2025), 2026)
FORMS = ("8-K", "8-K/A")
OUT = ("parquet", "event_classifier", "trigger_8k.parquet")
REPORT = Path("reports/event_classifier/trigger_8k_coverage.md")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()
    cfg, secrets = startup(args.config)
    sealed = int(decisions.get("evaluation.sealed_year"))
    items, _ = filing_items(decisions.get("llm_roles.event_classifier.filing_items"))
    root = cfg.paths.data_dir
    syms = names(root)
    with httpx.Client(timeout=cfg.edgar.timeout_s, follow_redirects=True, headers={
            "User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"}) as http:
        fetcher = Fetcher(source="edgar", version=cfg.edgar.api_version,
                          cache=DiskCache(cfg.paths.cache_dir), client=http,
                          limiter=RateLimiter(cfg.edgar.max_rps),
                          max_retries=cfg.edgar.max_retries, refresh=False)
        edgar = EdgarClient(fetcher)
        idx = (index_rows(root, edgar, syms, sealed, FORMS, decisions.get("data.cik_map"))
               .filter(pl.col("filing_date").dt.year().is_in(YEARS))
               .with_columns(pl.col("items").fill_null("").str.split(",")
                             .list.eval(pl.element().str.strip_chars()).alias("item_list"))
               .with_columns(pl.col("item_list").list.set_intersection(sorted(items))
                             .alias("trigger_items"))
               .filter(pl.col("trigger_items").list.len() > 0))
        print(f"8-Ks to fetch: {idx.height}", flush=True)
        rows = []
        for r in idx.iter_rows(named=True):
            url = (f"{ARCHIVES_ROOT}/Archives/edgar/data/{r['cik']}/"
                   f"{r['accession'].replace('-', '')}/{r['primary_document']}")
            try:
                text = edgar.document_text(url)
                st = "ok" if text else "missing_document"
            except Exception as exc:  # noqa: BLE001  counted, never filled
                text, st = None, f"error: {type(exc).__name__}"
            rows.append({**{k: r[k] for k in ("symbol", "cik", "accession", "form", "filing_date",
                                              "acceptance_et", "items", "primary_document")},
                         "trigger_items": ",".join(sorted(r["trigger_items"])),
                         "doc_status": st, "text": text})
        print(f"EDGAR {fetcher.stats}")
    res = pl.DataFrame(rows, infer_schema_length=None).sort("acceptance_et", "symbol")
    assert not (res["filing_date"].dt.year() == sealed).any()
    write_parquet(res, root.joinpath(*OUT))
    write_report(res, sorted(items), len(syms))


def write_report(res: pl.DataFrame, items: list[str], n_names: int) -> None:
    y = res.with_columns(pl.col("filing_date").dt.year().alias("year"))
    long = y.with_columns(pl.col("trigger_items").str.split(",").alias("item")).explode("item")
    by = (long.group_by("year", "item").len().pivot(on="item", index="year", values="len")
          .fill_null(0).sort("year"))
    by = by.select("year", *[c for c in items if c in by.columns])
    tot = y.group_by("year").agg(pl.len().alias("filings"),
                                 (pl.col("form") == "8-K/A").sum().alias("of_which_8-K/A"),
                                 (pl.col("doc_status") != "ok").sum().alias("document_failed"),
                                 pl.col("symbol").n_unique().alias("names")).sort("year")
    t = by.join(tot, on="year", how="right").select("year", *by.columns[1:], *tot.columns[1:])
    lines = ["# event_classifier 8-Ks: coverage", "",
             f"Names: {n_names}. Items: {', '.join(items)}. Forms: 8-K and 8-K/A. Years 2016-2024 "
             "and 2026 (2025 sealed, never requested). A filing with two listed items counts "
             "under each item column, once under filings.", "", _md(t), "",
             f"Total filings: {res.height}; names with at least one: {res['symbol'].n_unique()}.",
             ""]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def _md(df: pl.DataFrame) -> str:
    head = "| " + " | ".join(df.columns) + " |\n|" + "---|" * len(df.columns)
    return head + "\n" + "\n".join("| " + " | ".join(str(v) for v in r) + " |" for r in df.rows())


if __name__ == "__main__":
    main()
