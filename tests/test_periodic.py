"""10-K / 10-Q table for text_features: prior-year pairing from the filer's own sequence and raw
section extraction (synthetic filings; no network)."""

from __future__ import annotations

from datetime import date, datetime

from tc.data.periodic import (
    IRREGULAR,
    NO_PRIOR,
    PAIRED,
    SECTIONS,
    extract_section,
    pair_prior,
    report_dates,
    sections_for,
)


def _row(acc: str, form: str, rep: date, filed: date) -> dict:
    return {"accession": acc, "form": form, "report_date": rep, "filing_date": filed,
            "acceptance_et": datetime(filed.year, filed.month, filed.day, 16)}


def _year(y: int, tag: str = "") -> list[dict]:
    return [_row(f"q1-{y}{tag}", "10-Q", date(y, 3, 31), date(y, 5, 1)),
            _row(f"q2-{y}{tag}", "10-Q", date(y, 6, 30), date(y, 8, 1)),
            _row(f"q3-{y}{tag}", "10-Q", date(y, 9, 30), date(y, 11, 1)),
            _row(f"k-{y}{tag}", "10-K", date(y, 12, 31), date(y + 1, 2, 15))]


def test_pairs_same_form_same_quarter_one_year_back() -> None:
    rows = _year(2014) + _year(2015) + _year(2016)
    out = {r["accession"]: r for r in pair_prior(rows, sealed=2025)}
    assert out["q2-2016"]["prior_accession"] == "q2-2015"
    assert out["q2-2016"]["pair_status"] == PAIRED
    assert out["k-2016"]["prior_accession"] == "k-2015"
    assert out["q1-2014"]["pair_status"] == NO_PRIOR


def test_incomplete_prior_year_is_not_paired() -> None:
    prior = [r for r in _year(2015) if r["accession"] != "q2-2015"]  # a missing 10-Q
    rows = _year(2014) + prior + _year(2016)
    out = {r["accession"]: r for r in pair_prior(rows, sealed=2025)}
    assert out["q3-2016"]["pair_status"] == IRREGULAR and out["q3-2016"]["prior_accession"] is None


def test_after_sealed_year_pairs_with_the_2024_filing_2y_gap() -> None:
    rows = _year(2022) + _year(2023) + [
        _row("k-2025", "10-K", date(2025, 12, 31), date(2026, 2, 15)),
        _row("q1-2026", "10-Q", date(2026, 3, 31), date(2026, 5, 1)),
        _row("q2-2026", "10-Q", date(2026, 6, 30), date(2026, 8, 1))]
    out = {r["accession"]: r for r in pair_prior(rows, sealed=2025)}
    assert out["k-2025"]["prior_accession"] == "k-2023" and out["k-2025"]["pair_gap"] == "2y"
    assert out["q2-2026"]["pair_status"] == NO_PRIOR  # no 10-Q filed in 2024 here
    assert out["q2-2023"]["pair_gap"] == "1y"


def test_after_sealed_year_quarters_count_back_before_the_first_10k() -> None:
    """A September fiscal year: 10-Qs in Jan/Apr/Jul 2026 are Q1-Q3 of the year the Oct 10-K
    closes; each pairs with the same quarter filed in 2024."""
    def fy(y: int) -> list[dict]:
        return [_row(f"q1-{y}", "10-Q", date(y - 1, 12, 31), date(y, 1, 30)),
                _row(f"q2-{y}", "10-Q", date(y, 3, 31), date(y, 4, 30)),
                _row(f"q3-{y}", "10-Q", date(y, 6, 30), date(y, 7, 30)),
                _row(f"k-{y}", "10-K", date(y, 9, 30), date(y, 10, 30))]
    rows = fy(2023) + fy(2024) + fy(2026)
    out = {r["accession"]: r for r in pair_prior(rows, sealed=2025)}
    for q in ("q1", "q2", "q3", "k"):
        assert out[f"{q}-2026"]["prior_accession"] == f"{q}-2024"
        assert out[f"{q}-2026"]["pair_gap"] == "2y" and out[f"{q}-2026"]["pair_status"] == PAIRED


def test_report_dates_block() -> None:
    assert report_dates({"accessionNumber": ["a", "b"], "reportDate": ["2024-03-31", ""]}) == {
        "a": "2024-03-31", "b": ""}


TEN_K = """Table of contents
Item 1A. Risk Factors 12
Item 1B. Unresolved Staff Comments 20
Item 7. Management's Discussion and Analysis 30
Item 7A. Quantitative Disclosures 40

| ITEM 1A. | RISK FACTORS |
Our business faces competition. Supply may be disrupted.
ITEM 1B. UNRESOLVED STAFF COMMENTS
None.
Items 7 and 7A. Management's Discussion and Analysis of Financial Condition
Revenue grew 5%. Margins fell.
Item 8. Financial Statements
"""


def test_extract_takes_the_longest_span_not_the_table_of_contents() -> None:
    rf, st = extract_section(TEN_K, sections_for("10-K")[0])
    assert st == "ok" and "Supply may be disrupted" in rf and "Risk Factors 12" not in rf
    md, st = extract_section(TEN_K, sections_for("10-K")[1])
    assert st == "ok" and "Margins fell" in md


def test_extract_failures_are_counted() -> None:
    assert extract_section("no items here", SECTIONS[0]) == (None, "no_heading")
    assert extract_section("Item 1A. Risk Factors\ntext without an end", SECTIONS[0]) == (
        None, "no_end")


def test_ten_q_mdna_is_part_one_item_two() -> None:
    q = ("Item 2. Management's Discussion and Analysis\nSales rose.\nItem 3. Quantitative\n"
         "Part II\nItem 1A. Risk Factors\nNo material changes.\nItem 2. Unregistered Sales\n")
    md, st = extract_section(q, sections_for("10-Q")[1])
    assert st == "ok" and md.startswith("Item 2. Management") and "Sales rose" in md
    rf, st = extract_section(q, sections_for("10-Q")[0])
    assert st == "ok" and "No material changes" in rf
