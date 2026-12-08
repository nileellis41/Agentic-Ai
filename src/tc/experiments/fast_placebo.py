"""Vectorized placebo (Nile 2026-12-08, run-speed item 4).

The placebo draws (tc.experiments.evaluate.placebo, scripts/placebo_universe.py) change only the
evidence order. Here the node functions of one graph pass (Bull and Bear: tc.agents.cases.
build_case; the PM: tc.agents.sleeves.nodes / tc.agents.pm._hy; the Risk Manager; the Auditor;
the book node) are computed with numpy across draws instead of one LangGraph pass per event per
draw. Everything around the pass is the original code, called as is: the shuffle
(shuffle_evidence, same seeds), the per-draw refit of scaler and band (sleeves.fit /
HYSleeve.fit, which the graph path also redoes on every shuffled panel), the sleeve's return
series (sleeve_returns) and the metrics (series_stats).

Exactness: Case.score is Python's sum() over the evidence terms; on Python 3.12+ sum() of floats
uses Neumaier compensation, reproduced in py_sum. `exact_check` runs the real (unshuffled)
evidence, and draw 0, through both paths and requires identical decisions and Sharpe ratios;
the caller falls back to graph passes when it fails.

Built for every sleeve: macro, equity (the tilt) and HY (the weight carried week to week).
"""

from __future__ import annotations

import sys
from typing import Any

import numpy as np
import polars as pl

import decisions
from tc.control.event_graph import Rules


def py_sum(terms: list[np.ndarray]) -> np.ndarray:
    """Elementwise CPython sum(terms) with start 0. 3.12+: Neumaier compensation, as in
    Python/bltinmodule.c builtin_sum_impl; a 0.0 term leaves both sum and compensation unchanged
    (so absent evidence can be passed as 0.0)."""
    f = np.zeros_like(terms[0], dtype=float)
    if sys.version_info < (3, 12):
        for x in terms:
            f = f + x
        return f
    c = np.zeros_like(f)
    for x in terms:
        t = f + x
        c = c + np.where(np.abs(f) >= np.abs(x), (f - t) + x, (x - t) + f)
        f = t
    return np.where((c != 0) & np.isfinite(c), f + c, f)


def case_scores(X: dict[str, np.ndarray], specs: tuple, mean: dict[str, np.ndarray],
                std: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """build_case vectorized: (score, any evidence present). X[col]: (draws, events), null =
    NaN; mean/std[col]: (draws, 1), each draw's own fit-window scaler."""
    present = [~np.isnan(X[s.column]) for s in specs]
    cnt = np.sum(present, axis=0)
    weight = 1.0 / np.maximum(cnt, 1)
    terms = []
    with np.errstate(invalid="ignore"):
        for s, p in zip(specs, present, strict=True):
            z = s.sign * ((X[s.column] - mean[s.column]) / std[s.column])
            terms.append(np.where(p, np.maximum(z, 0.0) * weight, 0.0))
    return np.where(cnt > 0, py_sum(terms), 0.0), cnt > 0


def _stack(panels: list[pl.DataFrame], cols: list[str]) -> dict[str, np.ndarray]:
    return {c: np.vstack([p[c].cast(pl.Float64).fill_null(np.nan).to_numpy() for p in panels])
            for c in cols}


def _scaler_arrays(scalers: list, cols: list[str]) -> tuple[dict, dict]:
    mean = {c: np.array([[s.mean[c]] for s in scalers]) for c in cols}
    std = {c: np.array([[s.std[c]] for s in scalers]) for c in cols}
    return mean, std


# ---------------------------------------------------------------------------------- macro

def sleeve_decisions(panels: list[pl.DataFrame], sleeve: str, rules: Rules,
                     fits: list[tuple[Any, float]]) -> list[pl.DataFrame]:
    """tc.agents.sleeves.decide for many panels (one per draw) at once: date, key, net,
    position per row, in each panel's row order. Macro: direction from net vs band, request 1.
    Equity: long-only tilt m = max(0, 1 + clip(net / band, -1, 1)) (1 if band = 0)."""
    from tc.agents.sleeves import MACRO, _dry, evidence
    if sleeve not in (*MACRO, "equity"):
        raise ValueError(f"sleeve_decisions: {sleeve} is not a macro or equity sleeve")
    rules = rules.model_copy(update={"highvol_gate": False})  # as decide(): no gate
    if sleeve in MACRO and decisions.get("sleeves.macro.sizing") != "all_or_nothing":
        raise NotImplementedError("vectorized path: all_or_nothing macro sizing only")
    bull, bear = evidence(sleeve)
    cols = sorted({s.column for s in bull + bear})
    X = _stack(panels, cols)
    mean, std = _scaler_arrays([f[0] for f in fits], cols)
    band = np.array([[f[1]] for f in fits])
    sb, anyb = case_scores(X, bull, mean, std)
    ss, anys = case_scores(X, bear, mean, std)
    none = ~anyb & ~anys
    net = np.where(none, 0.0, sb - ss)                   # PM: all evidence null -> flat, net 0
    if sleeve == "equity":
        with np.errstate(divide="ignore", invalid="ignore"):
            req = np.where(band > 0, np.maximum(0.0, 1.0 + np.clip(net / band, -1, 1)), 1.0)
        trade = ~none & (req > 0)                        # m = 0 -> flat
        sign = np.ones_like(net)                         # long only
        limit_key = "sleeves.equity.max_tilt"
    else:
        trade = ~none & ~(np.abs(net) <= band)           # |net| <= band -> flat
        req = np.full(net.shape, 1.0)                    # PM requests exactly 1
        sign = np.where(net > 0, 1.0, -1.0)
        limit_key = "sleeves.macro.max_position"
    size = req
    if rules.pm_limits:                                  # Risk Manager bound
        size = np.minimum(size, float(decisions.get(limit_key, dry_run=_dry())))
    if rules.size_only_shrinks:
        size = np.minimum(size, req)
    final = size * 1.0                                   # Auditor inactive: multiplier 1
    position = np.where(trade, sign * final, 0.0)
    key = "ticker" if sleeve == "equity" else "instrument"
    return [pl.DataFrame({"date": p["date"], key: p[key], "net": net[k],
                          "position": position[k]}) for k, p in enumerate(panels)]


def macro_sharpes(panels: list[pl.DataFrame], sleeve: str, rules: Rules, windows: dict,
                  periods: int) -> list[dict[str, float | None]]:
    """Per panel: the placebo's per-window Sharpe (evaluate.placebo.sharpes) via the vectorized
    pass; the refit, sleeve_returns and series_stats are the original functions."""
    from tc.agents.sleeves import fit, sleeve_returns
    fits = [fit(p, sleeve) for p in panels]
    out = []
    for p, dec in zip(panels, sleeve_decisions(panels, sleeve, rules, fits), strict=True):
        r = sleeve_returns(p, dec, sleeve)
        out.append(_window_sharpes(r, windows, periods))
    return out


def _window_sharpes(r: pl.DataFrame, windows: dict, periods: int) -> dict[str, float | None]:
    from tc.experiments.metrics import series_stats
    out = {}
    for w, (a, b) in windows.items():
        x = r.filter((pl.col("date") >= a) & (pl.col("date") <= b))
        out[w] = series_stats(x["ret"].to_numpy(), x["turnover"].to_numpy(), periods,
                              0.0).get("sharpe")
    return out


# ------------------------------------------------------------------------------------- HY

def hy_returns(panels: list[pl.DataFrame], rules: Rules) -> list[pl.DataFrame]:
    """HYSleeve.returns for many panels at once (each without the instrument column): the HY
    weight carried week to week, vectorized across panels."""
    from tc.agents.books import columns, specs
    from tc.experiments.books import HYSleeve
    book = HYSleeve()
    rules = rules.model_copy(update={"highvol_gate": False})  # as HYSleeve.returns
    panels = [book.with_ts(p) for p in panels]
    fits = [book.fit(p) for p in panels]
    bull, bear = specs("hy")
    cols = columns("hy")
    X = _stack(panels, cols)
    mean, std = _scaler_arrays([f[0] for f in fits], cols)
    band = np.array([f[1] for f in fits])
    sb, anyb = case_scores(X, bull, mean, std)
    ss, anys = case_scores(X, bear, mean, std)
    wts = decisions.get("pm.hy.weights")
    mc = float(decisions.get("pm.hy.max_change"))
    hy = np.vstack([p["hy_ret_next"].to_numpy() for p in panels])
    ust = np.vstack([p["ust_ret_next"].to_numpy() for p in panels])
    cash = np.vstack([p["cash_next"].to_numpy() for p in panels])
    K, N = sb.shape
    held = np.full(K, 1.0)
    W, R, T, NET = (np.empty((K, N)) for _ in range(4))
    for t in range(N):
        none = ~anyb[:, t] & ~anys[:, t]
        raw = sb[:, t] - ss[:, t]
        net = np.where(none, 0.0, raw)
        target = np.where(raw >= 0, wts["risk_on"],
                          np.where(raw > -band, wts["hold"], wts["risk_off"])).astype(float)
        w = target
        if rules.pm_limits:                              # PM: max weekly change
            w = np.minimum(np.maximum(w, held - mc), held + mc)
        req = np.where(none, held, w)                    # all evidence null: weight unchanged
        if ((req < 0) | (req > 1)).any():
            raise ValueError("HY weight outside [0, 1]")  # quant_risk bound
        size = req                                        # Risk Manager passes the size
        if rules.size_only_shrinks:
            size = np.minimum(size, req)
        final = np.where(req == 0, 0.0, size) * 1.0      # Auditor: multiplier 1
        R[:, t] = final * hy[:, t] + (1 - final) * ust[:, t] - cash[:, t]
        T[:, t] = np.abs(final - held)
        NET[:, t] = net
        W[:, t] = final
        held = final
    return [pl.DataFrame({"date": p["date"], "ret": R[k], "turnover": T[k], "net": NET[k],
                          "weight": W[k]}) for k, p in enumerate(panels)]


def hy_sharpes(panels: list[pl.DataFrame], rules: Rules, windows: dict
               ) -> list[dict[str, float | None]]:
    return [_window_sharpes(r, windows, 52) for r in hy_returns(panels, rules)]


# ------------------------------------------------------------------------- shared entry

def hy_panel() -> pl.DataFrame:
    """scripts/placebo_universe.hy_placebo's panel: the HY panel with instrument 'HY'."""
    from tc.experiments.books import get_book
    return get_book("hy").panel().with_columns(pl.lit("HY").alias("instrument"))


def evidence_cols(sleeve: str) -> list[str]:
    if sleeve == "hy":
        from tc.agents.books import columns
        return columns("hy")
    from tc.agents.sleeves import evidence
    return sorted({s.column for side in evidence(sleeve) for s in side})


def draw_panels(panel: pl.DataFrame, sleeve: str, draws: list[int]) -> list[pl.DataFrame]:
    from tc.experiments.evaluate import shuffle_evidence
    cols = evidence_cols(sleeve)
    return [shuffle_evidence(panel, cols, k) for k in draws]


def sharpes_fast(panels: list[pl.DataFrame], sleeve: str, windows: dict, periods: int
                 ) -> list[dict[str, float | None]]:
    if sleeve == "hy":
        return hy_sharpes([p.drop("instrument") for p in panels], Rules(), windows)
    return macro_sharpes(panels, sleeve, Rules(), windows, periods)


def sharpes_graph(panels: list[pl.DataFrame], sleeve: str, windows: dict, periods: int
                  ) -> list[dict[str, float | None]]:
    """The original path: one LangGraph pass per event per panel."""
    from tc.agents.sleeves import decide, sleeve_returns
    from tc.experiments.books import get_book
    out = []
    for p in panels:
        if sleeve == "hy":
            r = get_book("hy").returns(Rules(), p.drop("instrument"))
            out.append(_window_sharpes(r, windows, 52))
        else:
            r = sleeve_returns(p, decide(p, sleeve, Rules()), sleeve)
            out.append(_window_sharpes(r, windows, periods))
    return out


def exact_check(panel: pl.DataFrame, sleeve: str, windows: dict, periods: int
                ) -> dict[str, Any]:
    """The real evidence (and draw 0) through both paths: decisions and per-window Sharpe must
    be identical (==, no tolerance). Returns {'exact': bool, 'detail': ..., 'actual': ...}."""
    from tc.agents.sleeves import decide
    from tc.experiments.books import get_book
    detail = {}
    for label, p in (("real", panel), ("draw_0", draw_panels(panel, sleeve, [0])[0])):
        if sleeve == "hy":
            g = get_book("hy").returns(Rules(), p.drop("instrument"))
            f = hy_returns([p.drop("instrument")], Rules())[0]
            same = g.select("date", "ret", "turnover", "net", "weight").equals(f)
        else:
            from tc.agents.sleeves import fit
            g = decide(p, sleeve, Rules())
            key = "ticker" if sleeve == "equity" else "instrument"
            f = sleeve_decisions([p], sleeve, Rules(), [fit(p, sleeve)])[0]
            same = g.select("date", key, "net", "position").equals(
                f.select("date", key, "net", "position"))
        sg = sharpes_graph([p], sleeve, windows, periods)[0]
        sf = sharpes_fast([p], sleeve, windows, periods)[0]
        detail[label] = {"decisions_identical": bool(same), "sharpe_graph": sg,
                         "sharpe_fast": sf, "sharpe_identical": sg == sf}
        if label == "real":
            actual = sg
    exact = all(d["decisions_identical"] and d["sharpe_identical"] for d in detail.values())
    return {"exact": exact, "detail": detail, "actual": actual}
