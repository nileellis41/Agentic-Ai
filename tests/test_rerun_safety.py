"""Rerun safety (step 8): a job interrupted halfway resumes from the cache, nothing is sent twice,
and the result equals an uninterrupted run; runs never overwrite each other; scoring refuses
mixed runs. Stub backend only."""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime
from pathlib import Path

import polars as pl
import pytest

from tc.agents.llm_nodes import Doc, served_models, text_features_spec
from tc.data.cache import DiskCache
from tc.llm.backend import CachedBackend, prompt_hash
from tc.llm.stub import StubBackend
from tests.conftest import ROOT


def _load(name: str):  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _events(n: int) -> list[dict]:
    out = []
    for i in range(n):
        t = f"T{i}"
        prior = Doc(doc_id=f"p{i}", kind="10-Q", ticker=t, release_ts=datetime(2023, 5, 2),
                    text="", sections={"mdna": "Revenue grew in all segments. Costs rose."})
        cur = Doc(doc_id=f"c{i}", kind="10-Q", ticker=t, release_ts=datetime(2024, 5, 1),
                  text="", prior_doc_id=f"p{i}", pair_gap="1y",
                  sections={"mdna": f"Revenue grew in all segments. Plant {i} was closed."})
        out.append({"event_id": f"c{i}", "ticker": t, "decision_ts": datetime(2024, 5, 2, 9, 30),
                    "docs": (cur, prior)})
    return out


def _counts(events: list[dict]) -> pl.DataFrame:
    spec = text_features_spec("decision_ts")
    rows = []
    for e in events:
        msgs, _ = spec.render(e)
        rows += [{"node": "text_features", "event_id": e["event_id"],
                  "prompt_hash": prompt_hash(msgs), "model": m, "tokens": 500, "tokenizer": "t"}
                 for m in served_models()]
    return pl.DataFrame(rows)


class Interrupted(RuntimeError):
    pass


class DiesAfter(StubBackend):
    """The stub, killed after `limit` calls (a job hitting its time limit)."""

    limit: int = 0

    def complete(self, messages):  # noqa: ANN001, ANN201
        if len(self.calls) >= self.limit:
            raise Interrupted("time limit")
        return super().complete(messages)


def _stub(cls=StubBackend):  # noqa: ANN001, ANN202
    spec = text_features_spec("decision_ts")
    return cls([(spec.template.system[:60], spec.schema)], seed=11, invalid_rate=0.1,
               cutoff_rate=0.1)


def _answers(out: Path) -> dict:
    recs = [json.loads(x) for x in (out / "node_records.jsonl").read_text().splitlines()]
    return {r["event_id"]: (r["raw"], r["valid"], r["answer"]) for r in recs if r["ran"]}


def test_interrupted_job_resumes_without_calling_any_prompt_twice(tmp_path: Path) -> None:
    m = _load("run_v2_nodes")
    events = _events(8)
    counts = _counts(events)
    cache = DiskCache(tmp_path / "cache")
    nodes = ["text_features"]

    first = _stub(DiesAfter)
    first.limit = 4
    out1 = m.new_run_dir("stub", "1", tmp_path / "runs")
    with pytest.raises(Interrupted):
        m.run_job(nodes=nodes, backend=CachedBackend(first, cache, pin=first.pin),
                  events=events, counts=counts, out=out1, n_all=8, model="stub")
    assert len(first.calls) == 4 and json.loads((out1 / "run_summary.json").read_text())

    second = _stub()  # the resubmitted job: same cache, its own run folder
    out2 = m.new_run_dir("stub", "2", tmp_path / "runs")
    be2 = CachedBackend(second, cache, pin=second.pin)
    m.run_job(nodes=nodes, backend=be2, events=events, counts=counts, out=out2, n_all=8,
              model="stub")
    assert be2.cache_hits == 4 and len(second.calls) == 4
    assert not set(first.calls) & set(second.calls)  # no prompt sent twice

    clean = _stub()  # an uninterrupted run from an empty cache
    out3 = m.new_run_dir("stub", "3", tmp_path / "runs")
    m.run_job(nodes=nodes, backend=CachedBackend(clean, DiskCache(tmp_path / "c2"),
                                                 pin=clean.pin),
              events=events, counts=counts, out=out3, n_all=8, model="stub")
    assert len(clean.calls) == 8
    assert _answers(out2) == _answers(out3) and len(_answers(out3)) == 8


def test_a_run_never_overwrites_another(tmp_path: Path) -> None:
    m = _load("run_v2_nodes")
    m.new_run_dir("qwen", "77", tmp_path)
    with pytest.raises(FileExistsError):
        m.new_run_dir("qwen", "77", tmp_path)


def test_scoring_refuses_mixed_runs_unless_told(tmp_path: Path) -> None:
    from tc.analysis.scoring import MixedRunsError, Run, check_compatible

    def run(reg: str, ev: str) -> Run:
        return Run(path=tmp_path, manifest={"model": "x", "register_hash": reg,
                                            "event_set_hash": ev}, records=[], summary={})
    check_compatible([run("a", "e"), run("a", "e")])
    with pytest.raises(MixedRunsError, match="register_hash"):
        check_compatible([run("a", "e"), run("b", "e")])
    with pytest.raises(MixedRunsError, match="event_set_hash"):
        check_compatible([run("a", "e"), run("a", "f")])
    assert check_compatible([run("a", "e"), run("b", "f")], allow_mixed=True)


def test_manifest_records_the_run_settings(tmp_path: Path) -> None:
    m = _load("run_v2_nodes")
    events = _events(2)
    f = tmp_path / "prompt_tokens.csv"
    _counts(events).write_csv(f)
    man = m.manifest(model="qwen2.5-72b", label="hf-abc-bf16", nodes=["text_features"],
                     events=events, counts_path=f, serving={"gres": "gpu:h200:2"},
                     backend_pin="p", max_len=32000, test=None)
    for k in ("git_commit", "register_hash", "label", "serving", "max_input_tokens",
              "max_output_tokens", "event_set_hash", "prompt_tokens_sha256"):
        assert man[k] is not None, k
    assert man["max_input_tokens"] == {"text_features": 31488}
    assert man["max_output_tokens"] == 1024
