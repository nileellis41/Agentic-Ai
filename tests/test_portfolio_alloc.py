"""Held books F and M (tc.portfolio.legacy.alloc): drift rebalancing, costs, no look-ahead, 2025 gap."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
import pytest
import yaml

from tc.portfolio.legacy import alloc as al

REPO = Path(__file__).resolve().parents[1]


def _panel(n_days: int = 700, n: int = 40, seed: int = 0) -> al.Panel:
    rng = np.random.default_rng(seed)
    dates = np.array([np.datetime64("2018-01-01") + np.timedelta64(i, "D") for i in range(n_days)])
    vols = np.linspace(0.005, 0.03, n)
    ret = rng.normal(0.0004, vols, size=(n_days, n))
    return al.Panel(
        dates=dates,
        names=[f"S{i}" for i in range(n)],
        ret=ret,
        cash=np.full(n_days, 0.0001),
        bench=ret.mean(axis=1),
        bench_name="EW",
    )


def test_no_trade_inside_tolerance_and_initial_cost() -> None:
    p = _panel()
    w = np.full(len(p.names), 1 / len(p.names))
    res = al.simulate(p, al.target_static(w), 300, 320, tol=0.99, cost=0.001)
    assert res.rebalances == []
    exp0 = float(w @ p.ret[300]) - 0.001 * 1.0
    assert res.ret[0] == pytest.approx(exp0)


def test_breach_trades_at_next_close_with_cost() -> None:
    p = _panel()
    n = len(p.names)
    a, b = np.full(n, 1 / n), np.zeros(n)
    b[0] = 1.0

    def tgt(t: int) -> np.ndarray:
        return a if t < 310 else b

    res = al.simulate(p, tgt, 300, 320, tol=0.10, cost=0.001)
    assert res.rebalances[0] == 311  # breach seen at close 310, traded at close 311
    np.testing.assert_allclose(res.weights[11], b)  # day index 311 - 300


def test_targets_use_no_future_data() -> None:
    p = _panel()
    fc = al.FactorCfg(mom_lookback=252, mom_skip=21, vol_lookback=252, vol_min_obs=200, top_n=10)
    rc = al.RiskParityCfg(
        vol_lookback=63,
        trend_lookback=200,
        trend_cut=0.5,
        static_window=(date(2018, 1, 1), date(2018, 12, 31)),
    )
    t = 400
    future = p.ret.copy()
    future[t + 1 :] *= -5  # rewrite everything after t
    p2 = al.Panel(p.dates, p.names, future, p.cash, p.bench, p.bench_name)
    for make in (
        lambda x: al.target_factor(x, fc, 0.10, 63),
        lambda x: al.target_risk_parity(x, rc, 0.08, 63),
    ):
        np.testing.assert_allclose(make(p)(t), make(p2)(t))
    w = al.target_factor(p, fc, 1.0, 63)(t)
    assert (w > 0).sum() == 10 and w.sum() == pytest.approx(1.0)


def test_vol_target_scales_down_never_up() -> None:
    p = _panel()
    rc = al.RiskParityCfg(
        vol_lookback=63,
        trend_lookback=200,
        trend_cut=0.5,
        static_window=(date(2018, 1, 1), date(2018, 12, 31)),
    )
    w = al.target_risk_parity(p, rc, 0.0001, 63)(400)
    assert 0 < w.sum() < 0.05
    assert al.target_risk_parity(p, rc, 10.0, 63)(400).sum() <= 1.0 + 1e-12


def test_drop_sealed_removes_2025_and_the_gap_return() -> None:
    df = pl.DataFrame(
        {
            "date": [date(2024, 12, 31), date(2025, 6, 2), date(2026, 1, 2), date(2026, 1, 5)],
            "x": [0.01, 0.02, 0.03, 0.04],
        }
    )
    out = al.drop_sealed(df, ["x"])
    assert out["date"].dt.year().to_list() == [2024, 2026, 2026]
    assert out["x"].to_list() == [0.01, None, 0.04]


def test_equal_weight_survives_the_gap_day() -> None:
    p = _panel()
    ret = p.ret.copy()
    ret[350] = np.nan  # the day after the gap is null for every name
    p2 = al.Panel(p.dates, p.names, ret, p.cash, p.bench, p.bench_name)
    assert al.target_equal(p2)(350).sum() == pytest.approx(1.0)


def _ctx(tmp: Path) -> al.AllocCtx:
    for f in (*al.FROZEN_CODE, "docs/portfolio_prereg.md", "config/alloc.yaml"):
        (tmp / f).parent.mkdir(parents=True, exist_ok=True)
        src = REPO / f.replace("tc/portfolio/", "tc/portfolio/legacy/")  # moved 2026-12-08
        shutil.copy(src if src.is_file() else REPO / f, tmp / f)
    return al.AllocCtx(root=tmp, cfg=al.load_alloc_cfg(tmp / "config" / "alloc.yaml"))


def test_refusals(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    with pytest.raises(al.AllocFrozenError, match="not frozen"):
        al.run(ctx, "F", "test", panel=_panel())
    al.freeze(ctx, "F")
    with pytest.raises(al.AllocFrozenError, match="already frozen"):
        al.freeze(ctx, "F")
    with pytest.raises(al.AllocFrozenError, match="test period before"):
        al.run(ctx, "F", "final", panel=_panel())
    raw = yaml.safe_load((tmp_path / "config" / "alloc.yaml").read_text(encoding="utf-8"))
    raw["books"]["F"]["factor"]["top_n"] = 20
    (tmp_path / "config" / "alloc.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    ctx2 = al.AllocCtx(root=tmp_path, cfg=al.load_alloc_cfg(tmp_path / "config" / "alloc.yaml"))
    with pytest.raises(al.AllocFrozenError, match="config books.F"):
        al.run(ctx2, "F", "test", panel=_panel())


def test_sealed_period_refused(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    raw = yaml.safe_load((tmp_path / "config" / "alloc.yaml").read_text(encoding="utf-8"))
    raw["books"]["M"]["periods"]["test"] = ["2020-01-01", "2025-03-31"]
    (tmp_path / "config" / "alloc.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="sealed"):
        al.load_alloc_cfg(tmp_path / "config" / "alloc.yaml")
    assert ctx  # the original config loaded fine
