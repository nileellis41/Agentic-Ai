#!/bin/bash
# Version C overlay on the NYU Torch cluster: serve the model with vLLM on this node and replay
# the frozen prompts (reports/portfolio/overlay/inputs/*.jsonl). docs/overlay_prereg.md.
#
#   sbatch --partition=<gpu partition> --export=ALL,MODEL=llama,REVISION=<hf commit> hpc/overlay_vllm.sbatch
#
# Before the first run (once, on a login node; see hpc/README.md):
#   - the repo copied to $SCRATCH/agentic (with the frozen files), uv installed, `uv sync` run
#   - the vLLM container pulled to $SCRATCH/containers/vllm.sif
#   - the weights downloaded to $SCRATCH/hf (Llama needs the approved Hugging Face token)
#SBATCH --job-name=overlay
#SBATCH --account=torch_pr_1393_tandon_advanced
#SBATCH --gres=gpu:2
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=10:00:00
#SBATCH --output=overlay-%x-%j.out
set -euo pipefail

MODEL=${MODEL:?MODEL=llama or qwen}
REVISION=${REVISION:?REVISION=the Hugging Face commit of the weights}
case "$MODEL" in
  llama) HF_ID=meta-llama/Llama-3.1-70B-Instruct; SERVED=meta-llama/llama-3.1-70b-instruct ;;
  qwen)  HF_ID=Qwen/Qwen2.5-72B-Instruct;         SERVED=qwen/qwen-2.5-72b-instruct ;;
  *) echo "unknown MODEL $MODEL"; exit 1 ;;
esac
NGPU=$(nvidia-smi -L | wc -l)
export PATH=$HOME/.local/bin:$PATH
export HF_HOME=$SCRATCH/hf HF_HUB_OFFLINE=1        # weights pre-downloaded; no network needed
SIF=$SCRATCH/containers/vllm.sif
REPO=$SCRATCH/agentic
PORT=8000

nvidia-smi
SNAP=$(ls -d "$HF_HOME"/hub/models--${HF_ID/\//--}/snapshots/"$REVISION")
echo "weights $HF_ID @ $REVISION"; sha256sum "$SNAP"/*.json   # fingerprint of the exact weights
apptainer exec --nv --bind "$SCRATCH" "$SIF" python3 -c "import vllm; print('vllm', vllm.__version__)"

apptainer exec --nv --bind "$SCRATCH" "$SIF" vllm serve "$HF_ID" \
  --revision "$REVISION" --served-model-name "$SERVED" \
  --tensor-parallel-size "$NGPU" --dtype bfloat16 --max-model-len 16384 \
  --gpu-memory-utilization 0.92 --seed 20261207 --port "$PORT" > "vllm-$SLURM_JOB_ID.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT

for i in $(seq 1 120); do                           # loading 140GB of weights takes minutes
  curl -sf "http://localhost:$PORT/health" >/dev/null && break
  kill -0 $SERVER 2>/dev/null || { echo "vLLM exited"; tail -50 "vllm-$SLURM_JOB_ID.log"; exit 1; }
  sleep 15
done
curl -sf "http://localhost:$PORT/health" >/dev/null || { echo "vLLM not ready"; exit 1; }

cd "$REPO"
for PERIOD in y2024 y2026; do
  uv run --offline python scripts/run_overlay.py call --model "$MODEL" --period "$PERIOD" \
    --tag hpc --base-url "http://localhost:$PORT/v1" --revision "hf-$REVISION-bf16" \
    --no-route --workers 16
done
uv run --offline python -c "import json,sys; r=[json.loads(l) for l in open(sys.argv[1])]; print(len(r), 'decisions,', sum(x.get('parsed') is None for x in r), 'without a valid answer')" "reports/portfolio/overlay/decisions/${MODEL}_y2026_hpc.jsonl"
echo "done: copy reports/portfolio/overlay/decisions/${MODEL}_*_hpc.jsonl back to the laptop"
