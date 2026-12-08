"""Parse the Bloomberg Excel exports (Nile 2026-12-08). Licensed data: read from the folder the
user names (never copied into git, the HPC bundle or a report); loaders write validated parquet
to data/parquet/universe/ (git-ignored, refused by the bundle).

Layout of the BDH sheets: blocks side by side. Row 0 holds each block's ticker and Bloomberg's
returned row count; an optional label row; then a header row whose block starts read 'Date' (or
'Year/Period' in the earnings sheets), followed by the block's fields; then data rows. A cell
with a '#N/A ...' string is an error; an Excel serial date (e.g. 42006) is converted. Rows dated
in the sealed year are dropped here, so nothing dated 2025 leaves this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

STARTS = ("Date", "Year/Period")
EXCEL_EPOCH = date(1899, 12, 30)


@dataclass
class Block:
    sheet: str
    ticker: str
    label: str | None
    fields: list[str]
    declared: int | None          # Bloomberg's row count in row 0
    rows: list[dict[str, Any]] = field(default_factory=list)
    errors: int = 0               # '#N/A ...' cells
    bad_dates: int = 0
    sealed_dropped: int = 0

    def frame(self) -> pl.DataFrame:
        if not self.rows:
            return pl.DataFrame(schema={"date": pl.Date, **{f: pl.Float64 for f in self.fields}})
        return pl.DataFrame(self.rows, infer_schema_length=None)


def to_date(v: Any) -> date | None:  # noqa: ANN401
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, int | float) and 20000 < v < 80000:
        return EXCEL_EPOCH + timedelta(days=int(v))
    if isinstance(v, str):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def to_float(v: Any) -> tuple[float | None, bool]:  # noqa: ANN401
    """(value, is_error)."""
    if v is None or v == "":
        return None, False
    if isinstance(v, bool):
        return float(v), False
    if isinstance(v, int | float):
        return float(v), False
    s = str(v).strip()
    if s.startswith("#N/A") or s.startswith("#"):
        return None, True
    try:
        return float(s), False
    except ValueError:
        return None, False


def sheet_rows(path: Path, sheet: str) -> list[tuple]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        return list(wb[sheet].iter_rows(values_only=True))
    finally:
        wb.close()


def sheet_names(path: Path) -> list[str]:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def read_blocks(path: Path, sheet: str, sealed: int, keep_text: tuple[str, ...] = ()
                ) -> list[Block]:
    """Every block of a BDH-style sheet. `keep_text`: fields kept as text (e.g. the contract
    ticker FUT_CUR_GEN_TICKER, the earnings 'Year/Period')."""
    rows = sheet_rows(path, sheet)
    hdr_i = next((i for i, r in enumerate(rows[:5])
                  if any(isinstance(c, str) and c.strip() in STARTS for c in r)), None)
    if hdr_i is None:
        return []
    hdr = rows[hdr_i]
    top = rows[0]
    label_row = rows[1] if hdr_i >= 2 else None
    starts = [c for c, v in enumerate(hdr) if isinstance(v, str) and v.strip() in STARTS]
    blocks = []
    for k, s in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(hdr)
        fields = []
        for c in range(s + 1, end):
            v = hdr[c]
            if v is None or str(v).strip() in ("", "None"):
                if top[c] is None:  # the gap column between blocks
                    break
                v = top[c]  # earnings sheets: the 'Surprise' column is named in row 0
            fields.append(str(v).strip())
        first = hdr[s].strip()
        decl = top[s + 1] if s + 1 < len(top) else None
        b = Block(sheet=sheet, ticker=str(top[s]).strip() if top[s] is not None else "",
                  label=(str(label_row[s]) if label_row and label_row[s] else None),
                  fields=([first] if first != "Date" else []) + fields,
                  declared=int(decl) if isinstance(decl, int | float) else None)
        width = len(fields)
        for r in rows[hdr_i + 1:]:
            if s >= len(r):
                continue
            cells = r[s: s + 1 + width]
            if all(c is None for c in cells):
                continue
            if first == "Date":
                d = to_date(cells[0])
                if d is None:
                    if isinstance(cells[0], str) and cells[0].startswith("#"):
                        b.errors += 1
                    else:
                        b.bad_dates += 1
                    continue
                rec: dict[str, Any] = {"date": d}
                vals = cells[1:]
            else:  # Year/Period blocks: dated by their announcement date field
                rec = {first: cells[0]}
                vals = cells[1:]
            for f, v in zip(fields, vals, strict=False):
                if f in keep_text:
                    rec[f] = None if v is None else str(v)
                    continue
                if f in ("Announcement Date",):
                    rec[f] = to_date(v)
                    continue
                if f in ("Announcement Time",):
                    rec[f] = None if v is None else str(v)
                    continue
                x, err = to_float(v)
                b.errors += err
                rec[f] = x
            d = rec.get("date") or rec.get("Announcement Date")
            if d is not None and d.year == sealed:
                b.sealed_dropped += 1
                continue
            if first == "Date" and all(rec[f] is None for f in fields if f not in keep_text):
                continue
            b.rows.append(rec)
        blocks.append(b)
    return blocks
