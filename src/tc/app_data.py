"""Data for the local Streamlit app (app/). Pure functions, no Streamlit, so they are tested.

What the app reads:
- graph traces: reports/portfolio/traces/*.parquet (tc.control.trace), one row per graph pass
- book returns: reports/portfolio/books/<book>.parquet, long format: date, series, ret
  ("book" is the strategy; other series are its benchmarks). Written by the book runs.
- agent runs: reports/*_runs.jsonl (agentic analyst transcripts and tool calls)
- every LLM call: data/cache/llm/**.json, indexed to reports/app/llm_index.parquet
Demo traces are synthetic and carry run_id "DEMO-synthetic"; the app labels them on every page.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

DEMO_RUN = "DEMO-synthetic"
PERIODS = {"daily": 252, "weekly": 52}


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @property
    def traces(self) -> Path:
        return self.root / "reports" / "portfolio" / "traces"

    @property
    def books(self) -> Path:
        return self.root / "reports" / "portfolio" / "books"

    @property
    def frozen(self) -> Path:
        return self.root / "reports" / "portfolio" / "frozen.txt"

    @property
    def prereg(self) -> Path:
        return self.root / "docs" / "portfolio_prereg.md"

    @property
    def llm_cache(self) -> Path:
        return self.root / "data" / "cache" / "llm"

    @property
    def llm_index(self) -> Path:
        return self.root / "reports" / "app" / "llm_index.parquet"

    @property
    def bloomberg(self) -> Path:
        # C:\dev\NYU\VIP\Agentic Ai -> C:\dev\NYU\Q2\macro engine\macro_dashboard
        return (self.root.parents[1] / "Q2" / "macro engine" / "macro_dashboard" / "data"
                / "manual" / "bloomberg")


# --- traces -----------------------------------------------------------------------------------


def load_traces(paths: AppPaths) -> pl.DataFrame:
    files = sorted(paths.traces.glob("*.parquet")) if paths.traces.exists() else []
    if not files:
        return pl.DataFrame()
    df = pl.concat([pl.read_parquet(f) for f in files], how="vertical_relaxed")
    return df.with_columns(pl.col("run_id").str.starts_with("DEMO").alias("is_demo"))


def trace_summary(traces: pl.DataFrame) -> pl.DataFrame:
    """Per run and book: passes, gate pass rate, trades, and how each no-trade arose."""
    if traces.is_empty():
        return traces
    return (
        traces.group_by("run_id", "book", "rules_off")
        .agg(
            pl.len().alias("passes"),
            pl.col("gate_passed").mean().alias("gate_pass_rate"),
            (pl.col("final_size") > 0).sum().alias("positions"),
            pl.col("no_trade").drop_nulls().value_counts().alias("no_trade_reasons"),
        )
        .sort("run_id", "book")
    )


# --- book returns -----------------------------------------------------------------------------


def load_books(paths: AppPaths) -> pl.DataFrame:
    files = sorted(paths.books.glob("*.parquet")) if paths.books.exists() else []
    if not files:
        return pl.DataFrame()
    frames = [pl.read_parquet(f).with_columns(pl.lit(f.stem).alias("book_id")) for f in files]
    return pl.concat(frames, how="vertical_relaxed").sort("book_id", "series", "date")


def curves(book: pl.DataFrame) -> pl.DataFrame:
    """Growth of 1 and drawdown per series."""
    return (
        book.sort("date")
        .with_columns(((1 + pl.col("ret")).cum_prod().over("series")).alias("growth"))
        .with_columns(
            (pl.col("growth") / pl.col("growth").cum_max().over("series") - 1).alias("drawdown")
        )
    )


def stats(ret: pl.Series, *, periods: int) -> dict[str, float | int | None]:
    r = ret.drop_nulls()
    n = r.len()
    if n < 2:
        return {"n": n, "ann_return": None, "ann_vol": None, "sharpe": None, "max_dd": None}
    growth = (1 + r).cum_prod()
    years = n / periods
    total = float(growth[-1])
    ann_return = total ** (1 / years) - 1 if total > 0 else -1.0
    sd = float(r.std())
    ann_vol = sd * math.sqrt(periods)
    sharpe = float(r.mean()) / sd * math.sqrt(periods) if sd > 0 else None
    max_dd = float((growth / growth.cum_max() - 1).min())
    return {"n": n, "ann_return": ann_return, "ann_vol": ann_vol, "sharpe": sharpe,
            "max_dd": max_dd}


# --- freeze and data status -------------------------------------------------------------------


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_status(paths: AppPaths) -> dict[str, Any]:
    now = sha256(paths.prereg) if paths.prereg.exists() else None
    if not paths.frozen.exists():
        return {"frozen": False, "prereg_sha": now, "matches": None}
    recorded = {}
    for line in paths.frozen.read_text(encoding="utf-8").splitlines():
        if "  " in line:
            h, name = line.split("  ", 1)
            recorded[name.strip()] = h.strip()
    want = recorded.get("docs/portfolio_prereg.md")
    return {"frozen": True, "prereg_sha": now, "matches": want == now if want else None}


def book_status(paths: AppPaths) -> pl.DataFrame:
    """Per book: panel written, frozen, fit, gate result (files of tc.portfolio.engine)."""
    import json

    out = paths.root / "reports" / "portfolio"
    panels = paths.root / "data" / "parquet" / "portfolio"
    rows = []
    for b in ("F2", "F", "M", "H", "E", "O"):
        gate = out / f"gate_{b}.json"
        g = json.loads(gate.read_text(encoding="utf-8"))["passed"] if gate.exists() else None
        data = (panels / f"panel_{b}.parquet").exists() or b in ("F2", "F", "M")
        rows.append({"portfolio": BOOKS[b]["name"], "role": BOOKS[b]["role"], "data": data,
                     "frozen": (out / f"frozen_{b}.json").exists(),
                     "fit": (out / f"fit_{b}.json").exists(),
                     "gate": "not run" if g is None else ("passed" if g else "FAILED")})
    return pl.DataFrame(rows)


# Plain-language catalog used on every page (letters are only file names).
BOOKS: dict[str, dict[str, str]] = {
    "F2": {"name": "Stock-picking v2: enhanced index",
           "holds": "All 95 large US stocks, fully invested, close to their market-cap weights.",
           "how": "Starts from market-cap weights and leans toward stocks with strong momentum, "
                  "high gross profitability and high earnings yield, compared only with stocks "
                  "in the same sector. Sector weights stay at the index's. No cash, no risk cap: "
                  "risk control is the LLM's job later. Versions: the tilt (primary), a "
                  "concentrated 40-stock book, and the tilt plus earnings surprise.",
           "role": "Core candidate: must beat SPY on return and Sharpe"},
    "F": {"name": "Stock-picking v1: factor book with risk cap",
          "holds": "Up to 30 of 95 large US stocks (11 sectors), plus cash.",
          "how": "Ranks stocks by momentum (rising for the past year) and low volatility "
                 "(calm price history), holds the top 30, sizes calmer stocks larger, and keeps "
                 "total risk near 10% a year by moving the rest to cash.",
          "role": "Core portfolio candidate"},
    "M": {"name": "Balanced multi-asset portfolio",
          "holds": "US stocks, Treasury bonds, inflation-linked bonds, corporate bonds, "
                   "high-yield bonds and gold, plus cash.",
          "how": "Gives each asset the same share of risk (calmer assets get more money), halves "
                 "any asset in a downtrend, and keeps total risk near 8% a year.",
          "role": "Core portfolio candidate"},
    "H": {"name": "High-yield credit portfolio",
          "holds": "High-yield corporate bonds, switching into Treasuries when risk rises.",
          "how": "Reads credit spreads, trend and market fear (VIX, MOVE) each week.",
          "role": "Credit sleeve; waits for the Bloomberg data"},
    "E": {"name": "Earnings follow-through trades",
          "holds": "One stock for one day after its earnings release.",
          "how": "Bets that a big earnings-day move continues the next day.",
          "role": "Event study (reported, not the portfolio)"},
    "O": {"name": "Earnings options trades",
          "holds": "Options straddles / iron flies around earnings.",
          "how": "Buys or sells volatility when the forecast move differs from the price.",
          "role": "Event study (reported, not the portfolio)"},
}
BOOK_LABELS = {k: v["name"] for k, v in BOOKS.items()}
VERSIONS = {
    "A (static)": ("Static", "Holds the assets with fixed simple weights; no rules. "
                   "Rebalances only when weights drift too far."),
    "B (quant)": ("Quant rules", "The same assets managed by the quantitative rules above."),
    "C (LLM)": ("Quant rules + LLM risk manager", "The LLM reads news, filings and Fed text "
                "and may only cut positions, trim risk or rebalance early. Not run yet."),
}
SERIES_LABELS = {"A (static)": "Static", "B (quant)": "Quant rules", "book": "Quant rules",
                 "V1": "Enhanced index (primary)", "Enhanced V1": "Enhanced index (primary)",
                 "V2": "Concentrated 40 stocks", "Enhanced V2": "Concentrated 40 stocks",
                 "V3": "Enhanced + earnings surprise",
                 "Enhanced V3": "Enhanced + earnings surprise",
                 "A2": "Cap-weighted 95 (no signals)",
                 "Cap-weighted 95": "Cap-weighted 95 (no signals)",
                 "A": "Equal weight 95",
                 "SPY": "S&P 500 (SPY)", "60/40": "60/40 stocks/bonds",
                 "A1 100% HY": "100% high yield"}
PERIOD_LABELS = {"calibration": "Calibration years (rules were designed knowing these)",
                 "test": "Test 2020-2024 (pass/fail decided here)",
                 "final": "2026 so far (fresh data, scored once)", "fit": "Fit years"}


def split_book_id(book_id: str) -> tuple[str, str, str]:
    """'F_test' -> ('F', 'test', ''); 'E_test_ungated' -> ('E', 'test', 'ungated');
    'F2V1_test' -> ('F2', 'test', 'V1')."""
    if book_id.startswith("F2V"):
        variant, _, period = book_id[2:].partition("_")
        return "F2", period, variant
    parts = book_id.split("_", 2)
    return parts[0], parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else ""


def book_title(book_id: str) -> str:
    b, period, extra = split_book_id(book_id)
    name = BOOK_LABELS.get(b, b)
    per = PERIOD_LABELS.get(period, period).split(" (")[0]
    return f"{name}: {per}" + (f" ({extra})" if extra else "")


def run_summaries(paths: AppPaths) -> pl.DataFrame:
    """One row per (run, series) from reports/portfolio/runs/*.json (held books F and M)."""
    import json

    runs = paths.root / "reports" / "portfolio" / "runs"
    rows = []
    for f in sorted(runs.glob("*.json")) if runs.exists() else []:
        s = json.loads(f.read_text(encoding="utf-8"))
        book = s.get("book") or s["run"].split("_")[0]
        gate = s.get("gate", {}).get("passed") if book != "F2" else s.get("pass")
        primary = "V1" if book == "F2" else "B (quant)"
        for name, x in s.get("series", {}).items():
            if "sharpe" not in x:
                continue
            rows.append({"portfolio": BOOK_LABELS.get(book, book),
                         "period": PERIOD_LABELS.get(s["period"], s["period"]).split(" (")[0],
                         "dates": " to ".join(s["window"]),
                         "version": SERIES_LABELS.get(name, name),
                         "ann_return": x["ann_return"], "sharpe": x["sharpe"],
                         "max_dd": x["max_dd"],
                         "passed its bar": (None if gate is None or name != primary
                                            else ("passed" if gate else "failed"))})
    return pl.DataFrame(rows) if rows else pl.DataFrame()


BLOOMBERG_FILES = ("LF98TRUU.csv", "LF98OAS.csv", "LUACTRUU.csv", "LUACOAS.csv", "MOVE.csv")


def bloomberg_status(paths: AppPaths) -> pl.DataFrame:
    rows = []
    for name in BLOOMBERG_FILES:
        f = paths.bloomberg / name
        n = sum(1 for _ in f.open(encoding="utf-8")) - 1 if f.exists() else None
        rows.append({"file": name, "present": f.exists(), "rows": n})
    return pl.DataFrame(rows)


# --- agent runs (LLM transcripts) -------------------------------------------------------------


def agent_run_files(paths: AppPaths) -> list[Path]:
    return sorted((paths.root / "reports").glob("*_runs.jsonl"))


def load_agent_runs(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def agent_runs_table(runs: list[dict[str, Any]]) -> pl.DataFrame:
    rows = []
    for i, r in enumerate(runs):
        out = r.get("output") or {}
        rows.append({
            "i": i, "symbol": r.get("symbol"), "decision_ts": r.get("decision_ts"),
            "model": r.get("model"), "variant": r.get("variant"),
            "steps": r.get("steps"), "tool_calls": len(r.get("tool_calls") or []),
            "score": out.get("score"), "confidence": out.get("confidence"),
            "guidance": out.get("guidance_change"), "failure": r.get("failure"),
            "output_tokens": r.get("output_tokens"),
        })
    return pl.DataFrame(rows, infer_schema_length=None)


# --- every LLM call (disk cache) --------------------------------------------------------------


def _parse_cache_file(f: Path) -> dict[str, Any] | None:
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        body = json.loads(d["body"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    meta = d.get("meta", {})
    version = meta.get("version", "")
    return {
        "key": f.stem, "fetched_at": meta.get("fetched_at"),
        "model": body.get("model_version") or version.split("|")[0],
        "settings": version, "prompt_hash": (meta.get("params") or {}).get("prompt_hash"),
        "input_tokens": body.get("input_tokens"), "output_tokens": body.get("output_tokens"),
        "cache_read_tokens": body.get("cache_read_tokens"),
        "finish_reason": body.get("finish_reason"), "text": body.get("text"),
    }


def llm_index(paths: AppPaths, *, rebuild: bool = False) -> pl.DataFrame:
    """Index of every cached LLM call. Rebuilt when the number of cache files changes."""
    files = sorted(paths.llm_cache.rglob("*.json")) if paths.llm_cache.exists() else []
    if paths.llm_index.exists() and not rebuild:
        idx = pl.read_parquet(paths.llm_index)
        if idx.height == len(files):
            return idx
    rows = [r for f in files if (r := _parse_cache_file(f)) is not None]
    schema = {"key": pl.Utf8, "fetched_at": pl.Utf8, "model": pl.Utf8, "settings": pl.Utf8,
              "prompt_hash": pl.Utf8, "input_tokens": pl.Int64, "output_tokens": pl.Int64,
              "cache_read_tokens": pl.Int64, "finish_reason": pl.Utf8, "text": pl.Utf8}
    idx = pl.DataFrame(rows, schema=schema).with_columns(
        pl.col("fetched_at").str.to_datetime(time_zone="UTC", strict=False)
    )
    paths.llm_index.parent.mkdir(parents=True, exist_ok=True)
    idx.write_parquet(paths.llm_index)
    return idx


# --- demo traces ------------------------------------------------------------------------------


def demo_traces(n: int = 60, seed: int = 7) -> pl.DataFrame:
    """Synthetic events through the REAL equity and HY graphs, so the Process page has something
    to show before any book is run. Every row is run_id DEMO-synthetic. Not a result."""
    import random

    from tc.agents.books import columns, make_highvol_gate, make_nodes
    from tc.agents.cases import Scaler
    from tc.agents.pm import PMParams
    from tc.control.event_graph import Rules, run_event
    from tc.control.trace import SCHEMA, trace_row

    rng = random.Random(seed)

    def unit(book: str) -> Scaler:
        cols = columns(book)  # type: ignore[arg-type]
        return Scaler(mean=dict.fromkeys(cols, 0.0), std=dict.fromkeys(cols, 1.0),
                      n=dict.fromkeys(cols, 0), window=("synthetic", "synthetic"))

    rows = []
    eq = make_nodes("equity", unit("equity"), PMParams(book="equity", band=0.6),
                    make_highvol_gate(18.0), asof_col="decision_ts")
    t0 = datetime(2024, 1, 2, 16, 0)
    for i in range(n):
        ts = t0 + timedelta(days=3 * i)
        drift = rng.gauss(0, 1)
        ev = {"decision_ts": ts, "vix": rng.uniform(12, 32), "rv_20": rng.uniform(0.01, 0.04),
              **{c: drift + rng.gauss(0, 0.8) for c in columns("equity")}}
        if rng.random() < 0.1:
            ev["sue"] = None
        st = run_event(eq, Rules(), ev)
        rows.append(trace_row(st, book="E", event_id=f"DEMO-{i:03d}", decision_ts=ts,
                              run_id=DEMO_RUN, rules=Rules()))
    hy = make_nodes("hy", unit("hy"), PMParams(book="hy", band=0.5), make_highvol_gate(0.0),
                    asof_col="decision_ts")
    prev = 1.0
    for i in range(n):
        ts = t0 + timedelta(weeks=i)
        stress = math.sin(i / 8) + rng.gauss(0, 0.4)
        ev = {"decision_ts": ts, "prev_weight": prev, "spread_level": stress,
              "spread_chg_4w": stress, "hy_trend": -stress, "vix_chg_4w": stress,
              "vix_level": stress, "move_level": stress if i % 5 else None}
        rules = Rules(highvol_gate=False)
        st = run_event(hy, rules, ev)
        prev = st["final_size"]
        rows.append(trace_row(st, book="H", event_id=f"DEMO-W{i:03d}", decision_ts=ts,
                              run_id=DEMO_RUN, rules=rules))
    return pl.DataFrame(rows, schema=SCHEMA)
