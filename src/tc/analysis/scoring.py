"""Score LLM role v2 runs (text_features): outcomes, signed IC per feature, model and post-cutoff
year, the TF-IDF control next to the change scores, incremental IC, the skipped-tail control IC,
invalid and cut-off rates, and the pass rule. Used by scripts/score_run.py and
scripts/score_control.py. 2025 is never read: outcomes and prices come through
tc.analysis.text_outcomes, which refuses sealed rows, and filings dated 2025 are not in the
tables.

A dry run (stub backend, model "stub") has no training cutoff: every year is scored, and keys
still at `confirm` are read with dry_run=True and listed in the output; a real run reads only
approved keys.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

import decisions
from tc.analysis.text_ic import (
    CONTROL_COLUMNS,
    baseline_table,
    control_features,
    incremental_ic_by_form,
    outcome_column,
    score_ic,
    skipped_tail_control_ic,
)
from tc.analysis.freeze_v2 import check as freeze_check
from tc.analysis.text_outcomes import forward_excess, load_prices

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / "data" / "v2_nodes"
V1_COL = "v1_composite_z"
STUB = "stub"


class MixedRunsError(SystemExit):
    """Runs with different register hashes or event sets were given without --allow-mixed."""


@dataclass
class Run:
    path: Path
    manifest: dict[str, Any]
    records: list[dict[str, Any]]
    summary: dict[str, Any]

    @property
    def model(self) -> str:
        return str(self.manifest["model"])


@dataclass
class Reader:
    """Register reads of one scoring pass; a dry run may read confirm keys (listed)."""

    dry_run: bool
    confirm_read: list[str] = field(default_factory=list)

    def get(self, key: str) -> Any:  # noqa: ANN401
        if self.dry_run and decisions.status(key) == "confirm":
            self.confirm_read.append(key)
        return decisions.get(key, dry_run=self.dry_run)


def load_run(path: Path) -> Run:
    """A run folder. A run still going or stopped early (no run_summary.json, or fewer events
    recorded than the manifest planned) is loaded as partial (evaluation.preliminary_snapshot):
    its summary is rebuilt from the records, a half-written last line is dropped, and
    summary['partial'] says how far it got."""
    lines = [x for x in (path / "node_records.jsonl").read_text(encoding="utf-8").split("\n")
             if x.strip()]
    recs = []
    for i, line in enumerate(lines):
        try:
            recs.append(json.loads(line))
        except json.JSONDecodeError:
            if i != len(lines) - 1:  # only the line being written may be cut
                raise
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    sp = path / "run_summary.json"
    summary = json.loads(sp.read_text(encoding="utf-8")) if sp.is_file() else \
        summary_from_records(recs, manifest)
    done = len({r.get("event_id") for r in recs if r.get("event_id") is not None})
    planned = int(manifest.get("events") or 0)
    summary["partial"] = ({"events_recorded": done, "events_planned": planned,
                           "has_run_summary": sp.is_file()} if done < planned else None)
    if summary["partial"] and sp.is_file():  # a crashed job still writes a summary
        summary = {**summary_from_records(recs, manifest), "partial": summary["partial"]}
    return Run(path=path, manifest=manifest, records=recs, summary=summary)


def summary_from_records(recs: list[dict[str, Any]], manifest: dict[str, Any]
                         ) -> dict[str, Any]:
    """run_summary.json's per-node counts, from the records (as scripts/run_v2_nodes.py)."""
    nodes: dict[str, dict[str, Any]] = {}
    for r in recs:
        if not r.get("ran"):
            continue
        n = nodes.setdefault(r["node"], {"ran": 0, "valid": 0, "invalid": 0, "valid_strict": 0,
                                         "finish_reason_length": 0, "output_tokens": 0,
                                         "invalid_reasons": {}})
        n["ran"] += 1
        n["valid" if r.get("valid") else "invalid"] += 1
        n["valid_strict"] += bool(r.get("valid_strict"))
        n["finish_reason_length"] += r.get("finish_reason") == "length"
        n["output_tokens"] += int(r.get("output_tokens") or 0)
        if not r.get("valid"):
            why = str(r.get("invalid_reason")).split(":")[0]
            n["invalid_reasons"][why] = n["invalid_reasons"].get(why, 0) + 1
    for n in nodes.values():
        k = n["ran"]
        n["invalid_rate"] = round(n["invalid"] / k, 4) if k else None
        n["valid_strict_rate"] = round(n["valid_strict"] / k, 4) if k else None
        n["finish_reason_length_rate"] = round(n["finish_reason_length"] / k, 4) if k else None
    return {"model": manifest.get("model"), "nodes": nodes, "rebuilt_from_records": True}


def check_compatible(runs: list[Run], allow_mixed: bool = False) -> dict[str, list[str]]:
    """Register hash and event-set hash must agree across runs, unless allow_mixed. Returns the
    distinct values seen."""
    seen = {k: sorted({str(r.manifest[k]) for r in runs})
            for k in ("register_hash", "event_set_hash")}
    bad = {k: v for k, v in seen.items() if len(v) > 1}
    if bad and not allow_mixed:
        raise MixedRunsError(f"runs differ in {sorted(bad)}: {bad}; pass --allow-mixed to score "
                             "them together anyway")
    return seen


def text_records(run: Run) -> list[dict[str, Any]]:
    return [r for r in run.records if r["node"] == "text_features"]


def outcomes_for(records: list[dict[str, Any]], prices: pl.DataFrame | None = None
                 ) -> pl.DataFrame:
    """Outcome rows (event_id, date, ticker, fwd_ret_<h>d, status) for every text_features
    record with an input (ran or skipped over the limit)."""
    rows = {r["event_id"]: {"event_id": r["event_id"], "ticker": r["ticker"],
                            "decision_ts": _ts(r["asof"])}
            for r in records if r.get("event_id")}
    ev = pl.DataFrame(list(rows.values()))
    return forward_excess(ev, load_prices() if prices is None else prices)


def _ts(s: str) -> Any:  # noqa: ANN401
    from datetime import datetime
    return datetime.fromisoformat(s)


def features(records: list[dict[str, Any]], outcomes: pl.DataFrame) -> pl.DataFrame:
    """Valid answers -> date (decision day, from the outcome), ticker, event_id, <fields>."""
    rows = [{"event_id": r["event_id"],
             **{k: v for k, v in r["answer"].items() if k != "evidence"}}
            for r in records if r.get("ran") and r.get("valid")]
    if not rows:
        return pl.DataFrame(schema={"date": pl.Date, "ticker": pl.Utf8, "event_id": pl.Utf8})
    f = pl.DataFrame(rows, infer_schema_length=None)
    return (f.join(outcomes.select("event_id", "date", "ticker"), on="event_id", how="inner")
            .select("date", "ticker", "event_id", *[c for c in f.columns if c != "event_id"]))


def post_cutoff_years(model: str, years: list[int], reader: Reader) -> list[int]:
    """Calendar years after the model's training cutoff year (models.training_cutoff); a stub
    has none: every year."""
    if model == STUB:
        return sorted(years)
    cut = str(reader.get("models.training_cutoff")[model])
    return sorted(y for y in years if y > int(cut[:4]))


# --- V1 factors ---------------------------------------------------------------------------


def v1_panel(path: Path = CACHE / "v1_composite.parquet") -> pl.DataFrame:
    """date (month-end), ticker, v1_composite_z: V1's composite score per month-end
    (tc.portfolio.legacy.enhanced.build_signals, 'base'). Built once and cached."""
    if path.is_file():
        return pl.read_parquet(path)
    from tc.portfolio.legacy.enhanced import Ctx, build_signals, load_data, load_enhanced_cfg
    ctx = Ctx(root=ROOT, cfg=load_enhanced_cfg(ROOT / "config" / "enhanced.yaml"))
    data = load_data(ctx)
    d64 = data.dates.astype("datetime64[D]")
    rows = []
    for sig in build_signals(ctx, data):
        d = d64[sig.t].astype(object)
        rows += [{"date": d, "ticker": n, V1_COL: float(z)}
                 for n, z in zip(data.names, sig.z["base"], strict=True)]
    df = pl.DataFrame(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.write_parquet(path)
    return df


def with_v1(df: pl.DataFrame, panel: pl.DataFrame) -> pl.DataFrame:
    """Adds v1_composite_z of the last month-end strictly before each row's date."""
    p = panel.sort("date").with_columns(pl.col("date").alias("_me"))
    return (df.sort("date")
            .join_asof(p.select("_me", "ticker", V1_COL).sort("_me"), left_on="date",
                       right_on="_me", by="ticker", strategy="backward",
                       allow_exact_matches=False)
            .drop("_me"))


# --- scoring ------------------------------------------------------------------------------


def _ic_years(feats: pl.DataFrame, outcomes: pl.DataFrame, years: list[int]) -> pl.DataFrame:
    out = []
    for y in years:
        f = feats.filter(pl.col("date").dt.year() == y)
        if f.height:
            out.append(score_ic(f.drop("event_id", strict=False), outcomes)
                       .with_columns(pl.lit(str(y)).alias("year")))
    return pl.concat(out, how="diagonal_relaxed") if out else pl.DataFrame()


def chance_pass(groups_per_year: list[int]) -> float:
    """evaluation.chance_pass_method: P(pass) without signal = product over years of
    P(t > 2 | months - 1 degrees of freedom) x 0.5 (incremental IC > 0)."""
    from scipy.stats import t as student_t
    p = 0.5
    for n in groups_per_year:
        p *= float(student_t.sf(2.0, n - 1)) if n > 1 else 0.0
    return p


def pass_status(ic_years: pl.DataFrame, incr: pl.DataFrame) -> pl.DataFrame:
    """evaluation.text_features_pass_rule per feature (evaluation.pass_rule_unit): every year
    with an IC has mean > 0 and t > 2, and the pooled incremental IC is > 0. p_chance: the
    probability of passing without signal (chance_pass)."""
    rows = []
    for f in sorted(set(ic_years["feature"])) if ic_years.height else []:
        y = ic_years.filter((pl.col("feature") == f) & (pl.col("groups") > 0))
        inc = incr.filter(pl.col("feature") == f)
        inc_ic = float(inc["mean_ic"][0]) if inc.height else float("nan")
        if not y.height:
            rows.append({"feature": f, "years": 0, "status": "not evaluable"})
            continue
        years_ok = bool(((y["mean_ic"] > 0) & (y["t_stat"] > 2)).all())
        inc_ok = not math.isnan(inc_ic) and inc_ic > 0
        rows.append({"feature": f, "years": y.height, "years_pass": years_ok,
                     "incremental_ic": inc_ic, "incremental_pass": inc_ok,
                     "status": "pass" if years_ok and inc_ok else "fail",
                     "p_chance": chance_pass([int(n) for n in y["groups"]])})
    return pl.DataFrame(rows)


def rates(run: Run) -> list[dict[str, Any]]:
    return [{"model": run.model, "node": node, "ran": n["ran"], "invalid": n["invalid"],
             "invalid_rate": n["invalid_rate"], "valid_strict": n.get("valid_strict"),
             "valid_strict_rate": n.get("valid_strict_rate"), "cut_off": n["finish_reason_length"],
             "cut_off_rate": n["finish_reason_length_rate"]}
            for node, n in sorted(run.summary["nodes"].items())]


def funnel(run: Run, outcomes: pl.DataFrame, table: pl.DataFrame | None = None
           ) -> dict[str, Any]:
    """filings -> in scope -> events -> input -> over limit -> run -> valid -> outcome status
    -> scored, for text_features."""
    recs = text_records(run)
    skips: dict[str, int] = {}
    for r in recs:
        if not r["ran"]:
            skips[r["skip_reason"]] = skips.get(r["skip_reason"], 0) + 1
    ran = [r for r in recs if r["ran"]]
    valid = {r["event_id"] for r in ran if r["valid"]}
    st = outcomes.filter(pl.col("event_id").is_in(list(valid))).group_by("status").len()
    status = dict(zip(st["status"], st["len"], strict=True))
    out: dict[str, Any] = {}
    if table is not None:
        out["filings_in_table"] = table.height
        out["in_scope"] = int(table["in_scope"].sum())
    out.update({"events": len(recs),
                "no_input": {k: v for k, v in skips.items() if k != "over_limit"},
                "over_limit": skips.get("over_limit", 0), "ran": len(ran),
                "valid": len(valid), "invalid": len(ran) - len(valid),
                "outcome_status_of_valid": status, "scored": status.get("ok", 0)})
    return out


def filing_forms() -> pl.DataFrame:
    """accession -> form (10-K, 10-Q) from the text_features filing table."""
    return pl.read_parquet(ROOT / "data" / "parquet" / "text_features" /
                           "periodic_filings.parquet", columns=["accession", "form"])


def verdict(models: dict[str, Any], primary: list[str]) -> dict[str, Any]:
    """The verdict comes from models.primary (Nile 2026-12-08); the other models are robustness
    checks. Per set: tests, tests passed, passes expected by chance (sum of p_chance)."""
    out = {}
    for name, members in (("primary", [m for m in models if m in primary]),
                          ("robustness", [m for m in models if m not in primary])):
        tests = [(m, r) for m in members for r in models[m]["pass"].to_dicts()
                 if r.get("status") in ("pass", "fail")]
        out[name] = {"models": members, "tests": len(tests),
                     "passed": sum(r["status"] == "pass" for _, r in tests),
                     "expected_by_chance": round(sum(r["p_chance"] for _, r in tests), 4),
                     "passing": [f"{m}: {r['feature']}" for m, r in tests
                                 if r["status"] == "pass"]}
    missing = [m for m in primary if m not in models]  # evaluation.partial_model_reporting
    out["status"] = ("verdict from " + ", ".join(primary) if not missing else
                     "no verdict, primaries pending (missing: " + ", ".join(missing) + ")")
    return out


def score_runs(runs: list[Run], *, control: pl.DataFrame, runs_flag: pl.DataFrame | None,
               prices: pl.DataFrame | None = None, panel: pl.DataFrame | None = None,
               allow_mixed: bool = False) -> dict[str, Any]:
    """Everything the report needs, per model. control: the TF-IDF similarity table
    (accession, sim_change_*). runs_flag: event_id, runs (token limit), or None."""
    dry = all(r.model == STUB for r in runs)
    if not dry and any(r.model == STUB for r in runs):
        raise ValueError("stub and real runs cannot be scored together")
    freeze = None if dry else freeze_check()  # evaluation.v2_freeze: refuses on any change
    reader = Reader(dry_run=dry)
    reader.get("evaluation.text_features_pass_rule")
    unit = reader.get("evaluation.pass_rule_unit")
    reader.get("evaluation.chance_pass_method")
    controls = {k: list(v) for k, v in reader.get("evaluation.incremental_ic_controls").items()}
    primary = list(decisions.get(f"models.{unit['verdict_models']}"))
    forms = filing_forms()
    seen = check_compatible(runs, allow_mixed)
    y = outcome_column()
    out: dict[str, Any] = {"hashes": seen, "dry_run": dry, "freeze_sha256": freeze, "models": {}}
    all_out = []
    for run in runs:
        recs = text_records(run)
        oc = outcomes_for(recs, prices)
        all_out.append(oc)
        feats = features(recs, oc)
        years = sorted(set(feats["date"].dt.year().to_list())) if feats.height else []
        post = post_cutoff_years(run.model, years, reader)
        ic = _ic_years(feats, oc, post)
        ctl = control_features(control.filter(pl.col("accession").is_in(
            feats["event_id"].to_list() if feats.height else [])), oc)
        ctl_ic = _ic_years(ctl.with_columns(pl.lit(None).alias("event_id")), oc, post)
        base = []
        for yr in sorted(set(ic["year"])) if ic.height else []:
            rows = pl.concat([ic.filter(pl.col("year") == yr),
                              ctl_ic.filter(pl.col("year") == yr)],
                             how="diagonal_relaxed")
            try:
                base.append(baseline_table(rows).with_columns(pl.lit(yr).alias("year")))
            except KeyError:
                continue
        df = (feats.filter(pl.col("date").dt.year().is_in(post))
              .join(oc.select("event_id", y), on="event_id")
              .join(control.select("accession", *CONTROL_COLUMNS),
                    left_on="event_id", right_on="accession", how="left")
              .join(forms, left_on="event_id", right_on="accession", how="left"))
        if any(V1_COL in c for c in controls.values()):
            df = with_v1(df, v1_panel() if panel is None else panel)
        fcols = [c for c in feats.columns if c not in ("date", "ticker", "event_id")]
        incr = pl.DataFrame([incremental_ic_by_form(df.with_columns(
            pl.col(f).cast(pl.Float64)), f, controls, y) for f in fcols]) if df.height else \
            pl.DataFrame()
        in_post = pl.col("date").dt.year().is_in(post)
        pooled = (pl.concat([score_ic(feats.filter(in_post).drop("event_id"), oc),
                             score_ic(ctl.filter(in_post), oc)], how="diagonal_relaxed")
                  if post and feats.height else pl.DataFrame())
        out["models"][run.model] = {
            "run": str(run.path), "label": run.manifest.get("label"),
            "manifest": run.manifest, "ic_pooled": pooled,
            "post_cutoff_years": post, "ic_by_year": ic, "control_ic_by_year": ctl_ic,
            "baseline": pl.concat(base) if base else pl.DataFrame(),
            "incremental": incr, "pass": pass_status(ic, incr), "rates": rates(run),
            "funnel": funnel(run, oc), "partial": run.summary.get("partial"),
        }
    if runs_flag is not None and all_out:
        oc_all = pl.concat(all_out).unique("event_id")
        out["skipped_tail"] = skipped_tail_control_ic(control, oc_all, runs_flag)
    out["verdict"] = verdict(out["models"], primary)
    part = {m: v["partial"] for m, v in out["models"].items() if v.get("partial")}
    if part:  # evaluation.preliminary_snapshot: never a verdict
        if not dry:
            reader.get("evaluation.preliminary_snapshot")
        out["verdict"]["status"] = ("no verdict, preliminary snapshot of partial runs ("
                                    + "; ".join(f"{m}: {p['events_recorded']} of "
                                                f"{p['events_planned']} events"
                                                for m, p in part.items()) + "); "
                                    + out["verdict"]["status"])
    out["confirm_keys_read"] = sorted(set(reader.confirm_read))
    out["controls"] = controls
    return out


def write_scores(res: dict[str, Any], out: Path) -> None:
    """CSV per table and scores.json (scalars) in `out`."""
    out.mkdir(parents=True, exist_ok=True)
    js: dict[str, Any] = {k: res.get(k) for k in ("hashes", "dry_run", "freeze_sha256",
                                                  "confirm_keys_read", "verdict", "controls")}
    js["models"] = {}
    for model, m in res["models"].items():
        tag = model.replace("/", "_")
        for k in ("ic_pooled", "ic_by_year", "control_ic_by_year", "baseline", "incremental",
                  "pass"):
            if isinstance(m[k], pl.DataFrame) and m[k].height:
                m[k].write_csv(out / f"{tag}_{k}.csv")
        js["models"][model] = {k: m.get(k) for k in ("run", "label", "post_cutoff_years",
                                                     "rates", "funnel", "manifest", "partial")}
        js["models"][model]["pass"] = m["pass"].to_dicts() if m["pass"].height else []
    if isinstance(res.get("skipped_tail"), pl.DataFrame):
        res["skipped_tail"].write_csv(out / "skipped_tail_control_ic.csv")
    (out / "scores.json").write_text(json.dumps(js, indent=1, default=_json), encoding="utf-8")


def _json(o: Any) -> Any:  # noqa: ANN401
    if isinstance(o, float | np.floating) and math.isnan(o):
        return None
    if isinstance(o, np.generic):
        return o.item()
    return str(o)


def control_table(path: Path = CACHE / "control_similarity.parquet") -> pl.DataFrame:
    """The frozen TF-IDF control for every in-scope paired filing (accession, date, ticker,
    sim_change_*), computed once with the frozen weights and cached."""
    if path.is_file():
        return pl.read_parquet(path)
    from tc.analysis.text_similarity import load_control, similarity_table
    tables = ROOT / "data" / "parquet" / "text_features"
    df = similarity_table(pl.read_parquet(tables / "periodic_filings.parquet"),
                          load_control(tables / "control"))
    path.parent.mkdir(parents=True, exist_ok=True)
    df.write_parquet(path)
    return df


def run_flags(counts_path: Path, node: str = "text_features") -> pl.DataFrame:
    """event_id, runs: under the approved token limit (highest count over the served models)."""
    from tc.agents.token_counts import read_counts, with_run_flag
    f = with_run_flag(read_counts(counts_path).filter(pl.col("node") == node))
    return f.select("event_id", "runs", "max_tokens", "max_model")
