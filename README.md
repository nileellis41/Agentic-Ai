# Agentic AI for Risk Management: given the right environment, can an LLM evaluate risk?

NYU VIP, Fall 2026. Nile Ellis.

- **Final report:** `reports/agentic/Agentic_AI_Final_Report.docx` (and `.pdf`)
- **Final presentation:** `reports/agentic/Agentic_AI_Final_Presentation.pptx` (and `.pdf`);
  slides 1-16 as presented on 2026-12-10, slides 17-19 the final results
- **Code guide:** [docs/CODE_GUIDE.md](docs/CODE_GUIDE.md): what each part does and how to reproduce
- **Rules for working in this repo:** [CLAUDE.md](CLAUDE.md)

## What it is

A LangGraph multi-agent system (gate -> Bull || Bear -> Portfolio Manager -> Risk Manager ->
Auditor -> book) that tests whether open-weight LLMs with known training cutoffs add information
to risk decisions after their cutoff:

- **Equities:** an LLM node reads 10-K/10-Q changes and answers six fixed questions; its answers
  become Bull/Bear evidence for a 95-stock book (run on NYU's Torch cluster with vLLM).
- **AI desk:** LLM Bull, Bear and PM agents read Fed statements and minutes to manage US rates,
  international bonds, FX and high yield.

Every setting lives in `config/decisions.yaml`; inputs are hashed and frozen before scoring
(`reports/v2_nodes/frozen_v2.json`); 2025 is a sealed hold-out.

## Layout

```
config/        decision register and configs
src/tc/        package: agents, LangGraph control, LLM client, portfolio engines, scoring, data layer
scripts/       final pipeline: Torch runner, freeze, scoring, AI desk, data ingest
hpc/           Slurm/vLLM job files for Torch
experiments/   experiment specs (equity version C)
docs/          proposal, agent design, prompts, code guide
reports/       final deliverables, scores and run records
```

## Setup

Install [uv](https://docs.astral.sh/uv/), then `uv sync`. API keys go in `.env` (never committed).
`data/` (SEC filings, prices) is not in git; it is rebuilt by the `scripts/ingest_*.py` scripts.
Earlier one-off experiments, tests and the dashboard were removed from the tree for the final
submission; they remain in git history at the tag `final-fall-2026`.
