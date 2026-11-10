from datetime import date, datetime, timedelta

import polars as pl

from tc.checks.data_checks import (
    TradingCalendar,
    check_bars,
    check_consensus,
    check_constituents,
    check_transcripts,
    event_days,
    match_event,
)
from tc.config import Config


def weekdays(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


CAL = TradingCalendar(weekdays(date(2019, 1, 1), 60))


def events(rows: list[tuple[str, date, float | None]]) -> pl.DataFrame:
    return pl.DataFrame(
        {"symbol": [r[0] for r in rows], "date": [r[1] for r in rows],
         "eps_estimated": [r[2] for r in rows], "revenue_estimated": [1.0] * len(rows)},
        schema={"symbol": pl.String, "date": pl.Date, "eps_estimated": pl.Float64,
                "revenue_estimated": pl.Float64},
    )


def test_consensus_threshold_by_year() -> None:
    ev = events([("A", date(2019, 1, 29), 1.0)] * 9 + [("A", date(2019, 4, 30), None)])
    assert check_consensus(ev, 0.9).status == "PASS"
    assert check_consensus(ev, 0.95).status == "FAIL"


def test_match_event_trading_day_distance() -> None:
    filings = pl.DataFrame({"symbol": ["A", "A"], "acceptance_et": [
        datetime(2019, 1, 29, 16, 30), datetime(2019, 2, 1, 7, 0)]})
    assert match_event("A", date(2019, 1, 29), filings, CAL, 10)[:2] == ("matched", 0)
    # Saturday FMP date maps to Monday; filing on the Friday before is one session earlier.
    assert match_event("A", date(2019, 2, 2), filings, CAL, 10)[:2] == ("matched", -1)
    assert match_event("B", date(2019, 1, 29), filings, CAL, 10)[0] == "no_filing"


def test_event_days_cover_prior_event_and_next_session() -> None:
    assert event_days(date(2019, 1, 29), CAL) == [
        date(2019, 1, 28), date(2019, 1, 29), date(2019, 1, 30)]
    assert event_days(CAL.days[0], CAL) is None


def test_bars_flags_missing_open() -> None:
    days = event_days(date(2019, 1, 29), CAL)
    assert days is not None
    rows = [(s, d, 1.0, 1.0) for s in ("A", "SPY") for d in days]
    rows[1] = ("A", days[1], None, 1.0)
    prices = pl.DataFrame(rows, schema=["symbol", "date", "open", "close"], orient="row")
    res = check_bars(events([("A", date(2019, 1, 29), 1.0)]), prices, "SPY", CAL)
    assert res.status == "FAIL" and "A:2019-01-29" in res.body_md


def test_restricted_transcripts_and_constituents_fail(cfg: Config) -> None:
    log = pl.DataFrame({"dataset": ["transcripts"] * 2, "status": ["restricted"] * 2})
    assert check_transcripts(log).status == "FAIL"
    res = check_constituents(None, cfg)
    assert res.status == "FAIL" and "unverified" in res.body_md


def test_constituents_reproduce_known_change(cfg: Config) -> None:
    import json

    rows = [json.dumps({"symbol": k.symbol if k.change == "added" else "X",
                        "removedTicker": k.symbol if k.change == "removed" else "",
                        "date": k.date.isoformat()})
            for k in cfg.checks.known_index_changes]
    res = check_constituents(pl.DataFrame({"raw_json": rows}), cfg)
    assert res.status == "PASS"
