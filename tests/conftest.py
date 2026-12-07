from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
import yaml

import decisions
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


# --- decision register (config/decisions.yaml) --------------------------------------------------

SHIPPED_REGISTER = decisions.REGISTER


def _confirm_as_approved(node: object) -> object:
    """Tests only: an entry in use but awaiting Nile's sign-off (confirm) is read with its value
    unchanged. Pending entries stay pending. The shipped register is never written."""
    if isinstance(node, dict) and "status" in node:
        return {**node, "status": "approved", "by": "test"} if node["status"] == "confirm" else node
    if isinstance(node, dict):
        return {k: _confirm_as_approved(v) for k, v in node.items()}
    return node


class TestRegister:
    """A temporary register for one test. `set` stores a test value for a key as approved."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def set(self, values: dict[str, object]) -> None:
        """Store test values, keyed by dotted register paths, as approved."""
        reg = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        for dotted, value in values.items():
            *parents, leaf = dotted.split(".")
            node = reg
            for part in parents:
                node = node.setdefault(part, {})
            node[leaf] = {"status": "approved", "value": value, "by": "test"}
        self.path.write_text(yaml.safe_dump(reg, sort_keys=False), encoding="utf-8")

    def make_pending(self, key: str) -> None:
        reg = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        *parents, leaf = key.split(".")
        node = reg
        for p in parents:
            node = node[p]
        node[leaf] = {"status": "pending", "value": None}
        self.path.write_text(yaml.safe_dump(reg, sort_keys=False), encoding="utf-8")


@pytest.fixture(autouse=True)
def register(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
             ) -> TestRegister:
    raw = yaml.safe_load(SHIPPED_REGISTER.read_text(encoding="utf-8"))
    path = tmp_path_factory.mktemp("register") / "decisions.yaml"
    path.write_text(yaml.safe_dump(_confirm_as_approved(raw), sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(decisions, "REGISTER", path)
    return TestRegister(path)
