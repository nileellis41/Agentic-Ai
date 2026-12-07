"""News arm: parser, fetch windows, point-in-time assignment, returns, earnings flag, holdout."""

from __future__ import annotations

import json
from datetime import date, datetime, time
from pathlib import Path

import httpx
import polars as pl
import pytest

from tc.data.alpaca_news import AlpacaNewsClient, parse_news, stories_frame
from tc.news.config import PanelSettings, load_news_config
from tc.news.dates import bar_ranges, month_windows
from tc.news.panel import (
    HoldoutLeakError,
    assert_no_holdout,
    assign_stories,
    build_panel,
    daily_returns,
    earnings_days,
    trading_calendar,
)
from tests.conftest import ROOT, make_fetcher

S = PanelSettings(start=date(2024, 1, 1), decision_time_et=time(9, 0),
                  max_symbols_per_story=3, earnings_exclusion=(-1, 1),
                  max_calendar_gap_days=7, primary_return="ret_oc_xs",
                  sources=["benzinga"], sensitivity_sources=["benzinga"], drop_symbols=[])
DAYS = [date(2024, 12, 26), date(2024, 12, 27), date(2024, 12, 30), date(2024, 12, 31),
        date(2026, 1, 2), date(2026, 1, 5)]


def bars(symbol: str, closes: list[float], opens: list[float] | None = None) -> pl.DataFrame:
    opens = opens or closes
    return pl.DataFrame({"symbol": symbol, "date": DAYS[:len(closes)], "open": opens,
                         "close": closes})


def story(i: int, created: datetime, symbols: list[str], updated: datetime | None = None
          ) -> dict:
    return {"id": i, "created_at_et": created, "updated_at_et": updated or created,
            "headline": f"h{i}", "summary": "", "author": "", "source": "benzinga",
            "url": None, "symbols": symbols, "n_symbols": len(symbols)}


def test_real_config_loads() -> None:
    news, main = load_news_config(ROOT / "config" / "news_arm.yaml")
    assert news.panel.decision_time_et < time(9, 30)
    assert main.holdout_year == 2025


def test_decision_time_after_open_rejected() -> None:
    with pytest.raises(ValueError):
        PanelSettings(**{**S.model_dump(), "decision_time_et": time(9, 45)})


def test_parse_news_converts_to_eastern() -> None:
    body = json.dumps({"news": [{
        "id": 7, "headline": "X beats", "author": "a", "created_at": "2024-07-01T13:05:00Z",
        "updated_at": "2024-07-01T14:00:00Z", "summary": "", "content": "", "url": None,
        "symbols": ["AAPL", "MSFT"], "source": "benzinga", "images": []}],
        "next_page_token": "tok"})
    rows, token = parse_news(body)
    assert token == "tok"
    assert rows[0]["created_at_et"] == datetime(2024, 7, 1, 9, 5)  # EDT = UTC-4
    assert rows[0]["n_symbols"] == 2


def test_client_follows_pages_and_dedupes(tmp_path: Path) -> None:
    pages = {None: ([1, 2], "p2"), "p2": ([2, 3], None)}

    def handler(req: httpx.Request) -> httpx.Response:
        ids, nxt = pages[req.url.params.get("page_token")]
        news = [{"id": i, "headline": "h", "created_at": "2024-01-02T15:00:00Z",
                 "updated_at": "2024-01-02T15:00:00Z", "symbols": ["A"]} for i in ids]
        return httpx.Response(200, text=json.dumps({"news": news, "next_page_token": nxt}))

    news_cfg, _ = load_news_config(ROOT / "config" / "news_arm.yaml")
    client = AlpacaNewsClient(make_fetcher(tmp_path, handler), news_cfg.news)
    rows = client.window(["A"], date(2024, 1, 1), date(2024, 2, 1))
    assert stories_frame(rows)["id"].to_list() == [1, 2, 3]
    assert client.fetcher.stats.network == 2
    client.window(["A"], date(2024, 1, 1), date(2024, 2, 1))
    assert client.fetcher.stats.network == 2  # replayed from cache


def test_windows() -> None:
    w = month_windows(date(2024, 11, 15), date(2025, 1, 3), 1)
    assert w == [(date(2024, 11, 1), date(2024, 12, 1)), (date(2024, 12, 1), date(2025, 1, 1)),
                 (date(2025, 1, 1), date(2025, 2, 1))]
    assert bar_ranges(date(2015, 1, 1), date(2026, 3, 1), 2025) == [
        (date(2015, 1, 1), date(2024, 12, 31)), (date(2026, 1, 1), date(2026, 3, 1))]


def test_calendar_marks_the_sealed_year_as_a_break() -> None:
    cal = trading_calendar(bars("SPY", [1.0] * 6), S)
    assert cal.filter(pl.col("break_before"))["date"].to_list() == [DAYS[0], DAYS[4]]
    jan2 = cal.filter(pl.col("date") == DAYS[4]).row(0, named=True)
    assert jan2["window_start"] == datetime(2026, 1, 1, 9, 0)  # 24 h, not back to 2024


def test_story_assignment_is_point_in_time() -> None:
    cal = trading_calendar(bars("SPY", [1.0] * 6), S)
    st = stories_frame([
        story(1, datetime(2024, 12, 27, 8, 59), ["AAPL"]),            # before 09:00 -> 12-27
        story(2, datetime(2024, 12, 27, 9, 0), ["AAPL"]),             # at 09:00 -> next day
        story(3, datetime(2024, 12, 27, 8, 0), ["AAPL"],
              updated=datetime(2024, 12, 27, 10, 0)),                 # edited after -> dropped
        story(4, datetime(2024, 12, 27, 8, 0), ["AAPL", "B", "C", "D"]),  # roundup
        story(5, datetime(2024, 12, 27, 8, 0), ["ZZZZ"]),             # off universe
        story(6, datetime(2025, 6, 1, 8, 0), ["AAPL"]),               # sealed year
        story(7, datetime(2025, 12, 31, 20, 0), ["AAPL"]),            # sealed year
        story(8, datetime(2026, 1, 1, 12, 0), ["AAPL"]),              # inside the 24 h window
    ])
    got, counts = assign_stories(st, ["AAPL", "B", "C", "D"], cal, S, 2025)
    assert dict(zip(got["id"], got["date"], strict=True)) == {
        1: DAYS[1], 2: DAYS[2], 8: DAYS[4]}
    assert (counts.edited_after_decision, counts.roundup, counts.off_universe,
            counts.holdout_year) == (1, 4, 1, 2)
    assert (got["created_at_et"] < got["decision_ts"]).all()


def test_returns_never_span_the_break() -> None:
    cal = trading_calendar(bars("SPY", [1.0] * 6), S)
    b = pl.concat([bars("SPY", [100.0] * 6),
                   bars("AAPL", [10.0, 11, 12, 13, 20, 21], [10.0, 10.5, 11.5, 12.5, 19, 20])])
    r = daily_returns(b, "SPY", cal).sort("date")
    row = {d: x for d, x in zip(r["date"], r.iter_rows(named=True), strict=True)}
    assert row[DAYS[1]]["ret_gap"] == pytest.approx(10.5 / 10 - 1)
    assert row[DAYS[1]]["ret_oc_xs"] == pytest.approx(11 / 10.5 - 1)
    assert row[DAYS[1]]["ret_next"] == pytest.approx(12 / 11 - 1)
    assert row[DAYS[3]]["ret_next"] is None  # next session is across 2025
    assert row[DAYS[4]]["ret_gap"] is None
    assert row[DAYS[4]]["ret_oc"] == pytest.approx(20 / 19 - 1)


def test_earnings_window_uses_first_open_after_acceptance() -> None:
    cal = trading_calendar(bars("SPY", [1.0] * 6), S)
    e = pl.DataFrame({"symbol": ["AAPL", "AAPL"],
                      "acceptance_et": [datetime(2024, 12, 27, 16, 5),     # r = 12-30
                                        datetime(2025, 10, 30, 16, 5)]})   # sealed: ignored
    got = earnings_days(e, cal, S, 2025).sort("date")["date"].to_list()
    assert got == [DAYS[1], DAYS[2], DAYS[3]]


def test_build_panel_and_holdout_guard() -> None:
    b = pl.concat([bars("SPY", [100.0] * 6), bars("AAPL", [10.0] * 6)])
    st = stories_frame([story(1, datetime(2024, 12, 30, 7, 0), ["AAPL"])])
    e = pl.DataFrame({"symbol": [], "acceptance_et": []},
                     schema={"symbol": pl.String, "acceptance_et": pl.Datetime("us")})
    panel, assigned, _ = build_panel(b, st, e, ["AAPL"], "SPY", S, 2025)
    assert panel.height == 6 and panel["n_stories"].sum() == 1
    assert not panel["earnings_window"].any()
    with pytest.raises(HoldoutLeakError):
        assert_no_holdout(pl.DataFrame({"date": [date(2025, 3, 3)]}), 2025)


# ---- scorer and evaluation ------------------------------------------------------------------

def _llm(include_dates: bool = False):
    from tc.news.config import LlmSettings
    return LlmSettings(model_config_path=Path("x.yaml"), cost_cap_usd=1,
                       max_headlines_per_call=2, max_chars_per_story=40,
                       include_dates=include_dates)


def _assigned() -> pl.DataFrame:
    dec = datetime(2024, 12, 27, 9, 0)
    return pl.DataFrame([{"symbol": "AAPL", "date": DAYS[1], "id": i, "decision_ts": dec,
                          "created_at_et": datetime(2024, 12, 27, h, 0),
                          "headline": f"Apple story {i}", "summary": "x" * 100}
                         for i, h in [(1, 5), (2, 7), (3, 8)]])


def test_prompt_has_no_dates_and_keeps_newest() -> None:
    from tc.news.score import build_messages, select_stories
    rows = select_stories(_assigned(), "AAPL", DAYS[1], 2)
    assert [r["id"] for r in rows] == [3, 2]
    msgs = build_messages("AAPL", rows, _llm(), n_total=3)
    user = msgs[1]["content"]
    assert "2024" not in user and "12-27" not in user
    assert "1h before the open" in user and "(2 shown of 3)" in user
    assert all(len(line) < 80 for line in user.splitlines()[2:])  # truncated stories


def test_score_day_validates_and_never_salvages() -> None:
    from tc.llm.backend import Completion
    from tc.news.score import score_day

    class Fake:
        model = "fake"

        def __init__(self, replies: list[str]) -> None:
            self.replies = replies

        def complete(self, messages):
            return Completion(text=self.replies.pop(0), input_tokens=10, output_tokens=5)

    rows = _assigned().head(1).to_dicts()
    good = ('{"sentiment": 0.5, "materiality": 0.4, "confidence": 0.7, '
            '"reason": "Beat."}')
    rec = score_day(Fake([good]), "AAPL", DAYS[1], rows, 1, _llm())
    assert rec["ok"] and rec["sentiment"] == 0.5 and rec["attempts"] == 1
    bad = '{"sentiment": 2, "materiality": 0.4, "confidence": 0.7, "reason": "x"}'
    rec = score_day(Fake([bad, bad]), "AAPL", DAYS[1], rows, 1, _llm())
    assert not rec["ok"] and rec["sentiment"] is None and rec["attempts"] == 2


def test_daily_ic_and_sign_book() -> None:
    from tc.news.evaluate import daily_ic, period_of, sign_book, summarize_book

    df = pl.DataFrame({"date": [DAYS[0]] * 5 + [DAYS[1]] * 3,
                       "s": [1.0, 0.5, 0.0, -0.5, -1.0, 1.0, -1.0, 0.0],
                       "r": [0.02, 0.01, 0.0, -0.01, -0.02, 0.01, 0.01, 0.0]})
    ic = daily_ic(df, "s", "r", 5)
    assert ic.height == 1 and ic["ic"][0] == pytest.approx(1.0)
    book = sign_book(df, "s", "r", 5)
    first = book.filter(pl.col("date") == DAYS[0]).row(0, named=True)
    assert first["gross"] == pytest.approx(0.015) and first["net"] == pytest.approx(0.014)
    second = book.filter(pl.col("date") == DAYS[1]).row(0, named=True)
    assert second["gross"] == pytest.approx(0.0) and second["n"] == 2
    s = summarize_book(book.with_columns(p=pl.lit("a")), "p")
    assert s["days"][0] == 2
    years = pl.DataFrame({"y": [2016, 2020, 2026, 2015]})
    got = years.select(period_of(pl.col("y"), {"calibration": (2016, 2019),
                                               "post": (2026, 2026)}))["literal"].to_list()
    assert got == ["calibration", None, "post", None]


def test_alias_tickers_map_to_config_ticker() -> None:
    cal = trading_calendar(bars("SPY", [1.0] * 6), S)
    st = stories_frame([story(1, datetime(2024, 12, 27, 8, 0), ["FB"]),
                        story(2, datetime(2024, 12, 27, 8, 0), ["GOOG", "GOOGL", "X", "Y"])])
    got, counts = assign_stories(st, ["META", "GOOGL"], cal, S, 2025,
                                 {"META": ["FB"], "GOOGL": ["GOOG"]})
    assert sorted(zip(got["id"], got["symbol"], strict=True)) == [(1, "META"), (2, "GOOGL")]
    assert counts.roundup == 0  # GOOG+GOOGL count once, so story 2 has 3 symbols


def test_source_filter_and_dropped_symbols() -> None:
    s = S.model_copy(update={"drop_symbols": ["XOM"]})
    b = pl.concat([bars("SPY", [100.0] * 6), bars("AAPL", [10.0] * 6), bars("XOM", [5.0] * 6)])
    rows = [story(1, datetime(2024, 12, 30, 7, 0), ["AAPL"]),
            story(2, datetime(2024, 12, 30, 7, 0), ["AAPL"]),
            story(3, datetime(2024, 12, 30, 7, 0), ["XOM"])]
    rows[1]["source"] = "fiscal.ai"
    e = pl.DataFrame({"symbol": [], "acceptance_et": []},
                     schema={"symbol": pl.String, "acceptance_et": pl.Datetime("us")})
    panel, assigned, counts = build_panel(b, stories_frame(rows), e, ["AAPL", "XOM"], "SPY",
                                          s, 2025, None, ["benzinga"])
    assert assigned["id"].to_list() == [1] and counts.other_source == 1
    assert panel["symbol"].unique().to_list() == ["AAPL"]
