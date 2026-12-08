"""The served models of the LLM role v2 nodes: register name (models.primary, models.additional)
-> the HPC job's MODEL key, the Hugging Face repository and the name vLLM serves it under.
Serving settings (GPUs, dtype, weight precision) are in the register: hpc.serving.<register name>.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Served:
    job: str      # MODEL= in hpc/v2_nodes_<job>.sbatch
    hf_id: str
    served: str   # vllm serve --served-model-name


SERVED = {
    "llama-3.1-70b": Served("llama", "meta-llama/Llama-3.1-70B-Instruct",
                            "meta-llama/llama-3.1-70b-instruct"),
    "qwen2.5-72b": Served("qwen", "Qwen/Qwen2.5-72B-Instruct", "qwen/qwen-2.5-72b-instruct"),
    "gpt-oss-120b": Served("gptoss", "openai/gpt-oss-120b", "openai/gpt-oss-120b"),
    "llama-3.1-8b": Served("llama31_8b", "meta-llama/Llama-3.1-8B-Instruct",
                           "meta-llama/llama-3.1-8b-instruct"),
    "llama-3.3-70b": Served("llama33_70b", "meta-llama/Llama-3.3-70B-Instruct",
                            "meta-llama/llama-3.3-70b-instruct"),
    "llama-4-scout": Served("llama4_scout", "meta-llama/Llama-4-Scout-17B-16E-Instruct",
                            "meta-llama/llama-4-scout"),
}


def by_served_name(served: str) -> str:
    """Register name of the model vLLM serves as `served`."""
    for name, s in SERVED.items():
        if s.served == served:
            return name
    raise KeyError(f"{served!r} is not a served model: {sorted(s.served for s in SERVED.values())}")
