"""Freeze of the v2 text_features scoring (evaluation.v2_freeze, Nile 2026-12-10).

Before the first scored result: SHA-256 of every file the scoring depends on, plus the git
commit, written to the register's freeze file and committed. score_run refuses a real run when
the file is missing or any listed file's hash differs (`check`).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path

import decisions

ROOT = Path(__file__).resolve().parents[3]

# path -> what it is; a folder means every *.parquet in it (sorted)
FILES: dict[str, str] = {
    "config/decisions.yaml": "the register",
    "config/enhanced.yaml": "V1 settings (V1 composite for the incremental IC)",
    "docs/agents_v2.md": "v2 design",
    "docs/prompts/llm_text_features.md": "text_features prompt",
    "docs/prompts/llm_event_classifier.md": "event_classifier prompt",
    "scripts/score_run.py": "scoring entry point",
    "scripts/make_report.py": "report",
    "src/decisions.py": "register reader",
    "src/tc/analysis/scoring.py": "scoring",
    "src/tc/analysis/text_ic.py": "IC",
    "src/tc/analysis/text_outcomes.py": "outcomes",
    "src/tc/analysis/freeze_v2.py": "this freeze",
    "src/tc/agents/token_counts.py": "run set from token counts",
    "reports/v2_nodes/prompts/prompt_tokens.csv": "token counts from Torch (the run set)",
    "data/parquet/core_bars_open": "outcome prices (opens)",
    "data/parquet/core_bars": "price universe (symbols)",
    "data/parquet/text_features/periodic_filings.parquet": "filing table (forms, control)",
    "data/v2_nodes/control_similarity.parquet": "TF-IDF control similarity table",
    "data/v2_nodes/v1_composite.parquet": "V1 composite panel",
    "reports/text_features/control_freeze.json": "TF-IDF control freeze (2026-12-07)",
}


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hashes(root: Path = ROOT) -> dict[str, str]:
    out: dict[str, str] = {}
    for rel in FILES:
        p = root / rel
        if p.is_dir():
            parts = sorted(p.glob("*.parquet"))
            if not parts:
                raise FileNotFoundError(f"{rel}: no parquet files")
            for q in parts:
                out[q.relative_to(root).as_posix()] = _sha(q)
        elif p.is_file():
            out[rel] = _sha(p)
        else:
            raise FileNotFoundError(f"{rel}: missing (needed for the freeze)")
    return out


def freeze_path(root: Path = ROOT) -> Path:
    return root / decisions.get("evaluation.v2_freeze")["file"]


def build(root: Path = ROOT) -> dict:
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                            text=True, check=True).stdout.strip()
    return {"frozen_at": datetime.now().isoformat(timespec="seconds"), "git_commit": commit,
            "rule": decisions.get("evaluation.v2_freeze")["rule"],
            "files": {k: FILES.get(k, FILES.get(str(Path(k).parent.as_posix()), ""))
                      for k in hashes(root)},
            "sha256": hashes(root)}


def check(root: Path = ROOT) -> str:
    """The freeze file's own SHA-256 when every listed hash matches; raises otherwise."""
    path = freeze_path(root)
    if not path.is_file():
        raise RuntimeError(f"no freeze file {path}: run scripts/freeze_v2.py and commit it "
                           "before scoring real runs (evaluation.v2_freeze)")
    frozen = json.loads(path.read_text(encoding="utf-8"))["sha256"]
    now = hashes(root)
    bad = sorted(k for k in set(frozen) | set(now) if frozen.get(k) != now.get(k))
    if bad:
        raise RuntimeError(f"frozen inputs changed since {path.name}: {bad[:10]}"
                           f"{' ...' if len(bad) > 10 else ''}")
    return _sha(path)
