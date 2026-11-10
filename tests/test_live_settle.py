import json
from datetime import date
from pathlib import Path

import pytest

from tc.events.build import Bar
from tc.live import nasdaq
from tc.live.log import log_settlement, settled_windows
from tc.live.score import LiveCalendar
from tc.live.settle import settle_windows, window_days

CAL = LiveCalendar(frozenset({date(2026, 11, 26)}), frozenset({date(2026, 11, 27)}))


def test_parse_money_handles_dollars_negatives_and_blanks() -> None:
    assert nasdaq.parse_money("$1,164.43") == 1164.43
    assert nasdaq.parse_money("($1.10)") == -1.10
    assert nasdaq.parse_money("754.35") == 754.35
    assert nasdaq.parse_money("") is None and nasdaq.parse_money("N/A") is None
    with pytest.raises(nasdaq.NasdaqShapeError):
        nasdaq.parse_money("soon")


def test_calendar_and_history_parsing() -> None:
    cal = json.dumps({"data": {"rows": [{"symbol": "MRNA", "time": "time-pre-market",
                                         "epsForecast": "($1.10)", "noOfEsts": "9"}]}})
    assert nasdaq.calendar_rows(cal)[0]["eps_forecast"] == -1.10
    assert nasdaq.calendar_rows(json.dumps({"data": {"rows": None}})) == []
    hist = json.dumps({"data": {"tradesTable": {"rows": [
        {"date": "11/03/2026", "open": "$164.21", "close": "$164.43"}]}}})
    assert nasdaq.history_bars(hist) == {date(2026, 11, 3): Bar(164.21, 164.43)}
    with pytest.raises(nasdaq.NasdaqShapeError):
        nasdaq.calendar_rows(json.dumps({"data": None, "status": {"rCode": 400}}))


def test_window_days_follow_the_session_calendar() -> None:
    # Decision Wed Nov 25: prior session Tue Nov 24; 5 sessions on skips Thanksgiving
    w = window_days(date(2026, 11, 25), CAL)
    assert w["ret_reaction"] == ((date(2026, 11, 24), "close"), (date(2026, 11, 25), "open"))
    assert w["ret_drift"][1] == (date(2026, 12, 3), "close")


def test_windows_settle_only_when_every_bar_is_final() -> None:
    d0 = date(2026, 11, 5)
    stock = {date(2026, 11, 4): Bar(100, 100), d0: Bar(110, 121)}
    spy = {date(2026, 11, 4): Bar(500, 500), d0: Bar(505, 505)}
    out = {r["window"]: r for r in settle_windows(d0, CAL, stock, spy, skip=set())}
    assert set(out) == {"ret_reaction", "ret_tradable"}  # drift waits for Nov 12
    assert out["ret_reaction"]["value"] == pytest.approx(0.10 - 0.01)
    assert out["ret_tradable"]["value"] == pytest.approx(0.10 - 0.0)
    assert settle_windows(d0, CAL, stock, spy, skip={"ret_reaction", "ret_tradable"}) == []
    # today's bar not posted yet -> nothing settles, nothing is filled
    assert settle_windows(d0, CAL, {date(2026, 11, 4): Bar(100, 100)}, spy, skip=set()) == []


def test_settled_windows_reads_back(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    log_settlement(path, symbol="A", accession="x", window="ret_tradable", value=0.01)
    log_settlement(path, symbol="A", accession="x", window="ret_reaction", value=-0.02)
    assert settled_windows(path) == {"x": {"ret_tradable", "ret_reaction"}}
