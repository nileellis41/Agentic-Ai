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

--max-events N (test job; hpc.test_sample, Nile 2026-12-08): N events evenly spaced across the
sample in filing-date order, plus the 5 longest inputs that fit within the node's character
limit (llm_roles.<node>.max_input_chars); --check prints the sample's spread (years, forms,
names, input lengths). --print-max-model-len prints vLLM's --max-model-len for the nodes
(tc.llm.vllm.max_model_len). <out>/run_summary.json records, for this job's model: wall time
of the event loop, events and LLM calls per hour (cached replies are counted and reported
apart), output tokens, and per node the calls run, valid and invalid answers, the invalid-answer
rate, invalid reasons and replies cut off at the token limit (finish_reason length, count and
rate). Model loading before the runner starts is not included.
"""

from __future__ import annotations

import argparse
import json
import time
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
    classifier_input,
    filing_items,
    text_features_input,
)
from tc.agents.score_only import score_only_nodes
from tc.agents.text_events import DECISION_TIMES, decision_ts, text_events
from tc.control.event_graph import EventNodes, LLMNodes, Rules, run_event
from tc.control.graph import require_no_tracing
from tc.data.cache import DiskCache
from tc.llm.backend import CachedBackend
from tc.llm.vllm import max_model_len, runtime_fingerprint, vllm_backend, write_fingerprint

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


def run_summary(model: str, n_all: int, n_run: int, wall: float, calls: int, cache_hits: int,
                answers: dict[str, Counter]) -> dict[str, Any]:
    """Throughput and invalid-answer rate of one job (one model)."""
    hours = wall / 3600

    def rate(n: int) -> float | None:
        return round(n / hours, 1) if hours > 0 else None

    nodes = {}
    for node, a in answers.items():
        ran = a["valid"] + a["invalid"]
        nodes[node] = {
            "ran": ran, "valid": a["valid"], "invalid": a["invalid"],
            "invalid_rate": round(a["invalid"] / ran, 4) if ran else None,
            "finish_reason_length": a["finish_reason_length"],
            "finish_reason_length_rate": round(a["finish_reason_length"] / ran, 4) if ran else None,
            "output_tokens": a["output_tokens"],
            "invalid_reasons": {k.split(": ", 1)[1]: v for k, v in sorted(a.items())
                                if k.startswith("invalid_reason: ")},
        }
    return {"model": model, "events_available": n_all, "events_run": n_run,
            "wall_seconds": round(wall, 1), "events_per_hour": rate(n_run),
            "llm_calls": calls, "llm_cache_hits": cache_hits, "llm_calls_per_hour": rate(calls),
            "nodes": nodes}


def filing_ts(e: dict[str, Any]) -> Any:  # noqa: ANN401
    """When the event's filing was accepted: text_features events carry docs (the filing
    first), classifier events a filing."""
    return e["filing"].release_ts if "filing" in e else e["docs"][0].release_ts


def input_chars_fn() -> Any:  # noqa: ANN401
    """event -> length in characters of the input its node would show, or None when the node
    would skip it (over its max_input_chars included). Register values as the nodes read them."""
    sealed = int(decisions.get("evaluation.sealed_year"))
    cache: dict[str, dict[str, Any]] = {}

    def tf() -> dict[str, Any]:
        if "tf" not in cache:
            cache["tf"] = dict(
                documents=decisions.get("llm_roles.text_features.documents"),
                change_method=decisions.get("llm_roles.text_features.change_method"),
                max_chars=int(decisions.get("llm_roles.text_features.max_input_chars")),
                sealed=sealed)
        return cache["tf"]

    def ec() -> dict[str, Any]:
        if "ec" not in cache:
            items, gc = filing_items(decisions.get("llm_roles.event_classifier.filing_items"))
            key = "llm_roles.event_classifier."
            cache["ec"] = dict(
                items=items, going_concern=gc,
                phrases=decisions.get(key + "going_concern_phrases") if gc else None,
                excerpt=decisions.get(key + "going_concern_excerpt") if gc else None,
                missing_header=decisions.get(key + "missing_header_label") if gc else None,
                excerpt_label=decisions.get(key + "excerpt_label") if gc else None,
                max_chars=int(decisions.get(key + "max_input_chars")), sealed=sealed)
        return cache["ec"]

    def length(e: dict[str, Any]) -> int | None:
        if "filing" in e:
            inp, _, _ = classifier_input(e["filing"], e["ticker"], e["decision_ts"], **ec())
        else:
            inp, _ = text_features_input(e["docs"], e["ticker"], e["decision_ts"], **tf())
        return None if inp is None else len(inp.text())

    return length


def test_sample(events: list[dict[str, Any]], n: int, length: Any  # noqa: ANN401
                ) -> list[dict[str, Any]]:
    """hpc.test_sample: n events evenly spaced across the sample in filing-date order, plus the
    longest inputs within the limit (plus_longest_within_limit of them) not already taken.
    Returned in filing-date order."""
    rule = decisions.get("hpc.test_sample")
    if rule.get("order") != "filing_date" or rule.get("spacing") != "even":
        raise ValueError(f"hpc.test_sample: only even spacing in filing-date order is built: "
                         f"{rule!r}")
    extra = int(rule["plus_longest_within_limit"])
    if n < 1:
        raise ValueError("--max-events must be at least 1")
    ordered = sorted(events, key=lambda e: (filing_ts(e), e["event_id"]))
    m = len(ordered)
    if n >= m:
        return ordered
    idx = [0] if n == 1 else [round(k * (m - 1) / (n - 1)) for k in range(n)]
    taken = set(idx)
    sized = [(length(ordered[i]), i) for i in range(m) if i not in taken]
    longest = sorted(((c, i) for c, i in sized if c is not None),
                     key=lambda t: (-t[0], ordered[t[1]]["event_id"]))[:extra]
    taken |= {i for _, i in longest}
    return [ordered[i] for i in sorted(taken)]


def sample_spread(events: list[dict[str, Any]], length: Any  # noqa: ANN401
                  ) -> dict[str, Any]:
    """Years, forms, names and input lengths (characters) of a sample."""
    lens = sorted(c for c in (length(e) for e in events) if c is not None)
    kinds = Counter(e["filing"].kind if "filing" in e else e["docs"][0].kind for e in events)
    return {
        "events": len(events),
        "years": dict(sorted(Counter(filing_ts(e).year for e in events).items())),
        "forms": dict(sorted(kinds.items())),
        "names": len({e["ticker"] for e in events}),
        "input_chars": {"within_limit": len(lens), "skipped": len(events) - len(lens),
                        "min": lens[0] if lens else None,
                        "median": lens[len(lens) // 2] if lens else None,
                        "max": lens[-1] if lens else None},
    }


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
    p.add_argument("--max-events", type=int, default=None,
                   help="test job: N events evenly spaced in filing-date order plus the longest "
                        "inputs within the limit (hpc.test_sample; default: all events)")
    p.add_argument("--print-max-model-len", action="store_true",
                   help="print vLLM --max-model-len for --nodes and stop")
    p.add_argument("--check", action="store_true",
                   help="build everything from the register and stop (no server is called)")
    a = p.parse_args()
    if a.print_max_model_len:
        print(max_model_len(a.nodes))
        return
    require_no_tracing()
    out = a.out if a.out.is_absolute() else ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    log = (out / "node_records.jsonl").open("a", encoding="utf-8")

    counts: dict[str, Counter] = defaultdict(Counter)
    answers: dict[str, Counter] = defaultdict(Counter)

    def record(r: dict[str, Any]) -> None:
        log.write(json.dumps(r, default=str) + "\n")
        log.flush()
        counts[r["node"]]["ran" if r["ran"] else r["skip_reason"]] += 1
        for flag in r.get("flags") or ():  # e.g. section_header_missing: ran, but flagged
            counts[r["node"]][flag] += 1
        if r["ran"]:
            a = answers[r["node"]]
            a["valid" if r["valid"] else "invalid"] += 1
            if not r["valid"]:
                a[f"invalid_reason: {str(r['invalid_reason']).split(':')[0]}"] += 1
            if r.get("finish_reason") == "length":
                a["finish_reason_length"] += 1
            a["output_tokens"] += int(r.get("output_tokens") or 0)

    with httpx.Client() as http:
        inner = vllm_backend(http, a.base_url, a.model, a.revision, a.timeout_s)
        backend = CachedBackend(inner, DiskCache(ROOT / "data" / "cache"), pin=inner.pin)
        kw = {"asof_col": "decision_ts", "record": record}
        llm = LLMNodes(**{n: BUILDERS[n](backend, **kw) for n in a.nodes})
        rules = rules_for(a.nodes)
        nodes = quant_nodes(a.nodes)
        events = events_for(a.nodes)
        n_all = len(events)
        if a.max_events is not None:
            length = input_chars_fn()
            events = test_sample(events, a.max_events, length)
            spread = sample_spread(events, length)
            (out / "test_sample.json").write_text(json.dumps(spread, indent=2))
        if a.check:
            if a.max_events is not None:
                print(f"--max-events {a.max_events}: test sample of {len(events)} of {n_all} "
                      f"events: {json.dumps(spread)}")
            print(f"check passed: nodes {a.nodes}, {len(events)} events")
            for k, v in event_breakdown(events).items():
                print(f"  {k}: {v}")
            return
        write_fingerprint(runtime_fingerprint(http, a.base_url, a.snapshot),
                          out / "runtime.json")
        t0 = time.perf_counter()
        results = [run_event(nodes, rules, e, llm) for e in events]
        wall = time.perf_counter() - t0
    log.close()
    (out / "skip_counts.json").write_text(json.dumps(counts, indent=2, sort_keys=True))
    summary = run_summary(a.model, n_all, len(events), wall, backend.calls, backend.cache_hits,
                          answers)
    (out / "run_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True))
    print(f"{len(results)} events; {backend.calls} LLM calls, {backend.cache_hits} cached")
    for node, c in sorted(counts.items()):
        print(f"{node}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
    print(f"{a.model}: {summary['events_per_hour']} events/h, "
          f"{summary['llm_calls_per_hour']} LLM calls/h over {summary['wall_seconds']} s")
    for node, n in sorted(summary["nodes"].items()):
        print(f"{node}: invalid {n['invalid']} of {n['ran']} ({n['invalid_rate']}), "
              f"cut off at the token limit {n['finish_reason_length']}")


if __name__ == "__main__":
    main()
