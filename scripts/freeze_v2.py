"""Write the v2 scoring freeze (evaluation.v2_freeze) before the first scored result.

    uv run python scripts/freeze_v2.py

Refuses when a listed file has uncommitted changes or the freeze file already exists. Commit
the freeze file right after; scripts/score_run.py then checks every hash before scoring a real
run.
"""

from __future__ import annotations

import json
import subprocess

from tc.analysis.freeze_v2 import FILES, ROOT, build, freeze_path


def main() -> None:
    path = freeze_path()
    if path.exists():
        raise SystemExit(f"{path} exists: a freeze is written once")
    tracked = [f for f in FILES if not f.startswith(("data/", "reports/v2_nodes/prompts"))]
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", *tracked],
                           capture_output=True, text=True, check=True).stdout.strip()
    if dirty:
        raise SystemExit(f"commit these first:\n{dirty}")
    fz = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(fz, indent=1) + "\n", encoding="utf-8")
    print(f"{len(fz['sha256'])} files hashed at commit {fz['git_commit'][:7]} -> {path}")


if __name__ == "__main__":
    main()
