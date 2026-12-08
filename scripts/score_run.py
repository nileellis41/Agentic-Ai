"""Score LLM role v2 runs in one command (text_features).

    uv run python scripts/score_run.py reports/v2_nodes/runs/<run> [<run> ...] \
        --prompt-tokens reports/v2_nodes/prompts/prompt_tokens.csv [--out reports/scores/<name>]

Per model: outcomes (60 trading days vs SPY, next-open entry); signed Spearman IC per feature
and post-cutoff year (models.training_cutoff), monthly cross-sections with at least
llm_roles.text_features.ic_min_cross_section events (months below are counted); mean IC,
t-stat, hit rate; the TF-IDF control's IC next to the three change scores
(evaluation.control_baseline_features); incremental IC over evaluation.incremental_ic_controls;
the pass rule (evaluation.text_features_pass_rule, per evaluation.pass_rule_unit);
invalid-answer and cut-off rates; the event funnel. Across all runs: the skipped-tail control IC
(evaluation.skipped_tail_control_ic), using the token counts. Refuses runs with different
register hashes or event sets unless --allow-mixed. The sealed year 2025 is never read.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from tc.analysis.scoring import control_table, load_run, run_flags, score_runs, write_scores

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="+", type=Path)
    p.add_argument("--prompt-tokens", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--allow-mixed", action="store_true")
    a = p.parse_args()
    runs = [load_run(r) for r in a.runs]
    res = score_runs(runs, control=control_table(),
                     runs_flag=run_flags(a.prompt_tokens) if a.prompt_tokens else None,
                     allow_mixed=a.allow_mixed)
    out = a.out or ROOT / "reports" / "scores" / datetime.now().strftime("%Y%m%d-%H%M%S")
    write_scores(res, out)
    for model, m in res["models"].items():
        print(f"{model}: post-cutoff years {m['post_cutoff_years']}, scored "
              f"{m['funnel']['scored']}")
        if m["pass"].height:
            print(m["pass"])
    if res["confirm_keys_read"]:
        print(f"dry run: confirm keys read {res['confirm_keys_read']}")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
