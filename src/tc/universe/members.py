"""Eligible companies at the membership date, from data dated before it. Exclusions keep a reason.

Tickers come from fja05680/sp500. A ticker can be reused or renamed later, so a company must have
an unadjusted close before the date, a share count filed before it, and an Item 2.02 8-K in the
date's own year on the CIK that ticker resolves to today.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

from tc.data.edgar import EdgarClient, select_earnings_filings
from tc.data.fmp import FmpClient, FmpStatus
from tc.data.ingest import resolve_cik

PRICE_LOOKBACK_DAYS = 32


def members_at(path: Path, as_of: date) -> tuple[date, list[str]]:
    """The last snapshot on or before as_of. "." becomes "-", the form FMP and EDGAR use."""
    csv.field_size_limit(10**7)
    with path.open(encoding="utf-8", newline="") as f:
        rows = [(date.fromisoformat(r["date"]), r["tickers"]) for r in csv.DictReader(f)]
    earlier = [r for r in rows if r[0] <= as_of]
    if not earlier:
        raise ValueError(f"no membership snapshot on or before {as_of}")
    snapshot, tickers = max(earlier, key=lambda r: r[0])
    return snapshot, sorted(t.strip().replace(".", "-") for t in tickers.split(","))


def survey_symbol(
    symbol: str,
    as_of: date,
    fmp: FmpClient,
    edgar: EdgarClient,
    ticker_map: dict[str, int],
    items: tuple[str, list[str]],
) -> dict:
    """One row: `reason` is null when the company is eligible."""
    row = {"symbol": symbol, "cik": None, "sector": None, "close": None, "shares": None,
           "market_cap": None, "reason": None}

    def out(reason: str) -> dict:
        return {**row, "reason": reason}

    profile = fmp.profile(symbol)
    record = profile.records[0] if profile.status is FmpStatus.OK else {}
    row["sector"] = record.get("sector") or None
    fmp_cik = int(record["cik"]) if record.get("cik") else None
    try:
        row["cik"], _ = resolve_cik(symbol, ticker_map, fmp_cik)
    except LookupError:
        return out("no_cik")
    if row["sector"] is None:
        return out("no_sector")
    bars = fmp.prices(
        symbol, "unadjusted", as_of - timedelta(days=PRICE_LOOKBACK_DAYS),
        as_of - timedelta(days=1),
    )
    closes = sorted(
        (r["date"][:10], r["adjClose"]) for r in bars.records if r.get("adjClose") is not None
    )
    if not closes:
        return out("no_price_before_date")
    row["close"] = float(closes[-1][1])
    counts = [r for r in edgar.shares_outstanding(row["cik"]) or [] if r["filed"] < as_of]
    if not counts:
        return out("no_share_count_before_date")
    row["shares"] = max(counts, key=lambda r: (r["filed"], r["end"]))["shares"]
    row["market_cap"] = row["close"] * row["shares"]
    item, forms = items
    year_start, year_end = date(as_of.year, 1, 1), date(as_of.year, 12, 31)
    if not select_earnings_filings(edgar.filings(row["cik"]), item, forms, year_start, year_end):
        return out("no_earnings_8k_that_year")
    return row


def one_class_per_company(rows: list[dict]) -> list[dict]:
    """Keep the first ticker per CIK. An eligible company's later tickers get a reason."""
    seen: set[int] = set()
    out = []
    for row in sorted(rows, key=lambda r: r["symbol"]):
        if row["reason"] is None and row["cik"] in seen:
            row = {**row, "reason": "second_share_class"}
        elif row["reason"] is None:
            seen.add(row["cik"])
        out.append(row)
    return out
