"""Cache-first GET used by every external client."""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from tc.data.cache import CACHEABLE_STATUSES, CachedResponse, DiskCache, cache_key, public_params
from tc.data.http import HttpError, RateLimiter, get_with_retry


@dataclass
class FetchStats:
    network: int = 0
    cache_hits: int = 0


@dataclass
class Fetcher:
    source: str
    version: str
    cache: DiskCache
    client: httpx.Client
    limiter: RateLimiter
    max_retries: int
    refresh: bool
    secret_values: tuple[str, ...] = ()
    stats: FetchStats = field(default_factory=FetchStats)

    def get(self, endpoint: str, url: str, params: dict[str, str]) -> CachedResponse:
        """Return the cached response, fetching once if absent (or if refresh is set).

        Statuses other than 200/402/404 raise: they are neither data nor a known absence.
        """
        key = cache_key(self.source, endpoint, self.version, url, params)
        if not self.refresh:
            hit = self.cache.get(self.source, key)
            if hit is not None:
                self.stats.cache_hits += 1
                return hit
        resp = get_with_retry(
            self.client, url, params, limiter=self.limiter, max_retries=self.max_retries
        )
        self.stats.network += 1
        body = self._redact(resp.text)
        if resp.status_code not in CACHEABLE_STATUSES:
            raise HttpError(
                f"{self.source} {endpoint} {public_params(params)} -> HTTP {resp.status_code}: "
                f"{body[:200]}"
            )
        return self.cache.put(
            source=self.source,
            endpoint=endpoint,
            version=self.version,
            params=params,
            url=url,
            status=resp.status_code,
            body=body,
        )

    def _redact(self, text: str) -> str:
        for secret in self.secret_values:
            if secret:
                text = text.replace(secret, "<redacted>")
        return text
