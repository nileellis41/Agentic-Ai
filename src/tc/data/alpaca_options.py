"""Alpaca option contracts, option bars and stock bars for the event-vol arm (market data only).

Verified 2026-12-01 against the live API (paper keys): /v2/options/contracts on the trading host
(status active|inactive, paged), /v1beta1/options/bars (multi-symbol, paged; bars carry trade
count `n`), /v2/stocks/{sym}/bars. There is no historical options quotes endpoint, so prices are
trades. Every call is cached (rule 3). Any request touching the sealed holdout year raises (rule 2).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime

import httpx
import polars as pl

from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.eventvol.config import AlpacaOpts

EASTERN = "America/New_York"
MAX_SYMBOLS_PER_CALL = 100
OCC_SYMBOL = re.compile(r"^[A-Z]{1,5}\d{6}[CP]\d{8}$")


class HoldoutError(RuntimeError):
    pass


class AlpacaOptionsError(RuntimeError):
    pass


@dataclass(frozen=True)
class OptBar:
    start_et: datetime  # naive Eastern, bar start
    open: float
    high: float
    low: float
    close: float
    volume: float
    trades: int
    vwap: float


@dataclass(frozen=True)
class Contract:
    symbol: str
    underlying: str
    expiry: date
    strike: float
    right: str  # call | put
    style: str  # american | european
    multiplier: float


def to_et(utc_iso: str) -> datetime:
    utc = datetime.fromisoformat(utc_iso.replace("Z", "+00:00")).astimezone(UTC)
    return (pl.Series([utc.replace(tzinfo=None)], dtype=pl.Datetime("us"))
            .dt.replace_time_zone("UTC").dt.convert_time_zone(EASTERN)
            .dt.replace_time_zone(None).to_list()[0])


def et_to_utc_iso(et_naive: datetime) -> str:
    v = (pl.Series([et_naive], dtype=pl.Datetime("us")).dt.replace_time_zone(EASTERN)
         .dt.convert_time_zone("UTC").dt.replace_time_zone(None).to_list()[0])
    return v.strftime("%Y-%m-%dT%H:%M:%SZ")


def _bar(b: dict) -> OptBar:
    # JSON gives whole-number prices as ints (e.g. 42); cast so columns stay Float64.
    return OptBar(to_et(b["t"]), float(b["o"]), float(b["h"]), float(b["l"]), float(b["c"]),
                  float(b["v"]), int(b.get("n", 0)), float(b.get("vw", b["c"])))


def parse_contracts(body: str) -> tuple[list[Contract], str | None]:
    d = json.loads(body)
    out = [Contract(c["symbol"], c["underlying_symbol"], date.fromisoformat(c["expiration_date"]),
                    float(c["strike_price"]), c["type"], c["style"], float(c["multiplier"]))
           for c in d.get("option_contracts") or []]
    return out, d.get("next_page_token")


def parse_multi_bars(body: str) -> tuple[dict[str, list[OptBar]], str | None]:
    d = json.loads(body)
    return ({s: [_bar(b) for b in bars] for s, bars in (d.get("bars") or {}).items()},
            d.get("next_page_token"))


def parse_stock_bars(body: str) -> tuple[list[OptBar], str | None]:
    d = json.loads(body)
    return [_bar(b) for b in d.get("bars") or []], d.get("next_page_token")


class AlpacaOptionsClient:
    def __init__(self, fetcher: Fetcher, cfg: AlpacaOpts, holdout_year: int) -> None:
        self.fetcher, self.cfg, self.holdout_year = fetcher, cfg, holdout_year
        self.dropped_adjusted = 0

    @classmethod
    def build(cls, cfg: AlpacaOpts, cache: DiskCache, key_id: str, secret: str,
              holdout_year: int) -> AlpacaOptionsClient:
        client = httpx.Client(timeout=cfg.timeout_s, headers={
            "APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret})
        return cls(Fetcher(source="alpaca_options", version=cfg.api_version, cache=cache,
                           client=client, limiter=RateLimiter(cfg.max_rps),
                           max_retries=cfg.max_retries, refresh=False,
                           secret_values=(key_id, secret)), cfg, holdout_year)

    def _guard(self, a: date, b: date) -> None:
        if a.year <= self.holdout_year <= b.year:
            raise HoldoutError(f"request {a}..{b} touches the sealed {self.holdout_year}")

    def _paged(self, endpoint: str, url: str, params: dict[str, str], parse):
        token: str | None = None
        pages = []
        while True:
            p = dict(params, **({"page_token": token} if token else {}))
            resp = self.fetcher.get(endpoint, url, p)
            if resp.status != 200:
                raise AlpacaOptionsError(f"{endpoint} {p}: HTTP {resp.status} {resp.body[:200]}")
            page, token = parse(resp.body)
            pages.append(page)
            if not token:
                return pages

    def contracts(self, underlying: str, exp_from: date, exp_to: date, strike_lo: float,
                  strike_hi: float) -> list[Contract]:
        """Active and inactive contracts with expiry in [exp_from, exp_to] and strike in band.

        Expiries may run past the holdout boundary only on the 2024 side (Dec-2024 events with
        Jan-2025 expiries); the caller drops those events, so contract metadata (no prices) is
        allowed here."""
        url = f"{self.cfg.trading_base_url}/v2/options/contracts"
        out: list[Contract] = []
        for status in ("inactive", "active"):
            params = {"underlying_symbols": underlying, "status": status,
                      "expiration_date_gte": exp_from.isoformat(),
                      "expiration_date_lte": exp_to.isoformat(),
                      "strike_price_gte": f"{strike_lo:.2f}",
                      "strike_price_lte": f"{strike_hi:.2f}",
                      "limit": "10000"}
            for page in self._paged("options/contracts", url, params, parse_contracts):
                out += page
        # Adjusted contracts after corporate actions (e.g. "1KO...") have nonstandard roots and
        # deliverables; the bars endpoint rejects them. Dropped and counted.
        keep = [c for c in out if OCC_SYMBOL.match(c.symbol)]
        self.dropped_adjusted += len(out) - len(keep)
        return keep

    def option_bars(self, symbols: list[str], start_et: datetime, end_et: datetime
                    ) -> dict[str, list[OptBar]]:
        self._guard(start_et.date(), end_et.date())
        url = f"{self.cfg.data_base_url}/v1beta1/options/bars"
        out: dict[str, list[OptBar]] = {}
        for i in range(0, len(symbols), MAX_SYMBOLS_PER_CALL):
            chunk = sorted(symbols[i:i + MAX_SYMBOLS_PER_CALL])
            params = {"symbols": ",".join(chunk), "timeframe": self.cfg.bar_timeframe,
                      "start": et_to_utc_iso(start_et), "end": et_to_utc_iso(end_et),
                      "limit": "10000"}
            for page in self._paged("options/bars", url, params, parse_multi_bars):
                for s, bars in page.items():
                    out.setdefault(s, []).extend(bars)
        return out

    def ex_dividend_dates(self, symbols: list[str], start: date, end: date
                          ) -> dict[str, list[date]]:
        """Cash-dividend ex-dates (/v1/corporate-actions, verified 2026-12-01)."""
        self._guard(start, end)
        url = f"{self.cfg.data_base_url}/v1/corporate-actions"
        params = {"symbols": ",".join(sorted(symbols)), "types": "cash_dividend",
                  "start": start.isoformat(), "end": end.isoformat(), "limit": "1000"}

        def parse(body: str):
            d = json.loads(body)
            rows = (d.get("corporate_actions") or {}).get("cash_dividends") or []
            return [(r["symbol"], date.fromisoformat(r["ex_date"])) for r in rows], \
                d.get("next_page_token")

        out: dict[str, list[date]] = {}
        for page in self._paged("corporate-actions", url, params, parse):
            for s, d in page:
                out.setdefault(s, []).append(d)
        return out

    def stock_bars(self, symbol: str, start_et: datetime, end_et: datetime,
                   timeframe: str | None = None, adjustment: str = "raw") -> list[OptBar]:
        """SIP bars. Intraday legs use raw prices so they match option strikes; daily history
        uses adjustment='split' so returns span splits."""
        self._guard(start_et.date(), end_et.date())
        url = f"{self.cfg.data_base_url}/v2/stocks/{symbol}/bars"
        params = {"timeframe": timeframe or self.cfg.bar_timeframe,
                  "start": et_to_utc_iso(start_et), "end": et_to_utc_iso(end_et),
                  "feed": self.cfg.stock_feed, "adjustment": adjustment, "limit": "10000"}
        out: list[OptBar] = []
        for page in self._paged("stocks/bars", url, params, parse_stock_bars):
            out += page
        return out
