"""Nasdaq public API: the earnings calendar (pre-release consensus EPS) and daily bars (live
settlement). FMP prices only 13 symbols on this plan and its calendar returns 3 rows, so live
scoring uses Nasdaq for both. Every call goes through the disk cache (rule 3).

Endpoints, verified live 2026-11-04 (no published docs; shapes checked against responses):
  calendar: GET https://api.nasdaq.com/api/calendar/earnings?date=YYYY-MM-DD
            -> data.rows[] {symbol, time, epsForecast, noOfEsts, fiscalQuarterEnding, ...}
  history:  GET https://api.nasdaq.com/api/quote/{SYMBOL}/historical
                ?assetclass=stocks|etf&fromdate=YYYY-MM-DD&todate=YYYY-MM-DD&limit=N
            -> data.tradesTable.rows[] {date: MM/DD/YYYY, open: "$1.23", close: "$1.23", ...}
            Only completed sessions appear; today's bar is absent until it is final.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from tc.events.build import Bar

CALENDAR_URL = "https://api.nasdaq.com/api/calendar/earnings"
CALENDAR_ENDPOINT = "nasdaq/calendar/earnings"
HISTORY_ENDPOINT = "nasdaq/quote/historical"
API_VERSION = "nasdaq-api-2026-11-04"
# The API refuses clients without a browser-like User-Agent. Generic, no personal details.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "application/json",
}
ETFS = frozenset({"SPY"})


class NasdaqShapeError(ValueError):
    pass


def history_url(symbol: str) -> str:
    return f"https://api.nasdaq.com/api/quote/{symbol}/historical"


def history_params(symbol: str, start: date, end: date) -> dict[str, str]:
    return {"assetclass": "etf" if symbol in ETFS else "stocks", "fromdate": start.isoformat(),
            "todate": end.isoformat(), "limit": "60"}


def parse_money(text: str | None) -> float | None:
    """'$1.23' -> 1.23, '($1.10)' -> -1.10, '' / 'N/A' / None -> None. Anything else raises."""
    if text is None:
        return None
    s = text.strip().replace(",", "")
    if s in ("", "N/A", "--"):
        return None
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()").lstrip("$")
    try:
        value = float(s)
    except ValueError as exc:
        raise NasdaqShapeError(f"not a money value: {text!r}") from exc
    return -value if negative else value


def _data(body: str) -> dict[str, Any]:
    payload = json.loads(body)
    data = payload.get("data")
    if not isinstance(data, dict):
        raise NasdaqShapeError(f"no data object (status {payload.get('status')})")
    return data


def calendar_rows(body: str) -> list[dict[str, Any]]:
    """Calendar rows as {symbol, time, eps_forecast, no_of_ests, fiscal_quarter}."""
    rows = _data(body).get("rows")
    if rows is None:  # a day with no reporters returns rows: null
        return []
    out = []
    for r in rows:
        if "symbol" not in r or "epsForecast" not in r:
            raise NasdaqShapeError(f"calendar row missing fields: {sorted(r)}")
        out.append({"symbol": r["symbol"].strip(), "time": r.get("time"),
                    "eps_forecast": parse_money(r["epsForecast"]),
                    "no_of_ests": r.get("noOfEsts"),
                    "fiscal_quarter": r.get("fiscalQuarterEnding")})
    return out


def history_bars(body: str) -> dict[date, Bar]:
    table = _data(body).get("tradesTable") or {}
    rows = table.get("rows") or []
    out = {}
    for r in rows:
        if not {"date", "open", "close"} <= set(r):
            raise NasdaqShapeError(f"history row missing fields: {sorted(r)}")
        day = datetime.strptime(r["date"], "%m/%d/%Y").date()
        out[day] = Bar(parse_money(r["open"]), parse_money(r["close"]))
    return out
