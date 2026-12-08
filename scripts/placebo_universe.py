"""B5 placebo for one sleeve (evaluation.placebo_draws draws; evidence shuffled across dates,
outcomes fixed). Writes reports/universe_report/placebo_<sleeve>.json (derived numbers only).

    uv run python scripts/placebo_universe.py us_rates
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from tc.agents.sleeves import windows
from tc.control.event_graph import Rules
from tc.experiments.books import get_book
from tc.experiments.evaluate import placebo

ROOT = Path(__file__).resolve().parents[1]


def hy_placebo(book, wins: dict) -> dict:  # noqa: ANN001
    """HY: book H's evidence columns shuffled across weeks, outcomes fixed."""
    import decisions
    import polars as pl

    from tc.agents.books import columns
    from tc.experiments.evaluate import shuffle_evidence, summarize
    from tc.experiments.metrics import series_stats
    cols = columns("hy")
    panel = book.panel().with_columns(pl.lit("HY").alias("instrument"))

    def sharpes(p: pl.DataFrame) -> dict:
        r = book.returns(Rules(), p.drop("instrument"))
        out = {}
        for w, (a, b) in wins.items():
            x = r.filter((pl.col("date") >= a) & (pl.col("date") <= b))
            out[w] = series_stats(x["ret"].to_numpy(), x["turnover"].to_numpy(), 52,
                                  0.0).get("sharpe")
        return out
    n = int(decisions.get("evaluation.placebo_draws"))
    return summarize(sharpes(panel), [sharpes(shuffle_evidence(panel, cols, k))
                                      for k in range(n)])


def main() -> None:
    name = sys.argv[1]
    book = get_book(name)
    wins = {w: v for w, v in windows(name).items() if w != "fit"}
    out = hy_placebo(book, wins) if name == "hy" else         placebo(book.panel(), name, Rules(), wins, book.periods_per_year)
    f = ROOT / "reports" / "universe_report" / "substitute" / f"placebo_{name}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, indent=1, default=str))
    print(name, out)


if __name__ == "__main__":
    main()
