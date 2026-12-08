# Running the LLM overlay on NYU Torch

The HPC run replays the frozen prompts (`reports/portfolio/overlay/inputs/`) through a model served
by vLLM on a GPU node, and writes one decision per prompt. It is the official result for Llama
3.1 70B and a reproduction for Qwen2.5 72B (`docs/overlay_prereg.md`, section 2).

You run these steps yourself (they need your NYU login and Duo). Paste the outputs back to
Claude when asked. Never paste your Hugging Face token or password anywhere.

## 0. On the laptop: make the bundle

    cd "C:\dev\NYU\VIP\Agentic Ai"
    uv run python scripts/make_hpc_bundle.py

Copy it to the cluster (PowerShell; use the login address you normally SSH to):

    scp hpc\agentic_hpc_bundle.zip ne2420@<torch login address>:/scratch/ne2420/

## 1. On the login node: find the GPUs (paste the output back)

    sinfo -o "%P %G %l %D %a" | grep -i gpu
    sacctmgr show assoc user=$USER format=account%35,partition%20,qos%40,grptres%30
    which apptainer singularity

## 2. Set up once (login node)

    cd $SCRATCH && unzip -o agentic_hpc_bundle.zip      # -> $SCRATCH/agentic
    curl -LsSf https://astral.sh/uv/install.sh | sh       # uv in ~/.local/bin
    source ~/.bashrc
    cd $SCRATCH/agentic && uv sync                        # Python env for the call script

    mkdir -p $SCRATCH/containers
    apptainer pull $SCRATCH/containers/vllm.sif docker://vllm/vllm-openai:latest

    export HF_HOME=$SCRATCH/hf
    uv run --with huggingface_hub huggingface-cli login   # type the token; it is not echoed
    uv run --with huggingface_hub huggingface-cli download Qwen/Qwen2.5-72B-Instruct
    uv run --with huggingface_hub huggingface-cli download meta-llama/Llama-3.1-70B-Instruct \
        --exclude "original/*"                            # after Meta approves your access

For the v2 nodes (section 5), every served model, each in its own job:

    uv run --with huggingface_hub huggingface-cli download openai/gpt-oss-120b --exclude "original/*" "metal/*"
    uv run --with huggingface_hub huggingface-cli download meta-llama/Llama-3.1-8B-Instruct --exclude "original/*"
    uv run --with huggingface_hub huggingface-cli download meta-llama/Llama-3.3-70B-Instruct --exclude "original/*"
    uv run --with huggingface_hub huggingface-cli download meta-llama/Llama-4-Scout-17B-16E-Instruct --exclude "original/*"

The 70B models are about 140 GB each (gpt-oss-120b about 65 GB, Llama 3.1 8B about 16 GB,
Llama 4 Scout about 218 GB); the downloads take a while. The weights' commit (needed below) is
the folder name in:

    ls $HF_HOME/hub/models--meta-llama--Llama-3.1-70B-Instruct/snapshots/
    ls $HF_HOME/hub/models--Qwen--Qwen2.5-72B-Instruct/snapshots/

## 3. Submit (one job per model)

    cd $SCRATCH/agentic
    sbatch --partition=<gpu partition from step 1> \
        --export=ALL,MODEL=llama,REVISION=<llama snapshot folder> hpc/overlay_vllm.sbatch
    sbatch --partition=<gpu partition from step 1> \
        --export=ALL,MODEL=qwen,REVISION=<qwen snapshot folder> hpc/overlay_vllm.sbatch
    squeue -u $USER                                       # watch the jobs

GPUs: a 70B model in bf16 is about 140 GB of weights. 2 x H200 (141 GB each) is comfortable;
on 80 GB cards (A100/H100) use 4 GPUs: add `--gres=gpu:4` to the sbatch line. Tell Claude
which GPUs step 1 showed and it will set this for you.

## 4. Bring the results back

    # on the laptop, PowerShell:
    scp "ne2420@<torch login address>:/scratch/ne2420/agentic/reports/portfolio/overlay/decisions/*_hpc.jsonl" `
        "C:\dev\NYU\VIP\Agentic Ai\reports\portfolio\overlay\decisions\"

Then Claude scores them (`run_overlay.py score --tag hpc`) and reports agreement with the
OpenRouter runs (`run_overlay.py agree`). Also send back the job's `overlay-*.out` file: it
records the GPU, the vLLM version and the weights commit.

Note: /scratch is not backed up and is cleaned after a period of inactivity; copy the decisions
back soon after the jobs finish.

## 5. LLM role v2 nodes (text_features + event_classifier), all models

Every step below is a command to paste; nothing here is run by Claude. Keep exactly one
snapshot per model under `$SCRATCH/hf` (the submit scripts use the only one; with two they skip
that model).

### 5.1 On the laptop: build and copy the bundle (PowerShell)

    cd "C:\dev\NYU\VIP\Agentic Ai"
    uv run python scripts/make_hpc_bundle.py
    scp hpc\agentic_hpc_bundle.zip ne2420@<torch login address>:/scratch/ne2420/

### 5.2 On the login node: unpack (each new bundle)

    cd $SCRATCH && unzip -o agentic_hpc_bundle.zip && cd agentic && uv sync

`data/cache` (the answered prompts) and `reports/v2_nodes/` survive an unzip: a rerun replays
every prompt already answered.

### 5.3 Submit the test job (all models)

    bash $SCRATCH/agentic/hpc/submit_test.sh

The first time for a bundle it renders every prompt and counts it with every served model's
tokenizer inside the vLLM container (`hpc/prepare_prompts.sh`, CPU, on the login node; it takes
a while), then submits one job per model with TEST=1 and prints the job IDs: gpt-oss-120b,
Llama 3.1 8B, Llama 3.1 70B, Llama 3.3 70B, Llama 4 Scout (`hpc.serving.llama4_scout`,
approved 2026-12-08: 2 x H200) and Qwen2.5 72B. A model is skipped, with a SKIP line, when
`$SCRATCH/hf` does not hold exactly one snapshot of it.

### 5.4 Check

    squeue -u $USER
    tail -f $SCRATCH/agentic/v2nodes-v2-<job>-<job id>.out
    cat $SCRATCH/agentic/reports/v2_nodes/runs/<job>_<job id>/run_summary.json
    cat $SCRATCH/agentic/reports/v2_nodes/runs/<job>_<job id>/test_sample.json

A job that stops (time limit, node failure) is resubmitted by running the same submit script
again: it gets a new run folder, and every prompt already answered comes from the cache.

### 5.5 Full run (after the test jobs look right)

    bash $SCRATCH/agentic/hpc/submit_full.sh

### 5.6 Bring the results back and score (laptop, PowerShell)

    scp -r "ne2420@<torch login address>:/scratch/ne2420/agentic/reports/v2_nodes/runs" `
        "C:\dev\NYU\VIP\Agentic Ai\reports\v2_nodes\"
    scp "ne2420@<torch login address>:/scratch/ne2420/agentic/reports/v2_nodes/prompts/prompt_tokens.csv" `
        "C:\dev\NYU\VIP\Agentic Ai\reports\v2_nodes\prompts\"
    uv run python scripts/score_run.py reports/v2_nodes/runs/<job>_<id> [...] `
        --prompt-tokens reports/v2_nodes/prompts/prompt_tokens.csv --out reports/scores/<name>
    uv run python scripts/make_report.py reports/scores/<name>

Also copy back the `v2nodes-*.out` and `vllm-*.log` files of each job.
