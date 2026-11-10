"""Investigator variant: the LLM digests the release, lists what is missing, calls tools, scores.

    uv run --env-file .env python scripts/run_investigator.py --year 2024 --first 5 --cost-cap 1.25

--cost-cap is required: the run stops once fresh LLM spend reaches it (checked after each
event, so it can overshoot by one event). Disk-cache hits are free. Unmasked only. Writes
reports/investigator_<year>_runs.jsonl as it goes and reports/investigator_<year>.md, which
compares with the plain agent's scores from reports/agentic_arm_<year>_unmasked_runs.jsonl.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import httpx
import polars as pl

from tc.agents.agentic_analyst import AgentEvent
from tc.agents.agentic_arm import year_sample
from tc.agents.analyst import build_document, retrieve_releases
from tc.agents.investigator import TOOL_LIMITS, InvestigatorRun, run_investigator
from tc.audit.stats import hit_rate, information_coefficient
from tc.config import startup
from tc.control.gates import CostMeter, GateError
from tc.control.pipeline import _charge, _filings, load_events
from tc.control.steps import build_backend
from tc.tools.data_tools import data_registry
from tc.tools.fundamentals_tool import register_fundamentals

RET = "ret_reaction"


def agent_scores(path: Path) -> dict[str, float | None]:
    """The plain agent's unmasked scores by accession, if that run exists."""
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["variant"] == "unmasked":
            out[row["accession"]] = (row["output"] or {}).get("score")
    return out


def _show(v: float | None, pct: bool = False) -> str:
    return "n/a" if v is None else (f"{v:.1%}" if pct else f"{v:.3f}")


def render(runs: list[tuple[str, dict, InvestigatorRun]], spent: float, stopped: str | None,
           baseline: dict[str, float | None], year: int) -> str:
    n = len(runs)
    scored = [r for _, _, r in runs if r.output is not None]
    tools = Counter(c.tool for _, _, r in runs for c in r.tool_calls)
    statuses = Counter(s for _, _, r in runs for s in (r.question_status or []))
    failures = Counter(r.failure for _, _, r in runs if r.failure)
    df = pl.DataFrame(
        [{"accession": a, RET: e[RET], "investigator": r.output.score if r.output else None,
          "agent": baseline.get(a)} for a, e, r in runs],
        schema={"accession": pl.String, RET: pl.Float64, "investigator": pl.Float64,
                "agent": pl.Float64},
    )
    paired = df.drop_nulls(["investigator", "agent"])
    lines = [
        f"# Investigator variant, {year} (digest, open questions, tool calls, score)", "",
        f"Events run: {n}. Scored: {len(scored)}. Failures: {dict(failures) or 'none'}."
        + (f" Stopped early: {stopped}." if stopped else ""),
        f"Fresh LLM spend: ${spent:.2f} (${spent / max(n, 1):.3f} per event).",
        f"Tool calls per event: {sum(len(r.tool_calls) for _, _, r in runs) / max(n, 1):.1f} "
        f"(plain agent in the 2024 run: 1.3). By tool: {dict(tools)}.",
        "Open questions per event: "
        f"{sum(len(r.digest.open_questions) for _, _, r in runs if r.digest) / max(n, 1):.1f}. "
        f"End status: {dict(statuses)}. Replies sent back for correction: "
        f"{sum(r.corrections for _, _, r in runs)}.", "",
        "Small sample: the IC figures below are for plumbing, not evidence.", "",
        "| Score | Events | IC | Hit rate |", "|---|---|---|---|",
    ]
    for col, label, frame in (("investigator", "Investigator", df),
                              ("agent", "Plain agent, same events", df),
                              ("investigator", "Investigator, paired", paired),
                              ("agent", "Plain agent, paired", paired)):
        lines.append(f"| {label} | {frame[col].drop_nulls().len()} "
                     f"| {_show(information_coefficient(frame, col, RET))} "
                     f"| {_show(hit_rate(frame, col, RET), True)} |")
    lines += ["", "## Per event", "",
              "| Event | Open questions | Tools called (question) | Status | Score | Agent | "
              "Reaction |", "|---|---|---|---|---|---|---|"]
    for a, e, r in runs:
        qs = "<br>".join(f"{i}. {q}" for i, q in enumerate(r.digest.open_questions)) \
            if r.digest else "no digest"
        calls = ", ".join(f"{c.tool}({q})" + ("" if c.status == "ok" else f" [{c.status}]")
                          for c, q in zip(r.tool_calls, r.call_questions, strict=True))
        lines.append(
            f"| {e['symbol']} {e['decision_ts']:%Y-%m-%d} | {qs} | {calls or 'none'} "
            f"| {', '.join(r.question_status or []) or r.failure} "
            f"| {_show(r.output.score if r.output else None)} | {_show(baseline.get(a))} "
            f"| {_show(e[RET], True)} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--first", type=int, required=True, help="Events to run; 0 for all.")
    p.add_argument("--cost-cap", type=float, required=True, help="Stop at this fresh spend, USD.")
    args = p.parse_args()

    cfg, _ = startup(args.config)
    arm = cfg.agentic_analyst
    backend = build_backend(arm, cfg)
    c = cfg.control
    meter = CostMeter(args.cost_cap, c.input_usd_per_mtok, c.output_usd_per_mtok,
                      c.cache_write_multiplier, c.cache_read_multiplier)
    charged = [0, 0]
    filings = _filings(cfg)
    sample = year_sample(load_events(cfg), args.year)
    # Same order as run_agentic_arm.py --first, so small runs overlap the plain agent's pilot.
    sample = sample.sample(fraction=1.0, shuffle=True, seed=cfg.auditor.seed)
    if args.first:
        sample = sample.head(args.first)
    registry = register_fundamentals(data_registry(TOOL_LIMITS), cfg.financials)
    reports = cfg.paths.reports_dir
    reports.mkdir(parents=True, exist_ok=True)
    runs: list[tuple[str, dict, InvestigatorRun]] = []
    stopped = None
    with (reports / f"investigator_{args.year}_runs.jsonl").open("w", encoding="utf-8") as trail:
        for e in sample.to_dicts():
            releases = retrieve_releases(filings, e)
            if releases is None:
                continue
            doc = build_document(e, *releases, cfg.analyst.max_document_chars).text
            try:
                run = run_investigator(
                    AgentEvent(symbol=e["symbol"], decision_ts=e["decision_ts"], document=doc),
                    backend=backend, registry=registry, arm=arm, cfg=cfg.investigator,
                    holdout_year=cfg.holdout_year, data_dir=cfg.paths.data_dir,
                )
            except httpx.HTTPStatusError as exc:
                # e.g. out of API credit: stop, keep the trail, and still write the report.
                stopped = f"API error on {e['symbol']} {e['decision_ts']:%Y-%m-%d}: {exc}"
                break
            trail.write(json.dumps({"accession": e["accession"],
                                    **run.model_dump(mode="json")}) + "\n")
            trail.flush()
            runs.append((e["accession"], e, run))
            print(f"{e['symbol']} {e['decision_ts']:%Y-%m-%d}: calls {len(run.tool_calls)} "
                  f"score {run.output.score if run.output else run.failure}", flush=True)
            try:
                _charge(meter, backend, charged)
            except GateError as exc:
                stopped = str(exc)
                break
    baseline = agent_scores(reports / f"agentic_arm_{args.year}_unmasked_runs.jsonl")
    text = render(runs, meter.spent_usd, stopped, baseline, args.year)
    out = reports / f"investigator_{args.year}.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
