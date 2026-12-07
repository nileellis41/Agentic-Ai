"""Disk cache for every external response (CLAUDE.md rule 3).

Key = SHA-256 of (source, endpoint, version, url, params) with secret params removed.
Only final responses are stored: 2xx, 402 (plan-restricted) and 404 (not found).
Transient failures raise before reaching the cache.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SECRET_PARAMS = frozenset({"apikey", "api_key"})  # api_key: FRED
CACHEABLE_STATUSES = frozenset({200, 402, 404})


def public_params(params: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in params.items() if k.lower() not in SECRET_PARAMS}


def cache_key(
    source: str, endpoint: str, version: str, url: str, params: dict[str, str]
) -> str:
    payload = {
        "source": source,
        "endpoint": endpoint,
        "version": version,
        "url": url,
        "params": public_params(params),
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CachedResponse:
    status: int
    body: str
    meta: dict[str, Any]
    from_cache: bool


class DiskCache:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, source: str, key: str) -> Path:
        return self.root / source / key[:2] / f"{key}.json"

    def get(self, source: str, key: str) -> CachedResponse | None:
        path = self._path(source, key)
        if not path.exists():
            return None
        record = json.loads(path.read_text(encoding="utf-8"))
        return CachedResponse(record["status"], record["body"], record["meta"], from_cache=True)

    def put(
        self,
        *,
        source: str,
        endpoint: str,
        version: str,
        params: dict[str, str],
        url: str,
        status: int,
        body: str,
    ) -> CachedResponse:
        if status not in CACHEABLE_STATUSES:
            raise ValueError(f"status {status} is not cacheable")
        key = cache_key(source, endpoint, version, url, params)
        meta = {
            "source": source,
            "endpoint": endpoint,
            "version": version,
            "params": public_params(params),
            "url": url,
            "fetched_at": datetime.now(UTC).isoformat(),
        }
        record = {"status": status, "meta": meta, "body": body}
        path = self._path(source, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record), encoding="utf-8")
        os.replace(tmp, path)
        return CachedResponse(status, body, meta, from_cache=False)
