"""HPC plumbing for the LLM role v2 nodes: the vLLM backend (against a fake OpenAI-compatible
server, no model), the runtime fingerprint, the v2 runner and the bundle's 2025 check."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import zipfile
from datetime import date, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest

import decisions
from tc.agents.llm_nodes import build_event_classifier
from tc.control.event_graph import RISK_LLM_KEY
from tc.llm.vllm import (
    NotLocalError,
    gpu_info,
    runtime_fingerprint,
    vllm_backend,
    weights_fingerprint,
)
from tests.conftest import ROOT

SETTINGS = {"llm_client.seed": 7, "llm_client.temperature": 0.0,
            "llm_client.max_output_tokens": 300}
SERVED = "meta-llama/llama-3.1-70b-instruct"


def _load(name: str):  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_server(reply: str, seen: list[dict]) -> httpx.Client:
    """A fake vLLM: /v1/chat/completions returns `reply`; /version returns a version."""
    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/version":
            return httpx.Response(200, json={"version": "0.0.test"})
        if req.url.path == "/tokenize":
            body = json.loads(req.content)
            n = sum(len(m["content"]) for m in body["messages"]) // 4
            return httpx.Response(200, json={"count": n, "max_model_len": 16384, "tokens": []})
        body = json.loads(req.content)
        seen.append(body)
        return httpx.Response(200, json={
            "model": body["model"],
            "choices": [{"message": {"content": reply}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 3}})
    return httpx.Client(transport=httpx.MockTransport(handle))


def test_backend_reads_approved_settings(register) -> None:  # noqa: ANN001
    """llm_client.* approved 2026-12-07: temperature 0, seed 1234; max tokens 2048 for Llama 3.1
    70B (Nile 2026-12-09)."""
    seen: list[dict] = []
    be = vllm_backend(fake_server("ok", seen), "http://localhost:8000/v1", SERVED, "r", 10)
    be.complete([{"role": "user", "content": "x"}])
    assert (seen[0]["temperature"], seen[0]["seed"], seen[0]["max_tokens"]) == (0.0, 1234, 2048)
    register.make_pending("llm_client.seed")
    with pytest.raises(decisions.DecisionPending, match="llm_client"):
        vllm_backend(fake_server("{}", []), "http://localhost:8000/v1", SERVED, "r", 10)


def test_backend_is_localhost_only(register) -> None:  # noqa: ANN001
    register.set(SETTINGS)
    with pytest.raises(NotLocalError):
        vllm_backend(fake_server("{}", []), "https://openrouter.ai/api/v1", SERVED, "r", 10)


def test_backend_sends_register_settings(register) -> None:  # noqa: ANN001
    register.set({**SETTINGS, "llm_client.temperature": 0.25})
    seen: list[dict] = []
    be = vllm_backend(fake_server("hello", seen), "http://localhost:8000/v1", SERVED, "rev1", 10)
    out = be.complete([{"role": "user", "content": "x"}])
    assert out.text == "hello" and out.input_tokens == 11
    assert (seen[0]["seed"], seen[0]["temperature"], seen[0]["max_tokens"]) == (7, 0.25, 300)
    assert "temperature=0.25" in be.pin and "seed=7" in be.pin


def test_graph_node_runs_on_the_vllm_backend(register) -> None:  # noqa: ANN001
    """A v2 node built on the vLLM backend, answered by the fake server."""
    from tests.test_llm_nodes import TEST_VALUES, TOKENS, _event
    register.set({**TEST_VALUES, **SETTINGS})
    reply = json.dumps({"answer": "restatement",
                        "evidence": ["Non-Reliance on Previously Issued Financial Statements"]})
    seen: list[dict] = []
    be = vllm_backend(fake_server(reply, seen), "http://localhost:8000/v1", SERVED, "r", 10)
    res = build_event_classifier(be, asof_col="asof", record=lambda r: None,
                                 tokens=TOKENS)(_event())
    assert res["valid"] and res["action"] == "X" and len(seen) == 1
    assert RISK_LLM_KEY  # the node's result is what the graph hands the Risk Manager


def test_fingerprint(tmp_path: Path) -> None:
    snap = tmp_path / "abc123"
    snap.mkdir()
    (snap / "config.json").write_text("{}", encoding="utf-8")
    (snap / "model-00001.safetensors").write_bytes(b"weights")
    fp = weights_fingerprint(snap)
    assert fp["revision"] == "abc123" and fp["n_weight_files"] == 1
    assert fp["files"]["model-00001.safetensors"] == hashlib.sha256(b"weights").hexdigest()
    (snap / "model-00001.safetensors").write_bytes(b"other")
    assert weights_fingerprint(snap)["sha256"] != fp["sha256"]
    info = runtime_fingerprint(fake_server("", []), "http://localhost:8000/v1", snap,
                               run=lambda cmd: "0, Fake GPU, 1.0, 80 GB, GPU-x\n")
    assert info["vllm_version"] == "0.0.test" and info["gpus"][0]["name"] == "Fake GPU"


def test_gpu_info_unavailable() -> None:
    def boom(cmd: list[str]) -> str:
        raise FileNotFoundError("nvidia-smi")
    assert gpu_info(boom).startswith("unavailable")


def test_runner_refuses_the_base_book_path() -> None:
    """base_book keys approved 2026-12-08 (B3-EQ); the equity version B graph runs as the
    equity sleeve through the experiment runner, not through run_v2_nodes."""
    m = _load("run_v2_nodes")
    with pytest.raises(NotImplementedError, match="graph nodes"):
        m.base_book_nodes()


def test_runner_score_only_path() -> None:
    """text_features in score_only: gate bypassed, Bull/Bear/PM pass through (approved)."""
    m = _load("run_v2_nodes")
    assert m.rules_for(["text_features"]).highvol_gate is False
    nodes = m.quant_nodes(["text_features"])
    assert nodes.pm({}, nodes.bull({}), nodes.bear({}), m.Rules()).requested_size == 0.0


def test_bundle_skips_period_labels_only(tmp_path: Path) -> None:
    m = _load("make_hpc_bundle")
    f = tmp_path / "t.parquet"
    pl.DataFrame({"filing_date": [date(2026, 2, 20)],
                  "report_date": [date(2025, 12, 31)]}).write_parquet(f)
    assert m.sealed_hits(f, 2025, m.PERIOD_COLUMNS) == []
    assert m.sealed_hits(f, 2025) == ["report_date"]


def test_sbatch_rendered_per_model_from_the_register(tmp_path: Path, register) -> None:  # noqa: ANN001
    """One job file per served model; GPUs, dtype and weight precision from hpc.serving.<model>
    (Nile 2026-12-08, step 7); a model whose serving key is not approved gets no file."""
    m = _load("render_sbatch")
    register.make_pending("hpc.serving.llama4_scout")  # a key not approved: no job file
    done, waiting = m.render(out_dir=tmp_path)
    assert waiting == ["llama-4-scout"]
    names = sorted(p.name for p in done)
    assert names == sorted(f"v2_nodes_{j}.sbatch" for j in
                           ("llama", "qwen", "gptoss", "llama31_8b", "llama33_70b"))
    s8 = (tmp_path / "v2_nodes_llama31_8b.sbatch").read_bytes().decode()
    assert chr(13) + chr(10) not in s8 and "{{" not in s8
    for line in ("#SBATCH --account=torch_pr_1393_tandon_advanced",
                 "#SBATCH --partition=h200_tandon", "#SBATCH --gres=gpu:h200:1",
                 "#SBATCH --time=04:00:00", "HF_ID=meta-llama/Llama-3.1-8B-Instruct",
                 "--dtype bfloat16", 'LABEL="hf-$REVISION-bf16"'):
        assert line in s8
    oss = (tmp_path / "v2_nodes_gptoss.sbatch").read_text(encoding="utf-8")
    assert "#SBATCH --gres=gpu:h200:2" in oss and 'LABEL="hf-$REVISION-mxfp4"' in oss
    assert "quantization" not in oss.replace("no quantization at load", "")
    register.set({"hpc.serving.llama4_scout": {"gres": "gpu:h200:4", "dtype": "bfloat16",
                                                "weights": "bf16"}})
    done, waiting = m.render(out_dir=tmp_path)
    assert waiting == [] and "#SBATCH --gres=gpu:h200:4" in (
        tmp_path / "v2_nodes_llama4_scout.sbatch").read_text(encoding="utf-8")
    register.make_pending("hpc.partition")
    with pytest.raises(decisions.DecisionPending, match="hpc.partition"):
        m.render(out_dir=tmp_path)


def test_committed_sbatch_matches_the_template(tmp_path: Path) -> None:
    m = _load("render_sbatch")
    from tests.conftest import SHIPPED_REGISTER  # the shipped values, not test ones
    assert SHIPPED_REGISTER.exists()
    m.render(out_dir=tmp_path)
    committed = sorted((ROOT / "hpc").glob("v2_nodes_*.sbatch"))
    rendered = sorted(tmp_path.glob("v2_nodes_*.sbatch"))
    # one job file per approved serving key: all six since 2026-12-08 (llama4_scout approved)
    assert [f.name for f in committed] == [f.name for f in rendered]
    assert len(committed) == 6
    for f in committed:
        assert f.read_text(encoding="utf-8") == (tmp_path / f.name).read_text(encoding="utf-8")


# --- bundle --------------------------------------------------------------------------------------


def _root(tmp: Path, filing_date: date) -> Path:
    (tmp / "src" / "tc").mkdir(parents=True)
    (tmp / "src" / "tc" / "x.py").write_text("x = 1\n", encoding="utf-8")
    (tmp / "config").mkdir()
    (tmp / "config" / "decisions.yaml").write_text("a: 1\n", encoding="utf-8")
    t = tmp / "data/parquet/event_classifier"
    t.mkdir(parents=True)
    pl.DataFrame({"filing_date": [filing_date],
                  "acceptance_et": [datetime(filing_date.year, 3, 1, 16)]}).write_parquet(
        t / "trigger_8k.parquet")
    return tmp


def test_bundle_builds_clean_data(tmp_path: Path) -> None:
    m = _load("make_hpc_bundle")
    root = _root(tmp_path, date(2024, 3, 1))
    n = m.build(root, tmp_path / "out.zip")
    names = zipfile.ZipFile(tmp_path / "out.zip").namelist()
    assert n == 3 and "agentic/data/parquet/event_classifier/trigger_8k.parquet" in names


def test_bundle_fails_on_sealed_year(tmp_path: Path) -> None:
    m = _load("make_hpc_bundle")
    root = _root(tmp_path, date(2025, 3, 1))
    with pytest.raises(m.SealedDataError, match="2025"):
        m.build(root, tmp_path / "out.zip")
    assert not (tmp_path / "out.zip").exists()


def test_bundle_sealed_check_jsonl_and_csv(tmp_path: Path) -> None:
    m = _load("make_hpc_bundle")
    j = tmp_path / "x.jsonl"
    j.write_text(json.dumps({"date": "2025-02-03", "text": "2025-01-01 in text is fine"}) + "\n",
                 encoding="utf-8")
    assert m.sealed_hits(j, 2025) == ["date"]
    c = tmp_path / "x.csv"
    c.write_text("symbol,report_date\nA,2024-12-31\nB,2025-03-31\n", encoding="utf-8")
    assert m.sealed_hits(c, 2025) == ["report_date"]


def test_bundle_refuses_other_data(tmp_path: Path) -> None:
    m = _load("make_hpc_bundle")
    root = _root(tmp_path, date(2024, 3, 1))
    other = root / "data" / "parquet" / "prices.parquet"
    pl.DataFrame({"a": [1]}).write_parquet(other)
    with pytest.raises(SystemExit, match="refusing"):
        m.check(root, [*m.collect(root), other], 2025)


def test_runner_event_breakdown_by_node_and_form() -> None:
    from tc.agents.llm_nodes import Doc

    m = _load("run_v2_nodes")
    ts = datetime(2024, 5, 2, 17)

    def doc(kind: str) -> Doc:
        return Doc(doc_id=kind, kind=kind, ticker="ACME", release_ts=ts, text="t")

    events = [{"docs": (doc("10-K"),)}, {"docs": (doc("10-Q"),)}, {"docs": (doc("10-Q"),)},
              {"filing": doc("8-K")}, {"filing": doc("10-Q")}]
    assert m.event_breakdown(events) == {
        "event_classifier 10-Q": 1, "event_classifier 8-K": 1,
        "text_features 10-K": 1, "text_features 10-Q": 2}


def test_backend_empty_reply_is_an_invalid_answer(register) -> None:  # noqa: ANN001
    """gpt-oss on vLLM: reasoning can use the whole token limit; content is null, finish length.
    The reply is recorded as empty (an invalid answer), not a crash."""
    from tc.llm.backend import OpenAICompatBackend

    register.set(SETTINGS)

    def handle(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        return httpx.Response(200, json={
            "model": body["model"],
            "choices": [{"message": {"content": None, "reasoning": "thinking..."},
                         "finish_reason": "length"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 300}})

    be = vllm_backend(httpx.Client(transport=httpx.MockTransport(handle)),
                      "http://localhost:8000/v1", SERVED, "r", 10)
    out = OpenAICompatBackend.complete(be, [{"role": "user", "content": "x"}])
    assert (out.text, out.finish_reason, out.output_tokens) == ("", "length", 300)


def test_runner_summary_reports_throughput_and_invalid_rate() -> None:
    from collections import Counter

    m = _load("run_v2_nodes")
    answers = {"text_features": Counter({"valid": 3, "invalid": 1, "finish_reason_length": 1,
                                         "invalid_reason: not_json": 1, "output_tokens": 900})}
    s = m.run_summary("openai/gpt-oss-120b", 3785, 4, 7200.0, 4, 0, answers)
    assert (s["events_run"], s["events_available"], s["events_per_hour"],
            s["llm_calls_per_hour"]) == (4, 3785, 2.0, 2.0)
    n = s["nodes"]["text_features"]
    assert (n["ran"], n["invalid"], n["invalid_rate"], n["finish_reason_length"],
            n["invalid_reasons"]) == (4, 1, 0.25, 1, {"not_json": 1})


def test_sbatch_test_job_and_resume() -> None:
    """TEST=1 runs the test sample, MAX_EVENTS=N overrides it; each run has its own folder named
    by the job ID; the count table is passed to every runner call."""
    s = (ROOT / "hpc" / "v2_nodes_gptoss.sbatch").read_text(encoding="utf-8")
    assert '[ -n "${TEST:-}" ] && CAP="--max-events"' in s
    assert 'CAP="--max-events $MAX_EVENTS"' in s
    assert '--prompt-tokens "$PROMPTS/prompt_tokens.csv"' in s
    assert s.count('scripts/run_v2_nodes.py --check "${ARGS[@]}"') == 1
    assert '--run-id "$SLURM_JOB_ID"' in s and "--max-model-len \"$MAXLEN\"" in s


def test_gpt_oss_sends_the_register_reasoning_effort(register) -> None:  # noqa: ANN001
    """models.gpt_oss_reasoning_effort (medium, Nile 2026-12-08): sent explicitly and part of the
    pin; other models send none."""
    register.set(SETTINGS)
    seen: list[dict] = []
    oss = vllm_backend(fake_server("ok", seen), "http://localhost:8000/v1", "openai/gpt-oss-120b",
                       "hf-abc-mxfp4", 10)
    oss.complete([{"role": "user", "content": "x"}])
    assert seen[0]["reasoning_effort"] == "medium" and "reasoning_effort=medium" in oss.pin
    llama = vllm_backend(fake_server("ok", seen), "http://localhost:8000/v1", SERVED, "r", 10)
    llama.complete([{"role": "user", "content": "x"}])
    assert "reasoning_effort" not in seen[1] and "reasoning_effort" not in llama.pin
    register.make_pending("models.gpt_oss_reasoning_effort")
    with pytest.raises(decisions.DecisionPending, match="reasoning_effort"):
        vllm_backend(fake_server("ok", []), "http://localhost:8000/v1", "openai/gpt-oss-120b",
                     "r", 10)


def test_revision_label_changes_the_cache_key(register, tmp_path: Path) -> None:  # noqa: ANN001
    """hf-<commit>-mxfp4 vs the old hf-<commit>-bf16: a different pin, so an entry stored under
    the old label is never replayed; the record carries the label (model_version)."""
    from tc.data.cache import DiskCache
    from tc.llm.backend import CachedBackend

    register.set(SETTINGS)
    seen: list[dict] = []
    msgs = [{"role": "user", "content": "x"}]
    old = vllm_backend(fake_server("old", seen), "http://localhost:8000/v1",
                       "openai/gpt-oss-120b", "hf-abc-bf16", 10)
    new = vllm_backend(fake_server("new", seen), "http://localhost:8000/v1",
                       "openai/gpt-oss-120b", "hf-abc-mxfp4", 10)
    cache = DiskCache(tmp_path)
    CachedBackend(old, cache, pin=old.pin).complete(msgs)
    fresh = CachedBackend(new, cache, pin=new.pin)
    out = fresh.complete(msgs)
    assert out.text == "new" and fresh.cache_hits == 0 and fresh.calls == 1
    assert out.model_version == "openai/gpt-oss-120b@hf-abc-mxfp4"


def test_vllm_counts_prompt_tokens_on_the_server(register) -> None:  # noqa: ANN001
    register.set(SETTINGS)
    be = vllm_backend(fake_server("ok", []), "http://localhost:8000/v1", SERVED, "r", 10)
    assert be.count_prompt_tokens([{"role": "user", "content": "x" * 40}]) == 10


def _counts(rows: list[tuple[str, str, int]]) -> pl.DataFrame:
    """rows: (node, event_id, base count); every served model counted, the last one +3."""
    from tc.agents.llm_nodes import served_models
    models = served_models()
    return pl.DataFrame([{"node": n, "event_id": e, "prompt_hash": f"h{e}", "model": m,
                          "tokens": t + (3 if m == models[-1] else 0), "tokenizer": "x"}
                         for n, e, t in rows for m in models])


def test_run_set_and_max_model_len_from_the_counts(register) -> None:  # noqa: ANN001
    """Run or skip on the highest count over the models (Nile 2026-12-08, item 36); each model's
    max_model_len = its own highest count over the run set + its output limit (step 3)."""
    from tc.agents.token_counts import max_model_len, with_run_flag
    from tc.llm.vllm import output_limit
    register.set({"llm_roles.text_features.max_input_tokens": 100})
    c = _counts([("text_features", "a", 90), ("text_features", "b", 98),
                 ("text_features", "c", 150)])
    flag = with_run_flag(c).sort("event_id")
    assert flag["runs"].to_list() == [True, False, False]  # b: 98 + 3 > 100 on one model
    assert flag["max_model"][0] == "llama-4-scout"
    assert output_limit("gpt-oss-120b") == 4096 and output_limit("qwen2.5-72b") == 1024
    # Nile 2026-12-09: max_model_len = largest node max_input_tokens + the model's output limit
    assert max_model_len(["text_features"], "qwen2.5-72b", 1024) == 100 + 1024
    assert max_model_len(["text_features"], "gpt-oss-120b",
                         output_limit("gpt-oss-120b")) == 100 + 4096
    register.set({"llm_roles.text_features.max_input_tokens": 32000})
    with pytest.raises(ValueError, match="native context 32768"):
        max_model_len(["text_features"], "qwen2.5-72b", 1024)


def test_bundle_check_max_model_len_with_the_register() -> None:
    """The real register: 31,488 + 1,024 = 32,512 fits Qwen's 32,768; the others 2,048 / 4,096."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "make_hpc_bundle", Path(__file__).resolve().parents[1] / "scripts" / "make_hpc_bundle.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    lens = mod.check_max_model_len()
    assert lens["qwen2.5-72b"] == 31488 + 1024 and lens["gpt-oss-120b"] == 31488 + 4096
    assert lens["llama-3.3-70b"] == 31488 + 2048


def test_vllm_backend_uses_the_per_model_output_limit(register) -> None:  # noqa: ANN001
    seen: list[dict] = []
    oss = vllm_backend(fake_server("ok", seen), "http://localhost:8000/v1", "openai/gpt-oss-120b",
                       "hf-abc-mxfp4", 10)
    oss.complete([{"role": "user", "content": "x"}])
    qwen = vllm_backend(fake_server("ok", seen), "http://localhost:8000/v1",
                        "qwen/qwen-2.5-72b-instruct", "hf-abc-bf16", 10)
    qwen.complete([{"role": "user", "content": "x"}])
    assert [b["max_tokens"] for b in seen] == [4096, 1024]


def test_test_sample_even_spacing_plus_longest() -> None:
    """hpc.test_sample (Nile 2026-12-08, item 39): from the run set only, N events evenly spaced
    in filing-date order, plus the 5 longest not already taken; filing-date order."""
    from tc.agents.llm_nodes import Doc

    m = _load("run_v2_nodes")

    def ev(i: int) -> dict:
        d = Doc(doc_id=f"a{i:03d}", kind="10-Q", ticker=f"T{i % 7}",
                release_ts=datetime(2016 + i // 12, 1 + i % 12, 3), text="t")
        return {"event_id": d.doc_id, "ticker": d.ticker, "docs": (d,)}

    events = [ev(i) for i in range(100)][::-1]  # reversed: the sample sorts by filing date
    picked = m.test_sample(events, 5, lambda e: int(e["event_id"][1:]))
    ids = [e["event_id"] for e in picked]
    spaced = ["a000", "a025", "a050", "a074", "a099"]  # round(k * 99 / 4)
    longest = ["a098", "a097", "a096", "a095", "a094"]  # a099 taken already
    assert ids == sorted(spaced + longest)
    assert m.test_sample(events, 500, lambda e: 1) == sorted(events, key=lambda e: e["event_id"])
    s = m.sample_spread(picked, lambda e: int(e["event_id"][1:]))
    assert s["events"] == 10 and s["forms"] == {"10-Q": 10}
    assert s["max_prompt_tokens"]["max"] == 99
    assert s["companies"] == len({e["ticker"] for e in picked})


def test_run_set_drops_over_limit_events(register) -> None:  # noqa: ANN001
    from tc.agents.llm_nodes import Doc
    m = _load("run_v2_nodes")
    register.set({"llm_roles.text_features.max_input_tokens": 100})
    c = _counts([("text_features", "a", 50), ("text_features", "b", 120)])
    evs = [{"event_id": i, "ticker": "T", "docs": (Doc(doc_id=i, kind="10-K", ticker="T",
                                                        release_ts=datetime(2020, 1, 1),
                                                        text=""),)} for i in "abz"]
    runs, top = m.run_set(evs, c)
    assert [e["event_id"] for e in runs] == ["a"] and top == {("text_features", "a"): 53}


def test_submit_scripts_prepare_then_submit_every_model() -> None:
    """Step 9: one command each; the test job passes TEST=1; prompts are rendered and counted
    once per bundle before any job; the bundle ships the scripts."""
    test = (ROOT / "hpc" / "submit_test.sh").read_text(encoding="utf-8")
    full = (ROOT / "hpc" / "submit_full.sh").read_text(encoding="utf-8")
    jobs = (ROOT / "hpc" / "submit_jobs.sh").read_text(encoding="utf-8")
    prep = (ROOT / "hpc" / "prepare_prompts.sh").read_text(encoding="utf-8")
    assert 'submit_jobs.sh" "TEST=1"' in test and "TEST=1" not in full
    assert all("prepare_prompts.sh" in s for s in (test, full))
    assert "sbatch --parsable" in jobs and "hpc/v2_nodes_*.sbatch" in jobs
    assert "--render-prompts" in prep and "count_prompt_tokens.py" in prep
    assert chr(13) not in test + full + jobs + prep
    m = _load("make_hpc_bundle")
    names = {p.relative_to(ROOT).as_posix() for p in m.collect(ROOT)}
    assert {"hpc/submit_test.sh", "hpc/submit_full.sh", "hpc/submit_jobs.sh",
            "hpc/prepare_prompts.sh", "hpc/count_prompt_tokens.py"} <= names
