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


def main() -> None:
    name = sys.argv[1]
    book = get_book(name)
    out = {w: placebo(book.panel(), name, Rules(), win, book.periods_per_year)
           for w, win in windows(name).items() if w != "fit"}
    f = ROOT / "reports" / "universe_report" / f"placebo_{name}.json"
    f.write_text(json.dumps(out, indent=1, default=str))
    print(name, out)


if __name__ == "__main__":
    main()
