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

import os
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
# TC_UNIVERSE_DIR: another data directory (a swap test builds into its own; Nile 2026-12-08, 6)
DATA = Path(os.environ.get("TC_UNIVERSE_DIR") or ROOT / "data" / "parquet" / "universe")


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

    def returns(self, rules: Any, panel: pl.DataFrame | None = None,  # noqa: ANN401
                fitted: tuple[Any, float] | None = None) -> pl.DataFrame:
        """`panel`/`fitted`: the prepared panel and its fit, loaded once and reused across rule
        variants (tc.experiments.resumable); None: load and fit here."""
        from tc.agents.sleeves import decide, sleeve_returns
        if panel is None:
            panel = self.prepared_panel()
        return sleeve_returns(panel, decide(panel, self.name, rules, fitted), self.name)

    def prepared_panel(self) -> pl.DataFrame:
        panel = self.panel()
        return equity_inputs(panel) if self.name == "equity" else panel

    def run(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        return self.returns(rules).select("date", "ret", "turnover")


@dataclass
class HYSleeve:
    """HY version B (agents_v2 section 6): book H's quant nodes, one graph pass per week, the
    HY weight carried from week to week; return = w x HY + (1 - w) x Treasury - cash
    (sleeves.return_series.hy; Treasury leg sleeves.hy_treasury_leg)."""

    name: str = "hy"
    periods_per_year: int = 52
    data: Path = DATA

    def panel(self) -> pl.DataFrame:
        f = self.data / "hy" / "panel.parquet"
        if not f.is_file():
            raise BookDataMissingError(f"sleeve hy: no data in {f.parent}")
        return pl.read_parquet(f)

    def windows(self) -> dict[str, tuple[date, date]]:
        from tc.agents.sleeves import windows
        return windows("hy")

    @staticmethod
    def with_ts(panel: pl.DataFrame) -> pl.DataFrame:
        from tc.agents.sleeves import _ts
        return panel.with_columns(pl.col("date").map_elements(
            _ts, return_dtype=pl.Datetime).alias("decision_ts"))

    def fit(self, panel: pl.DataFrame) -> tuple[Any, float]:
        """(scaler, band) from the fit window of `panel` (with decision_ts); reads no rule and
        no outcome column."""
        from tc.agents.books import columns, specs
        from tc.agents.cases import build_case, fit_scaler
        from tc.agents.pm import fit_band
        from tc.agents.sleeves import _ts
        a, b = self.windows()["fit"]
        bull, bear = specs("hy")
        pit = panel.drop("hy_ret_next", "ust_ret_next", "cash_next")
        scaler = fit_scaler(pit, columns("hy"), ts_col="decision_ts", start=_ts(a), end=_ts(b))
        fit_rows = pit.filter((pl.col("date") >= a) & (pl.col("date") <= b)).to_dicts()
        band = fit_band(fit_rows, lambda r: build_case("bull", r, bull, scaler, r["decision_ts"]),
                        lambda r: build_case("bear", r, bear, scaler, r["decision_ts"]))
        return scaler, band

    def returns(self, rules: Any, panel: pl.DataFrame | None = None,  # noqa: ANN401
                fitted: tuple[Any, float] | None = None) -> pl.DataFrame:
        """`fitted`: fit(panel) computed once and reused across rule variants; None: fit here."""
        from tc.agents.books import make_highvol_gate, make_nodes
        from tc.agents.pm import PMParams
        from tc.control.event_graph import run_event
        panel = self.with_ts(self.panel() if panel is None else panel)
        scaler, band = self.fit(panel) if fitted is None else fitted
        pit = panel.drop("hy_ret_next", "ust_ret_next", "cash_next")
        nodes = make_nodes("hy", scaler, PMParams(book="hy", band=band), make_highvol_gate(0.0),
                           asof_col="decision_ts")
        rules = rules.model_copy(update={"highvol_gate": False})
        held, out = 1.0, []
        for e, r in zip(pit.to_dicts(), panel.iter_rows(named=True), strict=True):
            e["prev_weight"] = held
            st = run_event(nodes, rules, e)
            d = st.get("decision")
            w = float(st.get("final_size") or 0.0) if d is not None else held
            out.append({"date": r["date"], "ret": w * r["hy_ret_next"] + (1 - w) *
                        r["ust_ret_next"] - r["cash_next"], "turnover": abs(w - held),
                        "net": d.net if d is not None else 0.0, "weight": w})
            held = w
        return pl.DataFrame(out)

    def run(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        return self.returns(rules).select("date", "ret", "turnover")


@dataclass
class EquityStandIn:
    """Equity sleeve stand-in (sleeves.equity.stand_in, confirm): 01_Returns_Regime_v2 and
    02_Estimates_v2 fail the audit and SPXT was not returned, so version B cannot run; the
    combined book holds SPY (Alpaca adjusted closes, data/parquet/core_bars, read only) in
    excess of cash, monthly. Passive: no agents, no turnover."""

    name: str = "equity"
    periods_per_year: int = 12
    data: Path = DATA

    def windows(self) -> dict[str, tuple[date, date]]:
        from tc.agents.sleeves import windows
        return windows("other")

    def returns(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        import decisions
        sealed = int(decisions.get("evaluation.sealed_year"))
        spy = (pl.read_parquet(ROOT / "data" / "parquet" / "core_bars" / "SPY.parquet")
               .filter(pl.col("date").dt.year() != sealed).sort("date")
               .with_columns(pl.col("date").dt.month_end().alias("me"))
               .group_by("me", maintain_order=True).last().sort("me"))
        cash = (pl.read_parquet(self.data / "hy" / "panel.parquet")
                .with_columns(pl.col("date").dt.month_end().alias("me"))
                .group_by("me").agg((pl.col("cash_next") * 52 / 12).last().alias("cash")))
        df = spy.with_columns((pl.col("close").shift(-1) / pl.col("close") - 1).alias("r"),
                              pl.col("me").shift(-1).alias("next"))
        df = df.filter(pl.col("next") == pl.col("me").dt.offset_by("1mo").dt.month_end())
        df = df.join(cash, on="me", how="left")
        return df.select(pl.col("me").alias("date"),
                         (pl.col("r") - pl.col("cash").fill_null(0.0)).alias("ret"),
                         pl.lit(0.0).alias("turnover"), pl.lit(0.0).alias("net"))

    def run(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        return self.returns(rules).select("date", "ret", "turnover")


def hy_monthly(weekly: pl.DataFrame, daily: pl.DataFrame | None = None) -> pl.DataFrame:
    """HY's monthly series (sleeves.combined.hy_month, Nile 2026-12-08): each weekly HY weight
    (weekly: date = trade date, weight, turnover, net; HYSleeve.returns) is held from the day
    after its trade date to the end of the next calendar week (the window of hy_ret_next) and
    applied to daily returns: w x LF98TRUU + (1 - w) x 5Y Treasury - cash, cash = the week's
    cash (DTB3 / 52 at the trade date, as cash_next) spread evenly over its holding days
    (Treasury and cash legs: Claude's, not Nile's). Days are compounded by calendar month, and
    month M is labelled at the previous month-end, as every monthly series holds the next
    month's return. A label in the sealed year is dropped. Turnover is charged in the month of
    the holding period's first day.
    daily: date, hy_r, ust_r, short (data/parquet/universe/hy/daily.parquet when None)."""
    import decisions
    if daily is None:
        f = DATA / "hy" / "daily.parquet"
        if not f.is_file():
            raise BookDataMissingError(f"{f}: no daily HY file (scripts/build_universe.py)")
        daily = pl.read_parquet(f)
    sealed = int(decisions.get("evaluation.sealed_year"))
    wk = pl.col("date").dt.truncate("1w")
    trades = (weekly.select("date", "weight", "turnover", "net").sort("date")
              .with_columns((wk + pl.duration(days=7)).alias("hold_week")))
    days = daily.sort("date").with_columns(wk.alias("hold_week"))
    short_at_trade = daily.sort("date").select(pl.col("date").alias("trade_date"), "short")
    held = (days.join(trades.rename({"date": "trade_date"}), on="hold_week", how="inner")
            .sort("date")
            .join_asof(short_at_trade, left_on="trade_date", right_on="trade_date",
                       strategy="backward", suffix="_trade")
            .with_columns(pl.len().over("trade_date").alias("n_days")))
    if held["hy_r"].null_count() or held["ust_r"].null_count():
        raise ValueError("hy_monthly: a holding day without a daily return")
    held = held.with_columns(
        (pl.col("weight") * pl.col("hy_r") + (1 - pl.col("weight")) * pl.col("ust_r")
         - pl.col("short_trade") / 100 / 52 / pl.col("n_days")).alias("r"),
        pl.col("date").dt.month_start().alias("m"))
    first = held.group_by("trade_date", maintain_order=True).agg(pl.col("m").min().alias("m"),
                                            pl.col("turnover").first(), pl.col("net").first())
    rets = held.group_by("m", maintain_order=True).agg(((pl.col("r") + 1).product() - 1).alias("ret"))
    costs = first.sort("trade_date").group_by("m", maintain_order=True).agg(pl.col("turnover").sum(),
                                                       pl.col("net").last())
    out = (rets.join(costs, on="m", how="left")
           .with_columns(pl.col("turnover").fill_null(0.0),
                         (pl.col("m") - pl.duration(days=1)).alias("date"))
           .filter(pl.col("date").dt.year() != sealed)
           .select("date", "ret", "turnover", "net").sort("date"))
    return out


def to_monthly(name: str, r: pl.DataFrame) -> pl.DataFrame:
    """A sleeve's return series on the monthly convention (month-end row = next month's
    return): HY through hy_monthly; monthly sleeves dated at their month end."""
    if name == "hy":
        return hy_monthly(r)
    return r.with_columns(pl.col("date").dt.month_end())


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

    members: tuple[str, ...] = ("equity", "hy", "us_rates", "intl_bonds", "fx", "commodities")
    name: str = "combined"
    periods_per_year: int = 12
    data: Path = DATA

    def windows(self) -> dict[str, tuple[date, date]]:
        from tc.agents.sleeves import windows
        return windows("other")

    def run(self, rules: Any) -> pl.DataFrame:  # noqa: ANN401
        from tc.agents.sleeves import MACRO, combine
        rets = {}
        for m in self.members:
            book = get_book(m)
            r = book.returns(rules)
            rets[m] = to_monthly(m, r)
        return combine(rets, scaled=tuple(m for m in self.members if m in MACRO)).select(
            "date", "ret", "turnover")


def get_book(name: str) -> Book:
    if name == "synthetic_hy":
        return SyntheticHY()
    if name == "hy":
        return HYSleeve(data=DATA)
    if name == "equity" and not (DATA / "equity" / "panel.parquet").is_file() \
            and (DATA / "hy" / "panel.parquet").is_file():
        return EquityStandIn(data=DATA)
    if name in SLEEVES:
        return Sleeve(name, data=DATA)
    if name == "combined":
        return Combined(data=DATA)
    raise KeyError(f"unknown book {name!r}")
