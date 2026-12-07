"""Alpaca historical news (GET /v1beta1/news), cache-first through Fetcher.

Verified 2026-11-15 against docs.alpaca.markets/reference/news-3: params start/end (RFC-3339,
inclusive), symbols (comma list), limit (max 50), sort (by updated time), include_content,
page_token; response {news: [...], next_page_token}. Item fields: id, headline, author,
created_at, updated_at, summary, content, url, symbols, source.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import httpx
import polars as pl

from tc.data.alpaca import EASTERN
from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter
from tc.news.config import NewsSource

ENDPOINT = "news"

STORY_SCHEMA = {
    "id": pl.Int64, "created_at_et": pl.Datetime("us"), "updated_at_et": pl.Datetime("us"),
    "headline": pl.String, "summary": pl.String, "author": pl.String, "source": pl.String,
    "url": pl.String, "symbols": pl.List(pl.String), "n_symbols": pl.Int64,
}


class AlpacaNewsError(RuntimeError):
    pass


def _to_utc_naive(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC).replace(
        tzinfo=None)


def utc_to_et(values: list[datetime]) -> list[datetime]:
    if not values:
        return []
    return (pl.Series(values, dtype=pl.Datetime("us")).dt.replace_time_zone("UTC")
            .dt.convert_time_zone(EASTERN).dt.replace_time_zone(None).to_list())


def parse_news(body: str) -> tuple[list[dict], str | None]:
    """One page of stories (times in naive Eastern) and the next page token."""
    d = json.loads(body)
    raw = d.get("news") or []
    created = utc_to_et([_to_utc_naive(n["created_at"]) for n in raw])
    updated = utc_to_et([_to_utc_naive(n["updated_at"]) for n in raw])
    rows = [{
        "id": int(n["id"]), "created_at_et": c, "updated_at_et": u,
        "headline": n["headline"], "summary": n.get("summary") or "",
        "author": n.get("author") or "", "source": n.get("source") or "",
        "url": n.get("url"), "symbols": list(n.get("symbols") or []),
        "n_symbols": len(n.get("symbols") or []),
    } for n, c, u in zip(raw, created, updated, strict=True)]
    return rows, d.get("next_page_token")


def stories_frame(rows: list[dict]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=STORY_SCHEMA).unique("id", keep="first").sort("id")


class AlpacaNewsClient:
    def __init__(self, fetcher: Fetcher, cfg: NewsSource) -> None:
        self.fetcher, self.cfg = fetcher, cfg

    @classmethod
    def build(cls, cfg: NewsSource, cache: DiskCache, key_id: str, secret: str
              ) -> AlpacaNewsClient:
        client = httpx.Client(timeout=cfg.timeout_s, headers={
            "APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret})
        return cls(Fetcher(source="alpaca", version=cfg.api_version, cache=cache, client=client,
                           limiter=RateLimiter(cfg.max_rps), max_retries=cfg.max_retries,
                           refresh=False, secret_values=(key_id, secret)), cfg)

    def window(self, symbols: list[str], start: date, end: date) -> list[dict]:
        """Every story tagged with any of `symbols` in [start 00:00Z, end 00:00Z)."""
        url = f"{self.cfg.base_url.rstrip('/')}/news"
        params = {
            "symbols": ",".join(sorted(symbols)), "start": f"{start.isoformat()}T00:00:00Z",
            "end": f"{end.isoformat()}T00:00:00Z", "limit": str(self.cfg.page_limit),
            "sort": "asc", "include_content": str(self.cfg.include_content).lower(),
        }
        out: list[dict] = []
        token: str | None = None
        while True:
            p = dict(params, **({"page_token": token} if token else {}))
            resp = self.fetcher.get(ENDPOINT, url, p)
            if resp.status != 200:
                raise AlpacaNewsError(f"alpaca news {start}..{end}: HTTP {resp.status}")
            page, token = parse_news(resp.body)
            out += page
            if not token:
                return out
