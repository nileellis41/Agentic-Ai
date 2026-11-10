from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from tc.config import Config, load_config
from tc.data.cache import DiskCache
from tc.data.fetch import Fetcher
from tc.data.http import RateLimiter

ROOT = Path(__file__).resolve().parents[1]

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    base = load_config(ROOT / "config" / "config.yaml")
    paths = base.paths.model_copy(
        update={
            "data_dir": tmp_path / "data",
            "cache_dir": tmp_path / "data" / "cache",
            "reports_dir": tmp_path / "reports",
        }
    )
    return base.model_copy(update={"paths": paths})


def make_fetcher(
    tmp_path: Path, handler: Handler, *, source: str = "test", refresh: bool = False,
    secret_values: tuple[str, ...] = (),
) -> Fetcher:
    return Fetcher(
        source=source,
        version="v-test",
        cache=DiskCache(tmp_path / "cache"),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        limiter=RateLimiter(1e9),
        max_retries=0,
        refresh=refresh,
        secret_values=secret_values,
    )
