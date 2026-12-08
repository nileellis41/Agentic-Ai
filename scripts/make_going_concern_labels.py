"""Write reports/going_concern/labels_to_fill.csv: one row per going-concern match for Nile to
hand-label before seeing any classifier answer (llm_roles.event_classifier.going_concern_labels,
Nile 2026-12-08). Columns: match_id, accession, form, filing_date, company, header, excerpt,
label (empty: real | accounting_standard | counterparty). A match is one paragraph the
event_classifier would show (same phrase rule, header rule and excerpt as the node); no
classifier output is read or written here.

    uv run python scripts/make_going_concern_labels.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import polars as pl

import decisions
from tc.agents.llm_nodes import phrase_paragraphs

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "data" / "parquet" / "event_classifier" / "going_concern_filings.parquet"
OUT = ROOT / "reports" / "going_concern" / "labels_to_fill.csv"
LABELS = ("real", "accounting_standard", "counterparty")


def rows() -> list[dict[str, str]]:
    decisions.get("llm_roles.event_classifier.going_concern_labels")  # approved, or raises
    rule = decisions.get("llm_roles.event_classifier.going_concern_phrases")
    missing = str(decisions.get("llm_roles.event_classifier.missing_header_label"))
    sealed = int(decisions.get("evaluation.sealed_year"))
    out = []
    t = pl.read_parquet(TABLE).sort("acceptance_et")
    for r in t.iter_rows(named=True):
        if r["acceptance_et"].year == sealed:
            continue
        paras = phrase_paragraphs(r["text"] or "", rule)
        for k, (head, para) in enumerate(paras, 1):
            out.append({"match_id": f"{r['accession']}#{k}", "accession": r["accession"],
                        "form": r["form"], "filing_date": f"{r['acceptance_et']:%Y-%m-%d}",
                        "company": r["symbol"], "header": head or missing,
                        "excerpt": " ".join(para.split()), "label": ""})
    return out


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"{OUT.relative_to(ROOT)} exists: it may hold Nile's labels")
    data = rows()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)
    print(f"{len(data)} matches in {len({d['accession'] for d in data})} filings -> "
          f"{OUT.relative_to(ROOT)}; label each: {' | '.join(LABELS)}")


if __name__ == "__main__":
    main()
