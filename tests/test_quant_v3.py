"""Quant v3 additions: gross-margin trend, beat/miss cases, analyst rating revisions."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import polars as pl
import pytest

from tc.backtest.quant_v2 import COLUMNS, add_beat_miss
from tc.config import Config
from tc.data.xbrl import FACT_SCHEMA
from tc.features.analyst import rating_revisions
from tc.features.financials import Pairs, _gross_margin_trend, known_facts, last_quarters

FORMS = ["10-Q", "10-K"]


def _q(tag: str, end: date, val: float) -> dict:
    return {"symbol": "ACME", "cik": 1, "taxonomy": "us-gaap", "tag": tag, "unit": "USD",
            "start": end - timedelta(days=90), "end": end, "val": val, "form": "10-Q",
            "filed": end + timedelta(days=30), "accn": f"{tag}{end}"}


QUARTER_ENDS = [date(2022, 3, 31), date(2022, 6, 30), date(2022, 9, 30), date(2022, 12, 31),
                date(2023, 3, 31), date(2023, 6, 30), date(2023, 9, 30), date(2023, 12, 31)]


def _facts(gp_tag: str | None = "GrossProfit", gaps: bool = False) -> pl.DataFrame:
    rows = []
    for i, end in enumerate(QUARTER_ENDS):
        if gaps and i == 3:
            continue
        rows.append(_q("Revenues", end, 100.0))
        margin = 0.40 if i < 4 else 0.45  # older 4 quarters 40%, newest 4 quarters 45%
        if gp_tag == "GrossProfit":
            rows.append(_q("GrossProfit", end, 100.0 * margin))
        elif gp_tag == "CostOfRevenue":
            rows.append(_q("CostOfRevenue", end, 100.0 * (1 - margin)))
    return pl.DataFrame(rows, schema=FACT_SCHEMA)


def _trend(cfg: Config, facts: pl.DataFrame) -> float | None:
    known = known_facts(facts, date(2024, 6, 1), FORMS)
    return _gross_margin_trend(Pairs(known, QUARTER_ENDS[-1], cfg.financials))


def test_gross_margin_trend_from_tagged_gross_profit(cfg: Config) -> None:
    assert _trend(cfg, _facts("GrossProfit")) == pytest.approx(0.05)


def test_gross_margin_trend_from_cost_of_revenue(cfg: Config) -> None:
    assert _trend(cfg, _facts("CostOfRevenue")) == pytest.approx(0.05)


def test_gross_margin_trend_needs_eight_contiguous_quarters(cfg: Config) -> None:
    assert _trend(cfg, _facts("GrossProfit", gaps=True)) is None
    assert _trend(cfg, _facts(None)) is None
    series = {d: 1.0 for d in QUARTER_ENDS}
    assert last_quarters(series, QUARTER_ENDS[-1], 8, cfg.financials) == QUARTER_ENDS[::-1]


def test_v3_adds_gross_margin_to_revenue_industries_only(cfg: Config) -> None:
    fin = cfg.financials
    retail, bank = fin.industry_for(5331), fin.industry_for(6021)
    assert retail is not None and bank is not None
    assert "gross_margin_trend" in fin.kpis_for(retail, "v3")
    assert "gross_margin_trend" not in fin.kpis_for(retail, "v2")
    assert "gross_margin_trend" not in fin.kpis_for(bank, "v3")


def test_beat_miss_cases_and_in_line_counts_as_miss() -> None:
    df = pl.DataFrame({
        "eps_actual": [1.1, 1.1, 0.9, 1.0, None],
        "eps_estimated": [1.0, 1.0, 1.0, 1.0, 1.0],
        "revenue_actual": [11.0, 9.0, 11.0, 10.0, 11.0],
        "revenue_estimated": [10.0, 10.0, 10.0, 10.0, 10.0],
    })
    out = add_beat_miss(df).select(
        "bm_eps_beat_rev_miss", "bm_eps_miss_rev_beat", "bm_double_miss").rows()
    assert out == [(0.0, 0.0, 0.0),  # double beat: the base case
                   (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                   (0.0, 0.0, 1.0),  # exactly in line on both: a double miss
                   (None, None, None)]


def test_v3_columns_extend_v2() -> None:
    assert COLUMNS["v3"][: len(COLUMNS["v2"])] == COLUMNS["v2"]
    assert "ana_net_rev" in COLUMNS["v3"] and "ana_net_rev" not in COLUMNS["v2"]


def test_rating_revisions_are_point_in_time() -> None:
    release = datetime(2024, 7, 25, 16, 5)
    grades = pl.DataFrame({
        "symbol": ["ACME"] * 5,
        "date": [date(2024, 7, 25),  # release day: excluded, may react to the release
                 date(2024, 7, 24), date(2024, 6, 1), date(2024, 5, 1),
                 date(2024, 4, 1)],  # outside the 90-day window
        "action": ["downgrade", "upgrade", "upgrade", "maintain", "downgrade"],
    })
    events = pl.DataFrame({"symbol": ["ACME", "NONE"], "accession": ["a", "b"],
                           "release_ts": [release, release]})
    out = rating_revisions(events, grades, window_days=90)
    a = out.row(0, named=True)
    assert (a["ana_actions"], a["ana_up"], a["ana_down"]) == (3, 2, 0)
    assert a["ana_net_rev"] == pytest.approx(2 / 3)
    assert out.row(1, named=True)["ana_net_rev"] is None  # no grades data: null, not zero


def test_no_actions_in_window_is_a_true_zero() -> None:
    grades = pl.DataFrame({"symbol": ["ACME"], "date": [date(2020, 1, 1)],
                           "action": ["upgrade"]})
    events = pl.DataFrame({"symbol": ["ACME"], "accession": ["a"],
                           "release_ts": [datetime(2024, 7, 25, 16, 5)]})
    row = rating_revisions(events, grades, 90).row(0, named=True)
    assert row["ana_actions"] == 0 and row["ana_net_rev"] == 0.0
