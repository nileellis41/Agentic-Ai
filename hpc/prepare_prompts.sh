#!/bin/bash
# Render every v2 prompt and count it with every served model's tokenizer (login node, CPU).
# Runs once per bundle: skipped when reports/v2_nodes/prompts was made from this bundle's commit.
# Sourced by hpc/submit_test.sh and hpc/submit_full.sh; run it alone to prepare in advance.
set -euo pipefail
cd "$SCRATCH/agentic"
export PATH=$HOME/.local/bin:$PATH HF_HOME=$SCRATCH/hf HF_HUB_OFFLINE=1
export XDG_CACHE_HOME=$SCRATCH/cache UV_CACHE_DIR=$SCRATCH/cache/uv VLLM_CACHE_ROOT=$SCRATCH/cache/vllm TRITON_CACHE_DIR=$SCRATCH/cache/triton
PROMPTS=reports/v2_nodes/prompts
NODES="text_features event_classifier"
COMMIT=$(python3 -c "import json; print(json.load(open('BUNDLE.json'))['commit'])")
if [ -s "$PROMPTS/prompt_tokens.csv" ] && [ "$(cat "$PROMPTS/bundle_commit" 2>/dev/null)" = "$COMMIT" ]; then
  echo "prompts and token counts already made for bundle $COMMIT"
else
  rm -rf "$PROMPTS"
  uv run --offline python scripts/run_v2_nodes.py --render-prompts --nodes $NODES --out "$PROMPTS"
  apptainer exec --bind "$SCRATCH" "$SCRATCH/containers/vllm.sif" \
    python3 hpc/count_prompt_tokens.py "$PROMPTS" --hf-home "$HF_HOME"
  echo "$COMMIT" > "$PROMPTS/bundle_commit"
fi
