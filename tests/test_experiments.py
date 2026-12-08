"""Experiment runner (A4): rules as configuration. Synthetic book only."""

from __future__ import annotations

import hashlib
from pathlib import Path

import polars as pl
import pytest
import yaml

import decisions
from tc.control.event_graph import Rules
from tc.experiments import runner
from tc.experiments.books import BookDataMissingError
from tc.experiments.metrics import deflated_sharpe

ALL_ON = {k: True for k in Rules.model_fields}


def _exp(tmp_path: Path, variants: list[dict], name: str = "t") -> Path:
    p = tmp_path / f"{name}.yaml"
    p.write_text(yaml.safe_dump({"name": name, "family": "fam", "books": ["synthetic_hy"],
                                 "variants": variants}), encoding="utf-8")
    return p


def test_all_rules_on_variant_reproduces_the_base_run(tmp_path: Path) -> None:
    exp = _exp(tmp_path, [{"name": "all_on", "rules": {**ALL_ON, "highvol_gate": True}},
                          {"name": "all_off", "rules": {k: False for k in ALL_ON}}])
    table = runner.run(exp, tmp_path / "runs", "r1")
    base = pl.read_parquet(tmp_path / "runs/t/r1/synthetic_hy/base/returns.parquet")
    on = pl.read_parquet(tmp_path / "runs/t/r1/synthetic_hy/all_on/returns.parquet")
    off = pl.read_parquet(tmp_path / "runs/t/r1/synthetic_hy/all_off/returns.parquet")
    assert base.equals(on) and not base.equals(off)
    assert set(table["cost_bp"]) == {10.0, 20.0} and set(table["window"]) == {"fit", "test"}
    for c in ("ann_return", "ann_vol", "sharpe", "deflated_sharpe", "max_drawdown",
              "turnover_per_year", "trades"):
        assert c in table.columns


def test_integrity_rules_and_keys_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="point_in_time"):
        runner.load(_exp(tmp_path, [{"name": "x", "rules": {"point_in_time": False}}]))
    with pytest.raises(decisions.IntegrityOverrideError, match="sealed_year"):
        runner.load(_exp(tmp_path, [{"name": "x", "overrides": {"evaluation.sealed_year": 2030}}]))
    with pytest.raises(decisions.IntegrityOverrideError):
        with decisions.overrides({"llm_client.temperature": 1.0}):
            pass
    with pytest.raises(decisions.DecisionPending, match="not in the register"):
        with decisions.overrides({"risk.no_such_key": 1}):
            pass


def test_overrides_apply_inside_the_run_only(tmp_path: Path) -> None:
    before = hashlib.sha256(Path(decisions.REGISTER).read_bytes()).hexdigest()
    with decisions.overrides({"risk.cut_fractions": [0.0, 0.25, 0.5]}):
        assert decisions.get("risk.cut_fractions") == [0.0, 0.25, 0.5]
    assert decisions.get("risk.cut_fractions") == [0.0, 0.5]
    assert hashlib.sha256(Path(decisions.REGISTER).read_bytes()).hexdigest() == before


def test_deflated_sharpe_counts_every_variant_ever_run(tmp_path: Path) -> None:
    exp = _exp(tmp_path, [{"name": "off", "rules": {"size_only_shrinks": False}}])
    t1 = runner.run(exp, tmp_path / "runs", "a")
    t2 = runner.run(exp, tmp_path / "runs", "b")
    assert set(t1["trials"]) == {2} and set(t2["trials"]) == {4}  # base + off, twice
    with pytest.raises(FileExistsError):
        runner.run(exp, tmp_path / "runs", "a")  # a run is never overwritten
    sr = 0.1
    assert deflated_sharpe(sr, 200, 0.0, 3.0, [0.1]) > deflated_sharpe(
        sr, 200, 0.0, 3.0, [0.1, 0.05, 0.2, -0.05, 0.15])


def test_every_decision_rule_is_switchable(tmp_path: Path) -> None:
    for k in Rules.model_fields:
        assert runner.rules_for({"name": "x", "rules": {k: False}}).off() == (k,)


def test_sleeves_refuse_without_data(tmp_path: Path) -> None:
    from tc.experiments.books import HYSleeve, Sleeve
    empty = tmp_path / "universe"  # an empty data directory, whatever this machine holds
    empty.mkdir()
    for name in ("fx", "us_rates", "intl_bonds", "commodities", "equity"):
        with pytest.raises(BookDataMissingError, match="Bloomberg"):
            Sleeve(name, data=empty).run(Rules())
    with pytest.raises(BookDataMissingError):
        HYSleeve(data=empty).run(Rules())


def test_shipped_rule_study_is_valid() -> None:
    exp = runner.load(runner.ROOT / "experiments" / "rule_study.yaml")
    assert [v["name"] for v in exp["variants"]][0] == "all_off"
    assert len(exp["variants"]) == 1 + len(Rules.model_fields)


def test_register_values_are_copies() -> None:
    v = decisions.get("risk.cut_fractions")
    v.append(9.9)
    assert decisions.get("risk.cut_fractions") == [0.0, 0.5]
