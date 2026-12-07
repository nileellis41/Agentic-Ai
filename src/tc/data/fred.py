"""FRED series observations, cached (rule 3). `api_key` is excluded from cache keys and metadata.

Availability: a FRED daily value dated d (VIX close, H.15 yields) is published after the 16:00 ET
entry on d, so consumers use only observations dated strictly before the entry date.
"""

from __future__ import annotations

import json
from datetime import date

import httpx

from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.eventvol.config import Fred


class FredError(RuntimeError):
    pass


def parse_observations(body: str) -> list[tuple[date, float]]:
    """FRED marks missing values with '.'; those are dropped and counted by the caller."""
    out = []
    for o in json.loads(body).get("observations", []):
        if o["value"] != ".":
            out.append((date.fromisoformat(o["date"]), float(o["value"])))
    return out


class FredClient:
    def __init__(self, fetcher: Fetcher, cfg: Fred, api_key: str) -> None:
        self.fetcher, self.cfg, self.api_key = fetcher, cfg, api_key

    @classmethod
    def build(cls, cfg: Fred, cache: DiskCache, api_key: str) -> FredClient:
        client = httpx.Client(timeout=cfg.timeout_s)
        return cls(Fetcher(source="fred", version="v1", cache=cache, client=client,
                           limiter=RateLimiter(cfg.max_rps), max_retries=cfg.max_retries,
                           refresh=False, secret_values=(api_key,)), cfg, api_key)

    def series(self, series_id: str, start: date, end: date) -> list[tuple[date, float]]:
        resp = self.fetcher.get("series/observations", f"{self.cfg.base_url}/series/observations",
                                {"series_id": series_id, "observation_start": start.isoformat(),
                                 "observation_end": end.isoformat(), "file_type": "json",
                                 "api_key": self.api_key})
        if resp.status != 200:
            raise FredError(f"FRED {series_id}: HTTP {resp.status}")
        return parse_observations(resp.body)
