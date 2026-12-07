"""EDGAR filing index rows for the 95 names, sealed year removed (shared by the text_features
and event_classifier data steps)."""

from __future__ import annotations

from pathlib import Path

import polars as pl

from tc.data.edgar import EdgarClient


def names(root: Path) -> list[str]:
    """The 95 names of the overlay and event-vol work."""
    return sorted(pl.read_parquet(root / "parquet" / "event_vol" / "moves.parquet",
                                  columns=["symbol"])["symbol"].unique().to_list())


def index_rows(root: Path, edgar: EdgarClient, syms: list[str], sealed: int,
               forms: tuple[str, ...]) -> pl.DataFrame:
    """Index rows of `forms` from edgar_filings. Rows filed in the sealed year are dropped at the
    scan. A name absent from edgar_filings is read from EDGAR under its current CIK (ticker map);
    no predecessor CIK is guessed."""
    idx = (pl.scan_parquet(root / "parquet" / "edgar_filings" / "*.parquet")
           .filter(pl.col("filing_date").dt.year() != sealed)
           .filter(pl.col("form").is_in(forms) & pl.col("symbol").is_in(syms))
           .select("symbol", "cik", "accession", "form", "filing_date", "acceptance_et",
                   "items", "primary_document").collect())
    absent = sorted(set(syms) - set(idx["symbol"].unique().to_list()))
    extra = []
    if absent:
        tmap = edgar.ticker_map()
        for s in absent:
            cik = tmap.get(s)
            if cik is None:
                print(f"{s}: not in the EDGAR ticker map; not covered")
                continue
            for f in edgar.filings(cik):
                if f.filing_date.year == sealed or f.form not in forms:
                    continue
                extra.append({"symbol": s, "cik": cik, "accession": f.accession, "form": f.form,
                              "filing_date": f.filing_date, "acceptance_et": f.acceptance_et,
                              "items": ",".join(f.items), "primary_document": f.primary_document})
            print(f"{s}: index read from EDGAR under current CIK {cik}")
    if extra:
        idx = pl.concat([idx, pl.DataFrame(extra, schema=idx.schema)])
    return idx
