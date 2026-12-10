"""Universe sleeves, version B (docs/agents_v2.md section 10; Nile 2026-12-08, B3/B4).

Input contract, one validated parquet per sleeve (built by the B1 data layer from Bloomberg
files that pass the audit; git-ignored, never bundled): data/parquet/universe/<sleeve>/panel.parquet

- macro sleeves (intl_bonds, us_rates, fx, commodities): date (month-end decision day), instrument,
  mom_vol_adj (12-1 month return / trailing 12-month vol), carry, vol_12m (trailing annualized
  vol), ret_next (the next month's excess return: an outcome, never shown to a node).
- equity: date, ticker, index_weight (point-in-time S&P 500), mom_12_1, eps_rev_3m, surprise
  (each already point-in-time), ret_next.

Every (date, instrument) is one pass through the LangGraph event graph
(tc.control.event_graph.run_event): gate (off: the sleeves have no gate) -> Bull || Bear ->
PM -> Risk Manager -> Auditor (inactive: no LLM evidence) -> book. Bull and Bear are the shared
case builder (tc.agents.cases.build_case) on the register's evidence lists; z-scores use
fit-window means and standard deviations (fit_scaler); the PM's band is fit on the fit window
(tc.agents.pm.fit_band). Book construction across passes (inverse-vol weights within a sleeve;
the equity tilt; the combined book) follows the register (sleeves.*).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import numpy as np
import polars as pl

import decisions
from tc.agents.cases import EvidenceSpec, Scaler, build_case, fit_scaler
from tc.agents.messages import Case, PMDecision
from tc.agents.pm import fit_band
from tc.control.event_graph import EventNodes, Rules, run_event

MACRO = ("intl_bonds", "us_rates", "fx", "commodities")


def _specs(raw: list) -> tuple[EvidenceSpec, ...]:
    return tuple(EvidenceSpec(column=c, sign=int(s), why="register") for c, s in raw)


def evidence(sleeve: str) -> tuple[tuple[EvidenceSpec, ...], tuple[EvidenceSpec, ...]]:
    if sleeve in MACRO:
        return (_specs(decisions.get("sleeves.macro.bull_evidence")),
                _specs(decisions.get("sleeves.macro.bear_evidence")))
    if sleeve == "equity":
        bull = _specs(decisions.get("base_book.bull_evidence"))
        bear = _specs(decisions.get("base_book.bear_evidence"))
        if decisions.get("sleeves.equity.version") == "C":  # text_features answers as evidence
            signs = decisions.get("evaluation.text_features_ic_sign")
            keep = {f: s for f, s in signs.items() if f"{LLM_PREFIX}{f}" not in DROPPED_LLM}
            bull += tuple(EvidenceSpec(column=f"{LLM_PREFIX}{f}", sign=int(s), why="llm")
                          for f, s in keep.items())
            bear += tuple(EvidenceSpec(column=f"{LLM_PREFIX}{f}", sign=-int(s), why="llm")
                          for f, s in keep.items())
        return bull, bear
    raise KeyError(sleeve)


LLM_PREFIX = "tf_"
# sleeves.equity.llm_constant_fields (confirm, Claude 2026-12-10): text_features fields with no
# variation in the fit window cannot be scaled; fit() drops them and records them here
DROPPED_LLM: set[str] = set()


def universe_filter(panel: pl.DataFrame, names_95: set[str]) -> pl.DataFrame:
    """sleeves.equity.universe_set: full, or llm_95 (the names the LLM covers)."""
    u = decisions.get("sleeves.equity.universe_set")
    if u == "full":
        return panel
    if u == "llm_95":
        return panel.filter(pl.col("ticker").is_in(sorted(names_95)))
    raise ValueError(f"sleeves.equity.universe_set: {u!r}")


def attach_llm_answers(panel: pl.DataFrame, records: list[dict[str, Any]]) -> pl.DataFrame:
    """tf_<field> columns: for each (date, ticker), the latest valid text_features answer whose
    decision time is on or before the date (point-in-time); none: null (missing evidence)."""
    rows = [{"ticker": r["ticker"], "_t": datetime.fromisoformat(r["asof"]).date(),
             **{f"{LLM_PREFIX}{k}": (float(v) if not isinstance(v, bool) else float(v))
                for k, v in r["answer"].items() if k != "evidence"}}
            for r in records if r.get("node") == "text_features" and r.get("valid")]
    if not rows:
        return panel
    ans = pl.DataFrame(rows).sort("ticker", "_t")
    return (panel.sort("ticker", "date").join_asof(ans, left_on="date", right_on="_t",
                                                   by="ticker", strategy="backward",
                                                   check_sortedness=False)
            .drop("_t").sort("date", "ticker"))


def windows(sleeve: str) -> dict[str, tuple[date, date]]:
    w = decisions.get(f"sleeves.windows.{'hy' if sleeve == 'hy' else 'other'}",
                      dry_run=_dry())
    sealed = int(decisions.get("evaluation.sealed_year"))
    out = {k: (date.fromisoformat(str(a)), date.fromisoformat(str(b))) for k, (a, b) in w.items()}
    for k, (a, b) in out.items():
        if a.year <= sealed <= b.year:
            raise ValueError(f"window {k} {a}..{b} contains the sealed year {sealed}")
    return out


_DRY = {"on": False}


def _dry() -> bool:
    """Synthetic-data tests may read confirm keys (dry run); real runs never do."""
    return _DRY["on"]


def _ts(d: Any) -> datetime:  # noqa: ANN401
    return d if isinstance(d, datetime) else datetime(d.year, d.month, d.day, 16, 0)


def fit(panel: pl.DataFrame, sleeve: str) -> tuple[Scaler, float]:
    """Scaler and band from the fit window only (no outcome column is read)."""
    a, b = windows(sleeve)["fit"]
    DROPPED_LLM.clear()
    if sleeve == "equity" and decisions.get("sleeves.equity.version") == "C":
        decisions.get("sleeves.equity.llm_constant_fields", allow_confirm=True)
        w = panel.filter((pl.col("date") >= a) & (pl.col("date") <= b))
        for col in [c for c in panel.columns if c.startswith(LLM_PREFIX)]:
            sd = w[col].cast(pl.Float64).std()
            if sd is None or not sd > 0:
                DROPPED_LLM.add(col)
    bull, bear = evidence(sleeve)
    cols = sorted({s.column for s in bull + bear})
    rows = panel.drop("ret_next").with_columns(pl.col("date").map_elements(
        _ts, return_dtype=pl.Datetime).alias("ts"))
    scaler = fit_scaler(rows, cols, ts_col="ts", start=_ts(a), end=_ts(b))
    fit_rows = rows.filter((pl.col("date") >= a) & (pl.col("date") <= b)).to_dicts()
    band = fit_band(fit_rows, lambda r: build_case("bull", r, bull, scaler, r["ts"]),
                    lambda r: build_case("bear", r, bear, scaler, r["ts"]))
    return scaler, band


MACRO_SIZINGS = ("all_or_nothing", "graded")


def macro_size(net: float, band: float, sizing: str) -> float:
    """The macro PM's requested size once |net| > band (sleeves.macro.sizing): all_or_nothing
    (the approved base rule) = 1; graded (experiment variant, Nile 2026-12-08) =
    min(1, |net| / (2 x band))."""
    if sizing == "all_or_nothing":
        return 1.0
    if sizing == "graded":
        return min(1.0, abs(net) / (2 * band))
    raise ValueError(f"sleeves.macro.sizing: {sizing!r} not in {MACRO_SIZINGS}")


def nodes(sleeve: str, scaler: Scaler, band: float) -> EventNodes:
    bull_specs, bear_specs = evidence(sleeve)
    sizing = str(decisions.get("sleeves.macro.sizing")) if sleeve in MACRO else None
    if sizing is not None and sizing not in MACRO_SIZINGS:
        raise ValueError(f"sleeves.macro.sizing: {sizing!r} not in {MACRO_SIZINGS}")

    def pm(event: dict[str, Any], bull: Case, bear: Case, rules: Rules) -> PMDecision:
        net = bull.score - bear.score
        if not bull.evidence and not bear.evidence:
            return PMDecision(direction="flat", net=0.0, requested_size=0.0,
                              reason="missing_input: all evidence null")
        if sleeve == "equity":  # long-only tilt: the size is the tilt multiplier
            m = max(0.0, 1.0 + float(np.clip(net / band, -1, 1))) if band > 0 else 1.0
            return PMDecision(direction="long" if m > 0 else "flat", net=net,
                              requested_size=m, reason=f"tilt x{m:.3f} (band {band:.3f})")
        if abs(net) <= band:
            return PMDecision(direction="flat", net=net, requested_size=0.0,
                              reason=f"|net| <= band {band:.3f}")
        size = macro_size(net, band, sizing)
        return PMDecision(direction="long" if net > 0 else "short", net=net,
                          requested_size=size, reason=f"net vs band {band:.3f} ({sizing})")

    def risk(event: dict[str, Any], d: PMDecision, rules: Rules) -> tuple[float, str | None]:
        size = d.requested_size
        if rules.pm_limits:  # bounds (register): a macro position's units, the equity tilt
            size = min(size, float(decisions.get(
                "sleeves.equity.max_tilt" if sleeve == "equity" else "sleeves.macro.max_position",
                dry_run=_dry())))
        return size, None

    return EventNodes(
        gate=lambda e: (True, "no gate in the sleeves"),
        bull=lambda e: build_case("bull", e, bull_specs, scaler, e["decision_ts"]),
        bear=lambda e: build_case("bear", e, bear_specs, scaler, e["decision_ts"]),
        pm=pm, risk=risk, audit=lambda e: 1.0)  # Auditor inactive: no LLM evidence


def decide(panel: pl.DataFrame, sleeve: str, rules: Rules,
           fitted: tuple[Scaler, float] | None = None) -> pl.DataFrame:
    """One graph pass per (date, instrument): date, instrument, net, position. `fitted`: the
    (scaler, band) of fit(panel, sleeve) computed once and reused across rule variants (the fit
    reads no rule); None: fit here."""
    scaler, band = fit(panel, sleeve) if fitted is None else fitted
    ev_nodes = nodes(sleeve, scaler, band)
    key = "ticker" if sleeve == "equity" else "instrument"
    rules = rules.model_copy(update={"highvol_gate": False})  # the sleeves have no gate
    rows = []
    for e in panel.drop("ret_next").to_dicts():
        e["decision_ts"] = _ts(e["date"])
        st = run_event(ev_nodes, rules, e)
        d = st.get("decision")
        rows.append({"date": e["date"], key: e[key], "net": d.net if d else 0.0,
                     "position": float((st.get("book") or {}).get("position", 0.0))})
    return pl.DataFrame(rows)


def sleeve_returns(panel: pl.DataFrame, dec: pl.DataFrame, sleeve: str) -> pl.DataFrame:
    """Per decision date: ret (next month's excess return of the sleeve), turnover, net.
    Macro: inverse-vol weights over the instruments (each position x (1/vol) / sum(1/vol)).
    Equity: index weight x tilt, name cap pm.equity.name_cap, renormalized (sleeves.equity.tilt)."""
    key = "ticker" if sleeve == "equity" else "instrument"
    df = panel.join(dec, on=["date", key])
    out, prev = [], {}
    for d, g in df.sort("date").group_by("date", maintain_order=True):
        if sleeve == "equity":
            cap = float(decisions.get("pm.equity.name_cap"))
            w = (g["index_weight"] * g["position"]).to_numpy()
            w = w / w.sum() if w.sum() > 0 else w
            for _ in range(20):  # cap and renormalize until no name is over the cap
                over = w > cap
                if not over.any():
                    break
                w = np.where(over, cap, w)
                free = ~over
                if w[free].sum() <= 0:  # fewer names than 1 / cap: the rest stays in cash
                    break
                w[free] = w[free] * (1 - w[over].sum()) / w[free].sum()
        else:
            inv = 1.0 / g["vol_12m"].to_numpy()
            w = g["position"].to_numpy() * inv / inv.sum()
        names = g[key].to_list()
        cur = dict(zip(names, w, strict=True))
        # sorted: a fixed summation order, so turnover is identical across processes (a set's
        # order follows the per-process string hash seed)
        turn = sum(abs(cur.get(n, 0.0) - prev.get(n, 0.0)) for n in sorted(set(cur) | set(prev)))
        out.append({"date": d[0], "ret": float(np.nansum(w * g["ret_next"].to_numpy())),
                    "turnover": turn, "net": float(g["net"].mean())})
        prev = cur
    return pl.DataFrame(out)


def combine(sleeves: dict[str, pl.DataFrame], scaled: tuple[str, ...]) -> pl.DataFrame:
    """The combined book (sleeves.combined.*): inverse-vol risk parity over each sleeve's
    trailing 12 monthly returns, each scaled by (1 + net / 4), net clipped to -2..+2, only for
    the sleeves in `scaled` (HY and equity enter unscaled); renormalized; vol target with gross
    cap; weights set at a month-end apply to the next month's returns (trade at the next
    close). Input: per sleeve date, ret, net. Output: date, ret, turnover, gross."""
    target = float(decisions.get("sleeves.combined.vol_target"))
    clip = float(decisions.get("sleeves.combined.net_clip"))
    div = float(decisions.get("sleeves.combined.net_divisor"))
    gross_cap = float(decisions.get("sleeves.combined.gross_cap"))
    n_vol = int(decisions.get("sleeves.combined.vol_window", dry_run=_dry()))
    wide = None
    for name, df in sleeves.items():
        d = df.select("date", pl.col("ret").alias(f"r_{name}"), pl.col("net").alias(f"n_{name}"))
        wide = d if wide is None else wide.join(d, on="date", how="full", coalesce=True)
    wide = wide.sort("date")
    names = list(sleeves)
    R = wide.select([f"r_{n}" for n in names]).to_numpy()
    Nt = wide.select([f"n_{n}" for n in names]).to_numpy()
    out, prev, book_hist = [], np.zeros(len(names)), []
    for t in range(len(wide)):
        if t < n_vol:
            continue
        hist = R[t - n_vol:t]
        vol = np.nanstd(hist, axis=0, ddof=1) * np.sqrt(12)
        inv = np.where(vol > 0, 1 / vol, 0.0)
        scale = np.array([1 + np.clip(Nt[t - 1, i] if not np.isnan(Nt[t - 1, i]) else 0, -clip,
                                      clip) / div if n in scaled else 1.0
                          for i, n in enumerate(names)])
        w = inv * scale
        w = w / w.sum() if w.sum() > 0 else w
        port_hist = hist @ w
        pv = np.nanstd(port_hist, ddof=1) * np.sqrt(12)
        lev = min(target / pv, gross_cap / max(np.abs(w).sum(), 1e-12)) if pv > 0 else 1.0
        w = w * lev
        r = float(np.nansum(w * R[t]))
        out.append({"date": wide["date"][t], "ret": r, "turnover": float(np.abs(w - prev).sum()),
                    "gross": float(np.abs(w).sum()),
                    **{f"w_{n}": float(w[i]) for i, n in enumerate(names)}})
        prev = w
        book_hist.append(r)
    return pl.DataFrame(out)
