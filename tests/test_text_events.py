"""Events for the text_features node from the filing table, and the TF-IDF control's arithmetic
(nothing scored)."""

from __future__ import annotations

from datetime import date, datetime

import polars as pl
import pytest

import decisions
from tc.agents.text_events import CLOSE, OPEN, decision_ts, text_events
from tc.analysis.text_similarity import (
    cosine_change,
    fit_control,
    load_control,
    save_control,
    similarity_table,
)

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


def test_events_need_the_decision_time_key(register) -> None:  # noqa: ANN001
    register.make_pending("llm_roles.text_features.decision_time")
    with pytest.raises(decisions.DecisionPending, match="decision_time"):
        text_events(_table(), [date(2024, 5, 1)])


def test_events_carry_the_filing_and_its_comparable(register) -> None:  # noqa: ANN001
    ev = text_events(_table(), [date(2023, 5, 1), date(2024, 5, 1), date(2024, 5, 2)])
    e = {x["event_id"]: x for x in ev}["a2"]  # accepted 08:00: the open that day (approved)
    assert e["decision_ts"] == datetime(2024, 5, 1, 9, 30)
    assert [d.doc_id for d in e["docs"]] == ["a2", "a1"] and e["docs"][0].prior_doc_id == "a1"


def _fit_table() -> pl.DataFrame:
    rows = []
    for y, txt in ((2017, "Sales rose. Costs fell."), (2018, "Sales rose. Costs rose sharply."),
                   (2024, "Sales fell. A new plant opened.")):
        rows.append({"accession": f"a{y}", "symbol": "ACME", "form": "10-Q",
                     "filing_date": date(y, 5, 1), "acceptance_et": datetime(y, 5, 1, 8),
                     "in_scope": True, "prior_accession": None if y == 2017 else f"a{y - 1}",
                     "pair_gap": None if y == 2017 else "1y", "risk_factors": "Not for 10-Qs.",
                     "mdna": txt})
    rows[2]["prior_accession"] = "a2018"
    return pl.DataFrame(rows)


def test_control_frozen_on_2016_2019_and_shown_sections(tmp_path) -> None:  # noqa: ANN001
    t = _fit_table()
    vecs = fit_control(t.with_columns(pl.lit("10-K").alias("form")).vstack(t))
    assert "plant" not in vecs["mdna"].vocabulary_  # 2024 text is outside the fit years
    save_control(vecs, tmp_path)
    back = load_control(tmp_path)
    assert back["mdna"].vocabulary_ == vecs["mdna"].vocabulary_
    sim = similarity_table(t, back)
    assert sim["accession"].to_list() == ["a2018", "a2024"]
    assert sim["sim_change_risk_factors"].is_null().all()  # Item 1A: 10-K only
    assert 0 < sim["sim_change_mdna"][0] < 1
    assert cosine_change("Sales rose.", "Sales rose.", back["mdna"]) == pytest.approx(0.0)


def test_control_needs_its_fit_rule(register) -> None:  # noqa: ANN001
    register.make_pending("llm_roles.text_features.control_tfidf_fit")
    with pytest.raises(decisions.DecisionPending, match="control_tfidf_fit"):
        fit_control(_fit_table())
