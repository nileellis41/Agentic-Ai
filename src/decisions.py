"""Read approved values from config/decisions.yaml. Anything not approved raises.

`overrides` (the experiment runner, docs/agents_v2.md section 4) sets values for one run only:
in memory, never written to the register, and refused for any integrity key.
"""
import copy
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import yaml

REGISTER = Path(__file__).resolve().parents[1] / "config" / "decisions.yaml"

# Spec section 4, always on: point-in-time cutoff, the 2025 seal, caching, logging, schema
# validation, cost cap. These register keys carry them; an experiment may not override them.
INTEGRITY_KEYS = (
    "evaluation.sealed_year", "evaluation.sealed_year_basis",
    "llm_roles.text_features.decision_time", "llm_roles.event_classifier.decision_time",
    "llm_roles.text_features.outcome_sealed_overlap", "llm_roles.text_features.outcome_incomplete",
    "llm_roles.text_features.outcome_exit", "llm_roles.text_features.outcome_prices",
    "llm_roles.text_features.control_tfidf_fit", "models.training_cutoff",
    "llm_roles.prompt_shows_price_data", "architecture.",
    "llm_client.", "data.", "hpc.", "evaluation.costs_bp", "evaluation.costs_bp_stress",
    "evaluation.placebo_draws",
)


class DecisionPending(RuntimeError):
    pass


class IntegrityOverrideError(ValueError):
    """An experiment tried to override an integrity key (spec section 4)."""


_OVERRIDES: dict[str, Any] = {}


_CACHE: dict[tuple[str, int, int], Any] = {}


def _load():
    """The parsed register, re-read whenever the file changes (path, mtime, size). Callers
    never mutate it."""
    st = Path(REGISTER).stat()
    key = (str(REGISTER), st.st_mtime_ns, st.st_size)
    if key not in _CACHE:
        with open(REGISTER, encoding="utf-8") as f:
            _CACHE.clear()
            _CACHE[key] = yaml.safe_load(f)
    return _CACHE[key]


def _entry(key: str):
    node = _load()
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise DecisionPending(f"{key}: not in the register. Add it as pending and ask Nile.")
        node = node[part]
    if not isinstance(node, dict) or "status" not in node:
        raise DecisionPending(f"{key}: not a decision entry.")
    return node


def is_integrity(key: str) -> bool:
    return any(key == k or (k.endswith(".") and key.startswith(k)) for k in INTEGRITY_KEYS)


def status(key: str) -> str:
    """The entry's status (approved, pending, confirm, retired); its value is not returned."""
    if key in _OVERRIDES:
        return "approved"
    return str(_entry(key)["status"])


CONFIRM_READ: set[str] = set()  # confirm keys read with allow_confirm (listed in reports)


def get(key: str, *, dry_run: bool = False, allow_confirm: bool = False):
    """The approved value. dry_run=True (stub dry runs: no scientific result) or
    allow_confirm=True (Nile 2026-12-08: "mark anything new as confirm and continue") also
    return a `confirm` value; every such read is recorded in CONFIRM_READ for the report."""
    if key in _OVERRIDES:
        return copy.deepcopy(_OVERRIDES[key])
    node = _entry(key)
    if (dry_run or allow_confirm) and node["status"] == "confirm":
        CONFIRM_READ.add(key)
        return copy.deepcopy(node["value"])
    if node["status"] != "approved":
        raise DecisionPending(f"{key}: status is {node['status']}. Ask Nile; do not default.")
    return copy.deepcopy(node["value"])  # the parsed register is cached: never hand it out


@contextmanager
def overrides(values: dict[str, Any]) -> Iterator[None]:
    """Approved values for the duration of one experiment run. Each key must exist in the
    register and be a decision key: an integrity key is refused. Nothing is written."""
    bad = sorted(k for k in values if is_integrity(k))
    if bad:
        raise IntegrityOverrideError(f"integrity keys cannot be overridden: {bad}")
    for k in values:
        _entry(k)  # must exist (a typo is refused, not silently ignored)
    saved = dict(_OVERRIDES)
    _OVERRIDES.update(values)
    try:
        yield
    finally:
        _OVERRIDES.clear()
        _OVERRIDES.update(saved)
