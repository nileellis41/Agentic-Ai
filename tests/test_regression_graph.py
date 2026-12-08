"""Section 3 regression test (Nile 2026-12-08, A2): the LangGraph graphs reproduce the A0b
baseline exactly, record by record, every baseline field, every event, the same skip counts.
Baseline: tests/regression/ (tc.control.regression, stub LLM backend, fixed seed)."""

from __future__ import annotations

from collections import Counter

import pytest

from tc.control import regression as rg

TABLES = rg.ROOT / "data" / "parquet" / "text_features" / "periodic_filings.parquet"


def _check(old: list[dict], new: list[dict]) -> None:
    diff = rg.differences(old, new)
    assert not diff, "\n".join(f"{e} {f}: {a!r} -> {b!r}" for e, f, a, b in diff[:20])


def _skips(rows: list[dict]) -> Counter:
    return Counter((r["node"], "ran" if r["ran"] else r["skip_reason"])
                   for row in rows for r in row.get("llm_results", []))


@pytest.mark.skipif(not TABLES.is_file(), reason="local text tables not present")
def test_score_only_path_reproduces_the_baseline() -> None:
    old = rg.read(rg.BASELINE / "score_only_baseline.jsonl")
    new = rg.run_score_only(rg.score_only_sample())
    _check(old, new)
    assert _skips(old) == _skips(new)


@pytest.mark.parametrize(("name", "all_off"), [("hy_baseline", False),
                                               ("hy_all_off_baseline", True)])
def test_hy_graph_reproduces_the_baseline(name: str, all_off: bool) -> None:
    old = rg.read(rg.BASELINE / f"{name}.jsonl")
    _check(old, rg.run_hy(rg.hy_weeks(), all_off=all_off))
