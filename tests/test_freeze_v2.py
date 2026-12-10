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


def test_partial_run_is_loaded_and_labelled(tmp_path: Path) -> None:
    from tc.analysis.scoring import load_run
    (tmp_path / "manifest.json").write_text(json.dumps({"model": "m", "events": 3}))
    rec = {"node": "text_features", "event_id": "a", "ran": True, "valid": True,
           "valid_strict": False, "finish_reason": "stop", "output_tokens": 5}
    (tmp_path / "node_records.jsonl").write_text(
        json.dumps(rec) + "\n" + json.dumps({**rec, "event_id": "b", "valid": False,
                                             "invalid_reason": "not_json"}) + "\n{\"node\": \"te")
    run = load_run(tmp_path)  # no run_summary.json, last line cut mid-write
    assert run.summary["partial"] == {"events_recorded": 2, "events_planned": 3,
                                      "has_run_summary": False}
    n = run.summary["nodes"]["text_features"]
    assert (n["ran"], n["valid"], n["valid_strict"], n["invalid_reasons"]) == \
        (2, 1, 0, {"not_json": 1})
    # a crashed job's summary claiming every event is replaced by the records' counts
    (tmp_path / "run_summary.json").write_text(json.dumps({"events_run": 3, "nodes": {}}))
    assert load_run(tmp_path).summary["nodes"]["text_features"]["ran"] == 2
