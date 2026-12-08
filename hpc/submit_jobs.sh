#!/bin/bash
# Submit one v2 job per rendered model file (hpc/v2_nodes_<job>.sbatch); EXTRA is added to
# --export (TEST=1 for the test sample). Prints the job IDs. Used by submit_test.sh/submit_full.sh.
set -euo pipefail
cd "$SCRATCH/agentic"
HF_HOME=$SCRATCH/hf
EXTRA=${1:-}
IDS=()
for f in hpc/v2_nodes_*.sbatch; do
  job=$(basename "$f" .sbatch); job=${job#v2_nodes_}
  hf=$(grep -m1 '^HF_ID=' "$f" | cut -d= -f2)
  snaps=("$HF_HOME"/hub/models--${hf/\//--}/snapshots/*)
  if [ ${#snaps[@]} -ne 1 ] || [ ! -d "${snaps[0]}" ]; then
    echo "SKIP $job: expected one snapshot of $hf, found ${#snaps[@]}"; continue
  fi
  rev=$(basename "${snaps[0]}")
  id=$(sbatch --parsable --export=ALL,REVISION=$rev${EXTRA:+,$EXTRA} "$f")
  echo "$job: job $id (revision $rev)"
  IDS+=("$id")
done
for m in llama4_scout; do
  [ -f "hpc/v2_nodes_$m.sbatch" ] || echo "NOT SUBMITTED $m: hpc.serving.$m is not approved (see docs/open_questions.md)"
done
echo "job ids: ${IDS[*]}"
echo "watch: squeue -u \$USER"
