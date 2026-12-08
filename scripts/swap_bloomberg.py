r"""Bloomberg in one command (Nile 2026-12-08, item 5; sleeves.bloomberg_swap_rules approved
2026-12-08, decision 6).

    uv run python scripts/swap_bloomberg.py "C:\Users\naeni\Downloads\Bloomberg Data" \
        [--tag bloomberg | --tag bloomberg_test] [--fast]

Nothing the substitute run produced is overwritten: every output goes under the tag
(reports/universe_<tag>/, reports/universe_report/<tag>/, reports/experiments/rule_study/<tag>/,
reports/presentation_<tag>/).

Data: --tag bloomberg (the real swap) copies data/parquet/universe to
data/parquet/universe_substitute (once) and rebuilds data/parquet/universe from the files. Any
other tag (a test) builds into data/parquet/universe_<tag> and leaves data/parquet/universe as it
is; its rule study counts its trials in its own family, rule_study_<tag>.

1. The B0 audit on the files (scripts/audit_bloomberg.py) -> reports/universe_<tag>/.
2. Per data item, Bloomberg or the substitute (sleeves.bloomberg_swap_rules):
   - equity returns: 01_Returns_Regime_v2 is already first in the per-name order; the share of
     names it covers is reported. Index weights use CUR_MKT_CAP when 01 has that field
     (no loader until the field exists: equal weight kept, stated).
   - estimates: 02_Estimates (first pull) and 02_Estimates_v2, whichever exist.
   - international bonds: 10_Intl_Bonds, when present and passing; its layout has not been
     seen, so until a loader is written the FRED substitute is kept and the report says so.
   - short rate and ETF benchmarks: kept (no Bloomberg series replaces DTB3 / SPY / AGG / BNDX
     in the files pulled so far).
3. Rebuild the panels (scripts/build_universe.py), versions A and B and the combined book
   (scripts/run_universe.py --tag <tag>), the placebos and the rule study
   (scripts/run_queue.py --tag <tag>; skipped with --fast), write
   reports/universe_report/<tag>_vs_substitute.md, build reports/presentation_<tag>/.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "parquet" / "universe"
SUBSTITUTE_COPY = ROOT / "data" / "parquet" / "universe_substitute"
REAL_TAG = "bloomberg"
REP = ROOT / "reports" / "universe_report"


def py(*args: str) -> None:
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)


def _load(name: str):  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def decisions_from_audit(folder: Path, reports: Path) -> dict:
    sheets = pl.read_csv(reports / "audit_sheets.csv")
    def share(file: str, prefix: str) -> float | None:
        d = sheets.filter(pl.col("file") == file).filter(pl.col("sheet").str.starts_with(prefix))
        return float(d["with_data"].sum() / d["series"].sum()) if d.height else None
    cols01 = (pl.read_csv(reports / "audit_blocks.csv",
                          infer_schema_length=0)
              .filter(pl.col("file") == "01_Returns_Regime_v2.xlsx")["fields"].unique().to_list())
    return {
        "equity_returns_01_share": share("01_Returns_Regime_v2.xlsx", "R"),
        "estimates_v2_share": share("02_Estimates_v2.xlsx", "E"),
        "estimates_first_pull": (folder / "02_Estimates.xlsx").is_file(),
        "cur_mkt_cap_present": any("CUR_MKT_CAP" in (c or "") for c in cols01),
        "index_weights": "equal (no CUR_MKT_CAP loader until the field exists)",
        "intl_bonds_file": (folder / "10_Intl_Bonds.xlsx").is_file(),
        "intl_bonds_source": "FRED substitute kept (no loader for 10_Intl_Bonds yet)"
        if (folder / "10_Intl_Bonds.xlsx").is_file() else "FRED substitute (file missing)",
        "short_rate": "DTB3 kept", "benchmarks": "SPY/AGG/BNDX (Alpaca) kept",
    }


def compare(a: Path, b: Path) -> str:
    sa, sb = pl.read_csv(a / "a_vs_b.csv"), pl.read_csv(b / "a_vs_b.csv")
    key = ["sleeve", "version", "window", "cost"]
    j = sa.join(sb, on=key, how="full", suffix="_bbg", coalesce=True).filter(
        pl.col("cost") != "stress").select(*key, "sharpe", "sharpe_bbg", "ann_return",
                                           "ann_return_bbg")
    lines = ["| " + " | ".join(j.columns) + " |", "|" + "---|" * len(j.columns)]
    for r in j.iter_rows():
        lines.append("| " + " | ".join("-" if v is None else (f"{v:.3f}" if isinstance(v, float)
                                                               else str(v)) for v in r) + " |")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--tag", default=REAL_TAG)
    p.add_argument("--fast", action="store_true", help="skip the rule study and the placebo")
    a = p.parse_args()
    if a.tag == "substitute":
        raise SystemExit("--tag substitute would overwrite the substitute results")
    reports = ROOT / "reports" / f"universe_{a.tag}"
    if a.tag == REAL_TAG:
        data = DATA
        if not SUBSTITUTE_COPY.exists():
            shutil.copytree(DATA, SUBSTITUTE_COPY)  # the current data stays here
    else:
        data = ROOT / "data" / "parquet" / f"universe_{a.tag}"  # a test: main data untouched
    os.environ["TC_UNIVERSE_DIR"] = str(data)       # every step below reads and writes here
    os.environ["TC_UNIVERSE_REPORTS"] = str(reports)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")  # steps print non-ASCII names to a log
    print(f"tag {a.tag}: data {data}, reports {reports}", flush=True)
    py("scripts/audit_bloomberg.py", str(a.folder))
    choice = decisions_from_audit(a.folder, reports)
    py("scripts/build_universe.py", str(a.folder))
    py("scripts/run_universe.py", "--tag", a.tag)
    if not a.fast:
        q = ["scripts/run_queue.py", "--tag", a.tag]
        if a.tag != REAL_TAG:
            q += ["--family-suffix", f"_{a.tag}"]
        py(*q)
        py("scripts/pass_fail_all.py", "--tag", a.tag)
    md = [f"# {a.tag} vs substitute run", "",
          f"Files: `{a.folder}`. Data: `{data}`. Choices (sleeves.bloomberg_swap_rules):", "",
          "```json", json.dumps(choice, indent=1), "```", "",
          f"Sharpe and annual return per sleeve, version and window (substitute vs {a.tag} "
          "columns, `_bbg`):", "", compare(REP / "substitute", REP / a.tag), ""]
    if a.fast:
        md += ["Rule study and placebo not rerun (--fast).", ""]
    out = REP / f"{a.tag}_vs_substitute.md"
    out.write_text("\n".join(md), encoding="utf-8")
    _load("make_presentation").main(["--tag", a.tag])
    print(f"-> {out}")


if __name__ == "__main__":
    main()
