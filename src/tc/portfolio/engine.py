"""Book pipeline: panel -> freeze -> fit -> graph (gate, Bull || Bear, PM, Risk, Audit) -> returns.

The order of docs/portfolio_prereg.md is enforced in code:
1. `freeze` hashes this book's config block, prereg sections 0 + the book's section and the agent
   code. Each book freezes alone, so book H can wait for the Bloomberg pull.
2. `fit` reads only point-in-time columns (outcome columns are dropped before it sees the panel)
   and sets the stated statistics: scaler (fit-window mean/std), band (median |net|), the VIX gate
   threshold (daily VIX median) and, for options, the implied/historical ratio threshold.
3. `run` scores one window. It refuses if any frozen hash changed, if the window touches 2025,
   if the final (2026) window is asked for before the book's gate passed, or if a rules on/off
   run is asked for before the primary run of that window exists.
The graph decides; the outcome columns are joined only after every decision is made.

Every tunable value comes from the decision register (book_builder.<B>.*, pm.<book>.*, and
evaluation.costs_bp / costs_bp_stress for costs); config/portfolio.yaml keeps only paths and each
book's data contract. A tunable left in the yaml is refused.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import numpy as np
import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict, field_validator

import decisions
from tc.agents.books import columns, make_highvol_gate, make_nodes
from tc.agents.cases import Scaler, fit_scaler
from tc.agents.pm import PMParams, fit_band
from tc.control.event_graph import Rules, run_event
from tc.control.trace import trace_row, write_traces

BookId = Literal["E", "O", "H"]
Period = Literal["fit", "test", "final"]
SEALED_YEAR = 2025
FROZEN_CODE = (
    "src/tc/agents/books.py",
    "src/tc/agents/pm.py",
    "src/tc/agents/cases.py",
    "src/tc/agents/bull.py",
    "src/tc/agents/bear.py",
    "src/tc/control/event_graph.py",
    "src/tc/portfolio/engine.py",
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FinalGate(_Strict):
    period: Period
    min_mean: float
    min_t: float | None
    stress_min_mean: float | None
    min_trades: int


class PassTest(_Strict):
    benchmark: str
    block_weeks: int
    p_max: float
    n_boot: int
    seed: int


class BookCfg(_Strict):
    book: Literal["equity", "options", "hy"]
    prereg_section: str
    periods_per_year: int
    windows: dict[Period, tuple[date, date]]
    vix_gate_window: tuple[date, date] | None
    ratio_gate: bool
    band_on_gated: bool
    pm: dict[str, float | str]
    gross_cap: float | None
    outcome: dict[str, str]
    sign_short: bool
    stress_outcome: dict[str, str] | None = None
    cost_bp: float
    stress_cost_bp: float
    final_gate: FinalGate | None
    pass_test: PassTest | None = None
    variants: list[Literal["primary", "ungated"]]

    @field_validator("windows")
    @classmethod
    def _no_sealed_year(cls, v: dict[str, tuple[date, date]]) -> dict[str, tuple[date, date]]:
        for name, (a, b) in v.items():
            if a > b:
                raise ValueError(f"window {name}: start after end")
            if a.year <= SEALED_YEAR <= b.year:
                raise ValueError(f"window {name} touches the sealed year {SEALED_YEAR}")
        return v

    def outcome_columns(self) -> list[str]:
        cols = list(self.outcome.values())
        if self.stress_outcome:
            cols += list(self.stress_outcome.values())
        return sorted(set(cols))


class PortfolioCfg(_Strict):
    panels_dir: Path
    out_dir: Path
    prereg: Path
    books: dict[BookId, BookCfg]


# Book fields read from the register (book_builder.<B>.<field>), never from the yaml.
REGISTER_FIELDS = ("windows", "vix_gate_window", "ratio_gate", "band_on_gated", "gross_cap",
                   "final_gate", "pass_test", "variants")
PM_KEYS = {"equity": ("daily_risk", "vol_col", "name_cap"), "options": ("premium_at_risk",),
           "hy": ("max_change",)}
COSTS_FROM = ("evaluation", "in_outcome_columns")


class RegisterFieldInYamlError(ValueError):
    pass


def book_from_register(bid: str, raw: dict[str, Any]) -> dict[str, Any]:
    """One book's yaml block (data contract) plus its register values."""
    moved = sorted(set(raw) & {*REGISTER_FIELDS, "pm", "cost_bp", "stress_cost_bp"})
    if moved:
        raise RegisterFieldInYamlError(
            f"books.{bid}: {moved} live in config/decisions.yaml, not config/portfolio.yaml")
    out = dict(raw)
    for f in REGISTER_FIELDS:
        out[f] = decisions.get(f"book_builder.{bid}.{f}")
    out["pm"] = {k: decisions.get(f"pm.{raw['book']}.{k}") for k in PM_KEYS[raw["book"]]}
    costs = decisions.get(f"book_builder.{bid}.costs")
    if costs not in COSTS_FROM:
        raise ValueError(f"book_builder.{bid}.costs must be one of {COSTS_FROM}: {costs!r}")
    if costs == "evaluation":
        out["cost_bp"] = decisions.get("evaluation.costs_bp")
        out["stress_cost_bp"] = decisions.get("evaluation.costs_bp_stress")
    else:  # costs already inside the outcome columns
        out["cost_bp"] = out["stress_cost_bp"] = 0.0
    return out


def load_portfolio_cfg(path: Path) -> PortfolioCfg:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw["books"] = {b: book_from_register(b, v) for b, v in raw["books"].items()}
    return PortfolioCfg.model_validate(raw)


@dataclass(frozen=True)
class Ctx:
    """Resolved paths for one project root (tests use a temp root)."""

    root: Path
    cfg: PortfolioCfg
    cfg_path: Path

    def p(self, rel: Path | str) -> Path:
        return self.root / rel

    @property
    def panels(self) -> Path:
        return self.p(self.cfg.panels_dir)

    @property
    def out(self) -> Path:
        return self.p(self.cfg.out_dir)


# --- freeze -----------------------------------------------------------------------------------


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def prereg_sections(text: str, heads: tuple[str, ...]) -> str:
    """The text of every '## ' section whose heading starts with one of `heads`."""
    out, keep = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            keep = any(line.startswith(h) for h in heads)
        if keep:
            out.append(line)
    if not out:
        raise ValueError(f"prereg has no section {heads}")
    return "\n".join(out)


def freeze_hashes(ctx: Ctx, bid: BookId) -> dict[str, str]:
    bc = ctx.cfg.books[bid]
    text = ctx.p(ctx.cfg.prereg).read_text(encoding="utf-8")
    hashes = {
        f"prereg {bc.prereg_section} + ## 0.": _sha(
            prereg_sections(text, ("## 0.", bc.prereg_section)).encode()
        ),
        f"config books.{bid}": _sha(bc.model_dump_json().encode()),
    }
    for f in FROZEN_CODE:
        hashes[f] = _sha(ctx.p(f).read_bytes())
    return hashes


def frozen_path(ctx: Ctx, bid: BookId) -> Path:
    return ctx.out / f"frozen_{bid}.json"


def freeze(ctx: Ctx, bid: BookId) -> Path:
    path = frozen_path(ctx, bid)
    if path.exists():
        raise FrozenError(f"book {bid} is already frozen ({path}); a change needs a new prereg")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "book": bid,
                "frozen_at": datetime.now().isoformat(timespec="seconds"),
                "hashes": freeze_hashes(ctx, bid),
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    return path


class FrozenError(RuntimeError):
    pass


def check_frozen(ctx: Ctx, bid: BookId) -> None:
    path = frozen_path(ctx, bid)
    if not path.exists():
        raise FrozenError(f"book {bid} is not frozen: run `freeze` first")
    want = json.loads(path.read_text(encoding="utf-8"))["hashes"]
    now = freeze_hashes(ctx, bid)
    changed = sorted(k for k in want if want[k] != now.get(k))
    if changed:
        raise FrozenError(f"book {bid}: frozen inputs changed since the freeze: {changed}")


# --- panel ------------------------------------------------------------------------------------


def load_panel(ctx: Ctx, bid: BookId) -> pl.DataFrame:
    bc = ctx.cfg.books[bid]
    path = ctx.panels / f"panel_{bid}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path}: book {bid}'s data step has not written its panel yet")
    df = pl.read_parquet(path)
    need = {"event_id", "decision_ts", "exit_date", *columns(bc.book), *bc.outcome_columns()}
    if bc.book == "equity":
        need.add(str(bc.pm["vol_col"]))
    if bc.vix_gate_window:
        need.add("vix")
    missing = sorted(need - set(df.columns))
    if missing:
        raise ValueError(f"{path}: missing columns {missing}")
    if df["event_id"].n_unique() != df.height:
        raise ValueError(f"{path}: event_id is not unique")
    return df.with_columns(
        pl.col("decision_ts").cast(pl.Datetime("us")), pl.col("exit_date").cast(pl.Date)
    ).sort("decision_ts", "event_id")


def in_window(df: pl.DataFrame, w: tuple[date, date]) -> pl.DataFrame:
    return df.filter(pl.col("decision_ts").dt.date().is_between(w[0], w[1]))


def _refuse_sealed(df: pl.DataFrame, what: str) -> None:
    years = set(df["decision_ts"].dt.year().to_list()) | set(df["exit_date"].dt.year().to_list())
    if SEALED_YEAR in years:
        raise ValueError(f"{what}: rows in the sealed year {SEALED_YEAR}")


# --- fit --------------------------------------------------------------------------------------


class Fit(_Strict):
    book: BookId
    scaler: Scaler
    band: float
    vix_threshold: float | None
    ratio_threshold: float | None
    n_fit: int
    n_band: int


def fit_path(ctx: Ctx, bid: BookId) -> Path:
    return ctx.out / f"fit_{bid}.json"


def _gate(bc: BookCfg, vix_t: float | None, ratio_t: float | None):  # noqa: ANN202
    if vix_t is None:
        return lambda event: (True, "no gate in this book")
    return make_highvol_gate(vix_t, ratio_threshold=ratio_t if bc.ratio_gate else None)


def _pm_params(bc: BookCfg, band: float) -> PMParams:
    return PMParams(book=bc.book, band=band, **bc.pm)  # type: ignore[arg-type]


def fit(ctx: Ctx, bid: BookId) -> Fit:
    check_frozen(ctx, bid)
    bc = ctx.cfg.books[bid]
    pit = load_panel(ctx, bid).drop(bc.outcome_columns())  # the fit never sees outcomes
    w = bc.windows["fit"]
    rows = in_window(pit, w).filter(pl.col("exit_date").dt.year() != SEALED_YEAR)  # as in run
    _refuse_sealed(rows, f"book {bid} fit")
    start, end = (
        datetime.combine(w[0], datetime.min.time()),
        datetime.combine(w[1], datetime.max.time()),
    )
    scaler = fit_scaler(rows, columns(bc.book), ts_col="decision_ts", start=start, end=end)
    vix_t = ratio_t = None
    if bc.vix_gate_window:
        vix = pl.read_parquet(ctx.panels / "vix_daily.parquet").with_columns(
            pl.col("date").cast(pl.Date)
        )
        vw = vix.filter(pl.col("date").is_between(*bc.vix_gate_window))["vix"].drop_nulls()
        min_days = int(decisions.get("book_builder.vix_gate_min_days"))
        if vw.len() < min_days:
            raise ValueError(f"vix_daily: {vw.len()} days in {bc.vix_gate_window}, "
                             f"need >= {min_days}")
        vix_t = float(vw.median())
    if bc.ratio_gate:
        ratio_t = float(rows["implied_hist_ratio"].drop_nulls().drop_nans().median())
    nodes = make_nodes(
        bc.book, scaler, _pm_params(bc, 0.0), _gate(bc, vix_t, ratio_t), asof_col="decision_ts"
    )
    band_rows = rows.to_dicts()
    if bc.band_on_gated:
        band_rows = [r for r in band_rows if nodes.gate(r)[0]]
    band = fit_band(band_rows, nodes.bull, nodes.bear)
    f = Fit(
        book=bid,
        scaler=scaler,
        band=band,
        vix_threshold=vix_t,
        ratio_threshold=ratio_t,
        n_fit=rows.height,
        n_band=len(band_rows),
    )
    fit_path(ctx, bid).write_text(f.model_dump_json(indent=1), encoding="utf-8")
    return f


# --- run --------------------------------------------------------------------------------------


def run_name(bid: BookId, period: Period, variant: str, rules_off: tuple[str, ...]) -> str:
    name = f"{bid}_{period}" + ("" if variant == "primary" else f"_{variant}")
    return name + (f"_off-{'+'.join(rules_off)}" if rules_off else "")


def decide(
    ctx: Ctx, bid: BookId, f: Fit, rows: pl.DataFrame, rules: Rules, run_id: str
) -> tuple[pl.DataFrame, list[dict[str, Any]]]:
    """Every decision, made from PIT columns only. H runs in order and feeds prev_weight."""
    bc = ctx.cfg.books[bid]
    nodes = make_nodes(
        bc.book,
        f.scaler,
        _pm_params(bc, f.band),
        _gate(bc, f.vix_threshold, f.ratio_threshold),
        asof_col="decision_ts",
    )
    pit = rows.drop(bc.outcome_columns())
    held = 1.0  # H starts fully in HY, like A1 (so the first week's turnover is from 100% HY)
    decisions, traces = [], []
    for event in pit.to_dicts():
        if bc.book == "hy":
            event["prev_weight"] = held
        state = run_event(nodes, rules, event)
        d = state.get("decision")
        direction = d.direction if d is not None else "flat"
        size = float(state.get("final_size") or 0.0)
        if bc.book == "hy":
            held = size if d is not None else held
        decisions.append({"event_id": event["event_id"], "direction": direction, "size": size})
        traces.append(
            trace_row(
                state,
                book=bid,
                event_id=event["event_id"],
                decision_ts=event["decision_ts"],
                run_id=run_id,
                rules=rules,
            )
        )
    return pl.DataFrame(
        decisions, schema={"event_id": pl.Utf8, "direction": pl.Utf8, "size": pl.Float64}
    ), traces


def trade_pnl(bc: BookCfg, dec: pl.DataFrame, rows: pl.DataFrame, *, stress: bool) -> pl.DataFrame:
    """Per decision: unit return (per unit of size, after costs) and contribution to the book."""
    cost = (bc.stress_cost_bp if stress else bc.cost_bp) / 1e4
    df = dec.join(
        rows.select("event_id", "decision_ts", "exit_date", *bc.outcome_columns()),
        on="event_id",
        how="left",
    )
    if bc.book == "hy":
        hy, safe = pl.col(bc.outcome["hy"]), pl.col(bc.outcome["safe"])
        w = pl.col("size")
        turnover = (w - w.shift(1, fill_value=1.0)).abs()
        return df.with_columns(
            (w * hy + (1 - w) * safe - cost * turnover).alias("contrib"),
            turnover.alias("turnover"),
            pl.lit(None, pl.Float64).alias("unit"),
        )
    out = bc.stress_outcome if (stress and bc.stress_outcome) else bc.outcome
    raw = (
        pl.when(pl.col("direction") == "long")
        .then(pl.col(out["long"]))
        .when(pl.col("direction") == "short")
        .then(-pl.col(out["short"]) if bc.sign_short else pl.col(out["short"]))
        .otherwise(None)
    )
    df = df.with_columns((raw - cost).alias("unit"))
    df = df.with_columns(
        pl.when(pl.col("size") > 0).then(pl.col("size")).otherwise(0.0).alias("size")
    )
    if bc.gross_cap is not None:  # scale every position of one decision date pro rata
        gross = pl.col("size").sum().over(pl.col("decision_ts").dt.date())
        df = df.with_columns(
            pl.when(gross > bc.gross_cap)
            .then(pl.col("size") * bc.gross_cap / gross)
            .otherwise(pl.col("size"))
            .alias("size")
        )
    return df.with_columns(
        (pl.col("size") * pl.col("unit")).fill_null(0.0).alias("contrib"),
        pl.lit(None, pl.Float64).alias("turnover"),
    )


def _calendar(ctx: Ctx, bid: BookId, w: tuple[date, date], pnl: pl.DataFrame) -> pl.Series:
    bc = ctx.cfg.books[bid]
    if bc.book == "hy":
        return pnl["exit_date"].unique().sort()
    bench = ctx.panels / f"bench_{bid}.parquet"
    if bench.exists():
        d = pl.read_parquet(bench)["date"].cast(pl.Date).unique()
        return d.filter(d.is_between(w[0], w[1])).sort()
    days = pl.date_range(w[0], w[1], "1d", eager=True)
    return days.filter(days.dt.weekday() <= 5)


def book_series(ctx: Ctx, bid: BookId, w: tuple[date, date], pnl: pl.DataFrame) -> pl.DataFrame:
    """Book returns on a full calendar (0 on days without P&L), then the benchmarks."""
    cal = pl.DataFrame({"date": _calendar(ctx, bid, w, pnl)})
    daily = pnl.group_by(pl.col("exit_date").alias("date")).agg(pl.col("contrib").sum())
    book = cal.join(daily, on="date", how="left").select(
        "date", pl.lit("book").alias("series"), pl.col("contrib").fill_null(0.0).alias("ret")
    )
    parts = [book]
    bc = ctx.cfg.books[bid]
    if bc.book == "hy":
        parts.append(
            pnl.select(
                pl.col("exit_date").alias("date"),
                pl.lit("A1 100% HY").alias("series"),
                pl.col(bc.outcome["hy"]).alias("ret"),
            )
        )
    bench = ctx.panels / f"bench_{bid}.parquet"
    if bench.exists():
        b = pl.read_parquet(bench).with_columns(pl.col("date").cast(pl.Date))
        parts.append(
            b.filter(pl.col("date").is_between(book["date"].min(), book["date"].max())).select(
                "date", "series", pl.col("ret").cast(pl.Float64)
            )
        )
    return pl.concat(parts, how="vertical_relaxed").sort("series", "date")


def series_stats(r: pl.Series, periods: int) -> dict[str, float | None]:
    r = r.drop_nulls()
    if r.len() < 2 or not float(r.std() or 0) > 0:
        return {"ann_return": None, "sharpe": None, "max_dd": None}
    g = (1 + r).cum_prod()
    years = r.len() / periods
    total = float(g[-1])
    return {
        "ann_return": total ** (1 / years) - 1 if total > 0 else -1.0,
        "sharpe": float(r.mean()) / float(r.std()) * math.sqrt(periods),
        "max_dd": float((g / g.cum_max() - 1).min()),
    }


def trade_stats(unit: pl.Series) -> dict[str, float | int | None]:
    u = unit.drop_nulls()
    n = u.len()
    if n == 0:
        return {"n_trades": 0, "mean": None, "t": None}
    sd = float(u.std()) if n > 1 else 0.0
    return {
        "n_trades": n,
        "mean": float(u.mean()),
        "t": float(u.mean()) / sd * math.sqrt(n) if sd > 0 else None,
    }


def block_bootstrap_p(
    a: np.ndarray, b: np.ndarray, block: int, n_boot: int, seed: int, periods: int
) -> tuple[float, float]:
    """Sharpe(a) - Sharpe(b) and a one-sided p (share of resamples with the difference <= 0)."""

    def sh(x: np.ndarray) -> float:
        sd = x.std(ddof=1)
        return float(x.mean() / sd * math.sqrt(periods)) if sd > 0 else 0.0

    n = len(a)
    rng = np.random.default_rng(seed)
    starts_n = max(n - block + 1, 1)
    diffs = np.empty(n_boot)
    for i in range(n_boot):
        idx = np.concatenate(
            [np.arange(s, s + block) for s in rng.integers(0, starts_n, math.ceil(n / block))]
        )[:n]
        idx = np.minimum(idx, n - 1)
        diffs[i] = sh(a[idx]) - sh(b[idx])
    return sh(a) - sh(b), float((diffs <= 0).mean())


def gate_path(ctx: Ctx, bid: BookId) -> Path:
    return ctx.out / f"gate_{bid}.json"


def run(
    ctx: Ctx,
    bid: BookId,
    period: Period,
    *,
    variant: str = "primary",
    rules_off: tuple[str, ...] = (),
) -> dict[str, Any]:
    check_frozen(ctx, bid)
    bc = ctx.cfg.books[bid]
    if period not in bc.windows:
        raise ValueError(f"book {bid} has no {period} window")
    if variant not in bc.variants:
        raise ValueError(f"book {bid}: variant {variant!r} is not pre-registered ({bc.variants})")
    if not fit_path(ctx, bid).exists():
        raise FrozenError(f"book {bid} is not fit yet: run `fit` first")
    f = Fit.model_validate_json(fit_path(ctx, bid).read_text(encoding="utf-8"))
    if period == "final" and bc.final_gate is not None:
        g = gate_path(ctx, bid)
        if not g.exists() or not json.loads(g.read_text(encoding="utf-8"))["passed"]:
            raise FrozenError(
                f"book {bid}: the {bc.final_gate.period} gate has not passed; "
                "the final (2026) window stays unscored"
            )
    if period == "final" and bc.final_gate is None and "test" in bc.windows:
        if not (ctx.out / "books" / f"{bid}_test.parquet").exists():
            raise FrozenError(f"book {bid}: run the test window before the final window")
    if (
        rules_off
        and not (ctx.out / "books" / f"{run_name(bid, period, variant, ())}.parquet").exists()
    ):
        raise FrozenError("rules on/off runs come after the primary result of the same window")
    rules = Rules(**{k: False for k in rules_off})
    if variant == "ungated":
        rules = rules.model_copy(update={"highvol_gate": False})
    w = bc.windows[period]
    rows = in_window(load_panel(ctx, bid), w)
    # A decision near the end of 2024 can pay out in 2025: that return is sealed, so the row is
    # dropped before any decision is made, and counted in the summary.
    sealed_exit = rows.filter(pl.col("exit_date").dt.year() == SEALED_YEAR)
    rows = rows.filter(pl.col("exit_date").dt.year() != SEALED_YEAR)
    _refuse_sealed(rows, f"book {bid} {period}")
    name = run_name(bid, period, variant, rules_off)
    run_id = f"{name}@{datetime.now().isoformat(timespec='seconds')}"
    dec, traces = decide(ctx, bid, f, rows, rules, run_id)
    base, stress = trade_pnl(bc, dec, rows, stress=False), trade_pnl(bc, dec, rows, stress=True)
    series = book_series(ctx, bid, w, base)
    stress_series = book_series(ctx, bid, w, stress).filter(pl.col("series") == "book")
    traded = base.filter(pl.col("size") > 0) if bc.book != "hy" else base
    summary: dict[str, Any] = {
        "run": name,
        "run_id": run_id,
        "book": bid,
        "period": period,
        "window": [str(w[0]), str(w[1])],
        "rules_off": list(rules.off()),
        "n_rows": rows.height,
        "n_dropped_exit_in_sealed_year": sealed_exit.height,
        "n_gate_fail": sum(1 for t in traces if t["gate_passed"] is False),
        "n_positions": int((dec["size"] > 0).sum()),
        "trades": trade_stats(traded["unit"]) if bc.book != "hy" else {"n_weeks": base.height},
        "trades_stress": trade_stats(stress.filter(pl.col("size") > 0)["unit"])
        if bc.book != "hy"
        else None,
        "series": {
            s: series_stats(series.filter(pl.col("series") == s)["ret"], bc.periods_per_year)
            for s in series["series"].unique().sort().to_list()
        },
        "book_stress": series_stats(stress_series["ret"], bc.periods_per_year),
        "fit": {
            "band": f.band,
            "vix_threshold": f.vix_threshold,
            "ratio_threshold": f.ratio_threshold,
        },
    }
    if bc.book == "hy":
        summary["turnover_per_year"] = float(base["turnover"].sum()) / max(base.height / 52, 1e-9)
        if bc.pass_test and period == "test":
            pt = bc.pass_test
            a, b = base["contrib"].to_numpy(), base[bc.outcome["hy"]].to_numpy()
            diff, p = block_bootstrap_p(
                a, b, pt.block_weeks, pt.n_boot, pt.seed, bc.periods_per_year
            )
            bs, a1 = summary["series"]["book"], summary["series"]["A1 100% HY"]
            summary["pass_test"] = {
                "sharpe_diff": diff,
                "p": p,
                "passed": bool(
                    diff > 0
                    and p < pt.p_max
                    and bs["max_dd"] is not None
                    and a1["max_dd"] is not None
                    and bs["max_dd"] > a1["max_dd"]
                ),
            }
    fg = bc.final_gate
    if fg is not None and period == fg.period and variant == "primary" and not rules_off:
        t, ts = summary["trades"], summary["trades_stress"]
        passed = (
            t["n_trades"] >= fg.min_trades
            and t["mean"] is not None
            and t["mean"] > fg.min_mean
            and (fg.min_t is None or (t["t"] is not None and t["t"] >= fg.min_t))
            and (
                fg.stress_min_mean is None
                or (ts["mean"] is not None and ts["mean"] > fg.stress_min_mean)
            )
        )
        summary["final_gate"] = {"passed": bool(passed), **fg.model_dump()}
        gate_path(ctx, bid).write_text(
            json.dumps({"passed": bool(passed), "run": name}, indent=1), encoding="utf-8"
        )
    for sub in ("books", "trades", "runs"):
        (ctx.out / sub).mkdir(parents=True, exist_ok=True)
    series.write_parquet(ctx.out / "books" / f"{name}.parquet")
    base.write_parquet(ctx.out / "trades" / f"{name}.parquet")
    write_traces(traces, ctx.out / "traces" / f"{name}.parquet")
    (ctx.out / "runs" / f"{name}.json").write_text(
        json.dumps(summary, indent=1, default=str), encoding="utf-8"
    )
    return summary
