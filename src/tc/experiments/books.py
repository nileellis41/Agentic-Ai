"""Books the experiment runner can run. Each book runs its decisions through the LangGraph
graphs (tc.control.event_graph.run_event) under the variant's Rules and register overrides and
returns one row per decision period: date, ret (excess of cash, before costs), turnover.

Registered books:
- synthetic_hy: book H's quant nodes on synthetic weekly evidence and returns (fixed seed), for
  tests of the runner only; never a result.
- the universe sleeves (docs/agents_v2.md section 10) are registered by name and refuse to run
  until their data layer exists (data/parquet/universe/<sleeve>/).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Protocol

import polars as pl

ROOT = Path(__file__).resolve().parents[3]


class BookDataMissingError(FileNotFoundError):
    pass


class Book(Protocol):
    name: str
    periods_per_year: int

    def windows(self) -> dict[str, tuple[date, date]]: ...

    def run(self, rules: Any) -> pl.DataFrame: ...  # noqa: ANN401


@dataclass
class SyntheticHY:
    """Book H's nodes on synthetic weeks; HY and Treasury weekly excess returns drawn with a
    fixed seed (no information: a test fixture for the runner)."""

    name: str = "synthetic_hy"
    periods_per_year: int = 52
    seed: int = 7
    n_weeks: int = 300

    def windows(self) -> dict[str, tuple[date, date]]:
        return {"fit": (date(2016, 1, 1), date(2018, 12, 31)),
                "test": (date(2019, 1, 1), date(2021, 12, 31))}

    def run(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        from datetime import datetime

        from tc.control.regression import hy_weeks, run_hy
        weeks = hy_weeks(self.n_weeks, seed=self.seed, start=datetime(2016, 1, 8, 16, 0))
        rec = run_hy(weeks, rules=rules)
        rng = random.Random(self.seed + 1)
        rows = []
        for w, r in zip(weeks, rec, strict=True):
            hy, tsy = rng.gauss(0.0008, 0.012), rng.gauss(0.0002, 0.004)
            book = r.get("book") or {}
            wt = float(book.get("position", r.get("final_size") or 0.0))
            rows.append({"date": w["decision_ts"].date(), "ret": wt * hy + (1 - wt) * tsy,
                         "turnover": float(book.get("turnover", 0.0))})
        return pl.DataFrame(rows)


SLEEVES = ("equity", "hy", "intl_bonds", "us_rates", "fx", "commodities")
DATA = ROOT / "data" / "parquet" / "universe"


@dataclass
class Sleeve:
    """A universe sleeve's version B (docs/agents_v2.md section 10, tc.agents.sleeves). Runs once
    its panel exists (data/parquet/universe/<sleeve>/panel.parquet); until then it refuses with
    the reason. HY runs as book H (tc.portfolio.engine) once LF98TRUU/LF98OAS are in."""

    name: str
    periods_per_year: int = 12
    data: Path = DATA

    def panel(self) -> pl.DataFrame:
        import decisions
        f = self.data / self.name / "panel.parquet"
        if self.name == "hy" or not f.is_file():
            raise BookDataMissingError(
                f"sleeve {self.name}: no data in {f.parent} (blocked: the Bloomberg files are not "
                "on this machine; reports/universe/audit.md)")
        df = pl.read_parquet(f)
        sealed = int(decisions.get("evaluation.sealed_year"))
        if (df["date"].dt.year() == sealed).any():
            raise ValueError(f"{f}: rows dated in the sealed year {sealed}")
        return df

    def windows(self) -> dict[str, tuple[date, date]]:
        from tc.agents.sleeves import windows
        return windows(self.name)

    def returns(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        from tc.agents.sleeves import decide, sleeve_returns
        panel = self.panel()
        if self.name == "equity":
            panel = equity_inputs(panel)
        return sleeve_returns(panel, decide(panel, self.name, rules), self.name)

    def run(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        return self.returns(rules).select("date", "ret", "turnover")


def llm_names() -> set[str]:
    """The names the LLM covers: the tickers of the text_features filing table."""
    f = ROOT / "data" / "parquet" / "text_features" / "periodic_filings.parquet"
    return set(pl.read_parquet(f, columns=["symbol"])["symbol"].unique().to_list())


def equity_inputs(panel: pl.DataFrame) -> pl.DataFrame:
    """sleeves.equity.universe_set filter; version C adds the text_features answers of the run
    folders in sleeves.equity.llm_answers (pending until a Torch run exists)."""
    import json

    import decisions
    from tc.agents.sleeves import attach_llm_answers, universe_filter
    panel = universe_filter(panel, llm_names())
    if decisions.get("sleeves.equity.version") == "C":
        recs = []
        for run in decisions.get("sleeves.equity.llm_answers"):
            for line in (Path(run) / "node_records.jsonl").open(encoding="utf-8"):
                recs.append(json.loads(line))
        panel = attach_llm_answers(panel, recs)
    return panel


@dataclass
class Combined:
    """The combined book over the sleeves whose data exists (sleeves.combined.*)."""

    members: tuple[str, ...] = ("equity", "intl_bonds", "us_rates", "fx", "commodities")
    name: str = "combined"
    periods_per_year: int = 12
    data: Path = DATA

    def windows(self) -> dict[str, tuple[date, date]]:
        from tc.agents.sleeves import windows
        return windows("other")

    def run(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        from tc.agents.sleeves import MACRO, combine
        rets = {m: Sleeve(m, data=self.data).returns(rules) for m in self.members}
        return combine(rets, scaled=tuple(m for m in self.members if m in MACRO)).select(
            "date", "ret", "turnover")


def get_book(name: str) -> Book:
    if name == "synthetic_hy":
        return SyntheticHY()
    if name in SLEEVES:
        return Sleeve(name, data=DATA)
    if name == "combined":
        return Combined(data=DATA)
    raise KeyError(f"unknown book {name!r}")
