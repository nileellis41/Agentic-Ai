"""10-K/10-Q table for the event_classifier node's going-concern trigger: the 95 names, filed
2016-2024 and 2026.

    uv run --env-file=../.env --env-file=.env python scripts/ingest_going_concern.py

Every in-scope 10-K/10-Q of data/parquet/text_features/periodic_filings.parquet (the same
filings and years as the 8-K trigger table) is read in full from EDGAR (cached on disk, rule 3)
and kept when a sentence matches llm_roles.event_classifier.going_concern_phrases (both phrases
in one sentence). Kept rows carry the full document text; the classifier builds its excerpt
from it. Filings dated in the sealed year are never requested. Missing documents are counted,
never filled.

Writes data/parquet/event_classifier/going_concern_filings.parquet and
reports/event_classifier/going_concern_coverage.md.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import httpx
import polars as pl

import decisions
from tc.agents.llm_nodes import filing_items, gc_match, phrase_paragraphs
from tc.config import startup
from tc.data.cache import DiskCache
from tc.data.edgar import ARCHIVES_ROOT, EdgarClient
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.data.store import write_parquet

SOURCE = ("parquet", "text_features", "periodic_filings.parquet")
OUT = ("parquet", "event_classifier", "going_concern_filings.parquet")
REPORT = Path("reports/event_classifier/going_concern_coverage.md")
KEEP = ("symbol", "cik", "accession", "form", "filing_date", "acceptance_et", "primary_document")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    args = p.parse_args()
    cfg, secrets = startup(args.config)
    sealed = int(decisions.get("evaluation.sealed_year"))
    _, going_concern = filing_items(decisions.get("llm_roles.event_classifier.filing_items"))
    if not going_concern:
        raise SystemExit("going-concern language is not in llm_roles.event_classifier.filing_items")
    rule = decisions.get("llm_roles.event_classifier.going_concern_phrases")
    gc_match("", rule)  # format check
    root = cfg.paths.data_dir
    src = pl.read_parquet(root.joinpath(*SOURCE)).filter(pl.col("in_scope"))
    if (src["filing_date"].dt.year() == sealed).any():
        raise RuntimeError("sealed-year filings in the filing table")
    print(f"10-K/10-Q to scan: {src.height}", flush=True)
    scanned = []
    with httpx.Client(timeout=cfg.edgar.timeout_s, follow_redirects=True, headers={
            "User-Agent": secrets["EDGAR_USER_AGENT"], "Accept-Encoding": "gzip, deflate"}) as http:
        fetcher = Fetcher(source="edgar", version=cfg.edgar.api_version,
                          cache=DiskCache(cfg.paths.cache_dir), client=http,
                          limiter=RateLimiter(cfg.edgar.max_rps),
                          max_retries=cfg.edgar.max_retries, refresh=False)
        edgar = EdgarClient(fetcher)
        for i, r in enumerate(src.iter_rows(named=True), 1):
            url = (f"{ARCHIVES_ROOT}/Archives/edgar/data/{r['cik']}/"
                   f"{r['accession'].replace('-', '')}/{r['primary_document']}")
            try:
                text = edgar.document_text(url)
                st = "ok" if text else "missing_document"
            except Exception as exc:  # noqa: BLE001  counted, never filled
                text, st = None, f"error: {type(exc).__name__}"
            paras = phrase_paragraphs(text, rule) if text else []
            scanned.append({**{k: r[k] for k in KEEP}, "doc_status": st,
                            "n_paragraphs": len(paras),
                            "n_without_header": sum(h is None for h, _ in paras),
                            "text": text if paras else None})
            if i % 500 == 0:
                print(f"[{i}/{src.height}] {fetcher.stats}", flush=True)
        print(f"EDGAR {fetcher.stats}")
    allf = pl.DataFrame(scanned, infer_schema_length=None)
    res = allf.filter(pl.col("n_paragraphs") > 0).sort("acceptance_et", "symbol")
    assert not (res["filing_date"].dt.year() == sealed).any()
    write_parquet(res, root.joinpath(*OUT))
    write_report(allf)


def write_report(allf: pl.DataFrame) -> None:
    y = allf.with_columns(pl.col("filing_date").dt.year().alias("year"))
    t = (y.group_by("year").agg(
        pl.len().alias("scanned"),
        (pl.col("form") == "10-K").sum().alias("10-K"),
        (pl.col("form") == "10-Q").sum().alias("10-Q"),
        (pl.col("doc_status") != "ok").sum().alias("document_failed"),
        (pl.col("n_paragraphs") > 0).sum().alias("matched"),
        ((pl.col("n_paragraphs") > 0) & (pl.col("form") == "10-K")).sum().alias("matched_10-K"),
        ((pl.col("n_paragraphs") > 0) & (pl.col("form") == "10-Q")).sum().alias("matched_10-Q"),
        (pl.col("n_without_header") > 0).sum().alias("matched_without_header"))
        .sort("year"))
    m = allf.filter(pl.col("n_paragraphs") > 0)
    lines = ["# event_classifier going-concern 10-K/10-Q: coverage", "",
             "Scanned: every in-scope 10-K/10-Q of the text_features filing table (years 2016-2024 "
             "and 2026; 2025 sealed, never requested). Matched: a sentence holding both phrases of "
             "llm_roles.event_classifier.going_concern_phrases.", "", _md(t), "",
             f"Matched filings: {m.height}; names: {m['symbol'].n_unique()}.", ""]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def _md(df: pl.DataFrame) -> str:
    head = "| " + " | ".join(df.columns) + " |\n|" + "---|" * len(df.columns)
    return head + "\n" + "\n".join("| " + " | ".join(str(v) for v in r) + " |" for r in df.rows())


if __name__ == "__main__":
    main()
