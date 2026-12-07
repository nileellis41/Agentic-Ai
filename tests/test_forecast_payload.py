"""Point-in-time tests for the 8-K forecast payload (CLAUDE.md rule 1, rule 2, rule 6)."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from tc.forecast.config import load_forecast_config
from tc.forecast.cutoff import forecast_cutoff
from tc.forecast.payload import (
    UNAVAILABLE,
    Built,
    ForecastInputs,
    PointInTimeError,
    assert_point_in_time,
    build_forecast_payload,
    structured_text,
)

ROOT = Path(__file__).resolve().parents[1]
FC, MAIN, SECTORS = load_forecast_config(ROOT / "config" / "forecast_8k.yaml")
FC = FC.model_copy(update={"cutoff": FC.cutoff.model_copy(update={"lead_sessions": 5})})
HOLD = MAIN.holdout_year


def weekdays(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


SESSIONS = weekdays(date(2018, 1, 1), date(2018, 12, 31))
RELEASE = datetime(2018, 7, 26, 16, 5)          # Thursday, after the close
CUT = datetime(2018, 7, 19, 16, 0)              # 5 sessions before Thu Jul 26 = Thu Jul 19


def cut(release: datetime, sessions: list[date] = SESSIONS, unseal: bool = False):
    return forecast_cutoff(release, sessions, FC.cutoff, HOLD, unseal_holdout=unseal)


# ---- cutoff rule ---------------------------------------------------------------------------

def test_cutoff_is_close_n_sessions_before_release_day():
    assert cut(RELEASE).ts == CUT


def test_bmo_and_amc_on_same_day_share_the_cutoff():
    assert cut(datetime(2018, 7, 26, 7, 0)).ts == cut(RELEASE).ts


def test_weekend_release_counts_sessions_before_its_date():
    # Saturday Jul 28: sessions before are ... Jul 23-27; 5th back is Mon Jul 23
    assert cut(datetime(2018, 7, 28, 9, 0)).ts == datetime(2018, 7, 23, 16, 0)


def test_cutoff_always_before_release():
    for d in SESSIONS[10:]:
        for h in (6, 12, 17, 23):
            r = datetime.combine(d, datetime.min.time()) + timedelta(hours=h)
            c = cut(r)
            assert c.ts is not None and c.ts < r


def test_too_few_sessions_skips():
    assert cut(datetime(2018, 1, 3, 16, 5)).skip == "too_few_sessions"


def test_calendar_gap_skips():
    gapped = [d for d in SESSIONS if not date(2018, 7, 20) <= d <= date(2018, 7, 24)]
    assert cut(RELEASE, gapped).skip == "calendar_gap"


def test_holdout_release_refused_without_flag():
    sessions = weekdays(date(HOLD, 1, 1), date(HOLD, 3, 1))
    r = datetime(HOLD, 2, 5, 16, 5)
    assert cut(r, sessions).skip == "holdout"
    assert cut(r, sessions, unseal=True).ts is not None


def test_cutoff_in_holdout_year_refused():
    sessions = weekdays(date(HOLD, 12, 1), date(HOLD + 1, 1, 31))
    assert cut(datetime(HOLD + 1, 1, 6, 16, 5), sessions).skip == "holdout"


# ---- payload -------------------------------------------------------------------------------

def dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def inputs() -> ForecastInputs:
    releases = pl.DataFrame({
        "symbol": ["AAA"] * 4,
        "accession": ["r-old", "r-prev", "r-at-cut", "r-now"],
        "acceptance_et": [dt("2018-01-25 16:05"), dt("2018-04-26 16:05"),
                          CUT, RELEASE],
        "text": ["old release", "prev release guidance raised", "LEAK at cutoff", "LEAK now"],
    })
    stories = pl.DataFrame({
        "symbol": ["AAA"] * 4,
        "created_at_et": [dt("2018-07-18 10:00"), dt("2018-07-18 11:00"),
                          dt("2018-07-19 16:00"), dt("2018-07-10 09:00")],
        "updated_at_et": [dt("2018-07-18 10:00"), dt("2018-07-20 08:00"),
                          dt("2018-07-19 16:00"), dt("2018-07-10 09:00")],
        "headline": ["ok story", "LEAK updated later", "LEAK at cutoff", "older ok story"],
    })
    filings = pl.DataFrame({
        "symbol": ["AAA"] * 3,
        "form": ["8-K", "8-K", "4"],
        "acceptance_et": [dt("2018-06-01 17:00"), dt("2018-07-19 16:30"), dt("2018-07-02 18:00")],
        "items": ["5.02", "1.01", None],
    }, schema_overrides={"items": pl.String})
    q_ends = [date(2016, 3, 31) + timedelta(days=91 * i) for i in range(10)]
    facts = pl.DataFrame({
        "symbol": ["AAA"] * 11,
        "tag": ["Revenues"] * 10 + ["Revenues"],
        "unit": ["USD"] * 11,
        "start": [e - timedelta(days=90) for e in q_ends] + [date(2018, 4, 1)],
        "end": q_ends + [date(2018, 6, 30)],
        "val": [100.0 + i for i in range(10)] + [999.0],
        "form": ["10-Q"] * 11,
        "filed": [e + timedelta(days=30) for e in q_ends] + [date(2018, 7, 19)],  # last: cutoff day
        "accn": [f"a{i}" for i in range(11)],
    })
    days = weekdays(date(2018, 1, 1), date(2018, 8, 10))
    bars = pl.DataFrame({
        "symbol": ["AAA"] * len(days) + ["SPY"] * len(days),
        "date": days * 2,
        "close": [100.0 + i for i in range(len(days))]
                 + [200.0 + 0.5 * i for i in range(len(days))],
    })
    return ForecastInputs(releases, stories, filings, facts, bars)


def build(inp: ForecastInputs | None = None) -> Built:
    ev = {"symbol": "AAA", "accession": "r-now", "release_ts": RELEASE}
    return build_forecast_payload(ev, "Tech", CUT, inp or inputs(), FC, MAIN.financials, HOLD)


def test_nothing_at_or_after_cutoff_reaches_payload():
    b = build()
    assert "LEAK" not in str(b.payload)
    assert b.sources and all(ts < CUT for _, ts in b.sources)


def test_release_at_exact_cutoff_excluded_and_prior_ones_kept():
    texts = [r["text"] for r in build().payload["prior_releases"]]
    assert texts == ["prev release guidance raised", "old release"]


def test_story_updated_after_cutoff_excluded():
    h = build().payload["recent_headlines"]
    assert any("ok story" in x for x in h) and not any("LEAK" in x for x in h)


def test_fact_filed_on_cutoff_day_excluded():
    rev = build().payload["fundamentals"]["revenue"]
    assert 999.0 not in [q["value"] for q in rev]
    # quarter 9 (val 109) is filed Jul 28, after the cutoff; quarter 8 (filed May) is the latest
    assert rev[0]["value"] == 108.0


def test_cutoff_session_bar_excluded():
    b = build()
    bars = [ts for k, ts in b.sources if k == "bar"]
    assert max(bars).date() == date(2018, 7, 18)


def test_filing_after_cutoff_not_counted():
    notes = build().payload["sec_filings_notes"]
    assert "material agreement" not in notes and "director or officer change" in notes


def test_missing_data_is_unavailable_and_counted():
    empty = inputs()
    empty = ForecastInputs(empty.releases.clear(), empty.stories.clear(), empty.filings,
                           empty.facts.clear(), empty.bars)
    b = build(empty)
    p = b.payload
    assert p["recent_headlines"] == [UNAVAILABLE]
    assert p["fundamentals"]["revenue"] == UNAVAILABLE
    assert p["macro"] == p["consensus"] == UNAVAILABLE
    assert {"prior_releases", "headlines", "fundamentals_revenue"} <= set(b.missing)


def test_structured_fields_have_no_calendar_dates():
    s = structured_text(build().payload)
    assert not re.search(r"\b(19|20)\d{2}\b", s)
    assert not re.search(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b", s)


def test_assumption_flag_present():
    assert "actual EDGAR filing date" in build().payload["schedule"]["assumption"]


def test_guard_raises_on_late_source():
    b = Built(payload={}, sources=[("headline", CUT)])
    with pytest.raises(PointInTimeError):
        assert_point_in_time(b, CUT)
