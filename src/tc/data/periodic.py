"""10-K / 10-Q filings for the text_features node: point-in-time table, prior-year pairs and raw
sections (mechanical only; no change or diff is computed here, that needs change_method).

Prior-year comparable, from the filer's own filing sequence (no date tolerance): a company's
10-K and 10-Q filings, ordered by period of report, are split into fiscal years, each closed by
its 10-K. A 10-Q's quarter is its position among the 10-Qs of its fiscal year (1, 2, 3); a 10-K
is quarter 4. The comparable is the same form, same quarter, one fiscal year earlier, used only
when that earlier fiscal year is complete (three 10-Qs and one 10-K). Anything else is counted
with a status, never filled. Filings in the sealed year are removed before pairing; a filing
after it is paired with the same-form same-quarter filing filed the year before the sealed year
(pair_gap = 2y; register llm_roles.text_features.prior_pair_rule).

Sections, from the primary document as plain text: Item 1A (Risk Factors; 10-K, or 10-Q Part II)
and MD&A (10-K Item 7, or "Items 7 and 7A"; 10-Q Part I Item 2). A section starts at a line-start
"Item <n>" heading (also inside a table cell) with its title and ends at the next line-start
item heading named below. Among several heading matches (e.g. a table of contents), the longest
span is kept. No match: status, no text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

PERIODIC_FORMS = ("10-K", "10-Q")

# Pair statuses
PAIRED = "paired"
NO_PRIOR = "no_prior_filing"
IRREGULAR = "irregular_fiscal_sequence"
NO_REPORT_DATE = "no_report_date"


@dataclass(frozen=True)
class Section:
    name: str
    forms: tuple[str, ...]
    start: re.Pattern[str]
    end: re.Pattern[str]


_SEP = r"[\s\.\:\-–—|]*"
_I = r"(?im)^[ \t|]*items?[ \t]*"  # "Item", "ITEMS", or a table cell "| ITEM 1A. | ..."

SECTIONS = (
    Section("risk_factors", ("10-K", "10-Q"),
            re.compile(_I + r"1a" + _SEP + r"risk[ \t]+factors"),
            re.compile(_I + r"(?:1b|1c|2|3|4|5|6)\b")),
    Section("mdna", ("10-K",),
            re.compile(_I + r"7(?:[ \t]*and[ \t]*7a)?" + _SEP + r"management"),
            re.compile(_I + r"(?:7a|8)\b")),
    Section("mdna", ("10-Q",),
            re.compile(_I + r"2" + _SEP + r"management"),
            re.compile(_I + r"(?:3|4)\b")),
)


def extract_section(text: str, sec: Section) -> tuple[str | None, str]:
    """(text, status). status: ok | no_heading | no_end."""
    best: tuple[int, int] | None = None
    starts = list(sec.start.finditer(text))
    if not starts:
        return None, "no_heading"
    for m in starts:
        e = sec.end.search(text, m.end())
        if e is None:
            continue
        if best is None or e.start() - m.start() > best[1] - best[0]:
            best = (m.start(), e.start())
    if best is None:
        return None, "no_end"
    return text[best[0]:best[1]].strip(), "ok"


def sections_for(form: str) -> list[Section]:
    return [s for s in SECTIONS if form in s.forms]


def report_dates(block: dict[str, list[Any]]) -> dict[str, str]:
    """accession -> reportDate ('' kept as missing) from one submissions JSON block."""
    acc = block["accessionNumber"]
    rep = block.get("reportDate") or [""] * len(acc)
    return {a: r for a, r in zip(acc, rep, strict=True)}


def assign_fiscal(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One company's 10-K/10-Q rows (report_date set) -> each with fy (sequence number) and q."""
    out, fy, nq = [], 0, 0
    for r in sorted(rows, key=lambda r: (r["report_date"], r["acceptance_et"])):
        if r["form"] == "10-K":
            out.append({**r, "fy": fy, "q": 4})
            fy, nq = fy + 1, 0
        else:
            nq += 1
            out.append({**r, "fy": fy, "q": nq})
    return out


def _post_quarters(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fiscal quarter of filings after the sealed year, from their own order: 10-Qs after a 10-K
    count forward (1, 2, 3); 10-Qs before the first 10-K are the last quarters of the fiscal year
    that 10-K closes and count backward (..., 2, 3). A 10-K is quarter 4."""
    rows = sorted(rows, key=lambda r: (r["filing_date"], r["acceptance_et"]))
    ks = [i for i, r in enumerate(rows) if r["form"] == "10-K"]
    first_k = ks[0] if ks else len(rows)
    out, nq = [], 0
    for i, r in enumerate(rows):
        if r["form"] == "10-K":
            q, nq = 4, 0
        elif i < first_k:
            q = 3 - sum(1 for x in rows[i + 1:first_k] if x["form"] == "10-Q")
        else:
            nq += 1
            q = nq
        out.append({**r, "q": q})
    return out


def pair_prior(rows: list[dict[str, Any]], sealed: int) -> list[dict[str, Any]]:
    """One company's 10-K/10-Q rows, sealed-year filings already removed. Adds prior_accession,
    pair_gap and pair_status (register llm_roles.text_features.prior_pair_rule =
    prior_year_else_2024): the prior-year comparable; for a filing after the sealed year, whose
    prior-year comparable was filed in the sealed year, the same-form same-quarter filing filed
    in the year before the sealed year, flagged pair_gap = 2y."""
    pre = [r for r in rows if r["filing_date"].year < sealed and r["report_date"] is not None]
    post = [r for r in rows if r["filing_date"].year > sealed]
    out = []
    fis = assign_fiscal(pre)
    by_fy: dict[int, list[dict[str, Any]]] = {}
    for r in fis:
        by_fy.setdefault(r["fy"], []).append(r)

    def complete(fy: int) -> bool:
        g = by_fy.get(fy, [])
        return (sum(x["form"] == "10-Q" for x in g) == 3
                and sum(x["form"] == "10-K" for x in g) == 1)

    for r in fis:
        prior = [x for x in by_fy.get(r["fy"] - 1, [])
                 if x["form"] == r["form"] and x["q"] == r["q"]]
        if r["fy"] - 1 not in by_fy:
            st, acc = NO_PRIOR, None
        elif (r["form"] == "10-Q" and r["q"] > 3) or not complete(r["fy"] - 1) \
                or len(prior) != 1:
            st, acc = IRREGULAR, None
        else:
            st, acc = PAIRED, prior[0]["accession"]
        out.append({**r, "prior_accession": acc, "pair_gap": "1y" if acc else None,
                    "pair_status": st})
    for r in rows:
        if r["filing_date"].year < sealed and r["report_date"] is None:
            out.append({**r, "fy": None, "q": None, "prior_accession": None, "pair_gap": None,
                        "pair_status": NO_REPORT_DATE})
    before = [x for x in fis if x["filing_date"].year == sealed - 1]
    for r in _post_quarters(post):
        if r["form"] == "10-Q" and not 1 <= r["q"] <= 3:
            out.append({**r, "fy": None, "prior_accession": None, "pair_gap": None,
                        "pair_status": IRREGULAR})
            continue
        comp = [x for x in before if x["form"] == r["form"] and x["q"] == r["q"]]
        if len(comp) == 1:
            out.append({**r, "fy": None, "prior_accession": comp[0]["accession"],
                        "pair_gap": "2y", "pair_status": PAIRED})
        else:
            out.append({**r, "fy": None, "prior_accession": None, "pair_gap": None,
                        "pair_status": NO_PRIOR if not comp else IRREGULAR})
    return out


def parse_report_date(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None
