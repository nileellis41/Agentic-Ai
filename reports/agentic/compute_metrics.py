"""Compute every number used in the Agentic AI report, deck and script.

Reads only existing logs and the event table. Makes no API calls. Never reads 2025 (holdout)
returns: the event table is filtered to non-holdout rows before any return column is selected.

Run from the repo root:
    uv run python reports/agentic/compute_metrics.py
Outputs go to reports/agentic/outputs/*.csv.
"""

from __future__ import annotations

import csv
import json
import random
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import mean

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports" / "agentic" / "outputs"
PILOT_RUNS = ROOT / "reports" / "agentic_arm_2024_runs.jsonl"
LIVE_SCORES = ROOT / "reports" / "live" / "scores.jsonl"
LIVE_RUNS = ROOT / "reports" / "live" / "runs.jsonl"
EVENTS = ROOT / "data" / "parquet" / "events"
LIVE_CONSENSUS = ROOT / "config" / "live_consensus_2026-11-04.csv"
DATA_CHECKS = ROOT / "reports" / "data_checks.md"

# Published by Anthropic, read 2026-11-04 from the model page below. Not measured by us.
MODEL_SOURCE = "https://platform.claude.com/docs/en/models/sonnet-4-6/overview"
RELIABLE_CUTOFF = "2025-08-01"  # "Aug 2025", first day of the month used for the split
TRAINING_CUTOFF = "2026-01-01"  # "Jan 2026"
PRICE_IN, PRICE_OUT = 3.0, 15.0  # USD per million tokens, config/config.yaml control.*
BOOT_SEED, BOOT_N = 20261030, 2000  # config/config.yaml auditor.seed, auditor.bootstrap_resamples
PILOT_YEAR = 2024


def write(name: str, rows: list[dict]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / name).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def cost(tok_in: int, tok_out: int) -> float:
    return tok_in * PRICE_IN / 1e6 + tok_out * PRICE_OUT / 1e6


# ---------- statistics on small samples, stdlib only ----------


def auc(scores: list[float], labels: list[int]) -> float | None:
    """Mann-Whitney AUC; ties count one half. None when only one class is present."""
    pos = [s for s, y in zip(scores, labels, strict=True) if y == 1]
    neg = [s for s, y in zip(scores, labels, strict=True) if y == 0]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def balanced_accuracy(pred: list[int], labels: list[int]) -> float | None:
    recalls = []
    for cls in (0, 1):
        idx = [i for i, y in enumerate(labels) if y == cls]
        if not idx:
            return None
        recalls.append(sum(pred[i] == cls for i in idx) / len(idx))
    return mean(recalls)


def spearman(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3:
        return None
    df = pl.DataFrame({"x": x, "y": y})
    return df.select(pl.corr("x", "y", method="spearman")).item()


def boot_ci(stat, n: int) -> tuple[float | None, float | None, int]:
    """Percentile 95% CI over event resamples. Returns (lo, hi, draws skipped as undefined)."""
    rng = random.Random(BOOT_SEED)
    vals, skipped = [], 0
    for _ in range(BOOT_N):
        idx = [rng.randrange(n) for _ in range(n)]
        v = stat(idx)
        if v is None:
            skipped += 1
        else:
            vals.append(v)
    if not vals:
        return None, None, skipped
    vals.sort()
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1], skipped


def r4(v: float | None) -> str:
    return "" if v is None else f"{v:.4f}"


# ---------- inputs ----------


def events_non_holdout() -> pl.DataFrame:
    df = pl.read_parquet(EVENTS / "**" / "*.parquet")
    return df.filter(~pl.col("holdout"))  # filter first: holdout returns are never selected


def main() -> None:
    all_events = pl.read_parquet(EVENTS / "**" / "*.parquet").select(
        "symbol", "decision_ts", "holdout", "exclude_reason"
    )  # no return columns: used only for counts by date
    ev = events_non_holdout()
    ret = {
        r["accession"]: r for r in ev.select("accession", "ret_reaction", "ret_tradable").to_dicts()
    }
    runs = jsonl(PILOT_RUNS)

    # ---- model facts ----
    write(
        "model_facts.csv",
        [
            {
                "item": "model",
                "value": "claude-sonnet-4-6",
                "source": "config/config.yaml agentic_analyst.model",
            },
            {
                "item": "model_revision",
                "value": "alias-api-2023-06-01",
                "source": "config/config.yaml",
            },
            {"item": "api_version", "value": "2023-06-01", "source": "config/config.yaml"},
            {"item": "temperature", "value": "0", "source": "src/tc/llm/backend.py (hard-coded)"},
            {"item": "reliable_knowledge_cutoff", "value": "Aug 2025", "source": MODEL_SOURCE},
            {"item": "training_data_cutoff", "value": "Jan 2026", "source": MODEL_SOURCE},
            {"item": "context_window", "value": "1M tokens", "source": MODEL_SOURCE},
            {"item": "max_output_tokens_model", "value": "128K tokens", "source": MODEL_SOURCE},
            {
                "item": "max_output_tokens_pilot",
                "value": "1024",
                "source": "config/config.yaml comment (raised 2026-11-04)",
            },
            {
                "item": "max_output_tokens_live",
                "value": "2048",
                "source": "config/config.yaml agentic_analyst.max_output_tokens",
            },
            {"item": "max_tool_calls", "value": "5", "source": "config/config.yaml"},
            {"item": "max_steps", "value": "7", "source": "config/config.yaml"},
            {
                "item": "price_input_usd_per_mtok",
                "value": "3.0",
                "source": "config/config.yaml control",
            },
            {
                "item": "price_output_usd_per_mtok",
                "value": "15.0",
                "source": "config/config.yaml control",
            },
            {"item": "cost_cap_usd", "value": "100", "source": "config/config.yaml control"},
        ],
    )

    # ---- event counts relative to the published cutoff ----
    reliable = datetime.fromisoformat(RELIABLE_CUTOFF)
    training = datetime.fromisoformat(TRAINING_CUTOFF)
    counts = (
        all_events.with_columns(pl.col("decision_ts").dt.year().alias("year"))
        .group_by("year", "holdout")
        .len()
        .sort("year")
    )
    rows = [
        {"year": r["year"], "holdout_sealed": r["holdout"], "events": r["len"]}
        for r in counts.to_dicts()
    ]
    write("events_by_year.csv", rows)
    pre = all_events.filter(pl.col("decision_ts") < reliable)
    gray = all_events.filter(
        (pl.col("decision_ts") >= reliable) & (pl.col("decision_ts") < training)
    )
    post = all_events.filter(pl.col("decision_ts") >= training)
    live_all = jsonl(LIVE_SCORES)
    live = [r for r in live_all if r.get("kind") == "score"]
    write(
        "cutoff_split.csv",
        [
            {
                "period": "pre-cutoff, open (2015-2024)",
                "rule": f"decision_ts < {RELIABLE_CUTOFF}, not holdout",
                "events": pre.filter(~pl.col("holdout")).height,
                "scored": 0,
                "note": f"{pre.filter(~pl.col('holdout'))['symbol'].n_unique()} names; "
                "scored only in the 2024 pilot below",
            },
            {
                "period": "pre-cutoff, 2024 pilot",
                "rule": "10 of the 48 usable 2024 events",
                "events": 48,
                "scored": 10,
                "note": "reports/agentic_arm_2024.md",
            },
            {
                "period": "pre-cutoff, sealed 2025",
                "rule": f"2025 and decision_ts < {RELIABLE_CUTOFF}",
                "events": pre.filter(pl.col("holdout")).height,
                "scored": 0,
                "note": "holdout, returns not read",
            },
            {
                "period": "gray zone, sealed 2025",
                "rule": f"{RELIABLE_CUTOFF} <= decision_ts < {TRAINING_CUTOFF}",
                "events": gray.height,
                "scored": 0,
                "note": "after reliable cutoff, before training-data cutoff",
            },
            {
                "period": "post-cutoff, historical",
                "rule": f"decision_ts >= {TRAINING_CUTOFF}",
                "events": post.height,
                "scored": 0,
                "note": "event table ends 2025-12-31",
            },
            {
                "period": "live (Nov 4 - Dec 11, 2026)",
                "rule": "scored before the decision-time open",
                "events": len(live_all),
                "scored": len(live),
                "note": "returns not settled yet",
            },
        ],
    )

    # ---- pilot per-event table ----
    by = {}
    for r in runs:
        by.setdefault(r["accession"], {})[r["variant"]] = r
    per_event = []
    for acc, v in by.items():
        u, m = v["unmasked"], v["masked"]
        e = ret[acc]  # 2024 events only; KeyError would mean a holdout row, which must not happen
        per_event.append(
            {
                "symbol": u["symbol"],
                "decision_ts": u["decision_ts"],
                "accession": acc,
                "score_unmasked": (u["output"] or {}).get("score"),
                "conf_unmasked": (u["output"] or {}).get("confidence"),
                "failure_unmasked": u["failure"] or "",
                "score_masked": (m["output"] or {}).get("score"),
                "failure_masked": m["failure"] or "",
                "ret_reaction": e["ret_reaction"],
                "ret_tradable": e["ret_tradable"],
                "up": int(e["ret_reaction"] > 0),
            }
        )
    per_event.sort(key=lambda r: r["decision_ts"])
    write("pilot_events.csv", per_event)

    # ---- directional skill, 2024 pilot ----
    # Base rate of up moves in earlier years (2015-2023): an ex-ante majority class.
    prior = ev.filter(pl.col("decision_ts").dt.year() < PILOT_YEAR).drop_nulls("ret_reaction")
    prior_up = prior.select((pl.col("ret_reaction") > 0).mean()).item()
    skill_rows = []
    for variant, col in (("unmasked", "score_unmasked"), ("masked", "score_masked")):
        rows_v = [r for r in per_event if r[col] is not None]
        s = [r[col] for r in rows_v]
        y = [r["up"] for r in rows_v]
        rr = [r["ret_reaction"] for r in rows_v]
        pred = [int(x > 0) for x in s]
        p_up = [(x + 1) / 2 for x in s]
        n = len(rows_v)
        acc = mean(int(a == b) for a, b in zip(pred, y, strict=True))
        a = auc(s, y)
        lo, hi, skipped = boot_ci(
            lambda idx, s=s, y=y: auc([s[i] for i in idx], [y[i] for i in idx]), n
        )
        brier = mean((p - t) ** 2 for p, t in zip(p_up, y, strict=True))
        share_up = mean(y)
        majority_hindsight = max(share_up, 1 - share_up)
        exante_pred = 1 if prior_up >= 0.5 else 0
        majority_exante = mean(int(t == exante_pred) for t in y)
        nz = [(x, t) for x, t in zip(s, rr, strict=True) if x != 0 and t != 0]
        skill_rows.append(
            {
                "variant": variant,
                "n_events": n,
                "share_up": r4(share_up),
                "accuracy": r4(acc),
                "balanced_accuracy": r4(balanced_accuracy(pred, y)),
                "auc": r4(a),
                "auc_ci_lo": r4(lo),
                "auc_ci_hi": r4(hi),
                "auc_boot_undefined": skipped,
                "brier": r4(brier),
                "brier_constant_0p5": "0.2500",
                "majority_hindsight_acc": r4(majority_hindsight),
                "majority_exante_acc": r4(majority_exante),
                "exante_up_rate_2015_2023": r4(prior_up),
                "ic_spearman": r4(spearman(s, rr)),
                "hit_rate": r4(mean(int((x > 0) == (t > 0)) for x, t in nz)),
                "target": "sign(ret_reaction)",
                "p_up": "(score+1)/2",
            }
        )
    write("skill_2024_pilot.csv", skill_rows)

    # ---- masking ablation on paired events ----
    paired = [
        r for r in per_event if r["score_unmasked"] is not None and r["score_masked"] is not None
    ]
    su = [r["score_unmasked"] for r in paired]
    sm = [r["score_masked"] for r in paired]
    rr = [r["ret_reaction"] for r in paired]
    ic_u, ic_m = spearman(su, rr), spearman(sm, rr)

    def gap(idx: list[int]) -> float | None:
        a = spearman([su[i] for i in idx], [rr[i] for i in idx])
        b = spearman([sm[i] for i in idx], [rr[i] for i in idx])
        return None if a is None or b is None or a != a or b != b else a - b

    lo, hi, skipped = boot_ci(gap, len(paired))

    def hit(s: list[float]) -> float:
        nz = [(x, t) for x, t in zip(s, rr, strict=True) if x != 0 and t != 0]
        return mean(int((x > 0) == (t > 0)) for x, t in nz)

    write(
        "masking_ablation.csv",
        [
            {
                "n_paired_events": len(paired),
                "ic_unmasked": r4(ic_u),
                "ic_masked": r4(ic_m),
                "ic_gap": r4(ic_u - ic_m),
                "ic_gap_ci_lo": r4(lo),
                "ic_gap_ci_hi": r4(hi),
                "ic_gap_boot_undefined": skipped,
                "hit_unmasked": r4(hit(su)),
                "hit_masked": r4(hit(sm)),
                "mean_abs_score_shift": r4(mean(abs(a - b) for a, b in zip(su, sm, strict=True))),
                "direction_changes": sum((a > 0) != (b > 0) for a, b in zip(su, sm, strict=True)),
                "note": "one year, all pre-cutoff: gap mixes memorization with masked information",
            }
        ],
    )

    # ---- stability at temperature 0 ----
    devs, flips, failed, n_ev = [], 0, 0, 0
    for v in by.values():
        reps = [v[f"stability_{i}"] for i in range(3)]
        n_ev += 1
        sc = [r["output"]["score"] for r in reps if r["output"]]
        failed += 3 - len(sc)
        if len(sc) >= 2:
            c = mean(sc)
            devs.append(mean(abs(x - c) for x in sc))
            flips += len({x > 0 for x in sc}) > 1
    identical = sum(
        len({json.dumps(v[f"stability_{i}"]["output"], sort_keys=True) for i in range(3)}) == 1
        for v in by.values()
    )
    write(
        "stability.csv",
        [
            {
                "events": n_ev,
                "repeats_per_event": 3,
                "temperature": 0,
                "mean_abs_deviation": r4(mean(devs)),
                "direction_flip_rate": r4(flips / n_ev),
                "failed_repeats": failed,
                "events_identical_output_all_3": identical,
                "cross_temperature": "not run (temperature fixed at 0, CLAUDE.md rule 4)",
            }
        ],
    )

    # ---- operations ----
    ops = []
    for group, rs in (
        (
            "pilot_main (unmasked+masked)",
            [r for r in runs if r["variant"] in ("unmasked", "masked")],
        ),
        ("pilot_stability", [r for r in runs if r["variant"].startswith("stability")]),
        ("pilot_all", runs),
    ):
        fails = Counter(r["failure"] for r in rs if r["failure"])
        calls = [c for r in rs for c in r["tool_calls"]]
        status = Counter(c["status"] for c in calls)
        ti, to = sum(r["input_tokens"] for r in rs), sum(r["output_tokens"] for r in rs)
        ops.append(
            {
                "group": group,
                "runs": len(rs),
                "llm_steps": sum(r["steps"] for r in rs),
                "schema_failures": fails.get("schema", 0),
                "truncated": fails.get("truncated", 0),
                "other_failures": sum(
                    v for k, v in fails.items() if k not in ("schema", "truncated")
                ),
                "failure_rate": r4(sum(fails.values()) / len(rs)),
                "schema_failure_rate": r4(fails.get("schema", 0) / len(rs)),
                "tool_calls": len(calls),
                "tool_calls_per_run": r4(len(calls) / len(rs)),
                "tool_status": json.dumps(dict(status)),
                "point_in_time_refusals": status.get("refused_point_in_time", 0),
                "runs_with_leak_attempt": sum(
                    any(c["status"] == "refused_point_in_time" for c in r["tool_calls"]) for r in rs
                ),
                "input_tokens": ti,
                "output_tokens": to,
                "cost_usd": f"{cost(ti, to):.2f}",
                "cost_per_run_usd": f"{cost(ti, to) / len(rs):.4f}",
                "mean_tool_latency_ms": r4(mean(c["latency_ms"] for c in calls)) if calls else "",
                "llm_latency": "pending (not logged per call)",
            }
        )
    lruns = jsonl(LIVE_RUNS)
    calls = [c for r in lruns for c in r["tool_calls"]]
    status = Counter(c["status"] for c in calls)
    ti, to = sum(r["input_tokens"] for r in lruns), sum(r["output_tokens"] for r in lruns)
    ops.append(
        {
            "group": "live",
            "runs": len(lruns),
            "llm_steps": sum(r["steps"] for r in lruns),
            "schema_failures": sum(r["failure"] == "schema" for r in lruns),
            "truncated": sum(r["failure"] == "truncated" for r in lruns),
            "other_failures": sum(
                bool(r["failure"]) and r["failure"] not in ("schema", "truncated") for r in lruns
            ),
            "failure_rate": r4(sum(bool(r["failure"]) for r in lruns) / len(lruns)),
            "schema_failure_rate": r4(sum(r["failure"] == "schema" for r in lruns) / len(lruns)),
            "tool_calls": len(calls),
            "tool_calls_per_run": r4(len(calls) / len(lruns)),
            "tool_status": json.dumps(dict(status)),
            "point_in_time_refusals": status.get("refused_point_in_time", 0),
            "runs_with_leak_attempt": sum(
                any(c["status"] == "refused_point_in_time" for c in r["tool_calls"]) for r in lruns
            ),
            "input_tokens": ti,
            "output_tokens": to,
            "cost_usd": f"{sum(r['cost_usd'] for r in live):.2f}",
            "cost_per_run_usd": f"{sum(r['cost_usd'] for r in live) / len(live):.4f}",
            "mean_tool_latency_ms": r4(mean(c["latency_ms"] for c in calls)) if calls else "",
            "llm_latency": "pending (not logged per call)",
        }
    )
    write("operations.csv", ops)
    starts = sorted(datetime.fromisoformat(r["started_at"].replace("Z", "+00:00")) for r in runs)
    write(
        "pilot_timing.csv",
        [
            {
                "first_run_start_utc": starts[0].isoformat(),
                "last_run_start_utc": starts[-1].isoformat(),
                "minutes_first_to_last_start": f"{(starts[-1] - starts[0]).seconds / 60:.1f}",
                "runs": len(runs),
                "events": len(by),
                "note": "lower bound on wall time: the last run's own duration is not logged",
            }
        ],
    )

    # ---- live scores ----
    cons = {r["symbol"]: r for r in csv.DictReader(LIVE_CONSENSUS.open(encoding="utf-8"))}
    live_rows = []
    for r in live_all:
        o = r.get("output") or {}
        c = cons.get(r["symbol"], {})
        live_rows.append(
            {
                "symbol": r["symbol"],
                "kind": r["kind"],
                "reason": r.get("reason", ""),
                "acceptance_et": r.get("acceptance_et", ""),
                "decision_ts": r.get("decision_ts", ""),
                "score": o.get("score", ""),
                "confidence": o.get("confidence", ""),
                "eps_actual": o.get("eps_actual", ""),
                "eps_consensus": c.get("eps_estimated", ""),
                "guidance_change": o.get("guidance_change", ""),
                "steps": r.get("steps", ""),
                "input_tokens": r.get("input_tokens", ""),
                "output_tokens": r.get("output_tokens", ""),
                "cost_usd": r.get("cost_usd", ""),
                "tool_calls": ";".join(r.get("tool_calls", [])),
                "document_chars": r.get("document_chars", ""),
                "document_truncated": r.get("document_truncated", ""),
                "rationale": o.get("rationale", ""),
                "ret_reaction": "pending (not settled)",
            }
        )
    write("live_scores.csv", live_rows)

    # ---- Phase 2 data checks, copied from the summary table of reports/data_checks.md ----
    checks = []
    for line in DATA_CHECKS.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0].isdigit():
            checks.append(dict(zip(("check", "name", "status", "summary"), cells, strict=True)))
    write("data_checks.csv", checks)

    # ---- pending items ----
    write(
        "pending.csv",
        [
            {
                "item": "Contamination gap, pre minus post, with bootstrap CI",
                "blocked_by": "no settled post-cutoff events; live window settles from Nov 5 close",
            },
            {
                "item": "Recall probes (state the actual EPS beat/miss or move)",
                "blocked_by": "not run; API credit",
            },
            {
                "item": "Planted leak (outcome injected into context)",
                "blocked_by": "not run; API credit",
            },
            {
                "item": "Shuffled labels",
                "blocked_by": "not run; needs scored events beyond 9 to be meaningful",
            },
            {
                "item": "Look-ahead trap (unmasked dates or post-event text)",
                "blocked_by": "not run; API credit",
            },
            {"item": "Remaining 38 events of 2024", "blocked_by": "API credit; user approval"},
            {
                "item": "Backtest KPIs (hit rate, P/L, Sharpe CI, max drawdown) pre and post",
                "blocked_by": "no event_flags dataset or config/cutoffs.yaml; positions all zero",
            },
            {
                "item": "Benchmarks: always-majority, random, buy-and-hold P/L",
                "blocked_by": "backtest not run",
            },
            {
                "item": "Live forward scoring returns",
                "blocked_by": "first decision open is 2026-11-05; settle afterwards",
            },
            {
                "item": "LLM latency per call",
                "blocked_by": "not logged; only tool latency is logged",
            },
            {
                "item": "Guardrail block rate for JEV",
                "blocked_by": "JEV not integrated; deferred to full rerun",
            },
            {
                "item": "Cross-temperature stability",
                "blocked_by": "dropped: temperature fixed at 0",
            },
            {
                "item": "Measured effective cutoff (recall ladder)",
                "blocked_by": "deferred to full rerun; published cutoff used",
            },
        ],
    )
    tool_usage(runs)
    example_output(runs, ev)
    quant_sleeve()
    print("wrote", sorted(p.name for p in OUT.glob("*.csv")))


# ---------- added 2026-11-05 for the deck's agent and quant slides ----------

DATA_TOOLS = ("list_releases", "read_release", "earnings_history", "return_history")
MASKED_TOOLS = ("prior_release", "past_surprises", "recent_returns")
EXAMPLE = ("CVX", "2024-08-02")  # unmasked, used tools, a wrong call: chosen to not flatter
BACKTEST_BASELINE = ROOT / "reports" / "backtest_baseline.md"


def tool_usage(runs: list[dict]) -> None:
    """Calls per tool in the pilot's main runs (stability repeats excluded)."""
    rows = []
    for variant, tools in (("unmasked", DATA_TOOLS), ("masked", MASKED_TOOLS)):
        vr = [r for r in runs if r["variant"] == variant]
        for tool in tools:
            rows.append({
                "variant": variant,
                "tool": tool,
                "calls": sum(t["tool"] == tool for r in vr for t in r["tool_calls"]),
                "runs_using": sum(any(t["tool"] == tool for t in r["tool_calls"]) for r in vr),
                "runs": len(vr),
                "calls_per_run_all_tools": f"{sum(len(r['tool_calls']) for r in vr) / len(vr):.4f}",
            })
    write("tool_usage.csv", rows)


def example_output(runs: list[dict], ev: pl.DataFrame) -> None:
    sym, day = EXAMPLE
    run = next(r for r in runs if r["variant"] == "unmasked" and r["symbol"] == sym
               and r["decision_ts"].startswith(day))
    event = ev.filter(pl.col("accession") == run["accession"]).row(0, named=True)
    out = run["output"]
    cons = event["eps_estimated"]
    write("example_output.csv", [{
        "symbol": sym, "decision_ts": run["decision_ts"], "accession": run["accession"],
        "score": out["score"], "confidence": out["confidence"], "eps_actual": out["eps_actual"],
        "eps_consensus": cons,
        "eps_miss_pct": r4((out["eps_actual"] - cons) / abs(cons)),
        "guidance_change": out["guidance_change"],
        "tools": ";".join(t["tool"] for t in run["tool_calls"]),
        "rationale": out["rationale"], "ret_reaction": r4(event["ret_reaction"]),
    }])


def quant_sleeve() -> None:
    """No-LLM baseline: copies the table of reports/backtest_baseline.md and adds the hit rate.

    The hit rate refits the same baseline (tc.backtest.book.baseline_positions, fit on
    calibration_window only) and compares the sign of each traded position with ret_tradable.
    """
    from tc.backtest.book import baseline_positions
    from tc.config import load_config
    from tc.control.pipeline import load_events

    rows = []
    for line in BACKTEST_BASELINE.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 10 and cells[1] == "gated":
            rows.append(dict(zip(("slice", "gate", "cost_multiple", "sharpe", "total_return",
                                  "max_drawdown", "turnover", "trades", "missing_return",
                                  "worst_trade"), cells, strict=True)))
    fit = next(line for line in BACKTEST_BASELINE.read_text(encoding="utf-8").splitlines()
               if "fit on" in line)
    n_fit = fit.split("fit on ")[1].split(" ")[0]

    cfg = load_config(ROOT / "config" / "config.yaml")
    events = load_events(cfg).filter(~pl.col("holdout"))
    pos, _ = baseline_positions(events, cfg)
    w = cfg.calibration_window
    book = pos.join(events.select("accession", "decision_ts", "ret_tradable"), on="accession")
    book = book.filter((pl.col("position") != 0) & pl.col("ret_tradable").is_not_null())
    in_cal = pl.col("decision_ts").dt.date().is_between(w.start, w.end)
    hit = {}
    for name, cond in (("calibration (in-sample)", in_cal), ("outside calibration", ~in_cal),
                       ("all (ex holdout)", pl.lit(True))):
        part = book.filter(cond)
        hit[name] = (part.height, part.filter(
            (pl.col("position") > 0) == (pl.col("ret_tradable") > 0)).height)
    for r in rows:
        n, wins = hit[r["slice"]]
        r["hit_rate"] = r4(wins / n)
        r["hit_trades"] = n
        r["n_fit"] = n_fit
    write("quant_sleeve.csv", rows)


if __name__ == "__main__":
    main()
