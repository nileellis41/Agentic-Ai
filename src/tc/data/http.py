"""Shared HTTP layer: rate limiter and GET with bounded retry."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

import httpx

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class RateLimiter:
    """Minimum-interval limiter, safe across threads (ported from Ada market_bridge helpers)."""

    def __init__(
        self,
        calls_per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if calls_per_second <= 0:
            raise ValueError("calls_per_second must be positive")
        self.min_interval = 1.0 / calls_per_second
        self._clock = clock
        self._sleep = sleep
        self._next_allowed = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            if now < self._next_allowed:
                self._sleep(self._next_allowed - now)
                now = self._next_allowed
            self._next_allowed = now + self.min_interval


class HttpError(RuntimeError):
    pass


def get_with_retry(
    client: httpx.Client,
    url: str,
    params: dict[str, str],
    *,
    limiter: RateLimiter,
    max_retries: int,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """GET, retrying transport errors and 429/5xx with exponential backoff.

    Any other status is returned to the caller, which decides what it means.
    """
    last: str = ""
    for attempt in range(max_retries + 1):
        limiter.wait()
        try:
            resp = client.get(url, params=params)
        except httpx.TransportError as exc:
            last = f"{type(exc).__name__}"
        else:
            if resp.status_code not in RETRY_STATUSES:
                return resp
            last = f"HTTP {resp.status_code}"
        if attempt < max_retries:
            sleep(2.0**attempt)
    raise HttpError(f"GET {url} failed after {max_retries + 1} attempts: {last}")
