"""Render hpc/v2_nodes_<job>.sbatch, one per served model, from hpc/v2_nodes.sbatch.in with the
register's hpc.* values: account, partition, time, and per model hpc.serving.<model> (gres,
dtype, weights). A model whose serving key is not approved gets no job file (listed as
waiting); every other hpc.* key raises DecisionPending until approved.

    uv run python scripts/render_sbatch.py
"""

from __future__ import annotations

import re
from pathlib import Path

import decisions
from tc.agents.llm_nodes import served_models
from tc.llm.served import SERVED

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "hpc" / "v2_nodes.sbatch.in"
HPC = ROOT / "hpc"
KEYS = ("account", "partition", "time")


def render_one(model: str, template: Path = TEMPLATE, out_dir: Path = HPC) -> Path:
    text = template.read_text(encoding="utf-8")
    serving = decisions.get(f"hpc.serving.{SERVED[model].job}")
    s = SERVED[model]
    values = {**{k: str(decisions.get(f"hpc.{k}")) for k in KEYS},
              "gres": serving["gres"], "dtype": serving["dtype"], "weights": serving["weights"],
              "model": model, "job": s.job, "hf_id": s.hf_id, "served": s.served}
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", str(v))
    left = re.findall(r"\{\{(\w+)\}\}", text)
    if left:
        raise ValueError(f"unfilled placeholders in {template.name}: {left}")
    out = out_dir / f"v2_nodes_{s.job}.sbatch"
    out.write_text(text, encoding="utf-8", newline="\n")  # Slurm wants LF line endings
    return out


def render(template: Path = TEMPLATE, out_dir: Path = HPC) -> tuple[list[Path], list[str]]:
    """(job files written, models waiting for their hpc.serving key). Stale job files of
    waiting models are removed."""
    for k in KEYS:
        decisions.get(f"hpc.{k}")
    done, waiting = [], []
    for model in served_models():
        if decisions.status(f"hpc.serving.{SERVED[model].job}") == "approved":
            done.append(render_one(model, template, out_dir))
        else:
            waiting.append(model)
            (out_dir / f"v2_nodes_{SERVED[model].job}.sbatch").unlink(missing_ok=True)
    return done, waiting


if __name__ == "__main__":
    done, waiting = render()
    for p in done:
        print(p.relative_to(ROOT))
    for m in waiting:
        print(f"waiting: {m} (hpc.serving.{SERVED[m].job} is {decisions.status(f'hpc.serving.{SERVED[m].job}')})")
