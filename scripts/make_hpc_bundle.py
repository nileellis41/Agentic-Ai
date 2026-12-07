"""Zip what the HPC overlay run needs (code, configs, frozen files, built prompts). No data, no
secrets: `.env` files and `data/` are never included.

    uv run python scripts/make_hpc_bundle.py    # -> hpc/agentic_hpc_bundle.zip
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GLOBS = (
    "pyproject.toml", "uv.lock", "src/**/*.py", "config/*.yaml",
    "scripts/run_overlay.py", "docs/overlay_prereg.md", "docs/portfolio_prereg.md",
    "docs/prompts/overlay_*.md", "reports/portfolio/frozen_F2.json",
    "reports/portfolio/frozen_C.json", "reports/portfolio/overlay/inputs/inputs_y2024.jsonl",
    "reports/portfolio/overlay/inputs/inputs_y2026.jsonl", "hpc/*.sbatch", "hpc/README.md",
)


def main() -> None:
    out = ROOT / "hpc" / "agentic_hpc_bundle.zip"
    files = sorted({f for g in GLOBS for f in ROOT.glob(g) if f.is_file()})
    bad = [f for f in files if f.name.startswith(".env") or "data" in f.relative_to(ROOT).parts[:1]]
    if bad:
        raise SystemExit(f"refusing to bundle {bad}")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f"agentic/{f.relative_to(ROOT).as_posix()}")
    print(f"{len(files)} files, {out.stat().st_size / 1e6:.1f} MB -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
