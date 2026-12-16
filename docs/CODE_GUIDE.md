# Code guide: final state (Fall 2026)

Final deliverables: `reports/agentic/Agentic_AI_Final_Report.docx` and
`reports/agentic/Agentic_AI_Final_Presentation.pptx` (slides 1-16 as presented on 2026-12-10,
slides 17-19 the final results tab). Rules for working in this repo: `CLAUDE.md`. One-off experiments, tests and the dashboard were removed for the final submission; they are in git history at tag `final-fall-2026`.

## What the system does

One LangGraph StateGraph runs every decision: gate -> Bull || Bear -> Portfolio Manager ->
Risk Manager (can only shrink) -> Auditor -> book. A node is a rule or one LLM call that answers
one fixed question with a fixed schema and quotes its evidence. Two systems use the graph:

- **Equities (H1, H2):** the `text_features` LLM node reads each 10-K/10-Q change vs the prior
  year and answers six questions; Bull/Bear/PM are rules that turn the answers into a tilt of the
  95-stock book (version C) vs the same rules without the LLM (version B). Run on NYU Torch.
- **AI desk (H3):** Bull, Bear and PM are LLM agents reading Fed statements and minutes for US
  rates, international bonds, FX and HY; Risk Manager and Auditor stay rules.

## Where things are

| Piece | Path |
|---|---|
| Decision register (every tunable value, with status) | `config/decisions.yaml`, read via `decisions.get` |
| Agent graph | `src/tc/control/event_graph.py`, `src/tc/control/graph.py` |
| Agents (Bull, Bear, PM, cases, books) | `src/tc/agents/` |
| LLM backend and cache | `src/tc/llm/` |
| Portfolio engines (sleeves, alloc, enhanced index) | `src/tc/portfolio/` |
| Scoring (IC, pass rule, control, verdict) | `src/tc/analysis/scoring.py` |
| Freeze (hashes before any score) | `src/tc/analysis/freeze_v2.py`, `scripts/freeze_v2.py`, `reports/v2_nodes/frozen_v2.json` |
| Torch jobs (vLLM, Slurm) | `hpc/v2_nodes_*.sbatch`, `scripts/make_hpc_bundle.py`, `hpc/README.md` |
| AI desk | `scripts/c_macro_agents.py`, outputs `reports/version_c_agents/` |
| Score a Torch run end to end | `scripts/score_llm.py` |
| Final report and deck builders | `reports/agentic/build_final_report.py`, `reports/agentic/build_final_tab.py` |

## Reproduce the final results

```
uv sync
# 1. Torch runs (on the cluster, from the bundle): see hpc/README.md and
#    docs/handoff_2026-12-09_v2_full_run.md. Copy complete run folders to reports/v2_nodes/.
#    A run is complete only if node_records.jsonl has a record per node per event;
#    run_summary.json alone is not enough (crashed jobs still write one).
# 2. Score under the freeze (refuses if any frozen input changed):
uv run python scripts/score_llm.py reports/v2_nodes/runs_torch_1215/llama33_70b_26213785 \
    --prompt-tokens reports/v2_nodes/prompts/prompt_tokens.csv --tag llama33_full_20261215
# 3. Rebuild the deliverables:
uv run --no-project --with python-docx python reports/agentic/build_final_report.py
uv run --no-project --with python-pptx python reports/agentic/build_final_tab.py
```

## Data

`data/` (about 20 GB: SEC filings, prices, caches) is not in git; it is rebuilt by the
`scripts/ingest*.py` scripts with keys in `.env` (never committed). Bloomberg exports are
licensed: raw files and the result folders computed from them are excluded from git.
2025 is sealed: no 2025 price, filing or news is read, printed or scored.

## Final run status (2026-12-15)

| Model | Role | Torch full run |
|---|---|---|
| Llama 3.3 70B | robustness | complete (scored: `reports/scores/llama33_full_20261215`) |
| Llama 3.1 70B | primary | 37% of filings, stopped at the 4-hour limit |
| Qwen2.5 72B | primary | 42% of filings, stopped at the 4-hour limit |
| gpt-oss-120b, Llama 3.1 8B, Llama 4 Scout | robustness | crashed at start |

Resubmitting resumes from the answer cache on scratch.
