# Handoff 2026-12-09: v2 LLM nodes full run on Torch

Read `CLAUDE.md` first. This file says where the v2 full run stands and what to do when the jobs
are done. Everything before the full run is committed (last commit `8bdfcb3`).

## State

Full run submitted 2026-12-09 ~12:00 ET on Torch, from bundle commit `8bdfcb3`. Prompts were
re-rendered and recounted on the cluster for this bundle
(`$SCRATCH/agentic/reports/v2_nodes/prompts/prompt_tokens.csv`, 2026-12-09 11:59).

| job id | model | test-job speed -> est. full run |
|---|---|---|
| 26125619 | llama-3.3-70b (`llama33_70b`) | ~6.7 h |
| 26125625 | gpt-oss-120b (`gptoss`) | ~6.5 h |
| 26125627 | llama-3.1-70b (`llama`) | ~9.3 h |
| 26125657 | qwen2.5-72b (`qwen`) | ~10.6 h |
| 26125677 | llama-3.1-8b (`llama31_8b`) | ~3.5 h |
| 26125703 | llama-4-scout (`llama4_scout`) | ~3.3 h |

Job ids are inferred from submission order (squeue truncates names). Confirm with
`squeue -u $USER -o "%.10i %.20j %.2t %.10M %R"` or the `v2nodes-v2-<job>-<id>.out` file names.
Each job: both nodes, 3,920 events (text_features 3,051 run / 591 over_limit; event_classifier
135), 3,186 LLM calls.

## Time limit: expect resubmits

`hpc.time` is 04:00:00 (approved; do not change without Nile). The estimates above come from the
test jobs (which included the 5 longest prompts), so four models will likely stop at the limit.
A stopped job has a run folder without `run_summary.json`. Resubmit with the same line; every
answered prompt comes from the cache, and the new run folder holds the complete run. On the
cluster, in `$SCRATCH/agentic`:

```
snap() { basename "$SCRATCH"/hf/hub/models--$1/snapshots/*; }
sbatch --export=ALL,REVISION=$(snap meta-llama--Llama-3.3-70B-Instruct) hpc/v2_nodes_llama33_70b.sbatch
sbatch --export=ALL,REVISION=$(snap openai--gpt-oss-120b) hpc/v2_nodes_gptoss.sbatch
sbatch --export=ALL,REVISION=$(snap meta-llama--Llama-3.1-70B-Instruct) hpc/v2_nodes_llama.sbatch
sbatch --export=ALL,REVISION=$(snap Qwen--Qwen2.5-72B-Instruct) hpc/v2_nodes_qwen.sbatch
sbatch --export=ALL,REVISION=$(snap meta-llama--Llama-3.1-8B-Instruct) hpc/v2_nodes_llama31_8b.sbatch
sbatch --export=ALL,REVISION=$(snap meta-llama--Llama-4-Scout-17B-16E-Instruct) hpc/v2_nodes_llama4_scout.sbatch
```

The run to use per model is the latest folder that has `run_summary.json` with
`events_run` 3,920. Earlier partial folders are not scored.

## Status 2026-12-10

Done (events_run 3,920): gpt-oss-120b `gptoss_26125625`, llama-3.1-8b `llama31_8b_26125677`.
Llama 3.3 70B (26125619) stopped at the time limit (partial folder `llama33_70b_26125619`, not
scored). Llama 3.1 70B, Qwen and Scout failed at start (home file limit, see Gotchas).
Resubmitted 2026-12-10: Llama 3.3 70B, Llama 3.1 70B, Qwen, Scout (job ids in the session).

## When the runs are done

1. **Find the complete folders** (cluster):
   `ls $SCRATCH/agentic/reports/v2_nodes/runs/*/run_summary.json`
2. **Copy them, plus the cluster's token counts**, to the laptop (PowerShell, from
   `C:\dev\NYU\VIP\Agentic Ai`; one line per folder):
   ```
   scp -r ne2420@10.32.51.10:/scratch/ne2420/agentic/reports/v2_nodes/runs/<folder> reports\v2_nodes\runs\
   scp ne2420@10.32.51.10:/scratch/ne2420/agentic/reports/v2_nodes/prompts/prompt_tokens.csv reports\v2_nodes\prompts\
   ```
   Score with the cluster's `prompt_tokens.csv`, not `data/v2_nodes/prompts/prompt_tokens.csv`:
   the laptop counts use mirror tokenizers and differ slightly (same prompts, different counts).
3. **Check each run before scoring:** `events_run` 3,920; same `event_set_hash` and
   `register_hash` across the six manifests; `max_model_len` = 31,488 + the model's output limit
   (Qwen 32,512; gpt-oss 35,584; others 33,536); per node: invalid rate, invalid reasons, cut-off
   rate, `valid_strict_rate`; `server_token_count_differs`. Compare with the test jobs
   (`reports/v2_nodes/runs/*_2606850*`/`*_2606851*`) and `docs/open_questions.md` 2026-12-09.
   `scripts/quote_diagnostic.py <run>` sorts quote rejections (characters / "..." / changed words).
4. **Gate: freeze before the first scored result.** CLAUDE.md requires design, config, code and
   data to be hashed and frozen before any scored result. No v2 text_features freeze file exists
   yet (v1 used `reports/portfolio/frozen_C.json`). The run manifests record the git commit,
   register hash, event-set hash and prompt-token file hash, which is not the same as a freeze.
   Ask Nile how to freeze before running `score_run.py` on real runs. Do not score first.
5. **Score** (after the freeze):
   `uv run python scripts/score_run.py reports/v2_nodes/runs/<six folders> --prompt-tokens reports/v2_nodes/prompts/prompt_tokens.csv --out reports/scores/<name>`
   then `uv run python scripts/make_report.py reports/scores/<name>`. Results count only for
   years after each model's cutoff (`models.training_cutoff`); 2025 is sealed. The verdict is from
   `models.primary` (llama-3.1-70b, qwen2.5-72b).

## Rules Nile set 2026-12-09 (after test jobs 26068506-11, before any scoring)

All approved in `config/decisions.yaml`; format and serving only; the same for every model.

- `llm_roles.evidence_quote_match`: letters and digits in order as whole words (NFKC, case
  ignored), or verbatim pieces joined with "..." (each at least 20 letters and digits, in order).
- `llm_roles.answer_parsing`: `"-1"`/`"0"`/`"1"`/`"true"`/`"false"` as text are read as values;
  one JSON object is taken out of surrounding text (two or more: invalid); integer enum fields
  reject true/false and decimals.
- `evaluation.strict_validity_report`: the share valid under word-for-word quotes and strict
  JSON is reported per model next to the results (`valid_strict` in node records and
  `run_summary.json`; rates table in the report).
- `llm_client.max_output_tokens` 2,048; `max_output_tokens_by_model` gpt-oss-120b 4,096,
  qwen2.5-72b 1,024 (`llm_client.qwen_output_fit`, its 32,768 context). Each model's cut-off
  rate is reported next to its results.
- `--max-model-len` = 31,488 + the model's output limit; `scripts/make_hpc_bundle.py` fails if
  that is over a model's native context (`tc.llm.served`; checked against the cluster's
  config.json files on 2026-12-09, all match).

Test jobs re-checked under these rules, text_features valid of 53 (new / strict): gpt-oss 31/14,
llama-3.3-70b 41/25, llama-4-scout 32/0, qwen 31/2, llama-3.1-70b 30/1, llama-3.1-8b 23/3.

Open, not blocking the run: confirm keys `llm_roles.text_features.cleanup_details` and
`hpc.token_count_host` describe the run but are not read by code (see open_questions.md,
"final touches 4"). The decision sheet has 9 pending and 37 confirm keys, none on the run path.

## Gotchas (Torch and the laptop)

- **Two windows.** Cluster commands (`$SCRATCH`, `sbatch`, `squeue`, `unzip`, `&&`) go in the
  ssh window. Windows PowerShell 5.1 runs only `ssh`/`scp` (it has no `&&`, `bash` or `squeue`).
  Paste one command at a time; joined lines have caused failures.
- **Host-key warnings are normal.** 10.32.51.10 rotates across login nodes with different
  ED25519 keys. `pXDv3SvF...` and `bgkPf0IW...` are in `~/.ssh/known_hosts`; `x/RBoZ8j...` and
  `i5C/sAh+...` were also seen. On a "changed" warning, retry until a known node answers;
  never answer yes to a fingerprint not seen before. Fingerprints are not yet confirmed with
  NYU HPC (hpc@nyu.edu). Login is a Microsoft device code, no password.
- **`.venv` rebuild error** ("failed to remove directory .venv/lib"): with no jobs running,
  `rm -rf $SCRATCH/agentic/.venv`, then rerun. A new bundle makes `prepare_prompts.sh`
  re-render and recount (~25 min).
- **Home folder file limit (30,000) was hit on 2026-12-09.** Llama 3.1 70B, Qwen and Scout failed at
  start ("Failed to initialize cache at /home/ne2420/.cache/uv ... Disk quota exceeded"); the
  uv (14,793 files) and vLLM (15,196) caches were moved to `\$SCRATCH/cache` on 2026-12-10. Until a
  new bundle ships (after the full run, so every run keeps bundle 8bdfcb3), run this in the login
  shell before any sbatch: `export XDG_CACHE_HOME=$SCRATCH/cache UV_CACHE_DIR=$SCRATCH/cache/uv
  VLLM_CACHE_ROOT=$SCRATCH/cache/vllm TRITON_CACHE_DIR=$SCRATCH/cache/triton`. The job template
  and prepare_prompts.sh set these from the next bundle on.
- **Commits** use `git -c user.name=naenile -c user.email=...` (no git identity on this laptop);
  no stash/reset/checkout without a commit; LF endings. Run folders are not committed
  (node_records are large); reports and small score files are.
