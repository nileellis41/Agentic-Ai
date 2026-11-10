"""Sanity check: every number in the deck, its notes, script.md and the report must be either a
value from figures_data.load() (which reads outputs/*.csv) or a listed design constant.

Writes outputs/number_check.csv and exits non-zero if any number is unexplained.

    python reports/agentic/check_numbers.py
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

from docx import Document
from pptx import Presentation

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from figures_data import load  # noqa: E402

# Design constants: not results. Each has a source; none is a measured figure.
CONSTANTS = {
    "0.5": "chance level for AUC; constant forecast for Brier",
    "0.500": "AUC and balanced accuracy of a constant forecast",
    "0.25": "Brier score of a constant 0.5 forecast (glossary)",
    "1": "score range -1 to 1; section numbering",
    "-1": "score range lower bound (src/tc/agents/messages.py)",
    "0": "temperature; zero counts",
    "95": "confidence level of intervals",
    "2,000": "bootstrap resamples (config auditor.bootstrap_resamples)",
    "20261030": "bootstrap seed (config auditor.seed)",
    "12,000": "max document characters (config analyst.max_document_chars)",
    "6,000": "tool result characters (config agentic_analyst.tool_max_chars)",
    "60": "tool result rows (config agentic_analyst.tool_max_rows)",
    "60,000": "input tokens per event (config agentic_analyst.max_input_tokens_per_event)",
    "80": "rationale word limit (system prompt)",
    "10": "schema-failure breaker 10% (config control.schema_failure_threshold)",
    "20": "schema breaker minimum events (config control.schema_failure_min_events)",
    "5": "costs 5 bp (config costs_bp.large_cap); tool-call cap; Nov 5",
    "1,024": "pilot max output tokens (config comment)",
    "2,048": "live max output tokens (config)",
    "2.02": "EDGAR 8-K item number",
    "99.1": "press release exhibit type",
    "8": "8-K form name",
    "4.6": "model version in its name",
    "4.7": "model version named in the temperature note",
}
DATES = re.compile(r"^(19|20)\d{2}$")  # years
WORDS_BEFORE_DATE = (
    "Nov", "Dec", "Aug", "Jan", "Oct", "November", "December", "October", "January",
)
LABELS_BEFORE = ("Phase", "boxes", "and", "Slide", "About")
NUM = re.compile(r"(?<![A-Za-z_\d.])[-$]?\d+(?:,\d{3})*(?:\.\d+)?%?")


def texts() -> list[tuple[str, str]]:
    out = []
    prs = Presentation(str(HERE / "Agentic_AI_Presentation.pptx"))
    for i, s in enumerate(prs.slides, 1):
        for sh in s.shapes:
            if sh.has_text_frame:
                out.append((f"slide {i}", sh.text_frame.text))
            if sh.has_table:
                for row in sh.table.rows:
                    for c in row.cells:
                        out.append((f"slide {i} table", c.text))
        out.append((f"slide {i} notes", s.notes_slide.notes_text_frame.text))
    out.append(("script.md", (HERE / "script.md").read_text(encoding="utf-8")))
    d = Document(str(HERE / "Agentic_AI_Contamination_Report.docx"))
    for p in d.paragraphs:
        out.append(("report", p.text))
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                out.append(("report table", c.text))
    return out


def main() -> None:
    n = load()
    values = set()
    for v in n.values():
        for tok in NUM.findall(v):
            values.add(tok.lstrip("$").rstrip("%").replace("-", "", 1) if tok else tok)
    rows, bad = [], 0
    for where, text in texts():
        # model ids, file names, hashes, URLs and code identifiers are not figures
        clean = re.sub(r"https?://\S+|[\w./-]+\.(py|md|csv|jsonl|yaml|docx|pptx|png)|"
                       r"claude-sonnet-4-6|alias-api-\S+|\b[HQ]\d\b|Ex-99\.1|8-K|"
                       r"\b\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?\b|\b\d{1,2}:\d{2}\b",
                       " ", text)
        for m in NUM.finditer(clean):
            tok = m.group()
            core = tok.lstrip("-$").rstrip("%")
            before = clean[max(0, m.start() - 12):m.start()]
            if DATES.match(core) or any(before.rstrip().endswith(w) for w in WORDS_BEFORE_DATE):
                status = "date"
            elif core in values or core.rstrip("0").rstrip(".") in values:
                status = "csv"
            elif core in CONSTANTS or tok in CONSTANTS:
                status = "constant"
            elif any(before.rstrip().endswith(w) for w in LABELS_BEFORE) and "." not in core:
                status = "label or count"
            elif m.start() == len(clean) - len(clean.lstrip()) and re.fullmatch(
                r"\d{1,2}(\.\d)?", core
            ):
                status = "numbering"
            else:
                status = "UNEXPLAINED"
                bad += 1
            rows.append({"where": where, "token": tok, "status": status,
                         "context": clean[max(0, m.start() - 40):m.end() + 20].replace("\n", " ")})
    with (HERE / "outputs" / "number_check.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["where", "token", "status", "context"])
        w.writeheader()
        w.writerows(rows)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(counts)
    for r in rows:
        if r["status"] == "UNEXPLAINED":
            print(f"  {r['where']}: {r['token']!r} in ...{r['context']}...")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
