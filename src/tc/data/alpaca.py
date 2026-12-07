"""Alpaca historical bars (market data only, no orders), cache-first through Fetcher.

Bars include the extended-hours sessions. Timestamps are bar starts in UTC; `bars_et` returns
them in US Eastern so they compare directly with EDGAR acceptance times.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
import polars as pl

from tc.config import AlpacaConfig
from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter

EASTERN = "America/New_York"  # polars carries the tz database; Windows stdlib has none
ENDPOINT = "stocks/bars"


@dataclass(frozen=True)
class Bar:
    start_et: datetime  # naive Eastern, bar start
    open: float
    high: float
    low: float
    close: float
    volume: float
    vwap: float


class AlpacaError(RuntimeError):
    pass


def parse_bars(body: str) -> tuple[list[Bar], str | None]:
    """One page of bars and the next page token."""
    d = json.loads(body)
    raw = d.get("bars") or []
    utc = [datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(UTC)
           .replace(tzinfo=None) for b in raw]
    et = (pl.Series(utc, dtype=pl.Datetime("us")).dt.replace_time_zone("UTC")
          .dt.convert_time_zone(EASTERN).dt.replace_time_zone(None).to_list()) if raw else []
    out = [Bar(t, b["o"], b["h"], b["l"], b["c"], b["v"], b.get("vw", b["c"]))
           for t, b in zip(et, raw, strict=True)]
    return out, d.get("next_page_token")


def _utc(et_naive: datetime) -> str:
    v = (pl.Series([et_naive], dtype=pl.Datetime("us")).dt.replace_time_zone(EASTERN)
         .dt.convert_time_zone("UTC").dt.replace_time_zone(None).to_list()[0])
    return v.strftime("%Y-%m-%dT%H:%M:%SZ")


class AlpacaClient:
    def __init__(self, fetcher: Fetcher, cfg: AlpacaConfig) -> None:
        self.fetcher, self.cfg = fetcher, cfg

    @classmethod
    def build(cls, cfg: AlpacaConfig, cache: DiskCache, key_id: str, secret: str) -> AlpacaClient:
        client = httpx.Client(timeout=cfg.timeout_s, headers={
            "APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret})
        return cls(Fetcher(source="alpaca", version=cfg.api_version, cache=cache, client=client,
                           limiter=RateLimiter(cfg.max_rps), max_retries=cfg.max_retries,
                           refresh=False, secret_values=(key_id, secret)), cfg)

    def bars_et(self, symbol: str, start_et: datetime, end_et: datetime) -> list[Bar]:
        """All bars with start in [start_et, end_et], following page tokens."""
        url = f"{self.cfg.base_url}/stocks/{symbol}/bars"
        params = {"timeframe": self.cfg.timeframe, "start": _utc(start_et),
                  "end": _utc(end_et), "feed": self.cfg.feed,
                  "adjustment": self.cfg.adjustment, "limit": "10000"}
        out: list[Bar] = []
        token: str | None = None
        while True:
            p = dict(params, **({"page_token": token} if token else {}))
            resp = self.fetcher.get(ENDPOINT, url, p)
            if resp.status != 200:
                raise AlpacaError(f"alpaca bars {symbol} {p['start']}: HTTP {resp.status}")
            page, token = parse_bars(resp.body)
            out += page
            if not token:
                return out
