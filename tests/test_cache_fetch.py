import json
from pathlib import Path

import httpx
import pytest

from tc.data.cache import cache_key
from tc.data.http import HttpError, RateLimiter, get_with_retry
from tests.conftest import make_fetcher


def test_cache_key_ignores_apikey() -> None:
    a = cache_key("fmp", "earnings", "stable", "u", {"symbol": "AAPL", "apikey": "k1"})
    b = cache_key("fmp", "earnings", "stable", "u", {"symbol": "AAPL", "apikey": "k2"})
    c = cache_key("fmp", "earnings", "stable", "u", {"symbol": "MSFT", "apikey": "k1"})
    assert a == b != c


def test_second_call_hits_cache_and_key_never_stored(tmp_path: Path) -> None:
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        return httpx.Response(200, text='[{"echo": "secret-key"}]')

    f = make_fetcher(tmp_path, handler, secret_values=("secret-key",))
    params = {"symbol": "AAPL", "apikey": "secret-key"}
    first = f.get("earnings", "https://x/earnings", params)
    second = f.get("earnings", "https://x/earnings", params)
    assert len(calls) == 1 and not first.from_cache and second.from_cache
    assert f.stats.network == 1 and f.stats.cache_hits == 1
    stored = "".join(p.read_text() for p in (tmp_path / "cache").rglob("*.json"))
    assert "secret-key" not in stored
    meta = json.loads(stored)["meta"]
    assert meta["endpoint"] == "earnings" and "apikey" not in meta["params"]


def test_refresh_refetches(tmp_path: Path) -> None:
    n = {"calls": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        n["calls"] += 1
        return httpx.Response(200, text="[]")

    make_fetcher(tmp_path, handler).get("e", "https://x/e", {})
    make_fetcher(tmp_path, handler, refresh=True).get("e", "https://x/e", {})
    assert n["calls"] == 2


def test_402_cached_but_401_raises(tmp_path: Path) -> None:
    f402 = make_fetcher(tmp_path, lambda r: httpx.Response(402, text="Restricted Endpoint"))
    assert f402.get("e", "https://x/a", {}).status == 402
    f401 = make_fetcher(tmp_path, lambda r: httpx.Response(401, text="bad key"))
    with pytest.raises(HttpError, match="401"):
        f401.get("e", "https://x/b", {})
    assert len(list((tmp_path / "cache").rglob("*.json"))) == 1


def test_retry_then_success() -> None:
    seq = iter([httpx.Response(503), httpx.Response(429), httpx.Response(200, text="ok")])
    client = httpx.Client(transport=httpx.MockTransport(lambda r: next(seq)))
    resp = get_with_retry(
        client, "https://x", {}, limiter=RateLimiter(1e9), max_retries=2, sleep=lambda s: None
    )
    assert resp.text == "ok"


def test_retry_exhausted_raises() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(HttpError, match="3 attempts"):
        get_with_retry(
            client, "https://x", {}, limiter=RateLimiter(1e9), max_retries=2, sleep=lambda s: None
        )


def test_rate_limiter_spaces_calls() -> None:
    now = {"t": 0.0}
    slept: list[float] = []

    def sleep(s: float) -> None:
        slept.append(s)
        now["t"] += s

    lim = RateLimiter(9, clock=lambda: now["t"], sleep=sleep)
    for _ in range(10):
        lim.wait()
    assert now["t"] == pytest.approx(9 / 9)
    assert all(s == pytest.approx(1 / 9) for s in slept)
