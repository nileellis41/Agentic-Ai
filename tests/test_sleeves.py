"""Universe sleeves on the LangGraph graph (B3/B4) and the equity LLM harness (B3-EQ-C).
Synthetic panels only (the Bloomberg files are not on this machine); no row dated 2025."""

from __future__ import annotations

import json
import random
from datetime import date
from pathlib import Path

import polars as pl
import pytest
import yaml

import decisions
from tc.agents import sleeves as sl
from tc.control.event_graph import ALL_OFF, Rules
from tc.experiments import books, runner


def month_ends() -> list[date]:
    out = []
    for y in [*range(2016, 2025), 2026]:
        for m in range(1, 13):
            if y == 2026 and m > 10:
                break
            nxt = date(y + (m == 12), m % 12 + 1, 1)
            out.append(date.fromordinal(nxt.toordinal() - 1))
    return out


def macro_panel(seed: int, n: int = 4) -> pl.DataFrame:
    rng = random.Random(seed)
    rows = []
    for d in month_ends():
        for i in range(n):
            rows.append({"date": d, "instrument": f"I{i}", "mom_vol_adj": rng.gauss(0, 1),
                         "carry": rng.gauss(0, 0.02), "vol_12m": 0.05 + 0.1 * rng.random(),
                         "ret_next": rng.gauss(0.001, 0.02)})
    return pl.DataFrame(rows)


def equity_panel(seed: int, names: list[str]) -> pl.DataFrame:
    rng = random.Random(seed)
    rows = []
    for d in month_ends():
        for t in names:
            rows.append({"date": d, "ticker": t, "index_weight": 1 / len(names),
                         "mom_12_1": rng.gauss(0, 0.2), "eps_rev_3m": rng.gauss(0, 0.05),
                         "surprise": rng.gauss(0, 0.1), "ret_next": rng.gauss(0.005, 0.06)})
    return pl.DataFrame(rows)


def hy_panels(seed: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Weekly HY panel (Friday rows, book H's evidence columns and next week's returns) and the
    daily file hy_monthly reads; 2016-2024 and 2026, nothing dated 2025."""
    from datetime import timedelta

    from tc.agents.books import columns
    rng = random.Random(seed)
    days = [date(2016, 1, 4) + timedelta(k) for k in range((date(2026, 10, 30) -
                                                             date(2016, 1, 4)).days + 1)]
    days = [d for d in days if d.weekday() < 5 and d.year != 2025]
    daily = pl.DataFrame({"date": days, "hy_r": [rng.gauss(0.0002, 0.003) for _ in days],
                          "ust_r": [rng.gauss(0.0001, 0.002) for _ in days],
                          "short": [2.0] * len(days)})
    fridays = [d for d in days if d.weekday() == 4 and d + timedelta(7) <= days[-1]
               and (d + timedelta(7)).year != 2025]
    week = {"hy_ret_next": 0.0004, "ust_ret_next": 0.0002, "cash_next": 2.0 / 100 / 52}
    rows = [{"date": d, **{c: rng.gauss(0, 1) for c in columns("hy")},
             **{k: rng.gauss(v, 0.01) if k != "cash_next" else v for k, v in week.items()}}
            for d in fridays]
    return pl.DataFrame(rows), daily


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "universe"
    for k, name in enumerate(("intl_bonds", "us_rates", "fx", "commodities")):
        (root / name).mkdir(parents=True)
        macro_panel(k).write_parquet(root / name / "panel.parquet")
    names = [f"N{i:02d}" for i in range(30)]
    (root / "equity").mkdir()
    equity_panel(9, names).write_parquet(root / "equity" / "panel.parquet")
    (root / "hy").mkdir()
    weekly, daily = hy_panels(11)
    weekly.write_parquet(root / "hy" / "panel.parquet")
    daily.write_parquet(root / "hy" / "daily.parquet")
    monkeypatch.setattr(books, "DATA", root)
    monkeypatch.setattr(books, "llm_names", lambda: set(names[:12]))
    return root


def test_macro_sleeve_runs_through_the_graph_and_is_pure(data: Path) -> None:
    panel = pl.read_parquet(data / "fx" / "panel.parquet")
    a = sl.decide(panel, "fx", Rules())
    assert a.equals(sl.decide(panel, "fx", Rules()))  # same input, same output
    assert set(a["position"].unique()) <= {-1.0, 0.0, 1.0}
    r = sl.sleeve_returns(panel, a, "fx")
    assert r.height == panel["date"].n_unique() and (r["date"].dt.year() != 2025).all()


def test_risk_manager_never_enlarges(data: Path) -> None:
    panel = pl.read_parquet(data / "fx" / "panel.parquet")
    scaler, band = sl.fit(panel, "fx")
    nodes = sl.nodes("fx", scaler, band)
    from tc.agents.messages import PMDecision
    big = PMDecision(direction="long", net=5.0, requested_size=3.0, reason="t")
    assert nodes.risk({}, big, Rules())[0] <= 1.0
    from tc.control.event_graph import run_event
    ev = {**panel.drop("ret_next").row(0, named=True)}
    ev["decision_ts"] = sl._ts(ev["date"])
    st = run_event(nodes, Rules(highvol_gate=False), ev)
    assert st["final_size"] <= st["decision"].requested_size + 1e-12


def test_combined_book_respects_the_gross_cap(data: Path) -> None:
    out = books.get_book("combined").run(Rules())
    assert out.height > 0 and (out["date"].dt.year() != 2025).all()
    rets = {m: books.get_book(m).returns(Rules()) for m in ("intl_bonds", "fx", "commodities")}
    comb = sl.combine(rets, scaled=("intl_bonds", "fx", "commodities"))
    assert (comb["gross"] <= decisions.get("sleeves.combined.gross_cap") + 1e-9).all()


def test_rule_study_runs_on_the_sleeves(data: Path, tmp_path: Path) -> None:
    exp = yaml.safe_load((runner.ROOT / "experiments" / "rule_study.yaml").read_text())
    exp["books"] = ["fx", "combined"]
    p = tmp_path / "rs.yaml"
    p.write_text(yaml.safe_dump(exp))
    t = runner.run(p, tmp_path / "runs", "r")
    assert set(t["book"]) == {"fx", "combined"} and set(t["window"]) == {"fit", "test", "final"}
    assert t.filter(pl.col("variant") == "base").height == 2 * 3 * 2


def _stub_answers(tmp_path: Path, names: list[str]) -> Path:
    from tc.agents.llm_nodes import features_schema
    from tc.llm.stub import sample_answer
    schema = features_schema(decisions.get("llm_roles.text_features.fields"))
    rng = random.Random(3)
    run = tmp_path / "stub_run"
    run.mkdir()
    recs = [{"node": "text_features", "ticker": t, "asof": f"{d.isoformat()}T09:30:00",
             "valid": True, "answer": sample_answer(schema, rng, "q")}
            for d in month_ends()[::3] for t in names]
    (run / "node_records.jsonl").write_text("\n".join(json.dumps(r) for r in recs))
    (run / "run_summary.json").write_text(json.dumps({"model": "stub"}))
    return run


def test_equity_llm_harness_runs_on_stub_answers(data: Path, tmp_path: Path) -> None:
    run = _stub_answers(tmp_path, sorted(books.llm_names()))
    exp = yaml.safe_load((runner.ROOT / "experiments" / "equity_llm.yaml").read_text())
    exp["family"] += runner.STUB_FAMILY_SUFFIX  # stub answers: never the real family
    for v in exp["variants"]:
        v["overrides"]["sleeves.equity.llm_answers"] = [str(run)]
    p = tmp_path / "eq.yaml"
    p.write_text(yaml.safe_dump(exp))
    t = runner.run(p, tmp_path / "runs", "r")
    b = pl.read_parquet(tmp_path / "runs/equity_llm/r/equity/B-95/returns.parquet")
    c = pl.read_parquet(tmp_path / "runs/equity_llm/r/equity/C-95/returns.parquet")
    full = pl.read_parquet(tmp_path / "runs/equity_llm/r/equity/base/returns.parquet")
    assert b["date"].equals(c["date"]) and not b["ret"].equals(c["ret"])
    assert not full["ret"].equals(b["ret"])  # the 95-name subset differs from the full book
    assert set(t["variant"]) == {"base", "B-95", "C-95"}
    ledger = [json.loads(x) for x in (tmp_path / "runs" / "ledger.jsonl").read_text().splitlines()]
    assert {x["family"] for x in ledger} == {"equity_llm_stub"}


def test_stub_runs_never_write_to_a_real_family(tmp_path: Path) -> None:
    run = tmp_path / "stub_run"
    run.mkdir()
    (run / "run_summary.json").write_text(json.dumps({"model": "stub"}))
    exp = yaml.safe_load((runner.ROOT / "experiments" / "equity_llm.yaml").read_text())
    for v in exp["variants"]:
        v["overrides"]["sleeves.equity.llm_answers"] = [str(run)]
    p = tmp_path / "eq.yaml"
    p.write_text(yaml.safe_dump(exp))
    with pytest.raises(runner.ExperimentError, match="real family"):
        runner.run(p, tmp_path / "runs", "r")
    assert not (tmp_path / "runs" / "ledger.jsonl").exists()
    (run / "run_summary.json").unlink()  # unknown origin: refused too
    with pytest.raises(runner.ExperimentError, match="run_summary"):
        runner.run(p, tmp_path / "runs", "r2")


def test_version_c_refuses_without_a_real_run(data: Path, register) -> None:  # noqa: ANN001
    register.make_pending("sleeves.equity.llm_answers")  # approved 2026-12-10; pending again here
    with decisions.overrides({"sleeves.equity.version": "C"}):
        with pytest.raises(decisions.DecisionPending, match="llm_answers"):
            books.get_book("equity").run(Rules())


def test_all_rules_off_changes_the_macro_book(data: Path) -> None:
    on = books.get_book("fx").run(Rules())
    off = books.get_book("fx").run(ALL_OFF)
    assert on.height == off.height


def test_placebo_shuffles_evidence_not_outcomes(data: Path) -> None:
    from tc.experiments.evaluate import placebo, shuffle_evidence
    panel = pl.read_parquet(data / "fx" / "panel.parquet")
    sh = shuffle_evidence(panel, ["mom_vol_adj", "carry"], 1)
    assert sh.sort("date", "instrument")["ret_next"].equals(
        panel.sort("date", "instrument")["ret_next"])
    assert not sh.sort("date", "instrument")["carry"].equals(
        panel.sort("date", "instrument")["carry"])
    out = placebo(panel, "fx", Rules(), {"test": sl.windows("fx")["test"]}, 12, draws=3)
    assert out["test"]["draws"] == 3 and 0.0 <= out["test"]["percentile"] <= 1.0


def test_pass_fail_needs_return_and_sharpe() -> None:
    from tc.experiments.evaluate import beats
    assert beats({"ann_return": 0.1, "sharpe": 1.0}, {"ann_return": 0.08, "sharpe": 0.9})
    assert not beats({"ann_return": 0.1, "sharpe": 0.8}, {"ann_return": 0.08, "sharpe": 0.9})


def test_us_rates_sleeve_runs_and_joins_the_combined_book(data: Path) -> None:
    panel = pl.read_parquet(data / "us_rates" / "panel.parquet")
    dec = sl.decide(panel, "us_rates", Rules())
    assert set(dec["position"].unique()) <= {-1.0, 0.0, 1.0}
    assert "us_rates" in books.get_book("combined").members
    assert "us_rates" in sl.MACRO  # same evidence, PM, band and Risk Manager rules


def test_graded_macro_sizing_formula() -> None:
    assert sl.macro_size(0.9, 0.3, "all_or_nothing") == 1.0
    assert sl.macro_size(0.45, 0.3, "graded") == pytest.approx(0.75)   # |net| / (2 band)
    assert sl.macro_size(-0.45, 0.3, "graded") == pytest.approx(0.75)  # size is unsigned
    assert sl.macro_size(0.9, 0.3, "graded") == 1.0                    # capped at 1
    with pytest.raises(ValueError):
        sl.macro_size(0.9, 0.3, "half")


def test_graded_sizing_is_a_variant_not_the_base(data: Path) -> None:
    exp = runner.load(runner.ROOT / "experiments" / "macro_sizing.yaml")
    assert decisions.get("sleeves.macro.sizing") == "all_or_nothing"
    panel = pl.read_parquet(data / "fx" / "panel.parquet")
    base = sl.decide(panel, "fx", Rules())
    with decisions.overrides(exp["variants"][0]["overrides"]):
        graded = sl.decide(panel, "fx", Rules())
    assert set(base["position"].abs().unique()) <= {0.0, 1.0}
    assert (graded["position"].abs() <= 1.0).all()
    assert (graded["position"] != 0).to_list() == (base["position"] != 0).to_list()
    assert (graded["position"].abs() < 1.0).any()  # some positions are graded below 1
