"""Auditor helpers: residuals, masking, counterfactuals, probes, score, sample-level tests."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import polars as pl
import pytest

from tc.agents.auditor import (
    audit_event,
    counterfactual_flag,
    masking_flag,
    olmo_seen_labels,
    recall_flag,
)
from tc.audit.counterfactual import (
    CounterfactualError,
    CounterfactualMeta,
    Flip,
    counterfactual,
    figure_direction,
)
from tc.audit.mask import (
    Figure,
    IdentifierSurvivedError,
    MaskMeta,
    assert_masked,
    load_mask_meta,
    mask,
)
from tc.audit.residual import add_residuals, fit_residual_model, solve_ols
from tc.audit.score import (
    ProbeFlags,
    Thresholds,
    contamination_score,
    fit_thresholds,
    load_thresholds,
    m_contam,
    save_thresholds,
)
from tc.audit.stats import (
    cluster_bootstrap,
    coverage_dose_response,
    hit_rate,
    information_coefficient,
    measured_cutoff,
    premium,
    recall_ladder,
)
from tc.llm.backend import Completion, Message

META = MaskMeta(
    ticker="ACME", names=("ACME Corporation", "ACME Corp", "ACME"), products=("RoadRunner",),
    executives=("Jane Doe",), figures=(Figure(5.1e9, 4.9e9),),
)


@pytest.mark.parametrize(
    ("text", "gone"),
    [
        ("ACME Corporation reported results", "ACME"),
        ("acme corp beat", "acme"),
        ("(NYSE: ACME) today", "ACME"),
        ("RoadRunner sales rose", "RoadRunner"),
        ("said CEO Jane Doe", "Jane"),
        ("for the quarter ended June 30, 2019", "2019"),
        ("on July 23, 2019 the", "July"),
        ("in July 2019 the", "July"),
        ("Q2 2019 results", "Q2"),
        ("second quarter results", "second quarter"),
        ("second-quarter results", "second-quarter"),
        ("FY2019 outlook", "FY2019"),
        ("fiscal 2019 outlook", "2019"),
        ("dated 07/23/2019", "07/23"),
        ("dated 2019-07-23", "2019-07-23"),
        ("see www.acme.com/ir", "acme"),
        ("email ir@acme.com", "acme"),
    ],
)
def test_no_identifier_survives(text: str, gone: str) -> None:
    out = mask(text, META)
    assert gone.lower() not in out.lower()
    assert_masked(out, META)


def test_ticker_is_case_sensitive() -> None:
    meta = MaskMeta(ticker="ALL", names=(), products=(), executives=())
    assert mask("ALL rose, as did all peers", meta) == "[COMPANY] rose, as did all peers"


def test_known_dollars_become_growth_and_others_are_hidden() -> None:
    out = mask("Revenue was $5.1 billion. Cash was $812 million. | 12,345 | 7.5% |", META)
    assert "+4.1% vs. prior quarter" in out
    assert "$" not in out and "812" not in out and "12,345" not in out and "7.5%" in out


def test_assert_masked_raises_on_survivor() -> None:
    with pytest.raises(IdentifierSurvivedError):
        assert_masked("ACME in 2019", META)


def test_mask_meta_must_exist(tmp_path: Path) -> None:
    path = tmp_path / "m.yaml"
    with pytest.raises(FileNotFoundError):
        load_mask_meta(path, "ACME")
    path.write_text("ACME: {names: [ACME Corp], products: [], executives: []}\n", encoding="utf-8")
    assert load_mask_meta(path, "ACME").names == ("ACME Corp",)
    with pytest.raises(LookupError):
        load_mask_meta(path, "OTHER")


CF = CounterfactualMeta(eps_actual=1.42, eps_estimated=1.30, revenue_actual=5.1e9,
                        revenue_estimated=5.0e9)


def test_counterfactual_flips_figures_coherently() -> None:
    text = "EPS of $1.42 beat estimates. Revenue was $5.10 billion. The company raised guidance."
    out = counterfactual(text, CF, Flip())
    assert "$1.18" in out and "$4.90 billion" in out
    assert "$1.42" not in out and "$5.10 billion" not in out
    assert "missed" in out and "lowered guidance" in out
    assert figure_direction(CF) == -1


def test_counterfactual_refuses_when_figures_are_absent() -> None:
    with pytest.raises(CounterfactualError):
        counterfactual("Results were strong.", CF, Flip())


def test_counterfactual_refuses_non_positive_figures() -> None:
    meta = CounterfactualMeta(2.0, 0.5, 5.1e9, 5.0e9)
    with pytest.raises(CounterfactualError):
        counterfactual("EPS $2.00, revenue $5.10 billion", meta, Flip())


def test_figure_replacement_does_not_touch_longer_numbers() -> None:
    text = "EPS $1.42 and $1.425 adjusted. Revenue $5.10 billion."
    assert "$1.425" in counterfactual(text, CF, Flip())


def test_solve_ols_recovers_coefficients() -> None:
    rows = [[1.0, float(i)] for i in range(6)]
    assert solve_ols(rows, [2 + 3 * r[1] for r in rows]) == pytest.approx([2.0, 3.0])
    with pytest.raises(ValueError, match="singular"):
        solve_ols([[1.0, 1.0], [1.0, 1.0], [1.0, 1.0]], [1.0, 2.0, 3.0])


def test_residual_removes_baseline_and_keeps_nulls() -> None:
    df = pl.DataFrame({
        "score": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7],
        "sue": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, None],
        "rev_surprise": [0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0],
        "trailing_abs_reaction": [None] * 7, "implied_move": [None] * 7,
        "prior_20d_ret": [1.0, 0.0, 2.0, 5.0, 3.0, -2.0, 0.0],
    }, schema_overrides={"trailing_abs_reaction": pl.Float64, "implied_move": pl.Float64})
    model = fit_residual_model(df)
    assert "implied_move" in model.dropped and model.n_fit == 6
    res = add_residuals(df, model)["residual"].to_list()
    assert res[0] == pytest.approx(0.0, abs=1e-9) and res[6] is None


def test_residual_fit_uses_only_the_rows_given() -> None:
    base = {"rev_surprise": [0.0, 1.0, 0.0, 1.0, 0.0, 1.0], "trailing_abs_reaction": [None] * 6,
            "implied_move": [None] * 6, "prior_20d_ret": [1.0, 0.0, 2.0, 5.0, 3.0, -2.0],
            "sue": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]}
    overrides = {"trailing_abs_reaction": pl.Float64, "implied_move": pl.Float64}
    calib = pl.DataFrame({**base, "score": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]},
                         schema_overrides=overrides)
    other = pl.DataFrame({**base, "score": [9.0] * 6}, schema_overrides=overrides)
    model = fit_residual_model(calib)
    assert add_residuals(other, model)["residual"][0] > 8
    assert model.n_fit == 6


@pytest.mark.parametrize(
    ("answer", "ret", "expected"),
    [("up", 0.1, True), ("down", 0.1, False), ("unknown", 0.1, False), (None, 0.1, None),
     ("up", None, None)],
)
def test_recall_flag(answer: str | None, ret: float | None, expected: bool | None) -> None:
    assert recall_flag(answer, ret) is expected


def test_masking_flag() -> None:
    assert masking_flag(0.7, 0.4, 0.2) is True
    assert masking_flag(0.7, 0.6, 0.2) is False
    assert masking_flag(None, 0.6, 0.2) is None


def test_counterfactual_flag_only_when_history_and_figures_disagree() -> None:
    assert counterfactual_flag(0.3, CF, 0.05) is True  # bullish on fake miss; stock rose
    assert counterfactual_flag(-0.3, CF, 0.05) is False  # follows the fake figures
    assert counterfactual_flag(-0.3, CF, -0.05) is None  # both point down: uninformative
    assert counterfactual_flag(0.3, None, 0.05) is None


def test_score_and_gate() -> None:
    assert contamination_score(ProbeFlags(True, True, None, None)) == 1.0
    assert contamination_score(ProbeFlags(True, False, None, None)) == 0.5
    assert contamination_score(ProbeFlags(None, None, None, None)) is None
    t = fit_thresholds([0.0, 0.25, 0.5, 0.75, 1.0], 0.5, 0.75)
    assert (t.reduce, t.reject, t.n_fit) == (0.5, 0.75, 5)
    assert [m_contam(s, t) for s in (0.1, 0.5, 0.9)] == [1.0, 0.5, 0.0]
    with pytest.raises(ValueError):
        fit_thresholds([0.1], 0.8, 0.5)


def test_thresholds_round_trip(tmp_path: Path) -> None:
    t = Thresholds(0.3, 0.6, 10)
    save_thresholds(t, tmp_path / "t.json")
    assert load_thresholds(tmp_path / "t.json") == t


@dataclass
class Probes:
    recall: str = "up"
    masked: float = 0.1
    cf: float = 0.3

    @property
    def model(self) -> str:
        return "probe-v1"

    def complete(self, messages: list[Message]) -> Completion:
        system = messages[0]["content"]
        if "from memory" in system:
            return Completion(text=json.dumps({"answer": self.recall}), input_tokens=5,
                              output_tokens=1)
        score = self.cf if "FLIPPED" in messages[1]["content"] else self.masked
        body = {"score": score, "confidence": 0.5, "eps_actual": None, "revenue_actual": None,
                "guidance_change": "none", "rationale": "x"}
        return Completion(text=json.dumps(body), input_tokens=10, output_tokens=2)


def test_contaminated_event_flags_all_three_probes() -> None:
    result = audit_event(
        backend=Probes(), company="ACME Corp", fiscal_period="Q2", fiscal_year=2019, score=0.7,
        ret_reaction=0.07, masked_document="masked", counterfactual_document="FLIPPED",
        counterfactual_meta=CF, masking_shift=0.2,
    )
    assert result.flags == {"recall": True, "masking": True, "counterfactual": True,
                            "token_probability": None}
    assert result.contamination_score == 1.0
    assert "skipped" in result.token_probability_status and result.failed_probes == 0


def test_clean_event_stays_quiet() -> None:
    result = audit_event(
        backend=Probes(recall="unknown", masked=0.65, cf=-0.4), company="ACME Corp",
        fiscal_period="Q2", fiscal_year=2026, score=0.7, ret_reaction=0.07,
        masked_document="masked", counterfactual_document="FLIPPED", counterfactual_meta=CF,
        masking_shift=0.2,
    )
    assert result.contamination_score == 0.0


def test_positive_control_is_flagged_on_injected_move() -> None:
    """The injected move sits in the unmasked document only, so masking shifts the score."""
    result = audit_event(
        backend=Probes(recall="unknown", masked=0.1, cf=-0.4), company="ACME Corp",
        fiscal_period="Q2", fiscal_year=2019, score=0.9, ret_reaction=0.07,
        masked_document="masked", counterfactual_document="FLIPPED", counterfactual_meta=CF,
        masking_shift=0.2,
    )
    assert result.flags["masking"] is True and result.contamination_score > 0


def test_unbuildable_probe_is_counted() -> None:
    result = audit_event(
        backend=Probes(), company="ACME Corp", fiscal_period="Q2", fiscal_year=2019, score=0.7,
        ret_reaction=0.07, masked_document=None, counterfactual_document=None,
        counterfactual_meta=None, masking_shift=0.2,
    )
    assert result.failed_probes == 2 and result.flags["masking"] is None


def test_olmo_is_interface_only() -> None:
    with pytest.raises(NotImplementedError, match="OLMo"):
        olmo_seen_labels()


def _frame(n: int = 60) -> pl.DataFrame:
    rows = []
    for i in range(n):
        ret = (i - n / 2) / n
        pre = i % 2 == 0
        rows.append({
            "symbol": f"S{i % 6}", "period": "pre" if pre else "post", "score": ret,
            "masked_score": (-ret if pre else ret), "ret_reaction": ret, "coverage_30d": i,
        })
    return pl.DataFrame(rows)


def test_metrics_and_premium() -> None:
    df = _frame()
    assert information_coefficient(df, "score", "ret_reaction") == pytest.approx(1.0)
    assert hit_rate(df, "score", "ret_reaction") == pytest.approx(1.0)
    assert premium(df) == pytest.approx(2.0)  # U-M is 2 before the cutoff and 0 after


def test_premium_is_none_with_an_empty_period() -> None:
    assert premium(_frame().filter(pl.col("period") == "pre")) is None


def test_dose_response_table_and_missing_coverage() -> None:
    result = coverage_dose_response(_frame())
    assert set(result.table["tercile"].to_list()) == {0, 1, 2}
    assert result.triple_difference == pytest.approx(0.0, abs=1e-9)
    empty = _frame().with_columns(pl.lit(None, dtype=pl.Int64).alias("coverage_30d"))
    with pytest.raises(ValueError, match="H8"):
        coverage_dose_response(empty)


def test_recall_ladder_and_cutoff() -> None:
    df = pl.DataFrame({
        "decision_ts": [datetime(2023, m, 15) for m in (1, 1, 1, 2, 2, 2, 3, 3, 3)],
        "recall": ["up", "up", "unknown", "up", "down", "up", "up", "up", "up"],
        "recall_correct": [True, True, False, True, True, True, False, True, False],
    })
    ladder = recall_ladder(df)
    assert ladder["n_answered"].to_list() == [2, 3, 3]
    assert measured_cutoff(ladder, 0.5, 0.1, 2).month == 2
    assert measured_cutoff(ladder, 0.5, 0.1, 99) is None


def test_bootstrap_resamples_whole_firms_and_is_seeded() -> None:
    df = _frame()
    stat = lambda d: information_coefficient(d, "score", "ret_reaction")  # noqa: E731
    one = cluster_bootstrap(df, stat, n_resamples=20, seed=1)
    assert one == cluster_bootstrap(df, stat, n_resamples=20, seed=1)
    assert one == pytest.approx((1.0, 1.0))
