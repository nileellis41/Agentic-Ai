"""The TF-IDF control alone on real outcomes (non-LLM, sign declared before scoring:
evaluation.control_ic_sign = -1). Its signed IC by year over every scorable in-scope filing, and
on the filings that run vs those skipped over the token limit (evaluation.skipped_tail_control_ic,
llm_roles.text_features.max_input_tokens). Writes reports/control/.

    uv run python scripts/score_control.py --prompt-tokens <prompt_tokens.csv>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import polars as pl

import decisions
from tc.agents.text_events import text_events
from tc.analysis.scoring import control_table, run_flags
from tc.analysis.text_ic import control_features, score_ic_by_year, skipped_tail_control_ic
from tc.analysis.text_outcomes import forward_excess, load_prices

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "data" / "parquet" / "text_features"
OUT = ROOT / "reports" / "control"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--prompt-tokens", type=Path, required=True)
    a = p.parse_args()
    days = pl.read_parquet(TABLES / "trading_days.parquet")["date"].to_list()
    ev = text_events(pl.read_parquet(TABLES / "periodic_filings.parquet"), days)
    events = pl.DataFrame([{"event_id": e["event_id"], "ticker": e["ticker"],
                            "decision_ts": e["decision_ts"]} for e in ev])
    oc = forward_excess(events, load_prices())
    ok = oc.filter(pl.col("status") == "ok")
    ctl = control_table()
    feats = control_features(ctl, ok)
    by_year = score_ic_by_year(feats, ok)
    flags = run_flags(a.prompt_tokens)
    tail = skipped_tail_control_ic(ctl, ok, flags)
    OUT.mkdir(parents=True, exist_ok=True)
    by_year.write_csv(OUT / "control_ic_by_year.csv")
    tail.write_csv(OUT / "control_ic_run_vs_skipped.csv")
    status = dict(zip(*oc.group_by("status").len().sort("status").to_dict().values(),
                      strict=True))
    meta = {"filing_events": len(ev), "outcome_status": status,
            "scorable_with_control": feats.height,
            "control_ic_sign": decisions.get("evaluation.control_ic_sign"),
            "max_input_tokens": decisions.get("llm_roles.text_features.max_input_tokens"),
            "ic_min_cross_section": decisions.get("llm_roles.text_features.ic_min_cross_section"),
            "prompt_tokens": str(a.prompt_tokens)}
    (OUT / "control_summary.json").write_text(json.dumps(meta, indent=1, default=str))
    cols = ["year", "feature", "groups", "groups_below_min", "mean_ic", "t_stat", "hit_rate"]
    with pl.Config(tbl_rows=40, tbl_cols=10, tbl_width_chars=160):
        print(by_year.select(cols))
        print(tail.select("subset", "filings", *cols[1:]))
    print(json.dumps(meta, indent=1, default=str))


if __name__ == "__main__":
    main()
