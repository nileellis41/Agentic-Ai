"""The decision register (config/decisions.yaml) and its reader (src/decisions.py)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

import decisions
from tests.conftest import SHIPPED_REGISTER

REGISTER = {
    "a": {
        "approved_key": {"status": "approved", "value": [1, 2], "by": "nile", "date": "2026-12-07"},
        "pending_key": {"status": "pending", "value": None, "options": ["x", "y"]},
        "confirm_key": {"status": "confirm", "value": 10},
    },
}


@pytest.fixture
def register(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "decisions.yaml"
    path.write_text(yaml.safe_dump(REGISTER), encoding="utf-8")
    monkeypatch.setattr(decisions, "REGISTER", path)
    return path


def _shipped() -> dict:
    return yaml.safe_load(SHIPPED_REGISTER.read_text(encoding="utf-8"))


def test_shipped_register_loads() -> None:
    assert SHIPPED_REGISTER.name == "decisions.yaml" and SHIPPED_REGISTER.parent.name == "config"
    reg = _shipped()
    assert {"architecture", "llm_roles", "risk", "evaluation"} <= set(reg)


def test_approved_returns_value(register: Path) -> None:
    assert decisions.get("a.approved_key") == [1, 2]


@pytest.mark.parametrize("key", ["a.pending_key", "a.confirm_key", "a.missing", "b.x", "a"])
def test_not_approved_raises(register: Path, key: str) -> None:
    with pytest.raises(decisions.DecisionPending):
        decisions.get(key)


def test_no_entry_is_both_approved_and_written_by_claude() -> None:
    """Only Nile approves: every approved entry carries by: nile."""
    def walk(node: object, path: str) -> None:
        if isinstance(node, dict) and "status" in node:
            if node["status"] == "approved":
                assert node.get("by") == "nile", path
            assert node["status"] in ("approved", "pending", "confirm", "retired"), path
            return
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{path}.{k}" if path else k)
    walk(_shipped(), "")


def test_no_live_code_reads_retired_keys() -> None:
    """Keys with status: retired (llm_risk.*) are read only under tc/agents/legacy."""
    import re
    src = SHIPPED_REGISTER.parents[1] / "src"
    hits = [str(f.relative_to(src)) for f in src.rglob("*.py")
            if "legacy" not in f.parts and re.search(r"llm_risk\.", f.read_text(encoding="utf-8"))]
    assert hits == []
