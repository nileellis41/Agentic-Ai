"""Events for the text_features node from the filing table, and the TF-IDF control's arithmetic
(nothing scored)."""

from __future__ import annotations

from datetime import date, datetime

import polars as pl
import pytest

import decisions
from tc.agents.text_events import CLOSE, OPEN, decision_ts, text_events
from tc.analysis.text_similarity import cosine_change, similarity_table

DAYS = [date(2024, 12, 30), date(2024, 12, 31), date(2026, 1, 2), date(2026, 1, 5)]


def test_decision_time_is_after_release_and_never_in_the_sealed_year() -> None:
    assert decision_ts(datetime(2024, 12, 30, 17), DAYS, CLOSE, 2025) == datetime(2024, 12, 31, 16)
    assert decision_ts(datetime(2024, 12, 30, 15), DAYS, CLOSE, 2025) == datetime(2024, 12, 30, 16)
    opened = decision_ts(datetime(2024, 12, 30, 15), DAYS, OPEN, 2025)
    assert opened == datetime(2024, 12, 31, 9, 30)
    assert decision_ts(datetime(2024, 12, 31, 17), DAYS, CLOSE, 2025) is None  # would be 2025
    assert decision_ts(datetime(2026, 1, 5, 17), DAYS, CLOSE, 2025) is None  # past the calendar


def _table() -> pl.DataFrame:
    return pl.DataFrame([
        {"accession": "a1", "symbol": "ACME", "form": "10-Q", "filing_date": date(2023, 5, 1),
         "acceptance_et": datetime(2023, 5, 1, 8), "in_scope": True, "prior_accession": None,
         "pair_gap": None, "risk_factors": None, "mdna": "Sales rose. Costs fell."},
        {"accession": "a2", "symbol": "ACME", "form": "10-Q", "filing_date": date(2024, 5, 1),
         "acceptance_et": datetime(2024, 5, 1, 8), "in_scope": True, "prior_accession": "a1",
         "pair_gap": "1y", "risk_factors": None, "mdna": "Sales rose. Costs rose sharply."},
    ])


def test_events_need_the_decision_time_key() -> None:
    with pytest.raises(decisions.DecisionPending, match="decision_time"):
        text_events(_table(), [date(2024, 5, 1)])


def test_events_carry_the_filing_and_its_comparable(register) -> None:  # noqa: ANN001
    register.set({"llm_roles.text_features.decision_time": "first market close after acceptance"})
    ev = text_events(_table(), [date(2023, 5, 1), date(2024, 5, 1)])
    e = {x["event_id"]: x for x in ev}["a2"]
    assert e["decision_ts"] == datetime(2024, 5, 1, 16)
    assert [d.doc_id for d in e["docs"]] == ["a2", "a1"] and e["docs"][0].prior_doc_id == "a1"


def test_cosine_change() -> None:
    assert cosine_change("same words here", "same words here") == pytest.approx(0.0)
    assert cosine_change("alpha beta", "gamma delta") == pytest.approx(1.0)


def test_control_needs_its_fit_key(register) -> None:  # noqa: ANN001
    with pytest.raises(decisions.DecisionPending, match="control_tfidf_fit"):
        similarity_table(_table())
    register.set({"llm_roles.text_features.control_tfidf_fit":
                  "each pair alone (the two sections)"})
    t = similarity_table(_table())
    assert t["accession"].to_list() == ["a2"] and t["sim_change_risk_factors"][0] is None
    assert 0 < t["sim_change_mdna"][0] < 1
