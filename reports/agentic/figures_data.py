"""Single source of every number shown in the report, deck and script.

Loads reports/agentic/outputs/*.csv (written by compute_metrics.py) and formats each value once,
so the three deliverables cannot disagree. Nothing here is typed in by hand except labels.
"""

from __future__ import annotations

import csv
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

OUT = Path(__file__).resolve().parent / "outputs"


def _rows(name: str) -> list[dict[str, str]]:
    with (OUT / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fx(v: str | float, places: int = 3) -> str:
    """Round half up from the CSV string, so 0.2315 -> 0.232 in every document."""
    q = Decimal(1).scaleb(-places)
    return str(Decimal(str(v)).quantize(q, rounding=ROUND_HALF_UP))


def pct(v: str | float, places: int = 1) -> str:
    return fx(Decimal(str(v)) * 100, places) + "%"


def usd(v: str | float, places: int = 2) -> str:
    return "$" + fx(v, places)


def load() -> dict[str, str]:
    n: dict[str, str] = {}
    facts = {r["item"]: r for r in _rows("model_facts.csv")}
    for k, r in facts.items():
        n[f"model_{k}"] = r["value"]
    n["model_source"] = facts["reliable_knowledge_cutoff"]["source"]

    split = {r["period"]: r for r in _rows("cutoff_split.csv")}
    n["pre_events"] = split["pre-cutoff, open (2015-2024)"]["events"]
    n["n_names"] = split["pre-cutoff, open (2015-2024)"]["note"].split(" ")[0]
    n["pilot_pool"] = split["pre-cutoff, 2024 pilot"]["events"]
    n["pilot_events"] = split["pre-cutoff, 2024 pilot"]["scored"]
    n["sealed_pre"] = split["pre-cutoff, sealed 2025"]["events"]
    n["sealed_gray"] = split["gray zone, sealed 2025"]["events"]
    n["sealed_total"] = str(int(n["sealed_pre"]) + int(n["sealed_gray"]))
    n["post_hist"] = split["post-cutoff, historical"]["events"]
    n["live_logged"] = split["live (Nov 4 - Dec 11, 2026)"]["events"]
    n["live_scored"] = split["live (Nov 4 - Dec 11, 2026)"]["scored"]
    n["pilot_remaining"] = str(int(n["pilot_pool"]) - int(n["pilot_events"]))

    for r in _rows("skill_2024_pilot.csv"):
        v = r["variant"][0]  # u or m
        n[f"{v}_n"] = r["n_events"]
        n[f"{v}_acc"] = pct(r["accuracy"])
        n[f"{v}_bacc"] = fx(r["balanced_accuracy"])
        n[f"{v}_auc"] = fx(r["auc"])
        n[f"{v}_auc_lo"] = fx(r["auc_ci_lo"])
        n[f"{v}_auc_hi"] = fx(r["auc_ci_hi"])
        n[f"{v}_brier"] = fx(r["brier"])
        n[f"{v}_ic"] = fx(r["ic_spearman"])
        n[f"{v}_hit"] = pct(r["hit_rate"])
        n["share_up"] = pct(r["share_up"])
        n["majority_acc"] = pct(r["majority_hindsight_acc"])
        n["majority_exante_acc"] = pct(r["majority_exante_acc"])
        n["exante_up"] = pct(r["exante_up_rate_2015_2023"])
        n["brier_const"] = fx(r["brier_constant_0p5"])

    ev = _rows("pilot_events.csv")
    scored_u = [r for r in ev if r["score_unmasked"]]
    n["u_pred_up"] = str(sum(float(r["score_unmasked"]) > 0 for r in scored_u))
    n["u_actual_up"] = str(sum(r["up"] == "1" for r in scored_u))

    mk = _rows("masking_ablation.csv")[0]
    n["mk_n"] = mk["n_paired_events"]
    n["mk_ic_u"] = fx(mk["ic_unmasked"])
    n["mk_ic_m"] = fx(mk["ic_masked"])
    n["mk_gap"] = fx(mk["ic_gap"])
    n["mk_gap_lo"] = fx(mk["ic_gap_ci_lo"])
    n["mk_gap_hi"] = fx(mk["ic_gap_ci_hi"])
    n["mk_hit_u"] = pct(mk["hit_unmasked"])
    n["mk_hit_m"] = pct(mk["hit_masked"])
    n["mk_shift"] = fx(mk["mean_abs_score_shift"])
    n["mk_flips"] = mk["direction_changes"]

    st = _rows("stability.csv")[0]
    n["st_events"] = st["events"]
    n["st_reps"] = st["repeats_per_event"]
    n["st_runs"] = str(int(st["events"]) * int(st["repeats_per_event"]))
    n["st_mad"] = fx(st["mean_abs_deviation"], 4)
    n["st_flip"] = pct(st["direction_flip_rate"], 0)
    n["st_failed"] = st["failed_repeats"]
    n["st_identical"] = st["events_identical_output_all_3"]

    ops = {r["group"]: r for r in _rows("operations.csv")}
    a, mn, sb, lv = (
        ops["pilot_all"],
        ops["pilot_main (unmasked+masked)"],
        ops["pilot_stability"],
        ops["live"],
    )
    n["ops_runs"] = a["runs"]
    n["ops_steps"] = a["llm_steps"]
    n["ops_cost"] = usd(a["cost_usd"])
    n["ops_cost_main"] = usd(mn["cost_usd"])
    n["ops_cost_stab"] = usd(sb["cost_usd"])
    n["ops_cost_run"] = usd(a["cost_per_run_usd"], 3)
    n["ops_cost_event"] = usd(float(a["cost_usd"]) / int(n["pilot_events"]), 2)
    n["ops_schema"] = a["schema_failures"]
    n["ops_schema_rate"] = pct(a["schema_failure_rate"])
    n["ops_trunc"] = a["truncated"]
    n["ops_fail_rate"] = pct(a["failure_rate"])
    n["ops_tools"] = a["tool_calls"]
    n["ops_tools_per_run"] = fx(a["tool_calls_per_run"], 2)
    n["ops_refusals"] = a["point_in_time_refusals"]
    n["ops_leak_runs"] = a["runs_with_leak_attempt"]
    n["ops_tool_ms"] = fx(a["mean_tool_latency_ms"], 1)
    n["ops_in_tok"] = f"{int(a['input_tokens']):,}"
    n["ops_out_tok"] = f"{int(a['output_tokens']):,}"
    n["main_runs"] = mn["runs"]
    n["main_fail_rate"] = pct(mn["failure_rate"])
    n["lv_runs"] = lv["runs"]
    n["lv_cost"] = usd(lv["cost_usd"])
    n["lv_cost_event"] = usd(lv["cost_per_run_usd"], 3)
    n["lv_schema"] = lv["schema_failures"]
    n["lv_trunc"] = lv["truncated"]
    n["lv_tools"] = lv["tool_calls"]
    n["lv_refusals"] = lv["point_in_time_refusals"]
    n["lv_steps"] = lv["llm_steps"]

    # Projection, not a result: remaining 2024 events x 2 runs x pilot cost per run.
    n["est_rest_cost"] = usd(int(n["pilot_remaining"]) * 2 * float(a["cost_per_run_usd"]))

    for r in _rows("data_checks.csv"):
        n[f"dc{r['check']}_status"] = r["status"]
        n[f"dc{r['check']}_name"] = r["name"]
        n[f"dc{r['check']}_summary"] = r["summary"]

    tm = _rows("pilot_timing.csv")[0]
    n["pilot_minutes"] = tm["minutes_first_to_last_start"]

    live = [r for r in _rows("live_scores.csv") if r["kind"] == "score"]
    unscored = [r for r in _rows("live_scores.csv") if r["kind"] != "score"]
    n["lv_unscored"] = str(len(unscored))
    n["lv_unscored_sym"] = ", ".join(r["symbol"] for r in unscored)
    n["lv_unscored_reason"] = ", ".join(r["reason"] for r in unscored)
    n["lv_beat"] = str(sum(float(r["eps_actual"]) > float(r["eps_consensus"]) for r in live))
    n["lv_raised"] = str(sum(r["guidance_change"] == "raised" for r in live))
    n["lv_positive"] = str(sum(float(r["score"]) > 0 for r in live))
    n["lv_truncated_docs"] = str(sum(r["document_truncated"] == "True" for r in live))
    n["lv_list"] = ", ".join(f"{r['symbol']} {fx(r['score'], 2)}" for r in live)
    for r in live:
        s = r["symbol"]
        for k in ("score", "confidence", "eps_actual", "eps_consensus"):
            n[f"lv_{s}_{k}"] = fx(r[k], 2)
        n[f"lv_{s}_guidance"] = r["guidance_change"]
        n[f"lv_{s}_steps"] = r["steps"]
        n[f"lv_{s}_in"] = f"{int(r['input_tokens']):,}"
        n[f"lv_{s}_out"] = f"{int(r['output_tokens']):,}"
        n[f"lv_{s}_cost"] = usd(r["cost_usd"], 3)
        n[f"lv_{s}_tools"] = r["tool_calls"].replace(";", ", ")
        n[f"lv_{s}_accept"] = r["acceptance_et"].replace("T", " ")
        n[f"lv_{s}_decision"] = r["decision_ts"].replace("T", " ")
        n[f"lv_{s}_rationale"] = r["rationale"]
        n[f"lv_{s}_doc_chars"] = f"{int(r['document_chars']):,}"

    for r in _rows("tool_usage.csv"):
        n[f"tu_{r['tool']}"] = r["calls"]
        n[f"tu_{r['variant']}_per_run"] = fx(r["calls_per_run_all_tools"], 1)
        n[f"tu_{r['variant']}_runs"] = r["runs"]

    ex = _rows("example_output.csv")[0]
    n["ex_symbol"] = ex["symbol"]
    n["ex_score"] = fx(ex["score"], 2)
    n["ex_conf"] = fx(ex["confidence"], 2)
    n["ex_eps"] = fx(ex["eps_actual"], 2)
    n["ex_cons"] = fx(ex["eps_consensus"], 2)
    n["ex_miss"] = pct(ex["eps_miss_pct"], 0)
    n["ex_guidance"] = ex["guidance_change"]
    n["ex_tools"] = ex["tools"].replace(";", ", ")
    n["ex_ret"] = pct(ex["ret_reaction"], 1)
    n["ex_rationale"] = ex["rationale"]

    q = {(r["slice"], r["cost_multiple"]): r for r in _rows("quant_sleeve.csv")}
    oos0, oos1 = q[("outside calibration", "0")], q[("outside calibration", "1")]
    n["q_fit"] = oos0["n_fit"]
    n["q_trades"] = oos0["trades"]
    n["q_hit"] = pct(oos0["hit_rate"])
    n["q_sharpe_gross"] = fx(oos0["sharpe"], 2)
    n["q_sharpe_net"] = fx(oos1["sharpe"], 2)
    n["q_ret_net"] = pct(oos1["total_return"], 2)
    n["q_dd_net"] = pct(oos1["max_drawdown"], 2)
    n["q_cal_sharpe_gross"] = fx(q[("calibration (in-sample)", "0")]["sharpe"], 2)
    return n


if __name__ == "__main__":
    for k, v in load().items():
        print(f"{k} = {v}")
