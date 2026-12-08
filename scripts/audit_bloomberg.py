r"""B0: audit the Bloomberg exports (derived counts only; no raw values are written).

    uv run python scripts/audit_bloomberg.py "C:\\Users\\naeni\\Downloads\\Bloomberg Data"

Writes reports/universe/audit.md and reports/universe/audit_blocks.csv (one row per series:
file, sheet, ticker, fields, declared and parsed rows, first and last date, duplicate dates,
error cells, rows dated in the sealed year dropped).
"""

from __future__ import annotations

import argparse
import csv
import os
from collections import Counter
from pathlib import Path

import polars as pl

import decisions
from tc.data.bloomberg import read_blocks, sheet_names

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("TC_UNIVERSE_REPORTS") or ROOT / "reports" / "universe")
SKIP = {"Instructions", "Settings", "Tickers", "Checklist", "Snap_Test", "Test_2015"}
FILES = ["01_Returns_Regime_v2.xlsx", "02_Estimates_v2.xlsx", "03_Earnings_v2.xlsx",
         "04_Options_IV_v2.xlsx", "05_Sentiment_v2.xlsx", "06_HY_Index_Inputs.xlsx",
         "07_HY_Issuer_Universe.xlsx", "07b_HY_ETF_Holdings.xlsx", "08_Commodities.xlsx",
         "09_FX.xlsx", "11_HY_Bonds.xlsx", "SP500_Universe_Builder2.xlsx"]
KEEP_TEXT = ("FUT_CUR_GEN_TICKER",)


def audit_file(path: Path, sealed: int) -> list[dict]:
    rows = []
    for sh in sheet_names(path):
        if sh in SKIP:
            continue
        for b in read_blocks(path, sh, sealed, keep_text=KEEP_TEXT):
            df = b.frame()
            dcol = "date" if "date" in df.columns else "Announcement Date"
            dates = df[dcol].drop_nulls() if dcol in df.columns and df.height else pl.Series([])
            rows.append({
                "file": path.name, "sheet": sh, "ticker": b.ticker, "label": b.label or "",
                "fields": "|".join(b.fields), "declared": b.declared, "rows": df.height,
                "start": str(dates.min()) if len(dates) else "", "end": str(dates.max())
                if len(dates) else "", "duplicate_dates": int(len(dates) - dates.n_unique())
                if len(dates) and dcol == "date" else 0, "error_cells": b.errors,
                "bad_dates": b.bad_dates, "sealed_rows_dropped": b.sealed_dropped})
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    a = p.parse_args()
    sealed = int(decisions.get("evaluation.sealed_year"))
    allrows = []
    for f in FILES:
        path = a.folder / f
        if path.is_file():
            allrows += audit_file(path, sealed)
            print(f"{f}: done", flush=True)
        else:
            print(f"{f}: not found", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "audit_blocks.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(allrows[0]))
        w.writeheader()
        w.writerows(allrows)
    df = pl.DataFrame(allrows, infer_schema_length=None)
    summary = (df.group_by("file", "sheet").agg(
        pl.len().alias("series"), (pl.col("rows") > 0).sum().alias("with_data"),
        pl.col("rows").median().alias("median_rows"), pl.col("start").filter(
            pl.col("start") != "").min().alias("first"), pl.col("end").filter(
            pl.col("end") != "").max().alias("last"),
        (pl.col("duplicate_dates") > 0).sum().alias("series_with_dup_dates"),
        pl.col("error_cells").sum(), pl.col("sealed_rows_dropped").sum())
        .sort("file", "sheet"))
    summary.write_csv(OUT / "audit_sheets.csv")
    dup_tickers = Counter(r["ticker"] for r in allrows if r["file"] == "01_Returns_Regime_v2.xlsx"
                          and r["sheet"].startswith("R"))
    print(summary)
    print("01 tickers appearing more than once:", sum(v > 1 for v in dup_tickers.values()))


if __name__ == "__main__":
    main()
