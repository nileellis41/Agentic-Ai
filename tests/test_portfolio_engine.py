"""Book pipeline (tc.portfolio.engine) on synthetic panels: order of work, refusals, arithmetic."""

from __future__ import annotations

import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest
import yaml

import decisions
from tc.agents.books import columns
from tc.portfolio import engine as eng

REPO = Path(__file__).resolve().parents[1]


def _ctx(tmp: Path, mutate=None) -> eng.Ctx:  # noqa: ANN001
    for f in (*eng.FROZEN_CODE, "docs/portfolio_prereg.md"):
        (tmp / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / f, tmp / f)
    raw = yaml.safe_load((REPO / "config" / "portfolio.yaml").read_text(encoding="utf-8"))
    if mutate:
        mutate(raw)
    cfg_path = tmp / "config" / "portfolio.yaml"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return eng.Ctx(root=tmp, cfg=eng.load_portfolio_cfg(cfg_path), cfg_path=cfg_path)


def _vix(ctx: eng.Ctx) -> None:
    days = pl.date_range(date(2015, 1, 1), date(2026, 12, 31), "1d", eager=True)
    rng = np.random.default_rng(0)
    pl.DataFrame({"date": days, "vix": 15 + 5 * rng.random(len(days))}).write_parquet(
        _mk(ctx.panels) / "vix_daily.parquet"
    )


def _mk(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def _panel_o(ctx: eng.Ctx, *, edge: float) -> None:
    """Events 2024 and 2026; `edge` > 0 makes long-vol trades win when Bull's case is strong."""
    rng = np.random.default_rng(1)
    rows = []
    for y in (2024, 2026):
        for i in range(200):
            ts = datetime(y, 1, 2, 16) + timedelta(days=int(i * 1.7))
            x = {c: float(rng.normal()) for c in columns("options")}
            x["implied_hist_ratio"] = float(1 + abs(rng.normal()) * 0.3)
            sig = x["fcst_over_implied"] + x["vix_chg_5d"] + x["term_slope"]
            rows.append(
                {
                    "event_id": f"{y}-{i}",
                    "decision_ts": ts,
                    "exit_date": (ts + timedelta(days=1)).date(),
                    **x,
                    "vix": 30.0,
                    "ret_long": edge * sig + float(rng.normal()) * 0.1,
                    "ret_short": -edge * sig + float(rng.normal()) * 0.1,
                    "ret_long_stress": edge * sig - 0.05,
                    "ret_short_stress": -edge * sig - 0.05,
                }
            )
    pl.DataFrame(rows).write_parquet(_mk(ctx.panels) / "panel_O.parquet")


def test_order_of_work_and_gate(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _vix(ctx)
    _panel_o(ctx, edge=0.3)
    with pytest.raises(eng.FrozenError, match="not frozen"):
        eng.fit(ctx, "O")
    eng.freeze(ctx, "O")
    with pytest.raises(eng.FrozenError, match="already frozen"):
        eng.freeze(ctx, "O")
    with pytest.raises(eng.FrozenError, match="not fit"):
        eng.run(ctx, "O", "fit")
    f = eng.fit(ctx, "O")
    assert f.vix_threshold is not None and f.ratio_threshold is not None and f.band > 0
    with pytest.raises(eng.FrozenError, match="gate has not passed"):
        eng.run(ctx, "O", "final")
    s = eng.run(ctx, "O", "fit")
    assert s["final_gate"]["passed"] is True
    assert s["trades"]["n_trades"] >= 25 and s["trades"]["mean"] > 0
    s26 = eng.run(ctx, "O", "final")
    assert s26["window"] == ["2026-01-01", "2026-12-31"]
    # the dashboard reads what the run wrote
    from tc.app_data import AppPaths, load_books

    books = load_books(AppPaths(tmp_path))
    assert set(books["book_id"].unique()) == {"O_fit", "O_final"}
    assert set(books.columns) >= {"date", "series", "ret"}


def test_failed_gate_keeps_2026_unscored(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _vix(ctx)
    _panel_o(ctx, edge=-0.3)  # the rules point the wrong way: the book loses
    eng.freeze(ctx, "O")
    eng.fit(ctx, "O")
    s = eng.run(ctx, "O", "fit")
    assert s["final_gate"]["passed"] is False
    with pytest.raises(eng.FrozenError, match="gate has not passed"):
        eng.run(ctx, "O", "final")


def test_fit_never_sees_outcomes(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _vix(ctx)
    _panel_o(ctx, edge=0.3)
    eng.freeze(ctx, "O")
    f1 = eng.fit(ctx, "O")
    p = pl.read_parquet(ctx.panels / "panel_O.parquet")
    p.with_columns(
        pl.lit(999.0).alias("ret_long"), pl.lit(-999.0).alias("ret_short")
    ).write_parquet(ctx.panels / "panel_O.parquet")
    assert eng.fit(ctx, "O") == f1


def test_changed_inputs_refuse(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _vix(ctx)
    _panel_o(ctx, edge=0.3)
    eng.freeze(ctx, "O")
    eng.fit(ctx, "O")
    prereg = tmp_path / "docs" / "portfolio_prereg.md"
    text = prereg.read_text(encoding="utf-8")
    # editing book H's section does not touch book O's freeze ...
    prereg.write_text(text.replace("## 3. Book H", "## 3. Book H (edited)"), encoding="utf-8")
    eng.run(ctx, "O", "fit")
    # ... editing book O's section does
    prereg.write_text(text.replace("## 2. Book O", "## 2. Book O (edited)"), encoding="utf-8")
    with pytest.raises(eng.FrozenError, match="changed"):
        eng.run(ctx, "O", "fit")


def test_config_change_refuses(tmp_path: Path, register) -> None:  # noqa: ANN001
    ctx = _ctx(tmp_path)
    _vix(ctx)
    _panel_o(ctx, edge=0.3)
    eng.freeze(ctx, "O")
    register.set({"pm.options.premium_at_risk": 0.02})  # a register change after the freeze
    ctx2 = _ctx(tmp_path)
    with pytest.raises(eng.FrozenError, match="config books.O"):
        eng.fit(ctx2, "O")


def test_sealed_year_window_refused(tmp_path: Path, register) -> None:  # noqa: ANN001
    register.set({"book_builder.E.windows": {"fit": ["2017-01-01", "2019-12-31"],
                                             "test": ["2020-01-01", "2025-06-30"]}})
    with pytest.raises(ValueError, match="sealed"):
        _ctx(tmp_path)


def test_tunable_left_in_yaml_is_refused(tmp_path: Path) -> None:
    def stale(raw: dict) -> None:
        raw["books"]["E"]["cost_bp"] = 12

    with pytest.raises(eng.RegisterFieldInYamlError, match="cost_bp"):
        _ctx(tmp_path, stale)


def test_costs_from_evaluation_except_options(tmp_path: Path) -> None:
    books = _ctx(tmp_path).cfg.books
    assert (books["E"].cost_bp, books["E"].stress_cost_bp) == (10, 20)
    assert (books["H"].cost_bp, books["H"].stress_cost_bp) == (10, 20)
    assert (books["O"].cost_bp, books["O"].stress_cost_bp) == (0.0, 0.0)


def test_book_builder_refuses_while_values_need_signoff(tmp_path: Path, register) -> None:  # noqa: ANN001
    register.make_pending("book_builder.E.windows")
    with pytest.raises(decisions.DecisionPending):
        _ctx(tmp_path)


def test_rules_off_needs_primary_first(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _vix(ctx)
    _panel_o(ctx, edge=0.3)
    eng.freeze(ctx, "O")
    eng.fit(ctx, "O")
    with pytest.raises(eng.FrozenError, match="after the primary"):
        eng.run(ctx, "O", "fit", rules_off=("pm_limits",))
    eng.run(ctx, "O", "fit")
    s = eng.run(ctx, "O", "fit", rules_off=("pm_limits",))
    assert s["rules_off"] == ["pm_limits"] and "final_gate" not in s


def _panel_h(ctx: eng.Ctx) -> None:
    rng = np.random.default_rng(2)
    rows = []
    d = datetime(1998, 1, 2, 16)
    i = 0
    while d.year <= 2026:
        if d.year != 2025:
            x = {c: float(rng.normal()) for c in columns("hy")}
            rows.append(
                {
                    "event_id": f"W{i}",
                    "decision_ts": d,
                    "exit_date": (d + timedelta(days=7)).date(),
                    **x,
                    "ret_hy_fwd": float(rng.normal(0.001, 0.01)),
                    "ret_tsy_fwd": float(rng.normal(0.0005, 0.004)),
                }
            )
        d += timedelta(days=7)
        i += 1
    pl.DataFrame(rows).write_parquet(_mk(ctx.panels) / "panel_H.parquet")


def test_hy_weights_limits_and_costs(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    _panel_h(ctx)
    eng.freeze(ctx, "H")
    eng.fit(ctx, "H")
    with pytest.raises(eng.FrozenError, match="test window before"):
        eng.run(ctx, "H", "final")
    s = eng.run(ctx, "H", "test")
    assert "pass_test" in s and 0 <= s["pass_test"]["p"] <= 1
    assert s["n_dropped_exit_in_sealed_year"] == 1  # last 2024 week pays out in 2025: dropped
    assert (
        pl.read_parquet(ctx.out / "trades" / "H_test.parquet")["exit_date"].dt.year().max() == 2024
    )
    t = pl.read_parquet(ctx.out / "trades" / "H_test.parquet")
    w = t["size"].to_list()
    assert all(0 <= x <= 1 for x in w)
    prev = [1.0, *w[:-1]]
    assert all(abs(a - b) <= 0.5 + 1e-12 for a, b in zip(w, prev, strict=True))  # max change
    exp = [
        wi * h + (1 - wi) * s_ - 10e-4 * abs(wi - pv)  # evaluation.costs_bp = 10
        for wi, h, s_, pv in zip(w, t["ret_hy_fwd"], t["ret_tsy_fwd"], prev, strict=True)
    ]
    assert np.allclose(t["contrib"].to_numpy(), exp)
    eng.run(ctx, "H", "final")


def test_equity_short_sign_and_gross_cap(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    bc = ctx.cfg.books["E"]
    ts = datetime(2020, 3, 2, 16)
    dec = pl.DataFrame(
        {
            "event_id": ["a", "b", "c"],
            "direction": ["long", "short", "short"],
            "size": [0.6, 0.6, 0.0],
        }
    )
    rows = pl.DataFrame(
        {
            "event_id": ["a", "b", "c"],
            "decision_ts": [ts] * 3,
            "exit_date": [date(2020, 3, 3)] * 3,
            "ret_trade": [0.02, 0.03, 0.5],
        }
    )
    out = eng.trade_pnl(bc, dec, rows, stress=False).sort("event_id")
    assert out["size"].to_list() == pytest.approx([0.5, 0.5, 0.0])  # gross 1.2 -> 1.0
    assert out["unit"].to_list()[:2] == pytest.approx([0.02 - 0.0010, -0.03 - 0.0010])  # 10 bp
    assert out["contrib"].to_list()[2] == 0.0
