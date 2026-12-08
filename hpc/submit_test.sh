#!/bin/bash
# Test job for every model with an approved serving key: the hpc.test_sample sample (50 events by
# default: evenly spaced in filing-date order over the events that will run, plus the 5 longest).
#   bash hpc/submit_test.sh            (login node, from anywhere)
set -euo pipefail
source "$SCRATCH/agentic/hpc/prepare_prompts.sh"
bash "$SCRATCH/agentic/hpc/submit_jobs.sh" "TEST=1"
