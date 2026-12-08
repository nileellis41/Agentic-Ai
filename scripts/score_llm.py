"""The LLM path in one command, after a Torch run (Nile 2026-12-08, item 4).

    uv run python scripts/score_llm.py reports/v2_nodes/runs/<job>_<id> [...] \
        --prompt-tokens reports/v2_nodes/prompts/prompt_tokens.csv [--tag <name>]

1. text_features IC vs the TF-IDF control, verdict from models.primary (tc.analysis.scoring)
   -> reports/scores/<tag>/
2. experiments/equity_llm.yaml: B-95 vs C-95, with sleeves.equity.llm_answers set to the runs
   for this experiment only (an override; the register is not changed). The Auditor's
   memorization multiplier (llm_roles.auditor, auditor.role_for_llm_cuts) needs memorization
   probe results, which no v2 run produces yet: version C runs with the multiplier at 1 and
   the report says so (sleeves.equity.auditor_multiplier, confirm).
3. the going-concern comparison, if reports/going_concern/labels_to_fill.csv is filled.
4. reports/presentation/ rebuilt (scripts/make_presentation.py).
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def labels_filled(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return bool(rows) and all(r["label"].strip() for r in rows)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="+", type=Path)
    p.add_argument("--prompt-tokens", type=Path, required=True)
    p.add_argument("--tag", default=datetime.now().strftime("%Y%m%d-%H%M%S"))
    p.add_argument("--experiments", type=Path, default=ROOT / "reports" / "experiments")
    a = p.parse_args()
    from tc.analysis.scoring import control_table, load_run, run_flags, score_runs, write_scores
    out = ROOT / "reports" / "scores" / a.tag
    runs = [load_run(r) for r in a.runs]
    res = score_runs(runs, control=control_table(), runs_flag=run_flags(a.prompt_tokens))
    write_scores(res, out)
    summary = {"scores": str(out), "verdict": res["verdict"], "dry_run": res["dry_run"],
               "confirm_keys_read": res["confirm_keys_read"]}
    print("1. text_features scored ->", out, json.dumps(res["verdict"], default=str))

    exp = yaml.safe_load((ROOT / "experiments" / "equity_llm.yaml").read_text(encoding="utf-8"))
    if res["dry_run"]:  # stub answers: their own family, never the real one (runner.check_family)
        from tc.experiments.runner import STUB_FAMILY_SUFFIX
        exp["family"] += STUB_FAMILY_SUFFIX
        exp["name"] += STUB_FAMILY_SUFFIX  # its run folders: reports/experiments/equity_llm_stub/
    for v in exp["variants"]:
        v.setdefault("overrides", {})["sleeves.equity.llm_answers"] = [str(r) for r in a.runs]
    tmp = out / "equity_llm.yaml"
    tmp.write_text(yaml.safe_dump(exp), encoding="utf-8")
    from tc.experiments.runner import run as run_experiment
    table = run_experiment(tmp, a.experiments, f"{a.tag}")
    table.write_csv(out / "equity_llm_comparison.csv")
    summary["equity_llm"] = str(out / "equity_llm_comparison.csv")
    summary["auditor_multiplier"] = ("1.0: no memorization-probe results exist for the v2 "
                                     "answers (sleeves.equity.auditor_multiplier, confirm)")
    print("2. equity B-95 vs C-95 ->", out / "equity_llm_comparison.csv")

    labels = ROOT / "reports" / "going_concern" / "labels_to_fill.csv"
    if labels_filled(labels):
        rows = _load("compare_going_concern").compare(a.runs)
        summary["going_concern"] = rows
        print("3. going-concern comparison:", len(rows), "rows")
    else:
        summary["going_concern"] = "skipped: labels_to_fill.csv not filled"
        print("3. going-concern comparison skipped (labels not filled)")
    (out / "score_llm.json").write_text(json.dumps(summary, indent=1, default=str))
    _load("make_presentation").main([])
    print("4. reports/presentation/ rebuilt")


if __name__ == "__main__":
    main()
