#!/bin/bash
# LLM role v2 nodes on the HPC, model llama-4-scout: serve it with vLLM on this node and run the
# agents v2 graph against it (scripts/run_v2_nodes.py). The run refuses (DecisionPending) until
# every register key the nodes, the vLLM client (llm_client.*) and the serving need is approved.
#
#   sbatch --export=ALL,REVISION=<hf commit> hpc/v2_nodes_llama4_scout.sbatch            # full run
#   sbatch --export=ALL,REVISION=<hf commit>,TEST=1 hpc/v2_nodes_llama4_scout.sbatch     # test job
#
# Rendered from hpc/v2_nodes.sbatch.in by scripts/render_sbatch.py with the register's hpc.*
# values (account, partition, time; GPUs, dtype and weight precision from hpc.serving.llama-4-scout);
# edit the template, not the output. hpc/submit_test.sh and hpc/submit_full.sh submit every
# model. NODES: text_features, event_classifier, or both (default both).
# TEST=1: the test sample (hpc.test_sample, n_default events); MAX_EVENTS=N: N events instead.
# PROMPTS: the folder with prompt_tokens.csv (default reports/v2_nodes/prompts), made by the
# submit scripts before any job (render + count with every served model's tokenizer).
# The run writes reports/v2_nodes/runs/llama4_scout_<job id>/ (never overwritten); a resubmitted job
# replays answered prompts from data/cache, so nothing is sent twice.
# The revision label is hf-<commit>-bf16; it is part of the cache key and of every node
# record. --max-model-len: the largest node max_input_tokens + this model's output limit (Nile 2026-12-09).
#SBATCH --job-name=v2-llama4_scout
#SBATCH --account=torch_pr_1393_tandon_advanced
#SBATCH --partition=h200_tandon
#SBATCH --gres=gpu:h200:2
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=04:00:00
#SBATCH --output=v2nodes-%x-%j.out
set -euo pipefail

REVISION=${REVISION:?REVISION=the Hugging Face commit of the weights}
NODES=${NODES:-text_features event_classifier}
CAP=""
[ -n "${TEST:-}" ] && CAP="--max-events"
[ -n "${MAX_EVENTS:-}" ] && CAP="--max-events $MAX_EVENTS"
HF_ID=meta-llama/Llama-4-Scout-17B-16E-Instruct
SERVED=meta-llama/llama-4-scout
LABEL="hf-$REVISION-bf16"
NGPU=$(nvidia-smi -L | wc -l)
export PATH=$HOME/.local/bin:$PATH
export HF_HOME=$SCRATCH/hf HF_HUB_OFFLINE=1
# every cache on scratch: home has a 30,000-file limit (full on 2026-12-09: uv and vLLM caches)
export XDG_CACHE_HOME=$SCRATCH/cache UV_CACHE_DIR=$SCRATCH/cache/uv VLLM_CACHE_ROOT=$SCRATCH/cache/vllm TRITON_CACHE_DIR=$SCRATCH/cache/triton
SIF=$SCRATCH/containers/vllm.sif
REPO=$SCRATCH/agentic
PROMPTS=${PROMPTS:-$REPO/reports/v2_nodes/prompts}
PORT=8000
SNAP=$(ls -d "$HF_HOME"/hub/models--${HF_ID/\//--}/snapshots/"$REVISION")
ARGS=(--nodes $NODES $CAP --prompt-tokens "$PROMPTS/prompt_tokens.csv"
      --base-url "http://localhost:$PORT/v1" --model "$SERVED" --revision "$LABEL")

# Fail before loading the weights if a register key is pending or the counts are stale: build
# the backend, nodes, graph and events from the register and call nothing.
cd "$REPO"
uv run --offline python scripts/run_v2_nodes.py --check "${ARGS[@]}"
MAXLEN=$(uv run --offline python scripts/run_v2_nodes.py --print-max-model-len "${ARGS[@]}")

# The server's seed is vLLM's global default only; each request sends llm_client.seed itself.
# Precision as published: --dtype bfloat16, no quantization at load.
apptainer exec --nv --bind "$SCRATCH" "$SIF" vllm serve "$HF_ID" \
  --revision "$REVISION" --served-model-name "$SERVED" \
  --tensor-parallel-size "$NGPU" --dtype bfloat16 --max-model-len "$MAXLEN" \
  --gpu-memory-utilization 0.92 --port "$PORT" > "vllm-$SLURM_JOB_ID.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT

for i in $(seq 1 120); do
  curl -sf "http://localhost:$PORT/health" >/dev/null && break
  kill -0 $SERVER 2>/dev/null || { echo "vLLM exited"; tail -50 "vllm-$SLURM_JOB_ID.log"; exit 1; }
  sleep 15
done
curl -sf "http://localhost:$PORT/health" >/dev/null || { echo "vLLM not ready"; exit 1; }

# GPU, vLLM version and weights fingerprint go to <run>/runtime.json; settings to manifest.json.
uv run --offline python scripts/run_v2_nodes.py "${ARGS[@]}" --snapshot "$SNAP" \
  --run-id "$SLURM_JOB_ID"
echo "done: copy reports/v2_nodes/runs/llama4_scout_${SLURM_JOB_ID}/ back to the laptop"
