"""Run LLM role v2 nodes inside the agents v2 graph against a local vLLM server (HPC).

    uv run --offline python scripts/run_v2_nodes.py --nodes text_features \
        --base-url http://localhost:8000/v1 --model <served model name> \
        --revision <hf commit> --snapshot <weights folder> --out reports/v2_nodes/<run>

Order: build the vLLM backend and the requested nodes from the register, the base book's graph
nodes and the events (each raises DecisionPending while a key it needs is pending; nothing is
called before all are built), write the runtime fingerprint (GPUs, vLLM version, weights), then
run every event through the graph (gate -> [LLM nodes] -> Bull || Bear -> PM -> Risk Manager ->
Auditor). Every LLM call is a graph node; there is no direct call here. Node records (answers,
skips, prompt hashes) go to <out>/node_records.jsonl; per node, the count of calls run and of
each skip reason (over_limit included) and of each flag on calls that ran
(section_header_missing) goes to <out>/skip_counts.json and is printed.

Events: text_features, one per in-scope filing of data/parquet/text_features/
periodic_filings.parquet; event_classifier (case study), one per 8-K of
data/parquet/event_classifier/trigger_8k.parquet and one per 10-K/10-Q with going-concern
language of data/parquet/event_classifier/going_concern_filings.parquet. --check prints the
event count by node and form.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import httpx
import polars as pl

import decisions
from tc.agents.llm_nodes import (
    Doc,
    build_alert_explainer,
    build_event_classifier,
    build_text_features,
    filing_items,
)
from tc.agents.score_only import score_only_nodes
from tc.agents.text_events import DECISION_TIMES, decision_ts, text_events
from tc.control.event_graph import EventNodes, LLMNodes, Rules, run_event
from tc.control.graph import require_no_tracing
from tc.data.cache import DiskCache
from tc.llm.backend import CachedBackend
from tc.llm.vllm import runtime_fingerprint, vllm_backend, write_fingerprint

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "data" / "parquet"
BUILDERS = {"text_features": build_text_features, "alert_explainer": build_alert_explainer,
            "event_classifier": build_event_classifier}
def base_book_nodes() -> EventNodes:
    """The quant nodes of the base book (base_book.book = V1 enhanced index). Its Bull/Bear
    evidence and PM rule are pending: this raises DecisionPending until Nile sets them."""
    book = decisions.get("base_book.book")
    for k in ("bull_evidence", "bear_evidence", "pm_rule"):
        decisions.get(f"base_book.{k}")
    raise NotImplementedError(f"base book {book!r}: its graph nodes are not built yet")


def score_only(nodes: list[str]) -> bool:
    return ("text_features" in nodes
            and decisions.get("llm_roles.text_features.action_map") == "score_only")


def rules_for(nodes: list[str]) -> Rules:
    """Graph rules from the register; a score-only text_features run bypasses the gate
    (llm_roles.text_features.gate_bypass = true: every filing is scored)."""
    if score_only(nodes):
        if decisions.get("llm_roles.text_features.gate_bypass") is True:
            return Rules(highvol_gate=False)
    return Rules()


def quant_nodes(nodes: list[str]) -> EventNodes:
    """Score-only: pass-through Bull/Bear/PM (graph.score_only_path). Otherwise the base book."""
    return score_only_nodes() if score_only(nodes) else base_book_nodes()


def trading_days() -> list:
    return pl.read_parquet(TABLES / "text_features" / "trading_days.parquet")["date"].to_list()


def classifier_events(days: list) -> list[dict[str, Any]]:
    at = DECISION_TIMES[decisions.get("llm_roles.event_classifier.decision_time")]
    sealed = int(decisions.get("evaluation.sealed_year"))
    out = []
    for r in pl.read_parquet(TABLES / "event_classifier" / "trigger_8k.parquet").iter_rows(
            named=True):
        ts = decision_ts(r["acceptance_et"], days, at, sealed)
        if ts is None or not r["text"]:
            continue
        doc = Doc(doc_id=r["accession"], kind="8-K", ticker=r["symbol"],
                  release_ts=r["acceptance_et"], text=r["text"],
                  items=tuple(i for i in (r["items"] or "").split(",") if i))
        out.append({"event_id": r["accession"], "ticker": r["symbol"], "decision_ts": ts,
                    "filing": doc})
    _, going_concern = filing_items(decisions.get("llm_roles.event_classifier.filing_items"))
    if going_concern:
        for r in pl.read_parquet(TABLES / "event_classifier" /
                                 "going_concern_filings.parquet").iter_rows(named=True):
            ts = decision_ts(r["acceptance_et"], days, at, sealed)
            if ts is None or not r["text"]:
                continue
            doc = Doc(doc_id=r["accession"], kind=r["form"], ticker=r["symbol"],
                      release_ts=r["acceptance_et"], text=r["text"])
            out.append({"event_id": r["accession"], "ticker": r["symbol"],
                        "decision_ts": ts, "filing": doc})
    return out


def event_breakdown(events: list[dict[str, Any]]) -> dict[str, int]:
    """Event count by node and form: text_features events carry docs, classifier events a
    filing."""
    c: Counter = Counter()
    for e in events:
        if "filing" in e:
            c[f"event_classifier {e['filing'].kind}"] += 1
        else:
            c[f"text_features {e['docs'][0].kind}"] += 1
    return dict(sorted(c.items()))


def events_for(nodes: list[str]) -> list[dict[str, Any]]:
    days = trading_days()
    out: list[dict[str, Any]] = []
    if "text_features" in nodes:
        out += text_events(pl.read_parquet(TABLES / "text_features" / "periodic_filings.parquet"),
                           days)
    if "event_classifier" in nodes:
        out += classifier_events(days)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--nodes", nargs="+", choices=sorted(BUILDERS), required=True)
    p.add_argument("--base-url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--snapshot", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--timeout-s", type=float, default=180)
    p.add_argument("--check", action="store_true",
                   help="build everything from the register and stop (no server is called)")
    a = p.parse_args()
    require_no_tracing()
    out = a.out if a.out.is_absolute() else ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    log = (out / "node_records.jsonl").open("a", encoding="utf-8")

    counts: dict[str, Counter] = defaultdict(Counter)

    def record(r: dict[str, Any]) -> None:
        log.write(json.dumps(r, default=str) + "\n")
        log.flush()
        counts[r["node"]]["ran" if r["ran"] else r["skip_reason"]] += 1
        for flag in r.get("flags") or ():  # e.g. section_header_missing: ran, but flagged
            counts[r["node"]][flag] += 1

    with httpx.Client() as http:
        inner = vllm_backend(http, a.base_url, a.model, a.revision, a.timeout_s)
        backend = CachedBackend(inner, DiskCache(ROOT / "data" / "cache"), pin=inner.pin)
        kw = {"asof_col": "decision_ts", "record": record}
        llm = LLMNodes(**{n: BUILDERS[n](backend, **kw) for n in a.nodes})
        rules = rules_for(a.nodes)
        nodes = quant_nodes(a.nodes)
        events = events_for(a.nodes)
        if a.check:
            print(f"check passed: nodes {a.nodes}, {len(events)} events")
            for k, v in event_breakdown(events).items():
                print(f"  {k}: {v}")
            return
        write_fingerprint(runtime_fingerprint(http, a.base_url, a.snapshot),
                          out / "runtime.json")
        results = [run_event(nodes, rules, e, llm) for e in events]
    log.close()
    (out / "skip_counts.json").write_text(json.dumps(counts, indent=2, sort_keys=True))
    print(f"{len(results)} events; {backend.calls} LLM calls, {backend.cache_hits} cached")
    for node, c in sorted(counts.items()):
        print(f"{node}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))


if __name__ == "__main__":
    main()
