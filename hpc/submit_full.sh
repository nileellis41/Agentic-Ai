#!/bin/bash
# Full run for every model with an approved serving key (every event; over-limit events are
# skipped and counted the same way on every model).
#   bash hpc/submit_full.sh            (login node, from anywhere)
set -euo pipefail
source "$SCRATCH/agentic/hpc/prepare_prompts.sh"
bash "$SCRATCH/agentic/hpc/submit_jobs.sh"
