"""evaluation.v2_freeze and evaluation.partial_model_reporting (Nile 2026-12-10)."""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl
import pytest

from tc.analysis import freeze_v2
from tc.analysis.scoring import verdict


def _tree(root: Path) -> None:
    for rel in freeze_v2.FILES:
        p = root / rel
        if rel.startswith(("data/parquet/core_bars", )) and not rel.endswith(".parquet"):
            p.mkdir(parents=True, exist_ok=True)
            (p / "a.parquet").write_bytes(b"x")
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(rel, encoding="utf-8")


def test_freeze_check_refuses_missing_and_changed(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    _tree(tmp_path)
    monkeypatch.setattr(freeze_v2, "freeze_path", lambda root=tmp_path: tmp_path / "frozen.json")
    with pytest.raises(RuntimeError, match="no freeze file"):
        freeze_v2.check(tmp_path)
    (tmp_path / "frozen.json").write_text(json.dumps({"sha256": freeze_v2.hashes(tmp_path)}),
                                          encoding="utf-8")
    assert len(freeze_v2.check(tmp_path)) == 64
    (tmp_path / "src/tc/analysis/scoring.py").write_text("changed", encoding="utf-8")
    with pytest.raises(RuntimeError, match="scoring.py"):
        freeze_v2.check(tmp_path)


def test_every_frozen_input_exists_in_the_repo() -> None:
    missing = [rel for rel in freeze_v2.FILES
               if not (freeze_v2.ROOT / rel).exists() and rel != "reports/v2_nodes/prompts/prompt_tokens.csv"]
    assert not missing


def test_verdict_waits_for_the_primaries() -> None:
    p = pl.DataFrame({"feature": ["f"], "status": ["fail"], "p_chance": [0.1]})
    models = {"gpt-oss-120b": {"pass": p}, "llama-3.1-8b": {"pass": p}}
    v = verdict(models, ["llama-3.1-70b", "qwen2.5-72b"])
    assert v["status"] == "no verdict, primaries pending (missing: llama-3.1-70b, qwen2.5-72b)"
    assert v["primary"]["models"] == [] and v["robustness"]["tests"] == 2
    v = verdict({**models, "llama-3.1-70b": {"pass": p}, "qwen2.5-72b": {"pass": p}},
                ["llama-3.1-70b", "qwen2.5-72b"])
    assert v["status"] == "verdict from llama-3.1-70b, qwen2.5-72b"
