"""EDGAR XBRL companyconcept facts, as filed, for the quant arm v2.

Shape verified live 2026-11-06 (AAPL, AMZN, COST, CVX, BA, CCL, MSFT, ABBV, ADBE, CSCO, JPM, BAC, C):
`units.<unit>` is a list of facts with `end`, `val`, `accn`, `fy`, `fp`, `form`, `filed`, and `start`
on duration facts only. The same period appears once per filing that reported it, so restated
values sit beside the originals with a later `filed` date. Nothing here picks one: point-in-time
selection happens in `tc.features.financials`.
"""

from __future__ import annotations

import json
from datetime import date

import polars as pl

CONCEPT_URL = "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/{taxonomy}/{tag}.json"

FACT_SCHEMA = {
    "symbol": pl.String, "cik": pl.Int64, "taxonomy": pl.String, "tag": pl.String,
    "unit": pl.String, "start": pl.Date, "end": pl.Date, "val": pl.Float64,
    "form": pl.String, "filed": pl.Date, "accn": pl.String,
}


def parse_concept(body: str, symbol: str, cik: int) -> list[dict]:
    """Every fact in every unit. A fact missing `end`, `val`, `form` or `filed` raises."""
    data = json.loads(body)
    rows = []
    for unit, facts in data.get("units", {}).items():
        for f in facts:
            rows.append({
                "symbol": symbol, "cik": cik, "taxonomy": data["taxonomy"], "tag": data["tag"],
                "unit": unit,
                "start": date.fromisoformat(f["start"]) if "start" in f else None,
                "end": date.fromisoformat(f["end"]), "val": float(f["val"]),
                "form": f["form"], "filed": date.fromisoformat(f["filed"]), "accn": f["accn"],
            })
    return rows


def parse_sic(body: str) -> tuple[int | None, str | None]:
    """SIC code and description from the submissions JSON. Blank SIC is None, not a guess."""
    data = json.loads(body)
    sic = str(data.get("sic") or "").strip()
    return (int(sic) if sic else None), (data.get("sicDescription") or None)
