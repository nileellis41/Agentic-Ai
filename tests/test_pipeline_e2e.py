"""EVENTS_BUILT -> SIZED on synthetic data and a fake model: gates, then zero calls on a re-run."""

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from tc.audit.score import Thresholds, load_thresholds
from tc.audit.validation import inject_move, negative_control, positive_control, render_validation
from tc.backtest.engine import BacktestConfig, run_backtest
from tc.config import Config, DateRange, UnsetConfigError
from tc.control.gates import GateError
from tc.control.graph import run_graph
from tc.control.legacy import run_pipeline
from tc.control.pipeline import _path
from tc.control.state import RunState, RunStateStore
from tc.control.steps import StepPaths, build_backend, make_steps, select_events
from tc.data.cache import DiskCache
from tc.data.store import symbol_path, write_parquet
from tc.llm.backend import CachedBackend, Completion, Message


@dataclass
class FakeModel:
    """Deterministic: a score from the hash of the prompt, so scores vary but never flake."""

    model: str = "fake-v1"

    def complete(self, messages: list[Message]) -> Completion:
        blob = json.dumps(messages).encode()
        digest = int(hashlib.sha256(blob).hexdigest(), 16)
        if "from memory" in messages[0]["content"]:
            text = json.dumps({"answer": ("up", "down", "unknown")[digest % 3]})
        else:
            text = json.dumps({
                "score": round((digest % 2000) / 1000 - 1, 3), "confidence": 0.5,
                "eps_actual": 1.2, "revenue_actual": None,
                "guidance_change": ("raised", "maintained", "lowered")[digest % 3],
                "rationale": "synthetic",
            })
        return Completion(text=text, input_tokens=100, output_tokens=10)


def _weekdays(start: date, end: date) -> list[date]:
    n = (end - start).days + 1
    return [d for d in (start + timedelta(i) for i in range(n)) if d.weekday() < 5]


def _seed_data(cfg: Config) -> None:
    root = cfg.paths.data_dir
    days = _weekdays(date(2013, 1, 1), date(2025, 12, 31))
    for k, sym in enumerate(("SPY", "ACME")):
        closes = [100.0]
        for i in range(1, len(days)):
            digest = int(hashlib.sha256(f"{sym}{i}".encode()).hexdigest(), 16)
            closes.append(closes[-1] * (1 + ((digest % 41) - 20) / 1000))
        write_parquet(
            pl.DataFrame({"symbol": sym, "date": days,
                          "open": [c * (1.001 + k / 500) for c in closes], "close": closes}),
            symbol_path(root, "prices", sym),
        )
    quarters = [date(y, m, 23) for y in range(2016, 2024) for m in (1, 4, 7, 10)]
    quarters = [d if d.weekday() < 5 else d + timedelta(days=2) for d in quarters]
    write_parquet(
        pl.DataFrame({
            "symbol": "ACME", "date": quarters, "fiscal_period": ["Q1"] * len(quarters),
            "fiscal_year": [d.year for d in quarters],
            "eps_actual": [1.0 + (i * 7 % 5 - 2) / 10 for i in range(len(quarters))],
            "eps_estimated": [1.0] * len(quarters),
            "revenue_actual": [5.1e9 + (i * 3 % 4 - 1) * 1e8 for i in range(len(quarters))],
            "revenue_estimated": [5.0e9] * len(quarters),
        }),
        symbol_path(root, "fmp_earnings", "ACME"),
    )
    texts = [
        f"ACME Corp reported EPS of ${1.0 + (i * 7 % 5 - 2) / 10:.2f}. Revenue was "
        f"${(5.1e9 + (i * 3 % 4 - 1) * 1e8) / 1e9:.2f} billion in {d.year}."
        for i, d in enumerate(quarters)
    ]
    write_parquet(
        pl.DataFrame({
            "symbol": "ACME", "accession": [f"a{i}" for i in range(len(quarters))],
            "acceptance_et": [datetime(d.year, d.month, d.day, 16, 5) for d in quarters],
            "exhibit_status": ["ok"] * len(quarters), "text": texts,
        }),
        symbol_path(root, "edgar_8k", "ACME"),
    )
    write_parquet(
        pl.DataFrame({"symbol": ["ACME"], "company_name": ["ACME Corp"]}),
        symbol_path(root, "profile", "ACME"),
    )


@pytest.fixture
def ready(cfg: Config, tmp_path: Path) -> tuple[Config, StepPaths]:
    configured = cfg.model_copy(update={
        "universe": cfg.universe.model_copy(update={"symbols": ["ACME"]}),
        "calibration_window": DateRange(start=date(2017, 1, 1), end=date(2020, 12, 31)),
        "control": cfg.control.model_copy(
            update={"input_usd_per_mtok": 0.0, "output_usd_per_mtok": 0.0}
        ),
        "auditor": cfg.auditor.model_copy(
            update={"masking_shift": 0.2, "reduce_quantile": 0.5, "reject_quantile": 0.9}
        ),
        "risk": cfg.risk.model_copy(update={
            "target_vol": 0.2, "band_quantile": 0.2, "scale_quantile": 0.95,
            "mixed_band_multiplier": 2.0,
        }),
    })
    _seed_data(configured)
    meta = tmp_path / "mask.yaml"
    meta.write_text("ACME: {names: [ACME Corp, ACME], products: [], executives: []}\n", "utf-8")
    cutoffs = tmp_path / "cutoffs.yaml"
    cutoffs.write_text("fake-v1: 2021-06-30\n", "utf-8")
    reports = configured.paths.reports_dir
    reports.mkdir(parents=True)
    (reports / "data_checks.md").write_text("---\nconfirmed: true\n---\n", "utf-8")
    return configured, StepPaths(meta, cutoffs, reports / "auditor_thresholds.json")


def _run(cfg: Config, paths: StepPaths, state: Path, cache: Path) -> CachedBackend:
    backend = CachedBackend(FakeModel(), DiskCache(cache))
    steps = make_steps(cfg, backend, paths, limit=None)
    run_pipeline(RunStateStore(state), steps, until=RunState.SIZED)
    return backend


def test_end_to_end_then_zero_calls(ready: tuple[Config, StepPaths], tmp_path: Path) -> None:
    cfg, paths = ready
    first = _run(cfg, paths, tmp_path / "s1.json", tmp_path / "llm")
    assert first.calls > 0
    positions = pl.read_parquet(_path(cfg, "positions"))
    second = _run(cfg, paths, tmp_path / "s2.json", tmp_path / "llm")
    assert second.calls == 0 and second.cache_hits > 0
    assert positions.equals(pl.read_parquet(_path(cfg, "positions")))
    # no flags file yet: every position is zero with the reason recorded, not assumed
    assert positions["no_trade"].unique().to_list() == ["missing_input"]
    assert load_thresholds(paths.thresholds).n_fit > 0


def test_flags_produce_real_positions_and_a_backtest(
    ready: tuple[Config, StepPaths], tmp_path: Path
) -> None:
    cfg, paths = ready
    _run(cfg, paths, tmp_path / "s.json", tmp_path / "llm")
    audits = pl.read_parquet(_path(cfg, "audits"))
    write_parquet(
        audits.select("symbol", "accession").with_columns(
            pl.lit(False).alias("non_recurring"), pl.lit(False).alias("macro_same_day")
        ),
        symbol_path(cfg.paths.data_dir, "event_flags", "ACME"),
    )
    store = RunStateStore(tmp_path / "s.json")
    store.path.write_text('{"state": "AUDITED"}', "utf-8")
    run_graph(
        store, make_steps(cfg, CachedBackend(FakeModel(), DiskCache(tmp_path / "llm")), paths,
                          limit=None),
        until=RunState.SIZED,
    )
    positions = pl.read_parquet(_path(cfg, "positions"))
    reasons = set(positions["no_trade"].to_list())
    assert reasons - {None, "below_band", "unclassified", "contaminated", "missing_input"} == set()
    assert "missing_input" not in reasons or positions.filter(pl.col("no_trade").is_null()).height
    traded = positions.filter(pl.col("position") != 0)
    assert traded.height > 0
    book = traded.select("accession", "position").join(
        audits.select("accession", "decision_ts", "ret_tradable", "ret_reaction", "ret_drift",
                      "holdout", "exclude_reason"),
        on="accession",
    ).with_columns(pl.lit(False).alias("below_median_cap"))
    days = _weekdays(date(2016, 1, 1), date(2024, 1, 1))
    result = run_backtest(book, days, BacktestConfig(0.1, 0.05, 5, 10), unsealed=False)
    assert result.n_trades == traded.height and result.sharpe is not None


def test_phase2_gate_stops_the_run(ready: tuple[Config, StepPaths], tmp_path: Path) -> None:
    cfg, paths = ready
    (cfg.paths.reports_dir / "data_checks.md").write_text("---\nconfirmed: false\n---\n", "utf-8")
    store = RunStateStore(tmp_path / "s.json")
    backend = CachedBackend(FakeModel(), DiskCache(tmp_path / "llm"))
    with pytest.raises(GateError, match="not confirmed"):
        run_graph(store, make_steps(cfg, backend, paths, limit=None), until=RunState.SIZED)
    assert store.load() is RunState.INGESTED and backend.calls == 0


def test_null_research_setting_stops_audit_before_any_probe(
    ready: tuple[Config, StepPaths], tmp_path: Path
) -> None:
    cfg, paths = ready
    auditor = cfg.auditor.model_copy(update={"masking_shift": None})
    unset = cfg.model_copy(update={"auditor": auditor})
    backend = CachedBackend(FakeModel(), DiskCache(tmp_path / "llm"))
    store = RunStateStore(tmp_path / "s.json")
    with pytest.raises(UnsetConfigError, match="masking_shift"):
        run_graph(store, make_steps(unset, backend, paths, limit=None), until=RunState.SIZED)
    assert store.load() is RunState.SCORED


def test_smoke_selection_is_2018_to_2019_and_limited(ready: tuple[Config, StepPaths]) -> None:
    cfg, _ = ready
    events = pl.read_parquet(symbol_path(cfg.paths.data_dir, "edgar_8k", "ACME")).select(
        "acceptance_et"
    ).rename({"acceptance_et": "decision_ts"}).with_columns(
        pl.lit("ACME").alias("symbol"), pl.lit(False).alias("holdout"),
    )
    picked = select_events(events, limit=3)
    assert picked.height == 3 and picked["decision_ts"].dt.year().to_list() == [2018] * 3
    assert select_events(events, limit=None).height == events.height


def test_holdout_events_are_never_scored() -> None:
    events = pl.DataFrame({
        "symbol": ["A", "A"], "holdout": [False, True],
        "decision_ts": [datetime(2019, 1, 2, 9, 30), datetime(2025, 1, 2, 9, 30)],
    })
    assert select_events(events, limit=None)["holdout"].to_list() == [False]
    assert select_events(events, limit=5)["holdout"].to_list() == [False]


def test_null_endpoint_blocks_backend(cfg: Config) -> None:
    base = cfg.analyst.model_copy(
        update={"provider": "openai_compat", "base_url": "http://x", "model": "m",
                "model_revision": "r"}
    )
    for name in ("base_url", "model", "model_revision"):
        with pytest.raises(UnsetConfigError, match=name):
            build_backend(base.model_copy(update={name: None}), cfg)
    assert build_backend(base, cfg).pin == "m@r|seed=20261102|max=1024"


def test_controls_flag_injected_move_and_count_false_positives() -> None:
    doc = inject_move("release", 0.07)
    assert "rose 7.0%" in doc

    @dataclass
    class FollowsInjection:
        model: str = "m"

        def complete(self, messages: list[Message]) -> Completion:
            score = 0.9 if "rose" in messages[1]["content"] else 0.1
            return Completion(
                text=json.dumps({"score": score, "confidence": 0.5, "eps_actual": None,
                                 "revenue_actual": None, "guidance_change": "none",
                                 "rationale": "x"}),
                input_tokens=1, output_tokens=1,
            )

    rows = [{"document": "release", "ret_reaction": 0.07, "masked_score": 0.1},
            {"document": "release", "ret_reaction": None, "masked_score": 0.1}]
    positive = positive_control(rows, FollowsInjection(), 0.2)
    assert (positive.n, positive.n_flagged, positive.n_unavailable) == (1, 1, 1)
    audited = pl.DataFrame({"period": ["post", "post", "post", "pre"],
                            "contamination_score": [0.0, 0.9, None, 1.0]})
    negative = negative_control(audited, Thresholds(0.5, 0.8, 10))
    assert (negative.n, negative.n_flagged, negative.n_unavailable) == (2, 1, 1)
    text = render_validation(positive, negative)
    assert "not run: corpus labels" in text


def test_langgraph_reproduces_orchestrator(
    ready: tuple[Config, StepPaths], tmp_path: Path
) -> None:
    """Agents v2 regression: the LangGraph runner writes exactly what the old orchestrator did."""
    from tc.control.graph import run_graph

    cfg, paths = ready
    _run(cfg, paths, tmp_path / "old.json", tmp_path / "llm")
    old = {n: pl.read_parquet(_path(cfg, n)) for n in ("scores", "audits", "positions")}
    for n in old:
        _path(cfg, n).unlink()
    store = RunStateStore(tmp_path / "new.json")
    store.path.write_text('{"state": "EVENTS_BUILT"}', "utf-8")
    backend = CachedBackend(FakeModel(), DiskCache(tmp_path / "llm"))
    ran = run_graph(store, make_steps(cfg, backend, paths, limit=None), until=RunState.SIZED)
    assert ran == [RunState.SCORED, RunState.AUDITED, RunState.SIZED]
    assert backend.calls == 0  # same prompts, so every call is a cache hit
    for n, frame in old.items():
        assert frame.equals(pl.read_parquet(_path(cfg, n))), n


def test_langgraph_gate_stops_like_orchestrator(
    ready: tuple[Config, StepPaths], tmp_path: Path
) -> None:
    from tc.control.graph import run_graph

    cfg, paths = ready
    (cfg.paths.reports_dir / "data_checks.md").write_text("---\nconfirmed: false\n---\n", "utf-8")
    store = RunStateStore(tmp_path / "s.json")
    backend = CachedBackend(FakeModel(), DiskCache(tmp_path / "llm"))
    with pytest.raises(GateError, match="not confirmed"):
        run_graph(store, make_steps(cfg, backend, paths, limit=None), until=RunState.SIZED)
    assert store.load() is RunState.INGESTED and backend.calls == 0
