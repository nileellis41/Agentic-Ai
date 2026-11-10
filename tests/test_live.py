from datetime import date, datetime
from pathlib import Path

from tc.data.edgar import Filing
from tc.live.log import log_unscored, logged_accessions, logged_cost
from tc.live.score import (
    LiveCalendar,
    edgar_ticker,
    find_candidates,
    latest_members,
    live_timing,
    match_consensus,
)

CAL = LiveCalendar(frozenset({date(2026, 11, 26)}), frozenset({date(2026, 11, 27)}))


def _filing(acc: str, ts: datetime, items: list[str] | None = None) -> Filing:
    return Filing(cik=1, accession=acc, form="8-K", filing_date=ts.date(), acceptance_et=ts,
                  items=items or ["2.02", "9.01"], primary_document="x.htm")


def test_live_timing_follows_the_session_calendar() -> None:
    assert live_timing(datetime(2026, 11, 3, 16, 5), CAL) == ("amc", datetime(2026, 11, 4, 9, 30))
    assert live_timing(datetime(2026, 11, 4, 7, 0), CAL) == ("bmo", datetime(2026, 11, 4, 9, 30))
    assert live_timing(datetime(2026, 11, 4, 11, 0), CAL) == ("intraday", None)
    # Friday after the close -> Monday; Wednesday before Thanksgiving -> Friday
    assert live_timing(datetime(2026, 11, 6, 17, 0), CAL)[1] == datetime(2026, 11, 9, 9, 30)
    assert live_timing(datetime(2026, 11, 25, 16, 30), CAL)[1] == datetime(2026, 11, 27, 9, 30)
    # Early close at 13:00, and a holiday filing goes to the next open
    assert live_timing(datetime(2026, 11, 27, 13, 30), CAL)[0] == "amc"
    assert live_timing(datetime(2026, 11, 26, 12, 0), CAL) == (
        "non_session", datetime(2026, 11, 27, 9, 30))


def test_find_candidates_keeps_recent_earnings_with_their_prior() -> None:
    old = _filing("a", datetime(2026, 7, 30, 16, 5))
    other = _filing("b", datetime(2026, 10, 1, 8, 0), items=["5.02"])
    new = _filing("c", datetime(2026, 11, 3, 16, 5))
    out = find_candidates("X", [new, other, old], item="2.02", forms=["8-K"],
                          since=date(2026, 10, 30), cal=CAL)
    assert [(c.filing.accession, c.prior and c.prior.accession, c.timing) for c in out] == [
        ("c", "a", "amc")]


def test_same_session_deck_is_a_followup_not_an_event() -> None:
    # Prior quarter: release then deck; this quarter: release 16:47, deck 16:59 (CF, 2026-11-04)
    old = _filing("a", datetime(2026, 8, 5, 16, 10))
    old_deck = _filing("b", datetime(2026, 8, 5, 17, 22))
    new = _filing("c", datetime(2026, 11, 4, 16, 47))
    deck = _filing("d", datetime(2026, 11, 4, 16, 59))
    out = find_candidates("CF", [deck, new, old_deck, old], item="2.02", forms=["8-K"],
                          since=date(2026, 10, 31), cal=CAL)
    assert [(c.filing.accession, c.prior and c.prior.accession, c.followup_of) for c in out] == [
        ("c", "a", None), ("d", "a", "c")]


def test_match_consensus_picks_the_row_nearest_the_release() -> None:
    rows = [{"date": d, "epsEstimated": v}
            for d, v in (("2026-08-01", 1.0), ("2026-11-03", 2.0), ("2026-11-05", 3.0))]
    assert match_consensus(rows, date(2026, 11, 3), date(2026, 11, 4))["epsEstimated"] == 2.0
    assert match_consensus(rows, date(2026, 10, 1), date(2026, 10, 2)) is None


def test_latest_members_and_ticker_mapping(tmp_path: Path) -> None:
    path = tmp_path / "m.csv"
    path.write_text('date,tickers\n2026-01-02,"A,B"\n2026-08-18,"MSFT,BRK.B,AAPL"\n', "utf-8")
    assert latest_members(path) == (date(2026, 8, 18), ["AAPL", "BRK.B", "MSFT"])
    assert edgar_ticker("BRK.B") == "BRK-B"


def test_unscored_records_are_skipped_on_repoll(tmp_path: Path) -> None:
    path = tmp_path / "scores.jsonl"
    assert logged_accessions(path) == set() and logged_cost(path) == 0.0
    log_unscored(path, symbol="A", accession="x", reason="run_schema", cost_usd=0.1)
    assert logged_accessions(path) == {"x"} and logged_cost(path) == 0.1
