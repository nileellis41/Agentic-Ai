"""Render hpc/v2_nodes.sbatch from hpc/v2_nodes.sbatch.in with the register's hpc.* values
(account, partition, gres, time). Each raises DecisionPending until approved.

    uv run python scripts/render_sbatch.py
"""

from __future__ import annotations

import re
from pathlib import Path

import decisions

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "hpc" / "v2_nodes.sbatch.in"
OUT = ROOT / "hpc" / "v2_nodes.sbatch"
KEYS = ("account", "partition", "gres", "time")


def render(template: Path = TEMPLATE, out: Path = OUT) -> Path:
    text = template.read_text(encoding="utf-8")
    for k in KEYS:
        text = text.replace("{{" + k + "}}", str(decisions.get(f"hpc.{k}")))
    left = re.findall(r"\{\{(\w+)\}\}", text)
    if left:
        raise ValueError(f"unfilled placeholders in {template.name}: {left}")
    out.write_text(text, encoding="utf-8", newline="\n")  # Slurm wants LF line endings
    return out


if __name__ == "__main__":
    print(render())
