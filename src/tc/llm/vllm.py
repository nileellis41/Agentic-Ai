"""vLLM backend for the LLM role v2 graph nodes (HPC): an OpenAI-compatible server on localhost.

Sampling settings come only from the decision register: llm_client.temperature, llm_client.seed,
the output limit (`output_limit`: llm_client.max_output_tokens_by_model, else
llm_client.max_output_tokens), and for gpt-oss models.gpt_oss_reasoning_effort (sent explicitly
as reasoning_effort). Building the backend raises DecisionPending while any is pending.
Only a localhost server is accepted (the HPC job serves the model on its own node).

`count_prompt_tokens` asks the server's /tokenize for the prompt's length in the served model's
own tokenizer, chat template applied. The run-or-skip decision uses the counts of every served
model (tc.agents.token_counts); the server's count is recorded next to them as a check.

`runtime_fingerprint` records what produced the answers: the GPUs (nvidia-smi), the vLLM version
(the server's /version) and a fingerprint of the weights. For a Hugging Face snapshot the weight
files are links to blobs named by their SHA-256, so the fingerprint uses those content hashes
without re-reading the weights; a plain file is hashed in full.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

import decisions
from tc.llm.backend import Message, OpenAICompatBackend
from tc.llm.served import by_served_name

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
WEIGHT_SUFFIXES = (".safetensors", ".bin", ".pt", ".gguf")


class NotLocalError(ValueError):
    """The vLLM backend only talks to a server on this machine."""


GPT_OSS = "gpt-oss"  # served model names containing this are gpt-oss (reasoning effort sent)


def is_gpt_oss(model: str) -> bool:
    return GPT_OSS in model.lower()


@dataclass(frozen=True)
class VLLMBackend(OpenAICompatBackend):
    """OpenAICompatBackend with the register's temperature (its parent always sends 0) and, for
    gpt-oss, the register's reasoning effort."""

    temperature: float = 0.0
    reasoning_effort: str | None = None

    @property
    def pin(self) -> str:
        effort = f"|reasoning_effort={self.reasoning_effort}" if self.reasoning_effort else ""
        return f"{super().pin}|temperature={self.temperature:g}{effort}|vllm"

    def _body(self, messages: list[Message]) -> dict:
        body = {**super()._body(messages), "temperature": self.temperature}
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        return body

    def count_prompt_tokens(self, messages: list[Message]) -> int:
        """Prompt length in the served model's tokenizer, chat template and generation prompt
        applied (vLLM POST /tokenize)."""
        root = self.base_url.rstrip("/").removesuffix("/v1")
        body: dict[str, Any] = {"model": self.model, "messages": messages,
                                "add_generation_prompt": True}
        if self.reasoning_effort:
            body["chat_template_kwargs"] = {"reasoning_effort": self.reasoning_effort}
        resp = self.client.post(f"{root}/tokenize", json=body, timeout=self.timeout_s)
        resp.raise_for_status()
        return int(resp.json()["count"])


def check_local(base_url: str) -> None:
    host = urlparse(base_url).hostname
    if host not in LOCAL_HOSTS:
        raise NotLocalError(f"vLLM base_url must be localhost, got {host!r}")


def vllm_backend(client: httpx.Client, base_url: str, model: str, revision: str,
                 timeout_s: float) -> VLLMBackend:
    """The backend for the graph nodes; every sampling setting read from the register."""
    check_local(base_url)
    effort = (str(decisions.get("models.gpt_oss_reasoning_effort")) if is_gpt_oss(model)
              else None)
    return VLLMBackend(
        client=client, base_url=base_url, model=model, timeout_s=timeout_s, revision=revision,
        seed=int(decisions.get("llm_client.seed")),
        max_output_tokens=output_limit(by_served_name(model)),
        temperature=float(decisions.get("llm_client.temperature")),
        reasoning_effort=effort,
    )


def output_limit(model: str) -> int:
    """Output token limit of a served model (register name): its entry in
    llm_client.max_output_tokens_by_model, else llm_client.max_output_tokens."""
    by_model = decisions.get("llm_client.max_output_tokens_by_model")
    if model in by_model:
        return int(by_model[model])
    return int(decisions.get("llm_client.max_output_tokens"))


Runner = Callable[[list[str]], str]


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=60).stdout


def gpu_info(run: Runner = _run) -> list[dict[str, str]] | str:
    """One entry per GPU from nvidia-smi, or why it is unavailable."""
    try:
        out = run(["nvidia-smi", "--query-gpu=index,name,driver_version,memory.total,uuid",
                   "--format=csv,noheader"])
    except (OSError, subprocess.SubprocessError) as exc:
        return f"unavailable: {type(exc).__name__}"
    keys = ("index", "name", "driver_version", "memory_total", "uuid")
    return [dict(zip(keys, (c.strip() for c in line.split(",")), strict=False))
            for line in out.splitlines() if line.strip()]


def vllm_version(client: httpx.Client, base_url: str) -> str:
    """The server's own version (vLLM serves GET /version next to /v1)."""
    root = base_url.rstrip("/").removesuffix("/v1")
    resp = client.get(f"{root}/version", timeout=30)
    resp.raise_for_status()
    return str(resp.json().get("version"))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def weights_fingerprint(snapshot: Path) -> dict[str, Any]:
    """Per-file content hash of a weights folder and one SHA-256 over all of them."""
    files = {}
    for f in sorted(p for p in snapshot.rglob("*") if p.is_file() or p.is_symlink()):
        rel = f.relative_to(snapshot).as_posix()
        real = Path(os.path.realpath(f))
        blob = real.name
        if f.is_symlink() and len(blob) == 64 and all(c in "0123456789abcdef" for c in blob):
            files[rel] = blob  # Hugging Face blob: the name is the content SHA-256
        else:
            files[rel] = _sha256_file(real)
    total = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    return {"snapshot": str(snapshot), "revision": snapshot.name, "files": files,
            "n_weight_files": sum(k.endswith(WEIGHT_SUFFIXES) for k in files),
            "sha256": total}


def runtime_fingerprint(client: httpx.Client, base_url: str, snapshot: Path | None,
                        run: Runner = _run) -> dict[str, Any]:
    return {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "gpus": gpu_info(run),
        "vllm_version": vllm_version(client, base_url),
        "weights": None if snapshot is None else weights_fingerprint(snapshot),
    }


def write_fingerprint(info: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(info, indent=1), encoding="utf-8")
