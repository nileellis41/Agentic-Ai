"""Experiment runner (Nile 2026-12-08, A4; docs/agents_v2.md section 4: rules as configuration).

experiments/<name>.yaml:

    name: rule_study
    family: rule_study            # trial-count family for the deflated Sharpe
    books: [hy, equity]           # tc.experiments.books names
    variants:                     # the base run (register values, every rule from the register)
      - name: all_off             # always runs first as "base"
        rules: {highvol_gate: false, size_only_shrinks: false}
      - name: wider_cuts
        overrides: {risk.cut_fractions: [0.0, 0.25, 0.5]}

- rules: decision rules only (tc.control.event_graph.Rules); an unknown name, such as an
  integrity rule, is refused.
- overrides: register keys set for that run only (decisions.overrides: in memory, never
  written); an integrity key is refused.
- Each variant of each book runs in its own folder <runs>/<name>/<run id>/<book>/<variant>/
  with manifest.json (run id, register hash, book, variant, rules, overrides) and
  returns.parquet. One comparison table per experiment run: return, vol, Sharpe, deflated
  Sharpe, max drawdown, turnover, trades, at evaluation.costs_bp and evaluation.costs_bp_stress,
  per window.
- Every variant ever run is appended to the ledger (<runs>/ledger.jsonl) per family, book and
  window; the deflated Sharpe counts all of them as trials.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl
import yaml

import decisions
from tc.control.event_graph import Rules
from tc.experiments.books import BookDataMissingError, get_book
from tc.experiments.metrics import deflated_sharpe, series_stats

ROOT = Path(__file__).resolve().parents[3]
RUNS = ROOT / "reports" / "experiments"
VARIANT_KEYS = {"name", "rules", "overrides"}
EXPERIMENT_KEYS = {"name", "family", "books", "variants", "description"}


class ExperimentError(ValueError):
    pass


def load(path: Path) -> dict[str, Any]:
    exp = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    extra = set(exp) - EXPERIMENT_KEYS
    if extra or not {"name", "family", "books", "variants"} <= set(exp):
        raise ExperimentError(f"{path}: keys {sorted(exp)}; allowed {sorted(EXPERIMENT_KEYS)}")
    names = [v.get("name") for v in exp["variants"]]
    if len(set(names)) != len(names) or "base" in names or None in names:
        raise ExperimentError(f"{path}: variant names must be unique, set, and not 'base'")
    for v in exp["variants"]:
        if set(v) - VARIANT_KEYS:
            raise ExperimentError(f"variant {v['name']}: keys {sorted(v)}")
        rules_for(v)  # refuses integrity or unknown rules now, before anything runs
        bad = [k for k in (v.get("overrides") or {}) if decisions.is_integrity(k)]
        if bad:
            raise decisions.IntegrityOverrideError(
                f"variant {v['name']}: integrity keys cannot be overridden: {bad}")
    return exp


def rules_for(variant: dict[str, Any]) -> Rules:
    """Register rules with the variant's switches; Rules refuses unknown (integrity) names."""
    sw = variant.get("rules") or {}
    if not all(isinstance(x, bool) for x in sw.values()):
        raise ExperimentError(f"variant {variant.get('name')}: rule switches must be true/false")
    return Rules(**sw)


STUB_MODEL = "stub"          # tc.analysis.scoring.STUB: the stub backend's model name
STUB_FAMILY_SUFFIX = "_stub"  # stub runs write only to <family>_stub (Nile 2026-12-08, decision 4)


def llm_answer_runs(exp: dict[str, Any]) -> list[Path]:
    return [Path(r) for v in exp["variants"]
            for r in (v.get("overrides") or {}).get("sleeves.equity.llm_answers") or []]


def check_family(exp: dict[str, Any]) -> None:
    """A run whose LLM answers come from the stub backend never writes to a real experiment
    family: its family must end in _stub. An answers folder without run_summary.json cannot be
    told apart and is refused."""
    stub = []
    for run in llm_answer_runs(exp):
        f = run / "run_summary.json"
        if not f.is_file():
            raise ExperimentError(f"{run}: no run_summary.json (cannot tell a stub run from a "
                                  "real one)")
        if json.loads(f.read_text(encoding="utf-8")).get("model") == STUB_MODEL:
            stub.append(str(run))
    if stub and not exp["family"].endswith(STUB_FAMILY_SUFFIX):
        raise ExperimentError(f"stub runs {stub} cannot write to the real family "
                              f"{exp['family']!r}: use {exp['family'] + STUB_FAMILY_SUFFIX!r}")


def register_hash() -> str:
    return hashlib.sha256(Path(decisions.REGISTER).read_bytes()).hexdigest()


def run_variant(book_name: str, variant: dict[str, Any]) -> pl.DataFrame:
    book = get_book(book_name)
    with decisions.overrides(variant.get("overrides") or {}):
        return book.run(rules_for(variant))


def _ledger(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def bps() -> dict[str, float]:
    return {"base_cost": float(decisions.get("evaluation.costs_bp")),
            "stress_cost": float(decisions.get("evaluation.costs_bp_stress"))}


def write_item(out: Path, exp: dict[str, Any], run_id: str, reg: str, book_name: str,
               v: dict[str, Any], df: pl.DataFrame) -> None:
    """One (book, variant): returns.parquet, then manifest.json (written last: a folder with a
    manifest is complete)."""
    d = out / book_name / v["name"]
    d.mkdir(parents=True, exist_ok=True)
    df.write_parquet(d / "returns.parquet")
    (d / "manifest.json").write_text(json.dumps({
        "experiment": exp["name"], "family": exp["family"], "run_id": run_id,
        "register_hash": reg, "book": book_name, "variant": v,
        "rules": rules_for(v).model_dump(), "created": datetime.now().isoformat(
            timespec="seconds")}, indent=1, default=str))


def item_done(out: Path, book_name: str, vname: str, reg: str) -> bool:
    m = out / book_name / vname / "manifest.json"
    return m.is_file() and json.loads(m.read_text(encoding="utf-8"))["register_hash"] == reg


def finalize(path: Path, exp: dict[str, Any], out: Path, runs: Path, run_id: str, reg: str,
             results: dict[tuple[str, str], pl.DataFrame], blocked: dict[str, str]
             ) -> pl.DataFrame:
    """Ledger (every variant ever run counts as a trial) and the comparison table. Resumable:
    the ledger append is recorded in <out>/ledger_appended, so a restart never appends twice."""
    check_family(exp)
    costs = bps()
    ledger_path = runs / "ledger.jsonl"
    marker = out / "ledger_appended"
    if not marker.is_file():
        new_trials = []
        for (book_name, vname), df in results.items():
            book = get_book(book_name)
            for wname, (a, b) in book.windows().items():
                w = df.filter((pl.col("date") >= a) & (pl.col("date") <= b))
                st = series_stats(w["ret"].to_numpy(), w["turnover"].to_numpy(),
                                  book.periods_per_year, costs["base_cost"])
                new_trials.append({"family": exp["family"], "book": book_name, "window": wname,
                                   "experiment": exp["name"], "run_id": run_id,
                                   "variant": vname, "sr_period": st.get("sr_period")})
        with ledger_path.open("a", encoding="utf-8") as fh:
            for t in new_trials:
                fh.write(json.dumps(t) + "\n")
        marker.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    ledger = _ledger(ledger_path)
    rows = []
    for (book_name, vname), df in results.items():
        book = get_book(book_name)
        for wname, (a, b) in book.windows().items():
            w = df.filter((pl.col("date") >= a) & (pl.col("date") <= b))
            trials = [t["sr_period"] for t in ledger if t["family"] == exp["family"]
                      and t["book"] == book_name and t["window"] == wname
                      and t["sr_period"] is not None]
            for cost_name, bp in costs.items():
                st = series_stats(w["ret"].to_numpy(), w["turnover"].to_numpy(),
                                  book.periods_per_year, bp)
                dsr = deflated_sharpe(st.get("sr_period"), st["periods"], st.get("skew", 0),
                                      st.get("kurt", 3), trials) if st["periods"] > 2 else None
                rows.append({"book": book_name, "variant": vname, "window": wname,
                             "cost": cost_name, "cost_bp": bp,
                             **{k: st.get(k) for k in ("periods", "ann_return", "ann_vol",
                                                       "sharpe", "max_drawdown",
                                                       "turnover_per_year", "trades")},
                             "deflated_sharpe": dsr, "trials": len(trials)})
    rows += [{"book": b, "variant": "blocked", "window": why} for b, why in blocked.items()]
    table = pl.DataFrame(rows, infer_schema_length=None)
    table.write_csv(out / "comparison.csv")
    variants = [{"name": "base"}, *exp["variants"]]
    (out / "manifest.json").write_text(json.dumps({
        "experiment": exp["name"], "family": exp["family"], "run_id": run_id,
        "register_hash": reg, "books": exp["books"], "variants": variants,
        "source": str(path)}, indent=1, default=str))
    return table


def run(path: Path, runs: Path = RUNS, run_id: str | None = None) -> pl.DataFrame:
    """Serial run in one call (tc.experiments.resumable runs the same items in parallel and
    resumes)."""
    exp = load(path)
    check_family(exp)  # before anything runs
    run_id = run_id or datetime.now().strftime("%Y%m%d-%H%M%S")
    out = runs / exp["name"] / run_id
    out.mkdir(parents=True, exist_ok=False)  # never overwrite a run
    reg = register_hash()
    variants = [{"name": "base"}, *exp["variants"]]
    results: dict[tuple[str, str], pl.DataFrame] = {}
    blocked = {}
    for book_name in exp["books"]:
        book = get_book(book_name)
        try:
            book.windows()
            if hasattr(book, "panel"):
                book.panel()
        except BookDataMissingError as exc:  # blocked: listed in the comparison, not run
            blocked[book_name] = str(exc)
            continue
        for v in variants:
            df = run_variant(book_name, v)
            results[(book_name, v["name"])] = df
            write_item(out, exp, run_id, reg, book_name, v, df)
    return finalize(path, exp, out, runs, run_id, reg, results, blocked)
