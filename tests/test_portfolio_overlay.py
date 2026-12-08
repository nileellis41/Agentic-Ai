"""Version C overlay (tc.portfolio.legacy.overlay): timing, cuts only, parsing, base equivalence."""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from tc.portfolio.legacy import enhanced as en
from tc.portfolio.legacy import overlay as ov

DAYS = np.array(["2024-03-04", "2024-03-05", "2024-03-06", "2024-03-07", "2024-03-08",
                 "2024-03-11"], dtype="datetime64[D]")
AC = ov.ActionsCfg(trim_multiple=0.5, cut_days=3, gross_levels=[1.0, 0.85, 0.7, 0.5])


def test_item_before_close_is_acted_on_that_close() -> None:
    assert ov.decision_index(DAYS, datetime(2024, 3, 5, 15, 59)) == 1
    assert ov.decision_index(DAYS, datetime(2024, 3, 5, 16, 0)) == 2   # at the close: next day
    assert ov.decision_index(DAYS, datetime(2024, 3, 9, 10, 0)) == 5   # Saturday -> Monday
    assert ov.decision_index(DAYS, datetime(2024, 3, 11, 17, 0)) is None


def test_pre_release_decision_is_the_last_close_before_the_release() -> None:
    assert ov.pre_release_index(DAYS, datetime(2024, 3, 5, 16, 5)) == 1   # after close: same day
    assert ov.pre_release_index(DAYS, datetime(2024, 3, 5, 7, 0)) == 0    # pre-market: day before
    assert ov.pre_release_index(DAYS, datetime(2024, 3, 9, 7, 0)) == 4    # weekend: Friday


def test_week_ends() -> None:
    assert ov.week_ends(DAYS, 0, 5) == [4, 5]


def test_cut_lasts_cut_days_or_until_the_next_decision() -> None:
    st = ov.state_from([{"t": 1, "j": 0, "mult": 0.0}], n=2, s=1, e=5, ac=AC)
    assert st.mult[:, 0].tolist() == [1, 0, 0, 0, 1, 1]
    assert st.force.tolist() == [False, True, False, False, True, False]  # cut, then restore
    st = ov.state_from([{"t": 1, "j": 0, "mult": 0.0}, {"t": 2, "j": 0, "mult": 1.0}],
                       n=2, s=1, e=5, ac=AC)
    assert st.mult[:, 0].tolist() == [1, 0, 1, 1, 1, 1]                 # a later hold restores
    st = ov.state_from([{"t": 2, "j": 1, "mult": 0.5}, {"t": 2, "j": 1, "mult": 0.0}],
                       n=2, s=1, e=5, ac=AC)
    assert st.mult[2, 1] == 0.0                                          # same day: deepest cut


def test_gross_holds_until_next_week_and_rebalance_forces_a_trade() -> None:
    st = ov.state_from([{"t": 1, "j": None, "gross": 0.7, "rebalance": False},
                        {"t": 4, "j": None, "gross": 0.7, "rebalance": True}],
                       n=2, s=1, e=5, ac=AC)
    assert st.gross.tolist() == [1, 0.7, 0.7, 0.7, 0.7, 0.7]
    assert st.force.tolist() == [False, True, False, False, True, False]


def test_overlay_never_adds_to_any_name() -> None:
    rng = np.random.default_rng(1)
    v1 = rng.dirichlet(np.ones(5), size=40)
    acts = [{"t": int(rng.integers(1, 40)), "j": int(rng.integers(5)),
             "mult": float(rng.choice([0.0, 0.5, 1.0]))} for _ in range(30)]
    acts += [{"t": t, "j": None, "gross": float(rng.choice(AC.gross_levels)), "rebalance": False}
             for t in range(1, 40, 5)]
    st = ov.state_from(acts, n=5, s=1, e=39, ac=AC)
    assert (v1 * st.mult * st.gross[:, None] <= v1 + 1e-15).all()


def _data(t: int = 60, n: int = 3) -> en.Data:
    rng = np.random.default_rng(0)
    dates = np.array([np.datetime64("2024-01-01") + np.timedelta64(i, "D") for i in range(t)])
    return en.Data(dates=dates, names=[f"n{i}" for i in range(n)],
                   ret=rng.normal(0.0005, 0.02, (t, n)), split_px=np.ones((t, n)),
                   spy=np.zeros(t), cash=np.full(t, 0.0001), sector=["s"] * n)


def test_no_actions_reproduces_the_base_simulation_exactly() -> None:
    data = _data()
    rng = np.random.default_rng(2)
    targets = rng.dirichlet(np.ones(3), size=60)
    tol = np.full(60, 0.02)
    base = en.simulate(data, lambda t: targets[t], 5, 59, 0.001, lambda t, x: 0.02)
    st = ov.state_from([], n=3, s=5, e=59, ac=AC)
    ovl = ov.simulate_overlay(data, targets, tol, st, 5, 59, 0.001)
    assert np.allclose(base.ret, ovl.ret) and base.rebalances == ovl.rebalances


def test_a_veto_moves_the_weight_to_cash_at_the_next_close() -> None:
    data = _data()
    targets = np.tile([0.5, 0.3, 0.2], (60, 1))
    tol = np.full(60, 1.0)  # no drift trades: only the overlay trades
    st = ov.state_from([{"t": 10, "j": 0, "mult": 0.0}], n=3, s=5, e=59,
                       ac=ov.ActionsCfg(trim_multiple=0.5, cut_days=20, gross_levels=[1.0]))
    sim = ov.simulate_overlay(data, targets, tol, st, 5, 59, 0.0)
    assert sim.weights[10 - 5, 0] > 0           # decided at close 10
    assert sim.weights[11 - 5, 0] == 0          # traded at close 11
    assert sim.weights[11 - 5].sum() == pytest.approx(0.5)
    assert sim.weights[30 - 5, 0] == 0          # restore decided at close 30
    assert sim.weights[31 - 5, 0] == pytest.approx(0.5)   # traded at close 31


def test_parse_answer() -> None:
    lv = AC.gross_levels
    ok = '{"action": "trim", "evidence": ["guidance cut"], "reason": "r"}'
    assert ov.parse_answer("filing", ok, lv)["action"] == "trim"
    assert ov.parse_answer("filing", f"```json\n{ok}\n```", lv)["action"] == "trim"
    assert ov.parse_answer("filing", "I think trim. " + ok, lv) is None       # no salvage
    assert ov.parse_answer("filing", ok.replace("trim", "buy"), lv) is None   # cannot add
    wk = '{"gross": 0.7, "rebalance": false, "evidence": [], "reason": "r"}'
    assert ov.parse_answer("weekly", wk, lv)["gross"] == 0.7
    assert ov.parse_answer("weekly", wk.replace("0.7", "1.2"), lv) is None    # no leverage
    assert ov.parse_answer("weekly", wk.replace("0.7", "0.6"), lv) is None    # not a level
    assert ov.parse_answer("weekly", wk.replace("false", '"no"'), lv) is None


def test_template_fields_are_filled_once(tmp_path) -> None:  # noqa: ANN001
    tpl = ov.Templates({"filing": ("sys", "A <<x>> B <<y>>")})
    msgs = tpl.render("filing", {"x": "text with <<y>> inside", "y": "Y"})
    assert msgs[1]["content"] == "A text with <<y>> inside B Y"
    with pytest.raises(ValueError):
        tpl.render("filing", {"x": "1"})


def test_clean_drops_xbrl_runs_and_cuts() -> None:
    s = "0000004904false" + "0" * 80 + "\nFORM 8-K\n\n\n\nItem 2.06 Impairment"
    assert ov.clean(s, 1000) == "FORM 8-K\n\nItem 2.06 Impairment"
    assert ov.clean("abc def", 3) == "abc"
