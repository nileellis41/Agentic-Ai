"""Run LLM role v2 nodes inside the agents v2 graph against a local vLLM server (HPC).

Three steps, all reading the register (each raises DecisionPending while a key it needs is
pending):

1. Render every prompt once (no model, login node):
       uv run --offline python scripts/run_v2_nodes.py --render-prompts \
           --nodes text_features event_classifier --out reports/v2_nodes/prompts
   -> prompts.jsonl (one rendered prompt per event with an input), prompts_index.csv (node,
   event_id, ticker, form, year of each), render_skips.jsonl (events
   without an input and why), models.json (served models, their chat-template arguments and the
   register hash the prompts were rendered under).
2. Count them with every served model's tokenizer: hpc/count_prompt_tokens.py ->
   prompt_tokens.csv. An event runs on every model when its highest count is within
   llm_roles.<node>.max_input_tokens, else it is skipped as over_limit on every model
   (tc.agents.token_counts).
3. Run one model (one job):
       uv run --offline python scripts/run_v2_nodes.py --nodes text_features event_classifier \
           --prompt-tokens reports/v2_nodes/prompts/prompt_tokens.csv \
           --base-url http://localhost:8000/v1 --model <served model name> \
           --revision <label> --snapshot <weights folder> --run-id <id>

A run writes to its own folder, reports/v2_nodes/runs/<model>_<run id>, and never overwrites one.
manifest.json records the git commit, the register hash, the model and its label, the serving
settings (hpc.serving.<model>), the token limits, the output limit, the event-set hash and the
token-count file's hash. Every reply is cached (data/cache, keyed by the model's pin and the
prompt), so a job that times out or is resubmitted resumes: answered prompts are replayed from
the cache, never sent twice. Per node, node_records.jsonl, skip_counts.json (calls run, each skip
reason, over_limit included, and each flag) and run_summary.json (throughput, invalid-answer and
cut-off rates, server token counts that differ from the table) are written.

--max-events [N] (test job; hpc.test_sample): N events (default n_default) evenly spaced in
filing-date order, drawn only from the events that will run, plus the plus_longest_in_run_set
longest (highest count) events that run; the spread goes to test_sample.json.
--print-max-model-len: this model's highest count over the run set + its output limit.
--check: build everything, check the counts cover every event, call nothing.
--stub SEED: a stub backend with random valid answers (tc.llm.stub) instead of vLLM, for dry
runs; --stub-invalid-rate and --stub-cutoff-rate set its bad-reply rates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

import decisions
from tc.agents.llm_nodes import (
    SPECS,
    Doc,
    build_alert_explainer,
    build_event_classifier,
    build_text_features,
    filing_items,
    served_models,
)
from tc.agents.score_only import score_only_nodes
from tc.agents.text_events import DECISION_TIMES, decision_ts, text_events
from tc.agents.token_counts import (
    event_set_hash,
    max_model_len,
    read_counts,
    token_table,
    with_run_flag,
)
from tc.control.event_graph import EventNodes, LLMNodes, Rules, run_event
from tc.control.graph import require_no_tracing
from tc.data.cache import DiskCache
from tc.llm.backend import CachedBackend, prompt_hash
from tc.llm.served import SERVED, by_served_name
from tc.llm.stub import StubBackend
from tc.llm.vllm import (
    is_gpt_oss,
    output_limit,
    runtime_fingerprint,
    vllm_backend,
    write_fingerprint,
)

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "data" / "parquet"
RUNS = ROOT / "reports" / "v2_nodes" / "runs"
BUILDERS = {"text_features": build_text_features, "alert_explainer": build_alert_explainer,
            "event_classifier": build_event_classifier}
LIMITED = ("text_features", "event_classifier")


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


def node_of(e: dict[str, Any]) -> str:
    return "event_classifier" if "filing" in e else "text_features"


def form_of(e: dict[str, Any]) -> str:
    return e["filing"].kind if "filing" in e else e["docs"][0].kind


def filing_ts(e: dict[str, Any]) -> Any:  # noqa: ANN401
    """When the event's filing was accepted: text_features events carry docs (the filing
    first), classifier events a filing."""
    return e["filing"].release_ts if "filing" in e else e["docs"][0].release_ts


def event_breakdown(events: list[dict[str, Any]]) -> dict[str, int]:
    """Event count by node and form."""
    c = Counter(f"{node_of(e)} {form_of(e)}" for e in events)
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


def graph_packages() -> dict[str, str]:
    """langgraph and langchain-core versions (they must import: the graph runs on them)."""
    import importlib.metadata as md

    import langchain_core  # noqa: F401
    import langgraph  # noqa: F401
    return {n: md.version(n) for n in ("langgraph", "langchain-core")}


def register_hash() -> str:
    return hashlib.sha256(Path(decisions.REGISTER).read_bytes()).hexdigest()


PROMPT_KEYS = (  # the values that shape a rendered prompt or its token count
    "llm_roles.text_features.enabled", "llm_roles.text_features.documents",
    "llm_roles.text_features.fields", "llm_roles.text_features.change_method",
    "llm_roles.text_features.near_duplicate_measure",
    "llm_roles.text_features.near_duplicate_threshold",
    "llm_roles.text_features.skip_without_prior_year", "llm_roles.text_features.decision_time",
    "llm_roles.event_classifier.enabled", "llm_roles.event_classifier.filing_items",
    "llm_roles.event_classifier.going_concern_phrases",
    "llm_roles.event_classifier.going_concern_excerpt",
    "llm_roles.event_classifier.missing_header_label",
    "llm_roles.event_classifier.excerpt_label", "llm_roles.event_classifier.answer_enum",
    "llm_roles.event_classifier.decision_time", "models.primary", "models.additional",
    "models.gpt_oss_reasoning_effort", "evaluation.sealed_year",
)


def prompt_register_hash() -> str:
    """Hash of the register values that shape a prompt or its token count (PROMPT_KEYS):
    another approval elsewhere does not make rendered prompts stale."""
    import yaml
    reg = yaml.safe_load(Path(decisions.REGISTER).read_text(encoding="utf-8"))
    vals = {}
    for k in PROMPT_KEYS:
        node = reg
        for part in k.split("."):
            node = (node or {}).get(part)
        vals[k] = None if node is None else node.get("value")
    return hashlib.sha256(json.dumps(vals, sort_keys=True, default=str).encode()).hexdigest()


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit(root: Path = ROOT) -> str:
    """The code's commit: BUNDLE.json of the HPC bundle, else git (with -dirty when the working
    tree has changes), else unknown."""
    bundle = root / "BUNDLE.json"
    if bundle.is_file():
        return str(json.loads(bundle.read_text(encoding="utf-8"))["commit"])
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                              text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True,
                               text=True, check=True).stdout.strip()
        return head + ("-dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return "unknown"


# --- step 1: render ---------------------------------------------------------------------------


def models_json() -> dict[str, Any]:
    out = {}
    for name in served_models():
        kw = ({"reasoning_effort": str(decisions.get("models.gpt_oss_reasoning_effort"))}
              if is_gpt_oss(name) else {})
        out[name] = {"hf_id": SERVED[name].hf_id, "chat_template_kwargs": kw}
    return out


def render_prompts(nodes: list[str], out: Path,
                   events: list[dict[str, Any]] | None = None) -> dict[str, Counter]:
    """prompts.jsonl, render_skips.jsonl and models.json in `out` (see the module doc)."""
    specs = {n: SPECS[n]("decision_ts") for n in nodes if n in LIMITED}
    events = events_for(nodes) if events is None else events
    out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, Counter] = defaultdict(Counter)
    with (out / "prompts.jsonl").open("w", encoding="utf-8") as fp, \
            (out / "render_skips.jsonl").open("w", encoding="utf-8") as fs, \
            (out / "prompts_index.csv").open("w", encoding="utf-8") as fi:
        fi.write("node,event_id,ticker,form,year\n")
        for e in events:
            node = node_of(e)
            spec = specs.get(node)
            if spec is None:
                continue
            msgs, why = spec.render(e)
            row = {"node": node, "event_id": e["event_id"], "ticker": e["ticker"],
                   "form": form_of(e), "year": filing_ts(e).year}
            if msgs is None:
                fs.write(json.dumps({**row, "skip_reason": why}) + "\n")
                counts[node][why] += 1
                continue
            fp.write(json.dumps({**row, "prompt_hash": prompt_hash(msgs), "messages": msgs})
                     + "\n")
            fi.write(f"{node},{e['event_id']},{e['ticker']},{row['form']},{row['year']}\n")
            counts[node]["rendered"] += 1
    (out / "models.json").write_text(json.dumps(
        {"prompt_register_hash": prompt_register_hash(), "nodes": nodes,
         "models": models_json()}, indent=1),
        encoding="utf-8")
    return counts


# --- run set and test sample ------------------------------------------------------------------


def load_counts(path: Path, nodes: list[str]) -> pl.DataFrame:
    """The token counts, checked against the render the counts came from (same register)."""
    meta = json.loads((path.parent / "models.json").read_text(encoding="utf-8"))
    if meta["prompt_register_hash"] != prompt_register_hash():
        raise SystemExit("the prompts were rendered under other llm_roles/models/evaluation "
                         "register values: render and count them again (hpc/README.md)")
    counts = read_counts(path)
    return counts.filter(pl.col("node").is_in(nodes))


def check_coverage(events: list[dict[str, Any]], counts: pl.DataFrame, skips_path: Path,
                   nodes: list[str]) -> None:
    """Every event of the job's nodes was either counted or skipped at render (no input)."""
    counted = set(zip(counts["node"], counts["event_id"], strict=True))
    skipped = set()
    if skips_path.is_file():
        for line in skips_path.open(encoding="utf-8"):
            r = json.loads(line)
            skipped.add((r["node"], r["event_id"]))
    want = {(node_of(e), e["event_id"]) for e in events if node_of(e) in nodes}
    missing = want - counted - skipped
    if missing:
        raise SystemExit(f"{len(missing)} events are neither counted nor skipped at render, e.g. "
                         f"{sorted(missing)[:3]}: render and count again")


def run_set(events: list[dict[str, Any]], counts: pl.DataFrame
            ) -> tuple[list[dict[str, Any]], dict[tuple[str, str], int]]:
    """(events that will run, highest count per (node, event_id) of those)."""
    flag = with_run_flag(counts).filter(pl.col("runs"))
    top = {(n, i): int(t) for n, i, t in
           zip(flag["node"], flag["event_id"], flag["max_tokens"], strict=True)}
    return [e for e in events if (node_of(e), e["event_id"]) in top], top


def test_sample(events: list[dict[str, Any]], n: int,
                length: Callable[[dict[str, Any]], int]) -> list[dict[str, Any]]:
    """hpc.test_sample: from `events` (the run set), n evenly spaced in filing-date order, plus
    the plus_longest_in_run_set longest (`length`: highest token count) not already taken.
    Returned in filing-date order."""
    rule = decisions.get("hpc.test_sample")
    if (rule.get("order") != "filing_date" or rule.get("spacing") != "even"
            or rule.get("draw_from") != "run_set"):
        raise ValueError(f"hpc.test_sample: only even spacing in filing-date order over the run "
                         f"set is built: {rule!r}")
    extra = int(rule["plus_longest_in_run_set"])
    if n < 1:
        raise ValueError("--max-events must be at least 1")
    ordered = sorted(events, key=lambda e: (filing_ts(e), e["event_id"]))
    m = len(ordered)
    if n >= m:
        return ordered
    idx = [0] if n == 1 else [round(k * (m - 1) / (n - 1)) for k in range(n)]
    taken = set(idx)
    longest = sorted((i for i in range(m) if i not in taken),
                     key=lambda i: (-length(ordered[i]), ordered[i]["event_id"]))[:extra]
    taken |= set(longest)
    return [ordered[i] for i in sorted(taken)]


def sample_spread(events: list[dict[str, Any]], length: Callable[[dict[str, Any]], int]
                  ) -> dict[str, Any]:
    """Years, forms, companies and token lengths (highest count over the models) of a sample."""
    lens = sorted(length(e) for e in events)
    return {
        "events": len(events),
        "nodes": dict(sorted(Counter(node_of(e) for e in events).items())),
        "years": dict(sorted(Counter(filing_ts(e).year for e in events).items())),
        "forms": dict(sorted(Counter(form_of(e) for e in events).items())),
        "companies": len({e["ticker"] for e in events}),
        "max_prompt_tokens": {"min": lens[0] if lens else None,
                              "median": lens[len(lens) // 2] if lens else None,
                              "max": lens[-1] if lens else None},
    }


# --- step 3: run ------------------------------------------------------------------------------


def run_summary(model: str, n_all: int, n_run: int, wall: float, calls: int, cache_hits: int,
                answers: dict[str, Counter]) -> dict[str, Any]:
    """Throughput, invalid-answer and cut-off rates of one job (one model)."""
    hours = wall / 3600

    def rate(n: int) -> float | None:
        return round(n / hours, 1) if hours > 0 else None

    nodes = {}
    for node, a in answers.items():
        ran = a["valid"] + a["invalid"]
        nodes[node] = {
            "ran": ran, "valid": a["valid"], "invalid": a["invalid"],
            "invalid_rate": round(a["invalid"] / ran, 4) if ran else None,
            "valid_strict": a["valid_strict"],
            "valid_strict_rate": round(a["valid_strict"] / ran, 4) if ran else None,
            "finish_reason_length": a["finish_reason_length"],
            "finish_reason_length_rate": round(a["finish_reason_length"] / ran, 4) if ran else None,
            "output_tokens": a["output_tokens"],
            "server_token_count_differs": a["server_token_count_differs"],
            "invalid_reasons": {k.split(": ", 1)[1]: v for k, v in sorted(a.items())
                                if k.startswith("invalid_reason: ")},
        }
    return {"model": model, "events_available": n_all, "events_run": n_run,
            "wall_seconds": round(wall, 1), "events_per_hour": rate(n_run),
            "llm_calls": calls, "llm_cache_hits": cache_hits, "llm_calls_per_hour": rate(calls),
            "nodes": nodes}


def new_run_dir(model_job: str, run_id: str, runs: Path = RUNS) -> Path:
    out = runs / f"{model_job}_{run_id}"
    out.mkdir(parents=True, exist_ok=False)  # a run never overwrites another
    return out


def run_job(*, nodes: list[str], backend: Any, events: list[dict[str, Any]],  # noqa: ANN401
            counts: pl.DataFrame, out: Path, n_all: int, model: str,
            after_build: Callable[[], None] | None = None) -> dict[str, Any]:
    """Build the nodes, then run every event through the graph; writes node_records.jsonl,
    skip_counts.json and run_summary.json to `out`. `backend` is a CachedBackend."""
    require_no_tracing()
    counts_tbl = token_table(counts)
    log = (out / "node_records.jsonl").open("a", encoding="utf-8")
    skips: dict[str, Counter] = defaultdict(Counter)
    answers: dict[str, Counter] = defaultdict(Counter)
    reg_model = model if model in SERVED else None

    def record(r: dict[str, Any]) -> None:
        log.write(json.dumps(r, default=str) + "\n")
        log.flush()
        skips[r["node"]]["ran" if r["ran"] else r["skip_reason"]] += 1
        for flag in r.get("flags") or ():  # e.g. section_header_missing: ran, but flagged
            skips[r["node"]][flag] += 1
        if r["ran"]:
            a = answers[r["node"]]
            a["valid" if r["valid"] else "invalid"] += 1
            a["valid_strict"] += bool(r.get("valid_strict"))
            if not r["valid"]:
                a[f"invalid_reason: {str(r['invalid_reason']).split(':')[0]}"] += 1
            if r.get("finish_reason") == "length":
                a["finish_reason_length"] += 1
            a["output_tokens"] += int(r.get("output_tokens") or 0)
            srv = r.get("prompt_tokens_server")
            if srv is not None and reg_model and srv != r["prompt_tokens"].get(reg_model):
                a["server_token_count_differs"] += 1

    kw = {"asof_col": "decision_ts", "record": record, "tokens": counts_tbl}
    llm = LLMNodes(**{n: BUILDERS[n](backend, **kw) for n in nodes})
    rules = rules_for(nodes)
    qn = quant_nodes(nodes)
    if after_build is not None:
        after_build()
    t0 = time.perf_counter()
    try:
        for e in events:
            run_event(qn, rules, e, llm)
    finally:
        wall = time.perf_counter() - t0
        log.close()
        (out / "skip_counts.json").write_text(json.dumps(skips, indent=2, sort_keys=True))
        summary = run_summary(model, n_all, len(events), wall, backend.calls,
                              backend.cache_hits, answers)
        (out / "run_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True))
    return summary


def manifest(*, model: str, label: str, nodes: list[str], events: list[dict[str, Any]],
             counts_path: Path, serving: Any, backend_pin: str,  # noqa: ANN401
             max_len: int | None, test: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "created": datetime.now().isoformat(timespec="seconds"),
        "git_commit": git_commit(), "register_hash": register_hash(),
        "packages": graph_packages(),
        "model": model, "label": label, "backend_pin": backend_pin, "serving": serving,
        "nodes": nodes,
        "max_input_tokens": {n: int(decisions.get(f"llm_roles.{n}.max_input_tokens"))
                             for n in nodes if n in LIMITED},
        "max_output_tokens": output_limit(model) if model in SERVED else None,
        "max_model_len": max_len,
        "events": len(events), "event_set_hash": event_set_hash(events),
        "prompt_tokens_file": str(counts_path), "prompt_tokens_sha256": file_hash(counts_path),
        "test_sample": test,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--nodes", nargs="+", choices=sorted(BUILDERS), required=True)
    p.add_argument("--render-prompts", action="store_true")
    p.add_argument("--prompt-tokens", type=Path)
    p.add_argument("--base-url")
    p.add_argument("--model", help="served model name (vLLM --served-model-name)")
    p.add_argument("--revision", help="label: hf-<commit>-<weights precision>")
    p.add_argument("--snapshot", type=Path)
    p.add_argument("--out", type=Path, help="--render-prompts: output folder")
    p.add_argument("--run-id", default=datetime.now().strftime("%Y%m%d-%H%M%S"))
    p.add_argument("--runs-dir", type=Path, default=RUNS)
    p.add_argument("--cache-dir", type=Path, default=ROOT / "data" / "cache")
    p.add_argument("--timeout-s", type=float, default=180)
    p.add_argument("--max-events", type=int, nargs="?", const=0, default=None,
                   help="test job (hpc.test_sample): N events, default n_default")
    p.add_argument("--print-max-model-len", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--stub", type=int, metavar="SEED")
    p.add_argument("--stub-invalid-rate", type=float, default=0.0)
    p.add_argument("--stub-cutoff-rate", type=float, default=0.0)
    a = p.parse_args()

    if a.render_prompts:
        out = a.out if a.out.is_absolute() else ROOT / a.out
        counts = render_prompts(a.nodes, out)
        for node, c in sorted(counts.items()):
            print(f"{node}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
        print(f"-> {out}/prompts.jsonl; count them next (hpc/count_prompt_tokens.py)")
        return
    if a.prompt_tokens is None:
        raise SystemExit("--prompt-tokens is needed (render and count the prompts first)")
    counts_path = a.prompt_tokens if a.prompt_tokens.is_absolute() else ROOT / a.prompt_tokens
    counts = load_counts(counts_path, a.nodes)
    model = "stub" if a.stub is not None else by_served_name(a.model)
    if a.print_max_model_len:
        print(max_model_len(counts, [n for n in a.nodes if n in LIMITED], model,
                            output_limit(model)))
        return

    events = events_for(a.nodes)
    n_all = len(events)
    check_coverage(events, counts, counts_path.parent / "render_skips.jsonl", a.nodes)
    test = None
    if a.max_events is not None:
        runnable, top = run_set(events, counts)
        n = a.max_events or int(decisions.get("hpc.test_sample")["n_default"])

        def length(e: dict[str, Any]) -> int:
            return top[(node_of(e), e["event_id"])]

        events = test_sample(runnable, n, length)
        test = {"n": n, **sample_spread(events, length)}
    serving = ("stub" if a.stub is not None else decisions.get(f"hpc.serving.{SERVED[model].job}"))
    max_len = (None if a.stub is not None else
               max_model_len(counts, [n for n in a.nodes if n in LIMITED], model,
                             output_limit(model)))

    with httpx.Client() as http:
        if a.stub is not None:
            specs = [SPECS[n]("decision_ts") for n in a.nodes if n in LIMITED]
            inner = StubBackend([(s.template.system[:60], s.schema) for s in specs if s],
                                seed=a.stub, invalid_rate=a.stub_invalid_rate,
                                cutoff_rate=a.stub_cutoff_rate)
            label = inner.pin
        else:
            inner = vllm_backend(http, a.base_url, a.model, a.revision, a.timeout_s)
            label = a.revision
        backend = CachedBackend(inner, DiskCache(a.cache_dir), pin=inner.pin)
        if a.check:
            kw = {"asof_col": "decision_ts", "record": lambda r: None,
                  "tokens": token_table(counts)}
            LLMNodes(**{n: BUILDERS[n](backend, **kw) for n in a.nodes})
            quant_nodes(a.nodes)
            if test:
                print(f"test sample: {json.dumps(test)}")
            print(f"check passed: nodes {a.nodes}, {len(events)} events, model {model}, "
                  f"max_model_len {max_len}, packages {graph_packages()}")
            for k, v in event_breakdown(events).items():
                print(f"  {k}: {v}")
            return
        job = SERVED[model].job if model in SERVED else model
        out = new_run_dir(job, a.run_id, a.runs_dir)
        (out / "manifest.json").write_text(json.dumps(manifest(
            model=model, label=label, nodes=a.nodes, events=events, counts_path=counts_path,
            serving=serving, backend_pin=inner.pin, max_len=max_len, test=test), indent=1))
        if test:
            (out / "test_sample.json").write_text(json.dumps(test, indent=2))

        def fingerprint() -> None:
            if a.stub is None:
                write_fingerprint(runtime_fingerprint(http, a.base_url, a.snapshot),
                                  out / "runtime.json")

        summary = run_job(nodes=a.nodes, backend=backend, events=events, counts=counts,
                          out=out, n_all=n_all, model=model, after_build=fingerprint)
    print(f"{summary['events_run']} events; {backend.calls} LLM calls, "
          f"{backend.cache_hits} cached -> {out}")
    skips = json.loads((out / "skip_counts.json").read_text())
    for node, c in sorted(skips.items()):
        print(f"{node}: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
    for node, n in sorted(summary["nodes"].items()):
        print(f"{node}: invalid {n['invalid']} of {n['ran']} ({n['invalid_rate']}), "
              f"cut off {n['finish_reason_length']}")


if __name__ == "__main__":
    main()
