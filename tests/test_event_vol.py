"""Event-vol: session placement + gap check, synchronous ATM pick, look-ahead guard."""

from datetime import date, datetime, time, timedelta

import pytest

from tc.data.alpaca_options import OptBar
from tc.eventvol import chain as ch
from tc.eventvol.panel import LookAheadError, assert_point_in_time, realized_daily_var
from tc.eventvol.sessions import Sessions, dedupe_releases, place

S = Sessions([date(2024, 7, 4)], date(2024, 6, 1), date(2024, 8, 31))
# Wed 2024-07-31, Thu 08-01, Fri 08-02


def daily(bmo_gap: float, amc_gap: float) -> dict[date, tuple[float, float]]:
    """Thu open gaps by bmo_gap vs Wed close; Fri open gaps by amc_gap vs Thu close."""
    return {date(2024, 7, 31): (100, 100), date(2024, 8, 1): (100 * (1 + bmo_gap), 100),
            date(2024, 8, 2): (100 * (1 + amc_gap), 100)}


def test_amc_label_kept_and_entry_is_announcement_day():
    p = place(datetime(2024, 8, 1, 16, 30), S, daily(0.002, 0.05), 2.0, 0.025)
    assert (p.timing_final, p.flag) == ("amc", "ok")
    assert p.reaction == date(2024, 8, 2) and p.entry == date(2024, 8, 1)


def test_bmo_entry_is_prior_close_and_never_overridden():
    p = place(datetime(2024, 8, 1, 6, 30), S, daily(0.001, 0.08), 2.0, 0.025)
    assert p.timing_final == "bmo" and p.flag == "gap_disagrees_kept"
    assert p.reaction == date(2024, 8, 1) and p.entry == date(2024, 7, 31)


def test_amc_overridden_only_on_a_large_gap():
    weak = place(datetime(2024, 8, 1, 16, 30), S, daily(0.010, 0.003), 2.0, 0.025)
    assert weak.timing_final == "amc" and weak.flag == "gap_disagrees_kept"
    strong = place(datetime(2024, 8, 1, 16, 30), S, daily(0.06, 0.004), 2.0, 0.025)
    assert strong.timing_final == "bmo" and strong.flag == "mismatch_override"
    assert strong.entry == date(2024, 7, 31)


def test_intraday_resolved_or_excluded():
    p = place(datetime(2024, 8, 1, 11, 0), S, daily(0.05, 0.005), 2.0, 0.025)
    assert p.timing_final == "bmo" and p.flag == "intraday_resolved"
    q = place(datetime(2024, 8, 1, 11, 0), S, daily(0.01, 0.008), 2.0, 0.025)
    assert q.timing_final is None and q.reaction is None


def test_weekend_filing_reacts_next_session():
    p = place(datetime(2024, 7, 6, 10, 0), S, {}, 2.0, 0.025)
    assert p.reaction == date(2024, 7, 8) and p.entry == date(2024, 7, 5)  # 07-04 holiday


def test_session_counting_skips_holiday():
    assert S.count_between(date(2024, 7, 2), date(2024, 7, 5)) == 2  # 07-03, 07-05


def test_dedupe_drops_refilings_keeps_first():
    t = [datetime(2024, 1, 25, 16, 5), datetime(2024, 1, 26, 9, 0), datetime(2024, 4, 25, 16)]
    assert dedupe_releases(t, 7, 30) == [t[0], t[2]]


def test_dedupe_keeps_earnings_after_pre_release():
    # TSLA pattern: deliveries 8-K on Apr 2, earnings on Apr 23 (21 days later)
    t = [datetime(2024, 1, 24, 17), datetime(2024, 4, 2, 16, 47), datetime(2024, 4, 23, 16, 9)]
    assert dedupe_releases(t, 7, 30) == [t[0], t[2]]


def _b(t: datetime, px: float, v: float = 50, n: int = 5) -> OptBar:
    return OptBar(t, px, px, px, px, v, n, px)


def test_pick_atm_needs_synchronous_bar():
    d = date(2024, 8, 1)
    t1, t2 = datetime(2024, 8, 1, 15, 30), datetime(2024, 8, 1, 15, 45)
    stock = [_b(t1, 101.0), _b(t2, 100.4)]
    chain = {(100.0, "call"): [_b(t1, 3.0), _b(t2, 2.7)], (100.0, "put"): [_b(t1, 2.4)],
             (105.0, "call"): [_b(t2, 1.0)], (105.0, "put"): [_b(t2, 5.6)]}
    q = ch.pick_atm(chain, stock, d, time(15, 0), time(16, 0))
    assert q.strike == 100.0 and q.bar_start == t1 and q.spot == 101.0
    assert (q.call, q.put) == (3.0, 2.4) and q.asof == t1 + timedelta(minutes=15)


def test_pick_atm_none_without_common_bar():
    d = date(2024, 8, 1)
    stock = [_b(datetime(2024, 8, 1, 15, 45), 100)]
    chain = {(100.0, "call"): [_b(datetime(2024, 8, 1, 15, 15), 3)],
             (100.0, "put"): [_b(datetime(2024, 8, 1, 15, 45), 3)]}
    assert ch.pick_atm(chain, stock, d, time(15, 0), time(16, 0)) is None


def test_price_at_waits_bounded():
    d = date(2024, 8, 2)
    bars = [_b(datetime(2024, 8, 2, 10, 0), 4.0)]
    assert ch.price_at(bars, d, time(9, 30), 2)[0] == 4.0
    assert ch.price_at(bars, d, time(9, 30), 1) is None


def test_lookahead_guard():
    entry = datetime(2024, 8, 1, 16, 0)
    good = {"symbol": "X", "release_ts": entry, "entry_ts": entry,
            "atm_asof": entry, "vix_asof": datetime(2024, 7, 31, 23, 59)}
    assert assert_point_in_time([good]) == 2
    bad = dict(good, hist_asof=entry + timedelta(minutes=1))
    with pytest.raises(LookAheadError):
        assert_point_in_time([bad])


def test_realized_var_skips_blocked_and_gaps():
    closes = {d: 100.0 * (1.01 if i % 2 else 1.0) for i, d in enumerate(S.days)}
    entry = date(2024, 8, 30)
    v, n = realized_daily_var(closes, S, entry, 20, set(), 10)
    assert n == 20 and v > 0
    _, n2 = realized_daily_var(closes, S, entry, 20, {date(2024, 8, 29)}, 10)
    assert n2 == 19
