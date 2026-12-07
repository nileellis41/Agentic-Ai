"""Evaluate stage-1 news scores: daily IC and sign book by period and year. No calls.

    uv run python scripts/news_eval.py --tag qwen3-235b-2507

Primary: LLM sentiment vs open->close excess return (tradable after the 09:00 decision).
Also shown: sentiment x materiality; the next-day return; and the gap (prior close -> open),
which is NOT tradable and only says whether the model reads the news the way the market did.
No-LLM baseline: story count (attention). Writes reports/news_arm/eval_<tag>.md.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import polars as pl

from tc.news.config import load_news_config
from tc.news.evaluate import daily_ic, period_of, sign_book, summarize_book, summarize_ic


def table(df: pl.DataFrame) -> str:
    out = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    for row in df.iter_rows():
        out.append("| " + " | ".join(
            "" if v is None else f"{v:.3f}" if isinstance(v, float) else str(v)
            for v in row) + " |")
    return "\n".join(out)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/news_arm.yaml"))
    p.add_argument("--tag", required=True)
    args = p.parse_args()
    ncfg, cfg = load_news_config(args.config)
    rd = cfg.paths.reports_dir / "news_arm"
    recs = [json.loads(x) for x in
            (rd / f"scores_{args.tag}.jsonl").read_text(encoding="utf-8").splitlines()]
    scores = pl.DataFrame([{k: r[k] for k in ("symbol", "date", "ok", "sentiment",
                                              "materiality", "confidence")} for r in recs]
                          ).with_columns(pl.col("date").str.to_date())
    panel = pl.read_parquet(cfg.paths.data_dir / "parquet" / "news_panel" / "panel.parquet")
    df = (panel.join(scores, on=["symbol", "date"], how="inner")
          .with_columns(sent_x_mat=pl.col("sentiment") * pl.col("materiality"),
                        year=pl.col("date").dt.year()))
    df = df.with_columns(period=period_of(pl.col("year"), ncfg.eval.periods))
    cost = cfg.costs_bp.large_cap
    m = ncfg.eval.min_names_per_day
    fails = scores.filter(~pl.col("ok")).height
    R = [f"# News arm stage 1: {args.tag}", "",
         f"{scores.height} scored symbol-days ({fails} schema failures, null, not salvaged), "
         f"{df['date'].n_unique()} days. Cost {cost} bp per side. Days need >= {m} names.",
         "", "Sentiment distribution:", "",
         table(df.group_by(pl.col("sentiment").sign().alias("sign")).agg(n=pl.len())
               .sort("sign")), ""]
    for label, score, ret in [
        ("Sentiment vs open->close (primary, tradable)", "sentiment", "ret_oc_xs"),
        ("Sentiment x materiality vs open->close", "sent_x_mat", "ret_oc_xs"),
        ("Sentiment vs next day close->close", "sentiment", "ret_next_xs"),
        ("Sentiment vs gap (NOT tradable: reads the news like the market?)", "sentiment",
         "ret_gap_xs"),
        ("Baseline, no LLM: story count vs open->close", "n_stories", "ret_oc_xs"),
    ]:
        ic = daily_ic(df, score, ret, m).with_columns(
            year=pl.col("date").dt.year()).with_columns(
            period=period_of(pl.col("year"), ncfg.eval.periods))
        R += [f"## {label}", "", "Daily IC by period:", "", table(summarize_ic(ic, "period")),
              "", "By year:", "", table(summarize_ic(ic, "year")), ""]
        if score != "n_stories" and ret != "ret_gap_xs":
            book = sign_book(df, score, ret, cost).with_columns(
                period=period_of(pl.col("date").dt.year(), ncfg.eval.periods))
            R += ["Sign book (net of costs):", "", table(summarize_book(book, "period")), ""]
    out = rd / f"eval_{args.tag}.md"
    out.write_text("\n".join(R), encoding="utf-8")
    print("\n".join(R))


if __name__ == "__main__":
    main()
