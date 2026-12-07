"""App data layer: traces, book stats, freeze status, LLM cache index, demo traces."""

import json
import math
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from tc.app_data import (
    DEMO_RUN,
    AppPaths,
    agent_runs_table,
    bloomberg_status,
    curves,
    demo_traces,
    freeze_status,
    llm_index,
    load_books,
    load_traces,
    stats,
    trace_summary,
)


def _root(tmp_path: Path) -> AppPaths:
    root = tmp_path / "NYU" / "VIP" / "Agentic Ai"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "portfolio_prereg.md").write_text("rules", "utf-8")
    return AppPaths(root)


def test_demo_traces_are_labelled_and_load(tmp_path: Path) -> None:
    p = _root(tmp_path)
    df = demo_traces(n=20)
    assert set(df["run_id"]) == {DEMO_RUN} and set(df["book"]) == {"E", "H"}
    p.traces.mkdir(parents=True)
    df.write_parquet(p.traces / "demo.parquet")
    t = load_traces(p)
    assert t["is_demo"].all() and t.height == 40
    s = trace_summary(t)
    assert set(s["book"]) == {"E", "H"} and s["passes"].sum() == 40
    # HY weights stay in [0, 1] and move at most 0.5 per week (pm_limits on)
    hy = t.filter(pl.col("book") == "H").sort("decision_ts")["final_size"]
    assert hy.min() >= 0 and hy.max() <= 1 and hy.diff().abs().max() <= 0.5 + 1e-12


def test_curves_and_stats() -> None:
    d0 = date(2024, 1, 1)
    df = pl.DataFrame({"date": [d0 + timedelta(days=i) for i in range(4)] * 2,
                       "series": ["book"] * 4 + ["SPY"] * 4,
                       "ret": [0.1, -0.5, 0.2, 0.0, 0.0, 0.0, 0.0, 0.0]})
    c = curves(df).filter(pl.col("series") == "book")
    assert c["growth"].to_list() == pytest.approx([1.1, 0.55, 0.66, 0.66])
    assert c["drawdown"].min() == pytest.approx(-0.5)
    s = stats(df.filter(pl.col("series") == "book")["ret"], periods=252)
    assert s["max_dd"] == pytest.approx(-0.5) and s["n"] == 4
    flat = stats(df.filter(pl.col("series") == "SPY")["ret"], periods=252)
    assert flat["sharpe"] is None
    assert stats(pl.Series([0.01]), periods=252)["sharpe"] is None


def test_books_load_long_format(tmp_path: Path) -> None:
    p = _root(tmp_path)
    p.books.mkdir(parents=True)
    pl.DataFrame({"date": [date(2024, 1, 2)], "series": ["book"], "ret": [0.01]}).write_parquet(
        p.books / "E.parquet")
    assert load_books(p)["book_id"].to_list() == ["E"]


def test_freeze_status(tmp_path: Path) -> None:
    p = _root(tmp_path)
    assert freeze_status(p)["frozen"] is False
    p.frozen.parent.mkdir(parents=True)
    sha = freeze_status(p)["prereg_sha"]
    p.frozen.write_text(f"{sha}  docs/portfolio_prereg.md\n", "utf-8")
    assert freeze_status(p)["matches"] is True
    p.prereg.write_text("rules changed", "utf-8")
    assert freeze_status(p)["matches"] is False


def test_bloomberg_status_points_at_the_macro_dashboard(tmp_path: Path) -> None:
    p = _root(tmp_path)
    assert p.bloomberg == tmp_path / "NYU/Q2/macro engine/macro_dashboard/data/manual/bloomberg"
    p.bloomberg.mkdir(parents=True)
    (p.bloomberg / "LF98OAS.csv").write_text("date,value\n2024-01-02,3.5\n", "utf-8")
    s = bloomberg_status(p)
    assert s.filter(pl.col("present"))["file"].to_list() == ["LF98OAS.csv"]
    assert s.filter(pl.col("present"))["rows"].to_list() == [1]


def test_llm_index_reads_cache_and_skips_bad_files(tmp_path: Path) -> None:
    p = _root(tmp_path)
    d = p.llm_cache / "ab"
    d.mkdir(parents=True)
    body = {"text": "{\"score\": 0.1}", "input_tokens": 10, "output_tokens": 5,
            "finish_reason": "stop", "model_version": "m@1", "cache_read_tokens": 0}
    meta = {"version": "m@1|seed=1", "params": {"prompt_hash": "h"},
            "fetched_at": "2026-11-16T16:40:34.821518+00:00"}
    (d / "ab1.json").write_text(json.dumps({"status": 200, "meta": meta,
                                            "body": json.dumps(body)}), "utf-8")
    (d / "ab2.json").write_text("not json", "utf-8")
    idx = llm_index(p)
    assert idx.height == 1 and idx["model"][0] == "m@1" and idx["output_tokens"][0] == 5
    assert p.llm_index.exists()


def test_agent_runs_table() -> None:
    runs = [{"symbol": "BAC", "decision_ts": "2024-01-12T09:30:00", "model": "m", "steps": 4,
             "tool_calls": [{"tool": "x"}], "output": {"score": -0.3, "confidence": 0.6}},
            {"symbol": "JPM", "failure": "schema", "output": None}]
    t = agent_runs_table(runs)
    assert t["tool_calls"].to_list() == [1, 0] and t["failure"].to_list() == [None, "schema"]
    assert math.isclose(t["score"][0], -0.3)
