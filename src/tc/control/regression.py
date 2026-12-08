"""Regression baseline of the agents v2 graphs (docs/agents_v2.md section 3; Nile 2026-12-08,
A0b/A2). Two fixed samples run through the graph with a stub LLM backend (random valid answers,
fixed seed), recorded field by field:

- score-only path: the first N text_features events and the first M event_classifier events
  (filing-date order) of the local text tables, through gate bypass -> text_features ->
  log, Bull/Bear/PM pass through, event_classifier on its log_only branch. Token counts are
  synthetic (characters / 4 per served model) so the sample does not depend on a count file.
- HY graph: a synthetic weekly panel (fixed seed; panel_H has never been built, so no real HY
  weeks exist) through book H's quant nodes, prev_weight carried from week to week as
  tc.portfolio.engine.decide does, with all rules on and with all decision rules off.

`record(state)` turns a graph state into plain JSON. The baseline files are in
tests/regression/; tests/test_regression_graph.py reruns both samples and compares every field
of every record.
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[3]
BASELINE = ROOT / "tests" / "regression"
SEED = 20261208
N_TEXT, N_CLASSIFIER, N_WEEKS = 20, 10, 60


def _plain(v: Any) -> Any:  # noqa: ANN401
    if isinstance(v, BaseModel):
        return _plain(v.model_dump())
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in sorted(v.items())}
    if isinstance(v, list | tuple):
        return [_plain(x) for x in v]
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, float) and v != v:
        return "nan"
    return v


def record(state: dict[str, Any], event_id: str) -> dict[str, Any]:
    """Every field of a graph state except the input event (identified by event_id)."""
    return {"event_id": event_id, **{k: _plain(v) for k, v in sorted(state.items())
                                     if k != "event"}}


# --- score-only path ----------------------------------------------------------------------


class CharTokens:
    """Synthetic token counts: characters / 4, the same for every served model."""

    def __init__(self) -> None:
        from tc.agents.llm_nodes import served_models
        self.models = served_models()

    def counts(self, messages: list[dict[str, str]]) -> dict[str, int]:
        n = sum(len(m["content"]) for m in messages) // 4
        return dict.fromkeys(self.models, n)


def score_only_sample() -> list[dict[str, Any]]:
    import importlib.util
    spec = importlib.util.spec_from_file_location("rv2", ROOT / "scripts" / "run_v2_nodes.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    ev = m.events_for(["text_features", "event_classifier"])
    tf = sorted((e for e in ev if "filing" not in e), key=lambda e: (m.filing_ts(e), e["event_id"]))
    ec = sorted((e for e in ev if "filing" in e), key=lambda e: (m.filing_ts(e), e["event_id"]))
    return tf[:N_TEXT] + ec[:N_CLASSIFIER]


def run_score_only(events: list[dict[str, Any]], run: Any = None) -> list[dict[str, Any]]:  # noqa: ANN401
    """Each event through the score-only graph; one record per event (graph state + the LLM
    node records). `run` is the graph runner (default tc.control.event_graph.run_event)."""
    from tc.agents.llm_nodes import (
        build_event_classifier,
        build_text_features,
        event_classifier_spec,
        text_features_spec,
    )
    from tc.agents.score_only import score_only_nodes
    from tc.control.event_graph import LLMNodes, Rules, run_event
    from tc.llm.stub import StubBackend

    run = run_event if run is None else run
    specs = [text_features_spec("decision_ts"), event_classifier_spec("decision_ts")]
    stub = StubBackend([(s.template.system[:60], s.schema) for s in specs], seed=SEED,
                       invalid_rate=0.1, cutoff_rate=0.05)
    tokens = CharTokens()
    log: list[dict[str, Any]] = []
    kw = {"asof_col": "decision_ts", "record": log.append, "tokens": tokens}
    llm = LLMNodes(text_features=build_text_features(stub, **kw),
                   event_classifier=build_event_classifier(stub, **kw))
    out = []
    for e in events:
        state = run(score_only_nodes(), Rules(highvol_gate=False), e, llm)
        out.append(record(state, e["event_id"]))
    return out


# --- HY graph -----------------------------------------------------------------------------


def hy_weeks(n: int = N_WEEKS, seed: int = SEED,
             start: datetime = datetime(2018, 1, 5, 16, 0)) -> list[dict[str, Any]]:
    """Synthetic weekly HY decision rows (z-score-scale evidence columns), fixed seed."""
    from tc.agents.books import columns
    rng = random.Random(seed)
    t0 = start
    rows = []
    for i in range(n):
        row: dict[str, Any] = {"event_id": f"w{i:03d}", "decision_ts": t0 + timedelta(weeks=i),
                               "vix": 15 + 10 * rng.random()}
        for c in columns("hy"):
            row[c] = None if rng.random() < 0.05 else rng.gauss(0, 1.2)
        rows.append(row)
    return rows


def run_hy(weeks: list[dict[str, Any]], all_off: bool = False, run: Any = None,  # noqa: ANN401
           rules: Any = None) -> list[dict[str, Any]]:  # noqa: ANN401
    """Book H's quant nodes (unit scaler, band 0.5) through the graph, prev_weight carried."""
    from tc.agents.books import columns, make_highvol_gate, make_nodes
    from tc.agents.cases import Scaler
    from tc.agents.pm import PMParams
    from tc.control.event_graph import ALL_OFF, Rules, run_event

    run = run_event if run is None else run
    cols = columns("hy")
    scaler = Scaler(mean=dict.fromkeys(cols, 0.0), std=dict.fromkeys(cols, 1.0),
                    n=dict.fromkeys(cols, 100), window=("1998-01-01", "2019-12-31"))
    nodes = make_nodes("hy", scaler, PMParams(book="hy", band=0.5), make_highvol_gate(0.0),
                       asof_col="decision_ts")
    if rules is None:
        rules = ALL_OFF if all_off else Rules(highvol_gate=False)
    held, out = 1.0, []
    for w in weeks:
        event = {**w, "prev_weight": held}
        state = run(nodes, rules, event)
        d = state.get("decision")
        held = float(state.get("final_size") or 0.0) if d is not None else held
        out.append(record(state, w["event_id"]))
    return out


def write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n",
                    encoding="utf-8")


def read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def differences(old: list[dict[str, Any]], new: list[dict[str, Any]],
                fields: str = "baseline") -> list[tuple[str, str, Any, Any]]:
    """(event_id, field, old, new) for every baseline field that differs; with
    fields='baseline' a field the new record adds is not a difference (listed apart)."""
    out = []
    if [r["event_id"] for r in old] != [r["event_id"] for r in new]:
        out.append(("*", "event_ids", [r["event_id"] for r in old],
                    [r["event_id"] for r in new]))
        return out
    for a, b in zip(old, new, strict=True):
        keys = set(a) if fields == "baseline" else set(a) | set(b)
        for k in sorted(keys):
            if a.get(k, "<missing>") != b.get(k, "<missing>"):
                out.append((a["event_id"], k, a.get(k, "<missing>"), b.get(k, "<missing>")))
    return out


def main() -> None:
    write(BASELINE / "score_only_baseline.jsonl", run_score_only(score_only_sample()))
    weeks = hy_weeks()
    write(BASELINE / "hy_baseline.jsonl", run_hy(weeks))
    write(BASELINE / "hy_all_off_baseline.jsonl", run_hy(weeks, all_off=True))
    print(f"baseline -> {BASELINE}")


if __name__ == "__main__":
    main()
