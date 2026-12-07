"""FMP /stable client.

Endpoints verified 2026-10-28 against site.financialmodelingprep.com/developer/docs/stable
(paths and query params) and by live probe with this project's key (response fields, plan access).
Plan access at that date: earnings, historical-price-eod/*, profile, splits -> 200;
historical-sp500-constituent, earning-call-transcript*, news/stock -> 402 restricted;
earnings?limit>5 -> 402 (omit limit to get full history).
"""

from __future__ import annotations

import json
from datetime import date
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel

from tc.data.fetch import Fetcher

EARNINGS = "earnings"
PRICES_SPLIT_ADJUSTED = "historical-price-eod/full"
PRICES_UNADJUSTED = "historical-price-eod/non-split-adjusted"
PROFILE = "profile"
SPLITS = "splits"
HISTORICAL_CONSTITUENTS = "historical-sp500-constituent"
TRANSCRIPT_DATES = "earning-call-transcript-dates"
TRANSCRIPT = "earning-call-transcript"
NEWS = "news/stock"
# Probed live 2026-11-09 on AAPL: 200, dated rows back to 2012 (grades) and monthly from
# 2018-12 (grades-historical). Analyst estimates by quarter are 402 on this plan.
GRADES = "grades"
GRADES_HISTORICAL = "grades-historical"
NEWS_MAX_LIMIT = 250
NEWS_MAX_PAGE = 100

PriceKind = Literal["split_adjusted", "unadjusted"]
_PRICE_ENDPOINTS: dict[str, str] = {
    "split_adjusted": PRICES_SPLIT_ADJUSTED,
    "unadjusted": PRICES_UNADJUSTED,
}


class FmpStatus(StrEnum):
    OK = "ok"
    EMPTY = "empty"
    RESTRICTED = "restricted"


class FmpResult(BaseModel):
    endpoint: str
    params: dict[str, str]
    status: FmpStatus
    http_status: int
    records: list[dict[str, Any]]
    message: str | None
    from_cache: bool


class FmpError(RuntimeError):
    pass


class FmpClient:
    def __init__(self, fetcher: Fetcher, base_url: str, api_key: str) -> None:
        self._fetcher = fetcher
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    def _get(self, endpoint: str, params: dict[str, str]) -> FmpResult:
        url = f"{self._base_url}/{endpoint}"
        resp = self._fetcher.get(endpoint, url, {**params, "apikey": self._api_key})
        common = {"endpoint": endpoint, "params": params, "from_cache": resp.from_cache}
        if resp.status == 402:
            return FmpResult(
                **common, status=FmpStatus.RESTRICTED, http_status=402, records=[],
                message=resp.body[:300],
            )
        if resp.status != 200:
            raise FmpError(f"{endpoint} {params}: HTTP {resp.status}: {resp.body[:200]}")
        try:
            data = json.loads(resp.body)
        except json.JSONDecodeError as exc:
            raise FmpError(f"{endpoint} {params}: non-JSON body: {resp.body[:200]}") from exc
        if isinstance(data, dict):
            # FMP reports some errors as a 200 with an "Error Message" object.
            raise FmpError(f"{endpoint} {params}: unexpected object: {str(data)[:200]}")
        if not isinstance(data, list):
            raise FmpError(f"{endpoint} {params}: unexpected type {type(data).__name__}")
        status = FmpStatus.OK if data else FmpStatus.EMPTY
        return FmpResult(**common, status=status, http_status=200, records=data, message=None)

    def earnings(self, symbol: str) -> FmpResult:
        """Full earnings history: actual/estimated EPS and revenue, time (bmo/amc), period."""
        return self._get(EARNINGS, {"symbol": symbol, "includeReportTimes": "true"})

    def prices(self, symbol: str, kind: PriceKind, start: date, end: date) -> FmpResult:
        return self._get(
            _PRICE_ENDPOINTS[kind],
            {"symbol": symbol, "from": start.isoformat(), "to": end.isoformat()},
        )

    def profile(self, symbol: str) -> FmpResult:
        return self._get(PROFILE, {"symbol": symbol})

    def splits(self, symbol: str) -> FmpResult:
        return self._get(SPLITS, {"symbol": symbol})

    def grades(self, symbol: str) -> FmpResult:
        """Every analyst rating action: date, firm, previous and new grade, action."""
        return self._get(GRADES, {"symbol": symbol})

    def grades_historical(self, symbol: str) -> FmpResult:
        """Monthly counts of strong buy / buy / hold / sell / strong sell ratings."""
        return self._get(GRADES_HISTORICAL, {"symbol": symbol})

    def historical_constituents(self) -> FmpResult:
        return self._get(HISTORICAL_CONSTITUENTS, {})

    def transcript_dates(self, symbol: str) -> FmpResult:
        return self._get(TRANSCRIPT_DATES, {"symbol": symbol})

    def transcript(self, symbol: str, year: int, quarter: int) -> FmpResult:
        return self._get(TRANSCRIPT, {"symbol": symbol, "year": str(year), "quarter": str(quarter)})

    def news_page(self, symbol: str, start: date, end: date, page: int) -> FmpResult:
        return self._get(
            NEWS,
            {
                "symbols": symbol,
                "from": start.isoformat(),
                "to": end.isoformat(),
                "page": str(page),
                "limit": str(NEWS_MAX_LIMIT),
            },
        )

    def news(self, symbol: str, start: date, end: date) -> FmpResult:
        """All pages for a window. Raises if the window exceeds the page cap (no truncation)."""
        records: list[dict[str, Any]] = []
        first: FmpResult | None = None
        for page in range(NEWS_MAX_PAGE):
            res = self.news_page(symbol, start, end, page)
            first = first or res
            if res.status is FmpStatus.RESTRICTED:
                return res
            records.extend(res.records)
            if len(res.records) < NEWS_MAX_LIMIT:
                status = FmpStatus.OK if records else FmpStatus.EMPTY
                return first.model_copy(update={"records": records, "status": status})
        raise FmpError(f"news {symbol} {start}..{end} exceeds {NEWS_MAX_PAGE} pages; split window")
