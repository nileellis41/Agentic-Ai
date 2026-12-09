"""Zip what the HPC runs need: code (the agents v2 graph and the LLM role v2 nodes included),
config/, prompts, frozen files, the overlay v1 inputs, and the two text tables of the v2 nodes.
No secrets: `.env` files are never included. From `data/` only the tables listed in DATA_TABLES.

    uv run python scripts/make_hpc_bundle.py    # -> hpc/agentic_hpc_bundle.zip

The build fails if any data file in the bundle holds a date in the sealed year
(evaluation.sealed_year): every date or datetime column of a parquet table, the date-like fields
of a JSONL row, and the date-like columns of a CSV. evaluation.sealed_year_basis = filing_date
(Nile 2026-12-07): a period label (PERIOD_COLUMNS, e.g. a 2026-filed 10-K's fiscal-2025 period of
report) is not a release date and is not checked; every release or decision date is.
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
    "hpc/count_prompt_tokens.py", "hpc/*.sh",
)
DATA_TABLES = (
    "data/parquet/text_features/periodic_filings.parquet",
    "data/parquet/text_features/trading_days.parquet",
    "data/parquet/event_classifier/trigger_8k.parquet",
    "data/parquet/event_classifier/going_concern_filings.parquet",
)
DATA_SUFFIXES = (".parquet", ".jsonl", ".csv")
# Licensed Bloomberg data (raw files and the universe tables built from them) never ships.
BLOOMBERG = ("data/manual/bloomberg/", "data/bloomberg/", "data/parquet/universe/")
PERIOD_COLUMNS = frozenset({"report_date"})  # period labels, not release dates
DATE_KEY = re.compile(r"(^|_)(date|ts|et|asof|time|day)($|_)", re.I)
ISO = re.compile(r"^(\d{4})-\d{2}-\d{2}")


class SealedDataError(SystemExit):
    pass


def sealed_hits(path: Path, sealed: int, skip: frozenset[str] = frozenset()) -> list[str]:
    """Where a data file holds a date in the sealed year (empty = clean); `skip` columns are
    period labels, not release dates."""
    if path.suffix == ".parquet":
        df = pl.read_parquet(path)
        return [c for c, t in df.schema.items() if t.is_temporal() and c not in skip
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


def check(root: Path, files: list[Path], sealed: int,
          skip: frozenset[str] = frozenset()) -> None:
    rel = [f.relative_to(root) for f in files]
    bad = [str(r) for r in rel if r.name.startswith(".env")
           or (r.parts[0] == "data" and r.as_posix() not in DATA_TABLES)
           or any(r.as_posix().startswith(x) for x in BLOOMBERG)]
    if bad:
        raise SystemExit(f"refusing to bundle {bad}")
    leaks = {str(r): h for f, r in zip(files, rel, strict=True)
             if f.suffix in DATA_SUFFIXES and (h := sealed_hits(f, sealed, skip))}
    if leaks:
        raise SealedDataError(f"sealed year {sealed} data in the bundle: {leaks}")


GRAPH_PACKAGES = ("langgraph", "langchain_core")


def graph_versions() -> dict[str, str]:
    """The pinned graph packages must import (A1, 2026-12-08); their versions go into
    BUNDLE.json and each run's manifest."""
    import importlib
    import importlib.metadata as md
    out = {}
    for name in GRAPH_PACKAGES:
        importlib.import_module(name)
        out[name] = md.version(name.replace("_", "-"))
    return out


def bundle_info(root: Path, files: list[Path]) -> dict:
    """The commit the bundle is built from (with -dirty when a bundled file differs from that
    commit or is not in it): the runner records it in each run's manifest.json (no .git on the
    cluster). Untracked files outside the bundle (reports, logs) do not make it dirty."""
    import subprocess
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                          text=True, check=True).stdout.strip()
    rel = [f.relative_to(root).as_posix() for f in files]
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *rel], cwd=root,
                           capture_output=True, text=True, check=True).stdout.strip()
    return {"commit": head + ("-dirty" if dirty else ""), "packages": graph_versions()}


LIMITED_NODES = ("text_features", "event_classifier")


def check_max_model_len() -> dict[str, int]:
    """Nile 2026-12-09 (final touches 3): every job's --max-model-len = the largest enabled
    node's max_input_tokens + that model's output limit, within the model's native context.
    Any violation stops the build."""
    from tc.agents.token_counts import max_model_len
    from tc.llm.served import SERVED
    from tc.llm.vllm import output_limit
    nodes = [n for n in LIMITED_NODES if decisions.get(f"llm_roles.{n}.enabled") is True]
    lens, bad = {}, []
    for model in SERVED:
        try:
            lens[model] = max_model_len(nodes, model, output_limit(model))
        except ValueError as exc:
            bad.append(str(exc))
    if bad:
        raise SystemExit("max_model_len check failed: " + "; ".join(bad))
    return lens


def build(root: Path, out: Path) -> int:
    for model, n in check_max_model_len().items():
        print(f"max_model_len {model}: {n}")
    sealed = int(decisions.get("evaluation.sealed_year"))
    basis = decisions.get("evaluation.sealed_year_basis")
    if basis != "filing_date":
        raise NotImplementedError(f"evaluation.sealed_year_basis {basis!r}: only filing_date built")
    graph_versions()  # langgraph and langchain-core must import
    files = collect(root)
    check(root, files, sealed, PERIOD_COLUMNS)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f"agentic/{f.relative_to(root).as_posix()}")
        if (root / ".git").exists():
            z.writestr("agentic/BUNDLE.json", json.dumps(bundle_info(root, files)))
    return len(files)


def main() -> None:
    import importlib.util  # render hpc/v2_nodes.sbatch from the register first (hpc.*)
    spec = importlib.util.spec_from_file_location("render_sbatch",
                                                  ROOT / "scripts" / "render_sbatch.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    done, waiting = mod.render()
    print("rendered " + ", ".join(p.name for p in done))
    for m in waiting:
        print(f"no job file for {m}: its hpc.serving key is not approved")
    out = ROOT / "hpc" / "agentic_hpc_bundle.zip"
    n = build(ROOT, out)
    print(f"{n} files, {out.stat().st_size / 1e6:.1f} MB -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
