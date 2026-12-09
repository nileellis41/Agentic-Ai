"""The served models of the LLM role v2 nodes: register name (models.primary, models.additional)
-> the HPC job's MODEL key, the Hugging Face repository and the name vLLM serves it under.
Serving settings (GPUs, dtype, weight precision) are in the register: hpc.serving.<register name>.
native_context: max_position_embeddings in the model's config.json on Hugging Face (Llama 4:
text_config); vLLM refuses a --max-model-len above it, so a wrong value here fails on Torch.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Served:
    job: str      # MODEL= in hpc/v2_nodes_<job>.sbatch
    hf_id: str
    served: str   # vllm serve --served-model-name
    native_context: int  # tokens, prompt + output


SERVED = {
    "llama-3.1-70b": Served("llama", "meta-llama/Llama-3.1-70B-Instruct",
                            "meta-llama/llama-3.1-70b-instruct", 131072),
    "qwen2.5-72b": Served("qwen", "Qwen/Qwen2.5-72B-Instruct", "qwen/qwen-2.5-72b-instruct",
                          32768),
    "gpt-oss-120b": Served("gptoss", "openai/gpt-oss-120b", "openai/gpt-oss-120b", 131072),
    "llama-3.1-8b": Served("llama31_8b", "meta-llama/Llama-3.1-8B-Instruct",
                           "meta-llama/llama-3.1-8b-instruct", 131072),
    "llama-3.3-70b": Served("llama33_70b", "meta-llama/Llama-3.3-70B-Instruct",
                            "meta-llama/llama-3.3-70b-instruct", 131072),
    "llama-4-scout": Served("llama4_scout", "meta-llama/Llama-4-Scout-17B-16E-Instruct",
                            "meta-llama/llama-4-scout", 10485760),
}


def by_served_name(served: str) -> str:
    """Register name of the model vLLM serves as `served`."""
    for name, s in SERVED.items():
        if s.served == served:
            return name
    raise KeyError(f"{served!r} is not a served model: {sorted(s.served for s in SERVED.values())}")
