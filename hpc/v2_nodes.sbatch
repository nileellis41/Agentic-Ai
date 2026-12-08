#!/bin/bash
# LLM role v2 nodes on the HPC: serve the model with vLLM on this node and run the agents v2
# graph against it (scripts/run_v2_nodes.py). The run refuses (DecisionPending) until every
# register key the nodes, the vLLM client (llm_client.*) and the base book need is approved.
#
#   sbatch --export=ALL,MODEL=llama,REVISION=<hf commit>,NODES=text_features hpc/v2_nodes.sbatch
#
# Account, partition, GPUs and time come from the register (hpc.*): this file is rendered
# from hpc/v2_nodes.sbatch.in by scripts/render_sbatch.py; edit the template, not the output.
# NODES: text_features, event_classifier, or both ("text_features event_classifier").
# MAX_EVENTS (optional, test job): run only the first N events, e.g.
#   sbatch --export=ALL,MODEL=gptoss,REVISION=<hf commit>,NODES=text_features,MAX_EVENTS=50 ...
# Throughput and the invalid-answer rate are written to <out>/run_summary.json.
# Before the first run (once, on a login node; see hpc/README.md): the bundle unpacked to
# $SCRATCH/agentic with `uv sync` run, the vLLM container at $SCRATCH/containers/vllm.sif, the
# weights in $SCRATCH/hf.
#SBATCH --job-name=v2nodes
#SBATCH --account=torch_pr_1393_tandon_advanced
#SBATCH --partition=h200_tandon
#SBATCH --gres=gpu:h200:2
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=04:00:00
#SBATCH --output=v2nodes-%x-%j.out
set -euo pipefail

MODEL=${MODEL:?MODEL=llama, qwen or gptoss}
REVISION=${REVISION:?REVISION=the Hugging Face commit of the weights}
NODES=${NODES:-text_features}
CAP=${MAX_EVENTS:+--max-events $MAX_EVENTS}
case "$MODEL" in
  llama) HF_ID=meta-llama/Llama-3.1-70B-Instruct; SERVED=meta-llama/llama-3.1-70b-instruct ;;
  qwen)  HF_ID=Qwen/Qwen2.5-72B-Instruct;         SERVED=qwen/qwen-2.5-72b-instruct ;;
  gptoss) HF_ID=openai/gpt-oss-120b;               SERVED=openai/gpt-oss-120b ;;
  *) echo "unknown MODEL $MODEL"; exit 1 ;;
esac
NGPU=$(nvidia-smi -L | wc -l)
export PATH=$HOME/.local/bin:$PATH
export HF_HOME=$SCRATCH/hf HF_HUB_OFFLINE=1
SIF=$SCRATCH/containers/vllm.sif
REPO=$SCRATCH/agentic
PORT=8000
SNAP=$(ls -d "$HF_HOME"/hub/models--${HF_ID/\//--}/snapshots/"$REVISION")

# Fail before loading 140GB of weights if a register key is still pending: build the backend,
# nodes, graph and events from the register and call nothing.
cd "$REPO"
uv run --offline python scripts/run_v2_nodes.py --check --nodes $NODES $CAP \
  --base-url "http://localhost:$PORT/v1" --model "$SERVED" --revision "hf-$REVISION-bf16" \
  --out "reports/v2_nodes/check_${SLURM_JOB_ID}"

# The server's seed is vLLM's global default only; each request sends llm_client.seed itself.
apptainer exec --nv --bind "$SCRATCH" "$SIF" vllm serve "$HF_ID" \
  --revision "$REVISION" --served-model-name "$SERVED" \
  --tensor-parallel-size "$NGPU" --dtype bfloat16 --max-model-len 16384 \
  --gpu-memory-utilization 0.92 --port "$PORT" > "vllm-$SLURM_JOB_ID.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT

for i in $(seq 1 120); do
  curl -sf "http://localhost:$PORT/health" >/dev/null && break
  kill -0 $SERVER 2>/dev/null || { echo "vLLM exited"; tail -50 "vllm-$SLURM_JOB_ID.log"; exit 1; }
  sleep 15
done
curl -sf "http://localhost:$PORT/health" >/dev/null || { echo "vLLM not ready"; exit 1; }

# GPU, vLLM version and weights fingerprint are written to <out>/runtime.json by the runner.
uv run --offline python scripts/run_v2_nodes.py --nodes $NODES $CAP --base-url "http://localhost:$PORT/v1" \
  --model "$SERVED" --revision "hf-$REVISION-bf16" --snapshot "$SNAP" \
  --out "reports/v2_nodes/${MODEL}_${SLURM_JOB_ID}"
echo "done: copy reports/v2_nodes/${MODEL}_${SLURM_JOB_ID}/ back to the laptop"
