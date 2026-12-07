"""EDGAR filing index rows for the 95 names, sealed year removed (shared by the text_features
and event_classifier data steps)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import polars as pl

from tc.data.edgar import EdgarClient


def names(root: Path) -> list[str]:
    """The 95 names of the overlay and event-vol work."""
    return sorted(pl.read_parquet(root / "parquet" / "event_vol" / "moves.parquet",
                                  columns=["symbol"])["symbol"].unique().to_list())


def _edgar_rows(edgar: EdgarClient, sym: str, cik: int, sealed: int, forms: tuple[str, ...]
                ) -> list[dict[str, Any]]:
    return [{"symbol": sym, "cik": cik, "accession": f.accession, "form": f.form,
             "filing_date": f.filing_date, "acceptance_et": f.acceptance_et,
             "items": ",".join(f.items), "primary_document": f.primary_document}
            for f in edgar.filings(cik) if f.filing_date.year != sealed and f.form in forms]


def index_rows(root: Path, edgar: EdgarClient, syms: list[str], sealed: int,
               forms: tuple[str, ...], cik_map: dict[str, dict[str, Any]] | None = None
               ) -> pl.DataFrame:
    """Index rows of `forms` from edgar_filings. Rows filed in the sealed year are dropped at the
    scan. A name in `cik_map` (register data.cik_map) is read from EDGAR: its predecessor CIK's
    filings dated before switch_date, then its current CIK's from switch_date. Any other name
    absent from edgar_filings is read under its current CIK (ticker map)."""
    cik_map = cik_map or {}
    idx = (pl.scan_parquet(root / "parquet" / "edgar_filings" / "*.parquet")
           .filter(pl.col("filing_date").dt.year() != sealed)
           .filter(pl.col("form").is_in(forms) & pl.col("symbol").is_in(syms))
           .select("symbol", "cik", "accession", "form", "filing_date", "acceptance_et",
                   "items", "primary_document").collect())
    idx = idx.filter(~pl.col("symbol").is_in(list(cik_map)))
    extra = []
    for s, m in cik_map.items():
        if s not in syms:
            continue
        cut = m["switch_date"]
        extra += [r for r in _edgar_rows(edgar, s, int(m["predecessor_cik"]), sealed, forms)
                  if r["filing_date"] < cut]
        extra += [r for r in _edgar_rows(edgar, s, int(m["current_cik"]), sealed, forms)
                  if r["filing_date"] >= cut]
        print(f"{s}: CIK {m['predecessor_cik']} before {cut}, CIK {m['current_cik']} from it")
    absent = sorted(set(syms) - set(idx["symbol"].unique().to_list()) - set(cik_map))
    if absent:
        tmap = edgar.ticker_map()
        for s in absent:
            cik = tmap.get(s)
            if cik is None:
                print(f"{s}: not in the EDGAR ticker map; not covered")
                continue
            extra += _edgar_rows(edgar, s, cik, sealed, forms)
            print(f"{s}: index read from EDGAR under current CIK {cik}")
    if extra:
        idx = pl.concat([idx, pl.DataFrame(extra, schema=idx.schema)])
    return idx
