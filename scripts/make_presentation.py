"""reports/presentation/: one folder for the talk (Nile 2026-12-08, item 6). Rebuilt by
scripts/score_llm.py and scripts/swap_bloomberg.py; derived results only.

    uv run python scripts/make_presentation.py [--tag substitute]

Contents: the architecture diagram (every LangGraph graph), A vs B per sleeve (test window),
the combined book vs SPY and 60/40 (cumulative), the rule study and placebo, the equity coverage
table, limitations. Missing inputs are listed, not invented.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import polars as pl  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "presentation"  # the substitute run's; another tag: presentation_<tag>


def tag_dirs(tag: str) -> tuple[Path, Path, Path]:
    """(output folder, data folder, reports/universe folder) for a run tag, so a swap test never
    overwrites or reads the substitute run's files (Nile 2026-12-08, decision 6)."""
    import os
    out = OUT if tag == "substitute" else ROOT / "reports" / f"presentation_{tag}"
    data = Path(os.environ["TC_UNIVERSE_DIR"]) if os.environ.get("TC_UNIVERSE_DIR") else None
    if data is None:
        sub = ROOT / "data" / "parquet" / "universe_substitute"  # kept by the real swap
        data = sub if tag == "substitute" and sub.is_dir() else (
            ROOT / "data" / "parquet" / ("universe" if tag in ("substitute", "bloomberg")
                                         else f"universe_{tag}"))
    rep = ROOT / "reports" / ("universe" if tag == "substitute" else f"universe_{tag}")
    return out, data, rep
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXT2, GRID = "#666666", "#e6e6e6"
DIAGRAM = """```mermaid
flowchart LR
    S([one pass: equity month x name / HY week / macro month x instrument / LLM event]) --> G{gate<br/>equity events only}
    G --> B[Bull] & R[Bear]
    S -.->|sleeves, HY, score-only: no gate| B & R
    TF[text_features LLM node<br/>pre_cases: version C, score-only] -.-> B & R
    EC[event_classifier LLM node<br/>log_only branch] -.-> L[(log)]
    B --> PM[Portfolio Manager]
    R --> PM
    PM --> RM[Risk Manager<br/>only shrinks; freed weight to GC/CL trend]
    RM --> AU[Auditor<br/>memorization multiplier, LLM evidence only]
    AU --> BK[book node: position, turnover]
    BK --> SB[[sleeve book: inverse vol / tilt]]
    SB --> CB[[combined book: risk parity x (1 + net/4), 10% vol, gross 2.0]]
```"""


def style(ax: plt.Axes) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=8)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def md(df: pl.DataFrame) -> list[str]:
    def f(v: object) -> str:
        return "-" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
    return (["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
            + ["| " + " | ".join(f(v) for v in r) + " |" for r in df.iter_rows()])


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tag", default="substitute")
    a = p.parse_args(argv)
    src = ROOT / "reports" / "universe_report" / a.tag
    out, data, urep = tag_dirs(a.tag)
    out.mkdir(parents=True, exist_ok=True)
    L = ["# Agentic AI: quant agent books on LangGraph, and the LLM harness", "",
         f"Data: **{a.tag}** run ({src}). Derived results only.", "",
         "## Architecture (every graph is a LangGraph StateGraph)", "", DIAGRAM, ""]
    missing = []
    ab = src / "a_vs_b.csv"
    if ab.is_file():
        d = pl.read_csv(ab).filter((pl.col("window") == "test") & (pl.col("cost") != "stress"))
        sleeves = d["sleeve"].unique(maintain_order=True).to_list()
        fig, ax = plt.subplots(figsize=(7.5, 3.4))
        for k, ver in enumerate(("A", "B")):
            vals = [d.filter((pl.col("sleeve") == s) & (pl.col("version") == ver))["sharpe"]
                    .to_list() for s in sleeves]
            ax.bar([i + (k - 0.5) * 0.38 for i in range(len(sleeves))],
                   [v[0] if v and v[0] is not None else 0 for v in vals], width=0.36,
                   color=SERIES[k], label=f"version {ver}")
        ax.axhline(0, color=TEXT2, linewidth=0.8)
        ax.set_xticks(range(len(sleeves)), sleeves)
        ax.set_ylabel("Sharpe, test 2020-2024 (B at 10 bp)", color=TEXT2, fontsize=8)
        ax.legend(frameon=False, fontsize=8)
        style(ax)
        fig.suptitle("A (benchmark) vs B (quant agents) per sleeve", x=0.01, ha="left",
                     fontsize=10)
        fig.tight_layout()
        fig.savefig(out / "a_vs_b.png", dpi=150)
        plt.close(fig)
        L += ["## A vs B per sleeve", "", "![a vs b](a_vs_b.png)", ""]
        t = pl.read_csv(ab).filter(pl.col("cost") != "stress")
        if "a_label" in t.columns:  # equity A: "equal-weight (market cap pending)"
            t = t.with_columns(pl.when(pl.col("a_label").is_not_null())
                               .then(pl.concat_str(pl.col("version"), pl.lit(": "),
                                                   pl.col("a_label")))
                               .otherwise(pl.col("version")).alias("version"))
        L += md(t.select("sleeve", "version", "window", "ann_return", "ann_vol", "sharpe",
                         "max_drawdown", "turnover_per_year")) + [""]
    else:
        missing.append("A vs B tables")
    cr = src / "combined_returns.parquet"
    bench = data / "combined" / "benchmark.parquet"
    if cr.is_file() and bench.is_file():
        c = pl.read_parquet(cr).select("date", "ret").join(pl.read_parquet(bench), on="date")
        fig, ax = plt.subplots(figsize=(7.5, 3.4))
        for k, (col, lab) in enumerate((("ret", "combined book (B)"), ("spy", "SPY"),
                                        ("sixty_forty", "60/40 SPY/AGG"))):
            w = (1 + c[col]).cum_prod()
            ax.plot(c["date"], w, color=SERIES[k], linewidth=2, label=lab)
        ax.set_ylabel("growth of 1, excess of T-bills", color=TEXT2, fontsize=8)
        ax.legend(frameon=False, fontsize=8)
        style(ax)
        fig.suptitle("Combined book vs SPY and 60/40 (2025 sealed: the gap is not a return)",
                     x=0.01, ha="left", fontsize=10)
        fig.tight_layout()
        fig.savefig(out / "combined.png", dpi=150)
        plt.close(fig)
        L += ["## Combined book vs SPY and 60/40", "", "![combined](combined.png)", ""]
        L += md(pl.read_csv(src / "combined.csv").filter(pl.col("cost") != "stress").select(
            "book", "window", "ann_return", "ann_vol", "sharpe", "max_drawdown")) + [""]
        hyp = pl.read_csv(src / "pass_fail.csv").filter(pl.col("book") == "hy B vs A1")
        if hyp.height:
            L += ["HY B vs A1 (100% HY), block bootstrap of the Sharpe difference "
                  "(book_builder.H.pass_test):", ""] + md(hyp.select(
                      "window", "sharpe_diff", "p", "pass")) + [""]
    else:
        missing.append("combined book")
    pfa = src / "pass_fail_all.csv"
    if pfa.is_file():
        d = pl.read_csv(pfa, infer_schema_length=None)
        base = d.filter(pl.col("cost") == "base")
        stress = d.filter(pl.col("cost") == "stress").select(
            "book", "window", pl.col("beats_spy").alias("beats_spy_20bp"),
            pl.col("beats_6040").alias("beats_6040_20bp"))
        t = base.join(stress, on=["book", "window"], how="left").select(
            "book", "window", "months", "B_ann_return", "B_sharpe", "spy_ann_return",
            "spy_sharpe", "beats_spy", "6040_ann_return", "6040_sharpe", "beats_6040",
            "beats_spy_20bp", "beats_6040_20bp", "months_without_benchmark")
        L += ["## Pass/fail: every sleeve and the combined book vs SPY and 60/40", "",
              "Rule base_book.must_beat_spy_return_and_sharpe (beat the benchmark on annualized "
              "return AND Sharpe), applied to SPY and to 60/40 SPY/AGG. Version B at 10 bp "
              "(beats_*) and 20 bp (beats_*_20bp); benchmarks gross; monthly, on the months "
              "the book and the benchmark both have (HY's weekly returns compounded to "
              "months).", ""] + md(t) + [""]
    else:
        missing.append("pass/fail for every sleeve")
    rs = [f for f in [ROOT / "reports" / "experiments" / "rule_study" / a.tag / "comparison.csv"]
          if f.is_file()]
    if rs:
        t = pl.read_csv(rs[-1], infer_schema_length=0).filter(
            (pl.col("window") == "test") & (pl.col("cost") == "base_cost"))
        t = t.with_columns(pl.col("sharpe").cast(pl.Float64, strict=False))
        L += ["## Rule study (test window, 10 bp)", ""] + md(t.select(
            "book", "variant", "sharpe", "deflated_sharpe", "max_drawdown", "trades")) + [""]
    else:
        missing.append("rule study")
    ms = ROOT / "reports" / "experiments" / "macro_sizing" / a.tag / "comparison.csv"
    if ms.is_file():
        t = pl.read_csv(ms, infer_schema_length=0).filter(
            pl.col("window").is_in(["test", "final"]) & (pl.col("cost") == "base_cost"))
        t = t.with_columns(pl.col(c).cast(pl.Float64, strict=False) for c in (
            "ann_return", "ann_vol", "sharpe", "deflated_sharpe", "turnover_per_year"))
        L += ["## Macro sizing experiment: all-or-nothing (base) vs graded (10 bp)", "",
              "Base: the approved rule (sleeves.macro.sizing = all_or_nothing: request 1 once "
              "|net| > band). Graded (experiment variant, Nile 2026-12-08; it does not replace "
              "the base): 0 if |net| <= band, else sign(net) x min(1, |net| / (2 x band)). "
              "Deflated Sharpe counts both variants as trials (family macro_sizing).", ""]
        L += md(t.select("book", "window", "variant", "ann_return", "ann_vol", "sharpe",
                         "deflated_sharpe", "turnover_per_year", "trials")) + [""]
    plc = sorted(src.glob("placebo_*.json"))
    if plc:
        rows = []
        for f in plc:
            for w, v in json.loads(f.read_text()).items():
                rows.append({"sleeve": f.stem.replace("placebo_", ""), "window": w, **v})
        pdf = pl.DataFrame(rows)
        L += ["## Placebo (evidence shuffled across dates)", ""] + md(pdf) + [""]
    else:
        missing.append("placebo")
    if ab.is_file() and pl.read_csv(ab).filter(pl.col("sleeve") == "equity").height:
        e = pl.read_csv(ab).filter(pl.col("sleeve") == "equity")
        L += ["## Equity: version A, equal-weight (market cap pending), vs version B", "",
              "Version B: the quant agents' long-only tilt of each name's index weight "
              "(sleeves.equity.tilt), name cap pm.equity.name_cap, monthly. Version A: "
              "equal-weight (market cap pending): equal weight over the same investable names "
              "each month until CUR_MKT_CAP arrives from Bloomberg (Nile 2026-12-08). Index "
              "weights are equal for the same reason, so A is B with every tilt at 1. B at "
              "10 bp (base) and 20 bp (stress); A gross.", ""]
        e = e.with_columns(pl.when(pl.col("version") == "A")
                           .then(pl.lit("A: equal-weight (market cap pending)"))
                           .otherwise(pl.col("version")).alias("version"))
        L += md(e.select("version", "window", "cost", "ann_return", "ann_vol", "sharpe",
                         "max_drawdown", "turnover_per_year")) + [""]
    else:
        missing.append("equity A vs B")
    cov = urep / "equity_coverage.csv"
    if cov.is_file():
        c = pl.read_csv(cov)
        by_year = (c.group_by(pl.col("date").str.slice(0, 4).alias("year")).agg(
            pl.len().alias("months"), pl.col("members").mean().round(1).alias("members_mean"),
            pl.col("investable").mean().round(1).alias("investable_mean"),
            pl.col("share").min().alias("share_min"),
            pl.col("share").median().alias("share_median")).sort("year"))
        L += ["## Equity coverage (point-in-time S&P 500)", "",
              f"Investable share of members per month: min {c['share'].min():.3f}, median "
              f"{c['share'].median():.3f}, max {c['share'].max():.3f} over {c.height} months. "
              "Names without a return that month drop out (survivorship limitation: mostly "
              "delisted names under Bloomberg codes that no other source carries). Months "
              "before the fit window (2017) have little coverage: momentum 12-1 needs a year of "
              "returns. The last month in the file has no next-month return yet (investable "
              "0); 2024 has 11 months because December 2024's next-month return falls in the "
              "sealed year.", ""] + md(by_year) + [""]
    else:
        missing.append("equity coverage")
    L += ["## Limitations", "",
          "- Substitute data where Bloomberg was incomplete: equity returns from Alpaca/FMP "
          "for names 01_Returns_Regime_v2 lacked; FRED OECD monthly yields for international "
          "bonds; DTB3 short rate; ETF benchmarks (SPY, AGG, BNDX). scripts/swap_bloomberg.py "
          "replaces each when the Bloomberg file passes the audit.",
          "- Equity index weights are equal (no market cap pulled).",
          "- HY in monthly series (combined book, pass/fail): HY's weekly weights applied to "
          "daily LF98TRUU returns, compounded by calendar month (sleeves.combined.hy_month, "
          "fixed 2026-12-08; before, weekly returns were bucketed by decision date, one month "
          "early).",
          "- 2025 is sealed: no 2025 data is read; 2026 is reported separately.",
          "- LLM results pending: no Torch run yet; the equity B vs C harness is tested on stub "
          "answers only.",
          "- International bonds and FX use 9 G10 pairs; Mexico unhedged with 26 months.", ""]
    if missing:
        L += ["Not yet available: " + ", ".join(missing) + ".", ""]
    (out / "README.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"-> {out / 'README.md'} (missing: {missing})")


if __name__ == "__main__":
    main()
