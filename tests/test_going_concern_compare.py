"""Going-concern labels vs classifier answers (synthetic labels and runs only)."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

from tests.conftest import ROOT


def _load(name: str):  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_labels_sheet_holds_no_classifier_output() -> None:
    with (ROOT / "reports" / "going_concern" / "labels_to_fill.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert list(rows[0]) == ["match_id", "accession", "form", "filing_date", "company", "header",
                             "excerpt", "label"]
    assert len({r["accession"] for r in rows}) == 37 and all(r["label"] == "" for r in rows)


def test_compare_counts_per_model_and_keeps_mixed_filings_apart(tmp_path: Path) -> None:
    m = _load("compare_going_concern")
    labels = tmp_path / "labels.csv"
    with labels.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["match_id", "accession", "label"])
        w.writerows([["a#1", "a", "real"], ["b#1", "b", "accounting_standard"],
                     ["c#1", "c", "real"], ["c#2", "c", "counterparty"]])
    run = tmp_path / "run"
    run.mkdir()
    (run / "manifest.json").write_text(json.dumps({"model": "qwen2.5-72b"}))
    recs = [{"node": "event_classifier", "event_id": "a", "ran": True, "valid": True,
             "answer": {"answer": "severe"}},
            {"node": "event_classifier", "event_id": "b", "ran": True, "valid": False},
            {"node": "event_classifier", "event_id": "c", "ran": True, "valid": True,
             "answer": {"answer": "benign"}}]
    (run / "node_records.jsonl").write_text("\n".join(json.dumps(r) for r in recs))
    m.LABELS = labels
    rows = m.compare([run])
    assert {(r["label"], r["answer"]) for r in rows} == {
        ("real", "severe"), ("accounting_standard", "invalid"), ("mixed: counterparty/real",
                                                                 "benign")}
