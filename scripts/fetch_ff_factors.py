"""Download the Ken French daily factors (Fama-French 5 + momentum) to data/reference/ff/.

    uv run python scripts/fetch_ff_factors.py

Public data (no key). Writes ff5_mom_daily.parquet: date, mkt_rf, smb, hml, rmw, cma, mom, rf
(decimals). Rows in the sealed year 2025 are dropped before writing.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import httpx
import polars as pl

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FILES = {
    "ff5": "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip",
    "mom": "F-F_Momentum_Factor_daily_CSV.zip",
}
OUT = Path(__file__).resolve().parents[1] / "data" / "reference" / "ff"


def parse(text: str) -> pl.DataFrame:
    """Daily table: rows YYYYMMDD,v1,... after the header line; stops at the first other line."""
    lines = text.splitlines()
    head = next(
        i
        for i, ln in enumerate(lines)
        if ln.strip().startswith(",")
        or (
            ln.count(",") >= 1
            and not ln.split(",")[0].strip().isdigit()
            and i + 1 < len(lines)
            and lines[i + 1].split(",")[0].strip().isdigit()
        )
    )
    cols = ["date", *[c.strip().lower().replace("-", "_") for c in lines[head].split(",")[1:]]]
    rows = []
    for ln in lines[head + 1 :]:
        parts = [p.strip() for p in ln.split(",")]
        if not parts[0].isdigit() or len(parts[0]) != 8:
            break
        rows.append([parts[0], *[float(p) / 100 for p in parts[1:]]])
    df = pl.DataFrame(rows, schema=cols, orient="row")
    return df.with_columns(pl.col("date").str.to_date("%Y%m%d"))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    frames = {}
    with httpx.Client(timeout=60, follow_redirects=True) as c:
        for key, name in FILES.items():
            r = c.get(BASE + name)
            r.raise_for_status()
            (OUT / name).write_bytes(r.content)
            z = zipfile.ZipFile(io.BytesIO(r.content))
            frames[key] = parse(z.read(z.namelist()[0]).decode("latin-1"))
    mom = frames["mom"].rename({c: "mom" for c in frames["mom"].columns if c != "date"})
    df = frames["ff5"].join(mom, on="date", how="inner").filter(pl.col("date").dt.year() != 2025)
    df.write_parquet(OUT / "ff5_mom_daily.parquet")
    print(df.columns, df.height, df["date"].min(), df["date"].max())


if __name__ == "__main__":
    main()
