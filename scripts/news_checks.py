"""Build the news-arm panel and write its data checks. No external calls, no LLM.

    uv run python scripts/news_checks.py

Writes data/parquet/news_panel/{panel,assigned}.parquet and reports/news_arm/data_checks.md.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

from tc.config import load_config
from tc.data.store import read_dataset, write_parquet
from tc.llm.backend import Message
from tc.news.config import load_news_config
from tc.news.panel import build_panel
from tc.news.score import build_messages, select_stories


def table(df: pl.DataFrame) -> str:
    cols = df.columns
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.iter_rows():
        out.append("| " + " | ".join(
            f"{v:.4f}" if isinstance(v, float) else str(v) for v in row) + " |")
    return "\n".join(out)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("config/news_arm.yaml"))
    args = p.parse_args()
    ncfg, cfg = load_news_config(args.config)
    d = cfg.paths.data_dir
    bars, stories, earnings = (read_dataset(d, x) for x in
                               ("news_bars", "news_stories", "news_earnings"))
    if bars is None or stories is None or earnings is None:
        raise SystemExit("run scripts/news_ingest.py first")
    universe = list(cfg.universe.symbols)
    bench = cfg.universe.benchmark
    sens_panel, sens_assigned, sens_counts = build_panel(
        bars, stories, earnings, universe, bench, ncfg.panel, cfg.holdout_year,
        ncfg.news.symbol_aliases, ncfg.panel.sensitivity_sources)
    write_parquet(sens_panel, d / "parquet" / "news_panel_sensitivity" / "panel.parquet")
    write_parquet(sens_assigned, d / "parquet" / "news_panel_sensitivity" / "assigned.parquet")
    panel, assigned, counts = build_panel(bars, stories, earnings, universe, bench,
                                          ncfg.panel, cfg.holdout_year,
                                          ncfg.news.symbol_aliases, ncfg.panel.sources)
    write_parquet(panel, d / "parquet" / "news_panel" / "panel.parquet")
    write_parquet(assigned, d / "parquet" / "news_panel" / "assigned.parquet")
    R: list[str] = ["# News arm: data checks", "",
                    f"Panel {panel['date'].min()} to {panel['date'].max()}, "
                    f"{panel['symbol'].n_unique()} symbols, {panel.height:,} symbol-days. "
                    f"Holdout year {cfg.holdout_year}: 0 rows (asserted).", ""]

    # --- bars
    spy_days = bars.filter(pl.col("symbol") == bench).height
    per = (bars.filter(pl.col("symbol") != bench).group_by("symbol")
           .agg(n=pl.len(), first=pl.col("date").min()).sort("n"))
    short = per.filter(pl.col("n") < spy_days)
    R += ["## Bars (Alpaca 1Day, split-adjusted)", "",
          f"{bench} has {spy_days} days; {short.height} names have fewer:", "",
          table(short) if short.height else "(none)", ""]
    fmp = read_dataset(d, "prices")
    if fmp is not None:
        cmp = (bars.join(fmp.select("symbol", "date", fmp_open="open", fmp_close="close"),
                         on=["symbol", "date"], how="inner")
               .with_columns(do=(pl.col("open") / pl.col("fmp_open") - 1).abs(),
                             dc=(pl.col("close") / pl.col("fmp_close") - 1).abs()))
        R += ["Alpaca vs FMP on overlapping names (does the Alpaca daily open equal the "
              "official open?):", "",
              table(cmp.group_by(pl.col("date").dt.year().alias("year")).agg(
                  n=pl.len(), med_open_diff=pl.col("do").median(),
                  share_open_gt_50bp=(pl.col("do") > 0.005).mean(),
                  med_close_diff=pl.col("dc").median(),
                  share_close_gt_50bp=(pl.col("dc") > 0.005).mean()).sort("year")), ""]
    ext = panel.filter(pl.col("ret_oc").abs() > 0.25)
    R += [f"Open-to-close moves over 25%: {ext.height}.", ""]

    # --- earnings
    ecount = (earnings.group_by("symbol").agg(n=pl.len()))
    missing = sorted(set(universe) - set(ecount["symbol"]))
    R += ["## Earnings dates (EDGAR 8-K item 2.02)", "",
          f"{earnings.height} filings, {ecount.height} names; no filings for: "
          f"{missing or 'none'}. Per-name count min {ecount['n'].min()}, median "
          f"{ecount['n'].median()}, max {ecount['n'].max()} (about 4 a year expected).",
          "Names with fewer than 30 filings (under ~3 a year: their earnings days may be "
          "missed by the exclusion):", "",
          table(ecount.filter(pl.col("n") < 30).sort("n")), "",
          f"Symbol-days flagged earnings window: {panel['earnings_window'].sum():,} "
          f"({panel['earnings_window'].mean():.1%}).", ""]

    # --- stories
    edited = counts.edited_after_decision / max(1, counts.edited_after_decision
                                                + counts.assigned)
    R += ["## Stories (Alpaca news)", "",
          f"{stories.height:,} unique stories. Primary panel sources {ncfg.panel.sources}; "
          f"dropped symbols {ncfg.panel.drop_symbols}. Funnel ('other_source' counts "
          "stories; the rest count (story, tagged symbol) pairs):", "",
          table(pl.DataFrame({"step": list(counts.as_dict()),
                              "pairs": list(counts.as_dict().values())})), "",
          f"Edited at or after the decision time: {edited:.1%} of otherwise usable pairs "
          "(dropped, rule 1).", "",
          table(stories.group_by("source").agg(n=pl.len()).sort("n", descending=True)
                .head(8)), ""]
    yr = (panel.with_columns(year=pl.col("date").dt.year())
          .group_by("year").agg(
              symbol_days=pl.len(),
              with_news=(pl.col("n_stories") > 0).mean(),
              with_news_ex_earn=((pl.col("n_stories") > 0) & ~pl.col("earnings_window")).sum(),
              mean_stories=pl.col("n_stories").mean(),
              p90_stories=pl.col("n_stories").quantile(0.9)).sort("year"))
    R += ["Coverage by year (with_news_ex_earn = LLM calls in a full run):", "", table(yr), ""]
    byname = (panel.group_by("symbol").agg(days_with_news=(pl.col("n_stories") > 0).mean())
              .sort("days_with_news"))
    R += ["Least- and most-covered names (share of days with any story):", "",
          table(pl.concat([byname.head(5), byname.tail(5)])), ""]

    def news_days_2026(pn: pl.DataFrame) -> int:
        return pn.filter((pl.col("date").dt.year() == 2026) & (pl.col("n_stories") > 0)
                         & ~pl.col("earnings_window")).height

    R += [f"Sensitivity panel (adds fiscal.ai): {sens_counts.assigned:,} assigned pairs; "
          f"2026 symbol-days with news {news_days_2026(sens_panel):,} vs "
          f"{news_days_2026(panel):,} in the primary panel.", ""]

    # --- prompt size and cost estimate
    news_days = (panel.filter((pl.col("n_stories") > 0) & ~pl.col("earnings_window"))
                 .select("symbol", "date"))
    sample = news_days.sample(min(400, news_days.height), seed=cfg.checks.seed)
    chars = []
    for sym, day in sample.iter_rows():
        rows = select_stories(assigned, sym, day, ncfg.llm.max_headlines_per_call)
        msgs: list[Message] = build_messages(sym, rows, ncfg.llm)
        chars.append(sum(len(m["content"]) for m in msgs))
    mean_in = sum(chars) / len(chars) / 3.5  # rough chars per token
    mcfg = load_config(ncfg.llm.model_config_path)
    pin, out_tok = mcfg.control, 60
    usd = news_days.height * (mean_in * pin.input_usd_per_mtok
                              + out_tok * pin.output_usd_per_mtok) / 1e6
    R += ["## LLM size estimate (no calls made)", "",
          f"Calls in a full run: {news_days.height:,}. Mean prompt about {mean_in:.0f} tokens "
          f"(sample of {len(chars)}), reply about {out_tok}. At "
          f"{mcfg.agentic_analyst.model} prices (${pin.input_usd_per_mtok}/"
          f"${pin.output_usd_per_mtok} per M): about ${usd:.2f} for everything. "
          "To be confirmed by a pilot before any full run.", ""]
    out = cfg.paths.reports_dir / "news_arm" / "data_checks.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(R), encoding="utf-8")
    print("\n".join(R))


if __name__ == "__main__":
    main()
