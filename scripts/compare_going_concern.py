"""Compare event_classifier answers on going-concern filings with Nile's hand labels, per model
(llm_roles.event_classifier.going_concern_labels, Nile 2026-12-08: the one comparison the
case-study role allows). Run only after reports/going_concern/labels_to_fill.csv is filled.

    uv run python scripts/compare_going_concern.py reports/v2_nodes/runs/<run> [<run> ...]

Labels are per matching paragraph; the classifier answers once per filing. A filing whose
paragraphs all carry one label is compared under that label; a filing with mixed labels is
listed apart, not merged (no rule for merging was set). Writes
reports/going_concern/comparison.md and comparison.csv (model, label, answer, filings).
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import decisions

ROOT = Path(__file__).resolve().parents[1]
LABELS = ROOT / "reports" / "going_concern" / "labels_to_fill.csv"
OUT = ROOT / "reports" / "going_concern"
ALLOWED = ("real", "accounting_standard", "counterparty")


def filing_labels(path: Path | None = None) -> tuple[dict[str, str], dict[str, list[str]]]:
    """(accession -> label for single-label filings, accession -> labels for mixed ones)."""
    path = LABELS if path is None else path
    per: dict[str, list[str]] = {}
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            lab = r["label"].strip()
            if lab not in ALLOWED:
                raise SystemExit(f"{r['match_id']}: label {lab!r} is not one of {ALLOWED}; "
                                 "fill every row first")
            per.setdefault(r["accession"], []).append(lab)
    single = {a: ls[0] for a, ls in per.items() if len(set(ls)) == 1}
    mixed = {a: ls for a, ls in per.items() if len(set(ls)) > 1}
    return single, mixed


def answers(run: Path) -> tuple[str, dict[str, str]]:
    """(model, accession -> answer or why it has none) from a run's node records."""
    model = json.loads((run / "manifest.json").read_text(encoding="utf-8"))["model"]
    out = {}
    for line in (run / "node_records.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        if r["node"] != "event_classifier" or not r.get("event_id"):
            continue
        if r["ran"] and r["valid"]:
            out[r["event_id"]] = r["answer"]["answer"]
        else:
            out[r["event_id"]] = "invalid" if r["ran"] else f"skipped: {r['skip_reason']}"
    return model, out


def compare(runs: list[Path]) -> list[dict]:
    decisions.get("llm_roles.event_classifier.going_concern_labels")  # approved, or raises
    single, mixed = filing_labels()
    rows = []
    for run in runs:
        model, ans = answers(run)
        c = Counter((lab, ans.get(acc, "not in run")) for acc, lab in single.items())
        rows += [{"model": model, "label": lab, "answer": a, "filings": n}
                 for (lab, a), n in sorted(c.items())]
        rows += [{"model": model, "label": "mixed: " + "/".join(sorted(set(mixed[acc]))),
                  "answer": ans.get(acc, "not in run"), "filings": 1} for acc in sorted(mixed)]
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="+", type=Path)
    rows = compare(p.parse_args().runs)
    with (OUT / "comparison.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["model", "label", "answer", "filings"])
        w.writeheader()
        w.writerows(rows)
    lines = ["# Going-concern matches: classifier answer vs Nile's label", "",
             "| model | label | answer | filings |", "|---|---|---|---|"]
    lines += [f"| {r['model']} | {r['label']} | {r['answer']} | {r['filings']} |" for r in rows]
    (OUT / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
