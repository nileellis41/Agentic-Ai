"""Zip what the HPC runs need: code (the agents v2 graph and the LLM role v2 nodes included),
config/, prompts, frozen files, the overlay v1 inputs, and the two text tables of the v2 nodes.
No secrets: `.env` files are never included. From `data/` only the tables listed in DATA_TABLES.

    uv run python scripts/make_hpc_bundle.py    # -> hpc/agentic_hpc_bundle.zip

The build fails if any data file in the bundle holds a date in the sealed year
(evaluation.sealed_year): every date or datetime column of a parquet table, the date-like fields
of a JSONL row, and the date-like columns of a CSV. Strict by design: a period-of-report date in
the sealed year also fails (see evaluation.sealed_year_basis).
"""

from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import polars as pl

import decisions

ROOT = Path(__file__).resolve().parents[1]
GLOBS = (
    "pyproject.toml", "uv.lock", "src/**/*.py", "config/**/*",
    "scripts/run_overlay.py", "scripts/run_v2_nodes.py",
    "docs/overlay_prereg.md", "docs/portfolio_prereg.md", "docs/agents_v2.md",
    "docs/prompts/overlay_*.md", "docs/prompts/llm_*.md",
    "reports/portfolio/frozen_F2.json", "reports/portfolio/frozen_C.json",
    "reports/portfolio/overlay/inputs/inputs_y2024.jsonl",
    "reports/portfolio/overlay/inputs/inputs_y2026.jsonl", "hpc/*.sbatch", "hpc/README.md",
)
DATA_TABLES = (
    "data/parquet/text_features/periodic_filings.parquet",
    "data/parquet/event_classifier/trigger_8k.parquet",
)
DATA_SUFFIXES = (".parquet", ".jsonl", ".csv")
DATE_KEY = re.compile(r"(^|_)(date|ts|et|asof|time|day)($|_)", re.I)
ISO = re.compile(r"^(\d{4})-\d{2}-\d{2}")


class SealedDataError(SystemExit):
    pass


def sealed_hits(path: Path, sealed: int) -> list[str]:
    """Where a data file holds a date in the sealed year (empty = clean)."""
    if path.suffix == ".parquet":
        df = pl.read_parquet(path)
        return [c for c, t in df.schema.items() if t.is_temporal()
                and (df[c].dt.year() == sealed).any()]
    if path.suffix == ".jsonl":
        hits = set()
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                for k, v in json.loads(line).items():
                    if DATE_KEY.search(k) and isinstance(v, str) and (m := ISO.match(v)) \
                            and int(m.group(1)) == sealed:
                        hits.add(k)
        return sorted(hits)
    if path.suffix == ".csv":
        df = pl.read_csv(path, infer_schema_length=0)
        return [c for c in df.columns if DATE_KEY.search(c)
                and df[c].str.extract(r"^(\d{4})-\d{2}-\d{2}").cast(pl.Int64, strict=False)
                .eq(sealed).any()]
    return []


def collect(root: Path) -> list[Path]:
    files = {f for g in GLOBS for f in root.glob(g) if f.is_file()}
    files |= {root / t for t in DATA_TABLES if (root / t).is_file()}
    return sorted(files)


def check(root: Path, files: list[Path], sealed: int) -> None:
    rel = [f.relative_to(root) for f in files]
    bad = [str(r) for r in rel if r.name.startswith(".env")
           or (r.parts[0] == "data" and r.as_posix() not in DATA_TABLES)]
    if bad:
        raise SystemExit(f"refusing to bundle {bad}")
    leaks = {str(r): h for f, r in zip(files, rel, strict=True)
             if f.suffix in DATA_SUFFIXES and (h := sealed_hits(f, sealed))}
    if leaks:
        raise SealedDataError(f"sealed year {sealed} data in the bundle: {leaks}")


def build(root: Path, out: Path) -> int:
    sealed = int(decisions.get("evaluation.sealed_year"))
    files = collect(root)
    check(root, files, sealed)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f"agentic/{f.relative_to(root).as_posix()}")
    return len(files)


def main() -> None:
    out = ROOT / "hpc" / "agentic_hpc_bundle.zip"
    n = build(ROOT, out)
    print(f"{n} files, {out.stat().st_size / 1e6:.1f} MB -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
