"""Live scoring log: one append-only JSONL line before the open, one settlement after the close."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tc.agents.messages import AnalystOutput


class LateScoreError(RuntimeError):
    pass


def log_score(
    path: Path,
    *,
    symbol: str,
    accession: str,
    decision_ts: datetime,
    output: AnalystOutput,
    model: str,
    prompt_hash: str,
    now: datetime,
    extra: dict[str, Any] | None = None,
) -> None:
    """Refuse a score logged at or after the open: it would no longer be a forecast."""
    if now >= decision_ts:
        raise LateScoreError(f"{symbol} scored at {now}, at or after decision time {decision_ts}")
    _append(path, {
        "kind": "score", "symbol": symbol, "accession": accession,
        "decision_ts": decision_ts.isoformat(), "logged_at": now.isoformat(),
        "model": model, "prompt_hash": prompt_hash, "output": output.model_dump(),
        **(extra or {}),
    })


def log_unscored(path: Path, *, symbol: str, accession: str, reason: str, **fields: Any) -> None:
    """A live release that got no score (failed run, no document, intraday, missed the open).
    Logged once so every release in the window is counted (rule 6)."""
    _append(path, {
        "kind": "unscored", "symbol": symbol, "accession": accession, "reason": reason,
        "logged_at": datetime.now(UTC).isoformat(), **fields,
    })


def logged_accessions(path: Path) -> set[str]:
    """Accessions already scored or counted as unscored; a re-poll skips them."""
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["kind"] in ("score", "unscored"):
            out.add(record["accession"])
    return out


def logged_cost(path: Path) -> float:
    if not path.exists():
        return 0.0
    return sum(
        json.loads(line).get("cost_usd", 0.0)
        for line in path.read_text(encoding="utf-8").splitlines()
    )


def log_settlement(
    path: Path, *, symbol: str, accession: str, window: str, value: float | None,
    **fields: Any,
) -> None:
    """One line per (accession, return window), with the prices it was computed from."""
    _append(path, {
        "kind": "settlement", "symbol": symbol, "accession": accession, "window": window,
        "value": value, "settled_at": datetime.now(UTC).isoformat(), **fields,
    })


def settled_windows(path: Path) -> dict[str, set[str]]:
    """accession -> windows already settled."""
    out: dict[str, set[str]] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["kind"] == "settlement":
            out.setdefault(record["accession"], set()).add(record["window"])
    return out


def logged_scores(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [r for r in rows if r["kind"] == "score"]


def _append(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
