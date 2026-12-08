"""Control sign and the control-baseline table for text_features IC (synthetic numbers only)."""

from __future__ import annotations

import polars as pl
import pytest

from tc.analysis.text_ic import CONTROL_COLUMNS, baseline_table, feature_signs


def test_control_columns_carry_the_distance_sign() -> None:
    """Approved 2026-12-07: the control is 1 - cosine (a distance), sign -1 (Lazy Prices),
    not borrowed from any text_features score."""
    assert feature_signs(list(CONTROL_COLUMNS)) == {c: -1 for c in CONTROL_COLUMNS}
    assert feature_signs(["tone_change"]) == {"tone_change": 1}


def _ic_rows(names: list[str]) -> pl.DataFrame:
    return pl.DataFrame([{"feature": n, "groups": 10, "mean_ic": 0.01 * i, "std_ic": 0.1,
                          "t_stat": 0.5 * i, "hit_rate": 0.5} for i, n in enumerate(names)])


def test_baseline_table_puts_each_change_score_next_to_the_control() -> None:
    feats = ["guidance_change", "customer_concentration_change", "tone_change"]
    out = baseline_table(_ic_rows([*feats, *CONTROL_COLUMNS, "going_concern"]))
    assert out["feature"].to_list() == feats
    assert out["sim_change_mdna_mean_ic"].to_list() == [pytest.approx(0.04)] * 3
    assert "going_concern" not in out["feature"].to_list()


def test_baseline_table_needs_every_row() -> None:
    with pytest.raises(KeyError, match="sim_change_mdna"):
        baseline_table(_ic_rows(["guidance_change", "customer_concentration_change",
                                 "tone_change", "sim_change_risk_factors"]))
