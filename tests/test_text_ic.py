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


# --- monthly minimum (step 5) and skipped-tail control IC (item 38), synthetic data only --------


def _synthetic(n_months: int = 6, per_month: int = 12, seed: int = 3):  # noqa: ANN202
    """Filings whose control column is (minus) the outcome plus noise: signed IC clearly > 0."""
    import random
    from datetime import date
    rng = random.Random(seed)
    rows, outs = [], []
    for m in range(n_months):
        for k in range(per_month):
            acc, d, t = f"acc{m}-{k}", date(2018, 1 + m, 2 + k), f"T{k}"
            y = rng.gauss(0, 1)
            rows.append({"accession": acc, "sim_change_risk_factors": -y + rng.gauss(0, 0.3),
                         "sim_change_mdna": rng.gauss(0, 1)})
            outs.append({"event_id": acc, "date": d, "ticker": t, "fwd_ret_60d": y,
                         "status": "ok"})
    return pl.DataFrame(rows), pl.DataFrame(outs)


def test_months_below_the_minimum_are_skipped_and_counted() -> None:
    from tc.analysis.text_ic import control_features, score_ic
    control, outcomes = _synthetic(n_months=4, per_month=12)
    thin = outcomes.filter(pl.col("date").dt.month() == 4).head(9)  # 9 < 10 in April
    outcomes = pl.concat([outcomes.filter(pl.col("date").dt.month() != 4), thin])
    ic = score_ic(control_features(control, outcomes), outcomes)
    row = ic.filter(pl.col("feature") == "sim_change_risk_factors").row(0, named=True)
    assert row["groups"] == 3 and row["groups_below_min"] == 1
    assert row["mean_ic"] > 0.8  # signed: the control is a distance (sign -1)


def test_skipped_tail_control_ic_splits_run_and_skipped() -> None:
    from tc.analysis.text_ic import skipped_tail_control_ic
    control, outcomes = _synthetic(n_months=6, per_month=24)
    runs = outcomes.select("event_id").with_columns(
        (pl.int_range(pl.len()) % 2 == 0).alias("runs"))
    out = skipped_tail_control_ic(control, outcomes, runs)
    assert sorted(set(out["subset"])) == ["runs", "skipped_over_limit"]
    assert set(out["filings"]) == {72}
    r = out.filter(pl.col("feature") == "sim_change_risk_factors")
    assert (r["mean_ic"] > 0.8).all() and set(r["groups"]) == {6}
