"""Run the LLM role v2 nodes inside the agents v2 graph against a local vLLM server (HPC).

    uv run --offline python scripts/run_v2_nodes.py --base-url http://localhost:8000/v1 \
        --model <served model name> --revision <hf commit> --snapshot <weights folder> \
        --out reports/v2_nodes/<run>

Order: build the vLLM backend and the three nodes from the register (raises DecisionPending while
a key they need is pending; nothing is called), write the runtime fingerprint (GPUs, vLLM
version, weights), then run every event through the graph (gate -> [LLM nodes] -> Bull || Bear ->
PM -> Risk Manager -> Auditor). Every LLM call is a graph node; there is no direct call here.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import httpx

import decisions
from tc.agents.llm_nodes import build_alert_explainer, build_event_classifier, build_text_features
from tc.control.event_graph import EventNodes, LLMNodes, Rules, run_event
from tc.control.graph import require_no_tracing
from tc.data.cache import DiskCache
from tc.llm.backend import CachedBackend
from tc.llm.vllm import runtime_fingerprint, vllm_backend, write_fingerprint

ROOT = Path(__file__).resolve().parents[1]


def base_book_nodes() -> tuple[EventNodes, list[dict[str, Any]]]:
    """The quant nodes and point-in-time events of the base book. Both depend on base_book.*,
    which is pending: this raises DecisionPending until Nile sets it."""
    book = decisions.get("base_book.book")
    for k in ("bull_evidence", "bear_evidence", "pm_rule"):
        decisions.get(f"base_book.{k}")
    raise NotImplementedError(f"base book {book!r}: its graph nodes and events are not built yet")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-url", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--snapshot", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--timeout-s", type=float, default=180)
    a = p.parse_args()
    require_no_tracing()
    out = a.out if a.out.is_absolute() else ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    log = (out / "node_records.jsonl").open("a", encoding="utf-8")

    def record(r: dict[str, Any]) -> None:
        log.write(json.dumps(r, default=str) + "\n")
        log.flush()

    with httpx.Client() as http:
        inner = vllm_backend(http, a.base_url, a.model, a.revision, a.timeout_s)
        backend = CachedBackend(inner, DiskCache(ROOT / "data" / "cache"), pin=inner.pin)
        kw = {"asof_col": "decision_ts", "record": record}
        llm = LLMNodes(text_features=build_text_features(backend, **kw),
                       alert_explainer=build_alert_explainer(backend, **kw),
                       event_classifier=build_event_classifier(backend, **kw))
        nodes, events = base_book_nodes()
        write_fingerprint(runtime_fingerprint(http, a.base_url, a.snapshot),
                          out / "runtime.json")
        results = [run_event(nodes, Rules(), e, llm) for e in events]
    log.close()
    print(f"{len(results)} events; {backend.calls} LLM calls, {backend.cache_hits} cached")


if __name__ == "__main__":
    main()
