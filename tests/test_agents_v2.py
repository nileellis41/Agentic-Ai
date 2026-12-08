"""Quant Bull, Bear and Portfolio Manager (agents v2): synthetic data only, no returns."""

from datetime import datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from tc.agents.books import (
    RiskBoundsError,
    columns,
    make_highvol_gate,
    make_nodes,
    quant_risk,
    specs,
)
from tc.agents.cases import EvidenceSpec, Scaler, ScalerFitError, build_case, fit_scaler
from tc.agents.messages import PMDecision
from tc.agents.pm import PMParams, fit_band, make_pm
from tc.control.event_graph import ALL_OFF, Rules, run_event
from tc.control.trace import evidence_table, trace_row, write_traces

T = datetime(2018, 6, 1, 16, 0)
UNIT = Scaler(mean={c: 0.0 for c in ("a", "b", "c")}, std={c: 1.0 for c in ("a", "b", "c")},
              n={c: 100 for c in ("a", "b", "c")}, window=("2017-01-01", "2019-12-31"))


def _unit(cols: list[str]) -> Scaler:
    return Scaler(mean=dict.fromkeys(cols, 0.0), std=dict.fromkeys(cols, 1.0),
                  n=dict.fromkeys(cols, 100), window=("2017-01-01", "2019-12-31"))


# --- evidence and scaler ----------------------------------------------------------------------


def test_scaler_uses_the_fit_window_only() -> None:
    ts = [datetime(2016, 1, 1) + timedelta(days=i) for i in range(2000)]
    vals = [1000.0 if t.year >= 2020 else float(i % 7) for i, t in enumerate(ts)]
    df = pl.DataFrame({"ts": ts, "a": vals})
    s = fit_scaler(df, ["a"], ts_col="ts", start=datetime(2016, 1, 1), end=datetime(2019, 12, 31))
    assert s.mean["a"] < 7 and s.n["a"] == df.filter(pl.col("ts").dt.year() < 2020).height


def test_scaler_refuses_thin_or_constant_inputs() -> None:
    df = pl.DataFrame({"ts": [T] * 30, "a": [1.0] * 30, "b": [None] * 25 + [1.0] * 5})
    with pytest.raises(ScalerFitError, match="zero std"):
        fit_scaler(df, ["a"], ts_col="ts", start=T, end=T)
    with pytest.raises(ScalerFitError, match="b: 5 fit rows"):
        fit_scaler(df, ["b"], ts_col="ts", start=T, end=T)


def test_case_is_mean_of_positive_signed_z_and_lists_missing() -> None:
    specs = (EvidenceSpec("a", 1, ""), EvidenceSpec("b", -1, ""), EvidenceSpec("c", 1, ""))
    case = build_case("bull", {"a": 2.0, "b": 1.0, "c": None}, specs, UNIT, T)
    # a -> +2, b -> -1 (clipped to 0), c missing: mean over the 2 present items = 1.0
    assert case.score == pytest.approx(1.0)
    assert case.missing == ("c",)
    assert [e.weight for e in case.evidence] == [0.5, 0.5]
    empty = build_case("bear", {}, specs, UNIT, T)
    assert empty.score == 0.0 and empty.evidence == () and len(empty.missing) == 3


def test_equity_bull_and_bear_mirror_each_other() -> None:
    scaler = _unit(columns("equity"))
    up = {"react_norm": 1.0, "ret_20d_pre": 1.0}
    down = {k: -v for k, v in up.items()}
    E_BULL, E_BEAR = specs("equity")
    assert build_case("bull", up, E_BULL, scaler, T).score == pytest.approx(1.0)
    assert build_case("bear", up, E_BEAR, scaler, T).score == 0.0
    assert build_case("bear", down, E_BEAR, scaler, T).score == pytest.approx(1.0)


def test_hy_bear_has_extra_items_and_drops_missing_move() -> None:
    H_BULL, H_BEAR = specs("hy")
    assert {s.column for s in H_BEAR} - {s.column for s in H_BULL} == {"vix_level", "move_level"}
    scaler = _unit(columns("hy"))
    row = {"spread_level": 0.0, "spread_chg_4w": 1.0, "hy_trend": -1.0, "vix_chg_4w": 1.0,
           "vix_level": 2.0, "move_level": None}
    case = build_case("bear", row, H_BEAR, scaler, T)
    assert case.missing == ("move_level",) and len(case.evidence) == 5
    # bear items: -0.0, +1 (widening), +1 (trend down), +1 (vix up), +2 (vix level) -> 5/5
    assert case.score == pytest.approx(1.0)


# --- Portfolio Manager ------------------------------------------------------------------------


def _cases(bull: float, bear: float):
    b = build_case("bull", {"a": bull}, (EvidenceSpec("a", 1, ""),), UNIT, T)
    r = build_case("bear", {"a": bear}, (EvidenceSpec("a", 1, ""),), UNIT, T)
    return b, r


def test_equity_pm_band_size_cap_and_missing_vol() -> None:
    pm = make_pm(PMParams(book="equity", band=0.5))
    assert pm({"rv_20": 0.02}, *_cases(0.6, 0.3), Rules()).direction == "flat"
    long = pm({"rv_20": 0.10}, *_cases(1.0, 0.0), Rules())
    assert long.direction == "long" and long.requested_size == pytest.approx(0.05)
    capped = pm({"rv_20": 0.01}, *_cases(0.0, 1.0), Rules())
    assert capped.direction == "short" and capped.requested_size == pytest.approx(0.10)
    uncapped = pm({"rv_20": 0.01}, *_cases(0.0, 1.0), ALL_OFF)
    assert uncapped.requested_size == pytest.approx(0.5)
    assert "missing_input" in pm({}, *_cases(1.0, 0.0), Rules()).reason


def test_options_pm_picks_structure() -> None:
    pm = make_pm(PMParams(book="options", band=0.4))
    assert pm({}, *_cases(1.0, 0.0), Rules()).reason.startswith("long ATM straddle")
    assert pm({}, *_cases(0.0, 1.0), Rules()).reason.startswith("short iron fly")
    assert pm({}, *_cases(0.5, 0.4), Rules()).direction == "flat"


def test_hy_pm_weights_and_weekly_limit() -> None:
    pm = make_pm(PMParams(book="hy", band=0.5))
    assert pm({}, *_cases(1.0, 0.2), Rules()).requested_size == 1.0
    assert pm({}, *_cases(0.0, 0.3), Rules()).requested_size == 0.5
    off = pm({}, *_cases(0.0, 1.0), Rules())
    assert off.requested_size == 0.0 and off.direction == "risk_off"
    limited = pm({"prev_weight": 1.0}, *_cases(0.0, 1.0), Rules())
    assert limited.requested_size == 0.5 and "limited" in limited.reason
    assert pm({"prev_weight": 1.0}, *_cases(0.0, 1.0), ALL_OFF).requested_size == 0.0


def test_hy_pm_keeps_weight_when_all_evidence_is_missing() -> None:
    pm = make_pm(PMParams(book="hy", band=0.5))
    empty = build_case("bull", {}, (EvidenceSpec("a", 1, ""),), UNIT, T)
    empty_bear = build_case("bear", {}, (EvidenceSpec("a", 1, ""),), UNIT, T)
    d = pm({"prev_weight": 0.5}, empty, empty_bear, Rules())
    assert d.requested_size == 0.5 and "missing_input" in d.reason


def test_band_is_median_abs_net() -> None:
    spec = (EvidenceSpec("a", 1, ""),)
    bull = lambda r: build_case("bull", r, spec, UNIT, T)  # noqa: E731
    bear = lambda r: build_case("bear", {"a": -r["a"]}, spec, UNIT, T)  # noqa: E731
    rows = [{"a": v} for v in (-3.0, -1.0, 0.5, 2.0, 4.0)]
    assert fit_band(rows, bull, bear) == pytest.approx(2.0)


def test_gate_conditions_and_missing_inputs() -> None:
    g = make_highvol_gate(18.0, ratio_threshold=1.1)
    assert g({"vix": 20.0, "implied_hist_ratio": 1.2}) == (True, "high vol")
    assert g({"vix": 15.0, "implied_hist_ratio": 2.0})[0] is False
    assert g({"vix": 20.0, "implied_hist_ratio": 1.0})[1].startswith("implied/hist")
    assert g({"implied_hist_ratio": 1.2}) == (False, "missing_vix")
    assert make_highvol_gate(18.0)({"vix": 19.0}) == (True, "high vol")


def test_hy_risk_refuses_impossible_weight() -> None:
    bad = PMDecision(direction="risk_on", net=1.0, requested_size=1.5, reason="x")
    with pytest.raises(RiskBoundsError):
        quant_risk("hy")({}, bad, Rules())


# --- full graph, determinism and traces -------------------------------------------------------


def _equity_event(sign: float, vix: float = 25.0) -> dict:
    return {"symbol": "ACME", "decision_ts": T, "vix": vix, "rv_20": 0.02,
            "react_norm": sign, "ret_20d_pre": sign}


def _equity_nodes():
    return make_nodes("equity", _unit(columns("equity")), PMParams(book="equity", band=0.5),
                      make_highvol_gate(18.0), asof_col="decision_ts")


def test_equity_book_end_to_end_and_deterministic(tmp_path: Path) -> None:
    nodes = _equity_nodes()
    out = run_event(nodes, Rules(), _equity_event(1.5))
    assert out["decision"].direction == "long" and out["final_size"] == pytest.approx(0.10)
    assert run_event(nodes, Rules(), _equity_event(1.5)) == out  # quant nodes: same in, same out
    short = run_event(nodes, Rules(), _equity_event(-1.5))
    calm = run_event(nodes, Rules(), _equity_event(1.5, vix=12.0))
    assert short["decision"].direction == "short"
    assert calm["no_trade"].startswith("gate:vix") and "bull" not in calm

    rows = [trace_row(s, book="E", event_id=f"e{i}", decision_ts=T, run_id="r1", rules=Rules())
            for i, s in enumerate((out, short, calm))]
    df = write_traces(rows, tmp_path / "traces.parquet")
    back = pl.read_parquet(tmp_path / "traces.parquet")
    assert back.equals(df) and back.height == 3
    assert back["path"][2] == "gate>no_trade"
    ev = evidence_table(back["bull_json"][0])
    assert set(ev["name"]) == {"react_norm", "ret_20d_pre"}


def test_hy_book_through_the_graph_without_a_gate() -> None:
    nodes = make_nodes("hy", _unit(columns("hy")), PMParams(book="hy", band=0.5),
                       make_highvol_gate(0.0), asof_col="decision_ts")
    week = {"decision_ts": T, "vix": 30.0, "prev_weight": 1.0, "spread_level": 0.0,
            "spread_chg_4w": 2.0, "hy_trend": -2.0, "vix_chg_4w": 2.0, "vix_level": 2.0,
            "move_level": 2.0}
    out = run_event(nodes, Rules(highvol_gate=False), week)
    assert out["decision"].direction == "risk_off"
    assert out["final_size"] == pytest.approx(0.5)  # limited to 1.0 - 0.5 this week
    assert run_event(nodes, ALL_OFF, week)["final_size"] == 0.0


def test_nodes_refuse_mismatched_params() -> None:
    with pytest.raises(ValueError, match="not equity"):
        make_nodes("equity", UNIT, PMParams(book="hy", band=0.1), make_highvol_gate(0.0),
                   asof_col="decision_ts")


def test_book_node_records_position_and_turnover_without_changing_size() -> None:
    """A1 (2026-12-08): the book node is the last node of every pass; it records the signed
    position and the turnover against the previous position and never changes a size."""
    nodes = _equity_nodes()
    long_ = run_event(nodes, Rules(), {**_equity_event(1.5), "prev_position": -0.05})
    assert long_["book"] == {"position": pytest.approx(0.10), "turnover": pytest.approx(0.15)}
    short = run_event(nodes, Rules(), _equity_event(-1.5))
    assert short["book"]["position"] == pytest.approx(-short["final_size"])
    assert "turnover" not in short["book"]  # no previous position given
    calm = run_event(nodes, Rules(), _equity_event(1.5, vix=12.0))
    assert "book" not in calm  # the gate's no_trade branch ends before the book
    hy = make_nodes("hy", _unit(columns("hy")), PMParams(book="hy", band=0.5),
                    make_highvol_gate(0.0), asof_col="decision_ts")
    week = {"decision_ts": T, "vix": 30.0, "prev_weight": 1.0, "spread_level": 0.0,
            "spread_chg_4w": 2.0, "hy_trend": -2.0, "vix_chg_4w": 2.0, "vix_level": 2.0,
            "move_level": 2.0}
    out = run_event(hy, Rules(highvol_gate=False), week)
    assert out["book"] == {"position": pytest.approx(0.5), "turnover": pytest.approx(0.5)}
