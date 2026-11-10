"""Risk Manager, backtest, agentic arm extras, live log and universe draw."""

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from tc.agents.agentic_analyst import AgentEvent, AgentRun, run_agentic_analyst, summarize
from tc.agents.agentic_arm import (
    SampleShortfallError,
    draw_sample,
    render_report,
    render_year_section,
    stability,
    year_sample,
)
from tc.agents.messages import AnalystOutput
from tc.agents.risk_manager import RiskParams, classify_scenario, scale_residual, size_position
from tc.audit.mask import MaskMeta
from tc.backtest.engine import BacktestConfig, cost_sensitivity, run_backtest, sharpe
from tc.config import Config
from tc.control.gates import GateError
from tc.data.store import symbol_path, write_parquet
from tc.live.log import LateScoreError, log_score, log_settlement
from tc.llm.backend import Completion, Message
from tc.tools.masked_tools import masked_registry
from tc.universe.select import sector_quotas, select_universe

PARAMS = RiskParams(target_vol=0.2, band=0.15, mixed_band_multiplier=2.0, halve_multiplier=0.5)
TS = datetime(2019, 7, 24, 9, 30)


def scenario(**over: object) -> str:
    base = {"guidance": "raised", "eps_surprise": 0.1, "revenue_surprise": 0.1,
            "non_recurring": False, "macro_same_day": False}
    return classify_scenario(**{**base, **over})


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ({}, "beat_and_raise"),
        ({"guidance": "lowered", "eps_surprise": -0.1}, "cut_or_miss"),
        ({"guidance": "maintained", "eps_surprise": -0.1}, "cut_or_miss"),
        ({"revenue_surprise": -0.1}, "mixed"),
        ({"guidance": "lowered"}, "mixed"),
        ({"non_recurring": True}, "non_recurring"),
        ({"macro_same_day": True, "non_recurring": True}, "macro_same_day"),
        ({"guidance": "maintained"}, "unclassified"),
    ],
)
def test_playbook_rows(over: dict, expected: str) -> None:
    assert scenario(**over) == expected


def size(**over: object):
    base = {"symbol": "A", "decision_ts": TS, "scenario": "beat_and_raise", "s": 0.5,
            "ewma_vol": 0.25, "m_contam": 1.0, "params": PARAMS}
    return size_position(**{**base, **over})


def test_position_formula_and_stored_multipliers() -> None:
    p = size(s=-0.6, scenario="non_recurring", m_contam=0.5)
    assert p.position == pytest.approx(-0.6 * 0.8 * 0.5 * 0.5)
    assert (p.vol_adj, p.m_scen, p.m_contam) == (pytest.approx(0.8), 0.5, 0.5)


def test_zero_contamination_multiplier_gives_zero_position() -> None:
    p = size(m_contam=0.0)
    assert p.position == 0 and p.no_trade == "contaminated"


def test_below_band_is_no_trade_and_mixed_widens_it() -> None:
    assert size(s=0.1).no_trade == "below_band"
    assert size(s=0.2).no_trade is None
    assert size(s=0.2, scenario="mixed").no_trade == "below_band"


def test_unclassified_and_missing_inputs_do_not_trade() -> None:
    assert size(scenario="unclassified").no_trade == "unclassified"
    assert size(ewma_vol=None).no_trade == "missing_input"
    assert size(m_contam=None).no_trade == "missing_input"


def test_scale_residual_is_bounded() -> None:
    assert scale_residual(0.5, 0.25) == 1.0 and scale_residual(-0.1, 0.5) == pytest.approx(-0.2)


# ---- backtest ----------------------------------------------------------------------------------

BT = BacktestConfig(position_unit=0.1, per_name_cap=0.05, cost_bp_large=5, cost_bp_small=10)
DAYS = [date(2019, 1, 1) + timedelta(i) for i in range(5)]


def book(**cols: list) -> pl.DataFrame:
    base = {"position": [0.2], "decision_ts": [datetime(2019, 1, 2, 9, 30)], "ret_tradable": [0.1],
            "below_median_cap": [False], "holdout": [False], "ret_reaction": [None],
            "ret_drift": [None], "exclude_reason": [None]}
    return pl.DataFrame({**base, **cols}, schema_overrides={
        "ret_reaction": pl.Float64, "ret_drift": pl.Float64, "exclude_reason": pl.String,
        "ret_tradable": pl.Float64, "below_median_cap": pl.Boolean})


def test_cost_and_cap_are_applied() -> None:
    r = run_backtest(book(), DAYS, BT, unsealed=False)
    assert r.total_return == pytest.approx(0.02 * 0.1 - 0.02 * 0.001)
    capped = run_backtest(book(position=[5.0]), DAYS, BT, unsealed=False)
    assert capped.total_return == pytest.approx(0.05 * 0.1 - 0.05 * 0.001)


def test_small_caps_cost_more_and_exclusions_are_dropped() -> None:
    small = run_backtest(book(below_median_cap=[True]), DAYS, BT, unsealed=False)
    assert small.total_return == pytest.approx(0.02 * 0.1 - 0.02 * 0.002)
    assert run_backtest(book(exclude_reason=["same_day_split"]), DAYS, BT,
                        unsealed=False).n_trades == 0


def test_missing_cost_tier_raises_and_missing_return_is_counted() -> None:
    with pytest.raises(ValueError, match="below_median_cap"):
        run_backtest(book(below_median_cap=[None]), DAYS, BT, unsealed=False)
    r = run_backtest(book(ret_tradable=[None]), DAYS, BT, unsealed=False)
    assert (r.n_trades, r.n_missing_return) == (0, 1)


def test_sealed_holdout_returns_block_the_backtest() -> None:
    with pytest.raises(GateError):
        run_backtest(book(holdout=[True]), DAYS, BT, unsealed=False)


def test_cost_sensitivity_grid_and_sharpe() -> None:
    grid = cost_sensitivity(book(), DAYS, BT, unsealed=False)
    assert list(grid) == [0.0, 1.0, 2.0, 3.0]
    assert grid[0.0].total_return > grid[3.0].total_return
    assert sharpe([0.0, 0.0]) is None and sharpe([0.01]) is None


# ---- agentic arm --------------------------------------------------------------------------------


def events_for_sample(pre: int, post: int) -> pl.DataFrame:
    rows = []
    for i in range(pre + post):
        is_pre = i < pre
        year = 2016 + i % 4 if is_pre else 2024
        rows.append({"symbol": f"S{i}", "decision_ts": datetime(year, 1 + i % 12, 15, 9, 30),
                     "period": "pre" if is_pre else "post", "holdout": False,
                     "exclude_reason": None})
    rows.append({"symbol": "H", "decision_ts": datetime(2025, 1, 15, 9, 30), "period": "post",
                 "holdout": True, "exclude_reason": None})
    return pl.DataFrame(rows, schema_overrides={"exclude_reason": pl.String})


def test_sample_is_balanced_seeded_and_skips_holdout() -> None:
    df = events_for_sample(40, 40)
    one = draw_sample(df, 20, seed=7)
    assert one.equals(draw_sample(df, 20, seed=7))
    assert not one.equals(draw_sample(df, 20, seed=8))
    assert one.group_by("period").len().sort("period")["len"].to_list() == [10, 10]
    assert "H" not in one["symbol"].to_list()
    years = one.filter(pl.col("period") == "pre")["decision_ts"].dt.year().value_counts()
    assert years["count"].max() - years["count"].min() <= 1


def test_sample_shortfall_raises() -> None:
    with pytest.raises(SampleShortfallError):
        draw_sample(events_for_sample(40, 2), 20, seed=7)


def test_year_sample_takes_one_year_and_never_the_holdout() -> None:
    df = events_for_sample(40, 10)
    picked = year_sample(df, 2024)
    assert picked.height == 10 and set(picked["period"]) == {"2024"}
    with pytest.raises(SampleShortfallError):
        year_sample(df, 2025)


def test_year_section_reports_gap_and_shift() -> None:
    df = pl.DataFrame({
        "score": [0.1, 0.5, -0.3, 0.2], "masked_score": [0.0, 0.3, -0.1, None],
        "ret_reaction": [0.01, 0.04, -0.02, 0.03],
    })
    text = render_year_section(df, 2024)
    assert "| Events with both scores | 3 |" in text
    assert "| IC, unmasked | 1.0000 |" in text
    assert "| Mean absolute score shift from masking | 0.1667 |" in text


def _run(score: float | None) -> AgentRun:
    output = None if score is None else AnalystOutput(
        score=score, confidence=0.5, eps_actual=None, revenue_actual=None,
        guidance_change="none", rationale="x",
    )
    return AgentRun(symbol="A", decision_ts=TS, model="m", prompt_hash="h", output=output,
                    failure=None if output else "schema", steps=1, input_tokens=1, output_tokens=1,
                    tool_calls=[], transcript=[])


def test_stability_measures_spread_flips_and_failures() -> None:
    s = stability([[_run(0.2), _run(0.4)], [_run(0.1), _run(-0.1)], [_run(None), _run(0.3)]])
    assert s.events == 3 and s.failed_runs == 1
    assert s.mean_abs_deviation == pytest.approx(0.1)
    assert s.direction_flip_rate == pytest.approx(1 / 3)


def test_report_marks_unavailable_measures() -> None:
    text = render_report(summarize([_run(0.2)]), None, 0.1, None)
    assert "| Premium, fixed Analyst | not run |" in text
    assert "| Stability | not run |" in text and "| Agentic minus fixed | not run |" in text


@dataclass
class Scripted:
    replies: list[str]
    seen: list[list[Message]] = field(default_factory=list)
    model: str = "s-v1"

    def complete(self, messages: list[Message]) -> Completion:
        self.seen.append(list(messages))
        return Completion(text=self.replies[len(self.seen) - 1], input_tokens=1, output_tokens=1)


FINAL = json.dumps({"action": "final", "output": {
    "score": 0.1, "confidence": 0.5, "eps_actual": None, "revenue_actual": None,
    "guidance_change": "none", "rationale": "x"}})


def test_masked_tools_are_locked_and_anonymized(tmp_path: Path, cfg: Config) -> None:
    root = tmp_path / "d"
    write_parquet(pl.DataFrame({
        "symbol": "ACME", "accession": ["a", "b", "c"], "exhibit_status": ["ok"] * 3,
        "acceptance_et": [datetime(2019, 1, 22, 16, 5), datetime(2019, 4, 23, 16, 5),
                          datetime(2019, 7, 23, 16, 5)],
        "text": ["ACME Corp in January 2019", "ACME Corp in April 2019 earned $812 million",
                 "current"],
    }), symbol_path(root, "edgar_8k", "ACME"))
    meta = MaskMeta(ticker="ACME", names=("ACME Corp",), products=(), executives=())
    backend = Scripted([
        json.dumps({"action": "tool", "tool": "prior_release", "args": {"quarters_back": 1}}),
        json.dumps({"action": "tool", "tool": "prior_release",
                    "args": {"quarters_back": 1, "symbol": "OTHER"}}),
        FINAL,
    ])
    run = run_agentic_analyst(
        AgentEvent(symbol="ACME", decision_ts=TS, document="masked", mask_meta=meta),
        backend=backend, registry=masked_registry(), cfg=cfg.agentic_analyst,
        holdout_year=2025, data_dir=root,
    )
    assert [c.status for c in run.tool_calls] == ["ok", "invalid_input"]
    text = " ".join(m["content"] for m in run.transcript[1:])
    assert "[COMPANY]" in text and "ACME" not in text and "April" not in text and "812" not in text
    assert "current time" not in backend.seen[0][0]["content"]


# ---- live log and universe ----------------------------------------------------------------------


def test_live_log_refuses_late_scores_and_appends(tmp_path: Path) -> None:
    path = tmp_path / "live.jsonl"
    output = _run(0.2).output
    assert output is not None
    kwargs = {"symbol": "A", "accession": "x", "decision_ts": TS, "output": output, "model": "m",
              "prompt_hash": "h"}
    with pytest.raises(LateScoreError):
        log_score(path, now=TS, **kwargs)
    log_score(path, now=TS - timedelta(hours=1), **kwargs)
    log_settlement(path, symbol="A", accession="x", window="ret_tradable", value=0.01)
    assert [json.loads(x)["kind"] for x in path.read_text("utf-8").splitlines()] == [
        "score", "settlement",
    ]


def test_sector_quotas_sum_to_total() -> None:
    assert sum(sector_quotas({"a": 50, "b": 30, "c": 21}, 10).values()) == 10
    with pytest.raises(ValueError):
        sector_quotas({"a": 1}, 2)


def test_universe_draw_is_seeded_balanced_and_excludes_berkshire() -> None:
    members = pl.DataFrame({
        "symbol": [f"S{i}" for i in range(120)] + ["BRK.B"],
        "sector": [("Tech" if i % 2 else "Energy") for i in range(120)] + ["Financials"],
        "market_cap": [float(i + 1) for i in range(121)],
    })
    one = select_universe(members, 30, seed=5)
    assert one.equals(select_universe(members, 30, seed=5))
    chosen = one.filter(pl.col("selected"))
    assert chosen.height == 30 and "BRK.B" not in one["symbol"].to_list()
    per_sector = chosen.group_by("sector").len().sort("sector")["len"].to_list()
    assert per_sector == [15, 15]
    for sector in ("Tech", "Energy"):
        tiers = chosen.filter(pl.col("sector") == sector).group_by("size_tier").len()
        assert tiers["len"].to_list() == [5, 5, 5]
