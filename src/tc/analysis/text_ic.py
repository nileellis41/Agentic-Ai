"""IC scoring for the text_features LLM node (LLM role v2). Written, not run.

`feature_table` turns the node's results into one row per (date, ticker) with one column per
feature field. `score_ic` correlates each numeric or true/false (as 1/0) feature with the
forward return over llm_roles.text_features.horizon_days, per cross-section
(llm_roles.text_features.ic_grouping), with the method in llm_roles.text_features.ic_method, and
reports the mean IC and its t-stat.
Forward returns are the caller's (column fwd_ret_<h>d, realized after the decision date). A row in
the sealed year raises.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import polars as pl

import decisions


class SealedYearError(RuntimeError):
    pass


def feature_table(results: Iterable[dict[str, Any]]) -> pl.DataFrame:
    """Valid text_features results -> date, ticker, <fields>. Invalid and skipped rows are left
    out here; they stay in the node's record for the audit."""
    rows = []
    for r in results:
        if r.get("node") != "text_features" or not r.get("valid"):
            continue
        feats = {k: v for k, v in r["answer"].items() if k != "evidence"}
        rows.append({"date": datetime.fromisoformat(r["asof"]).date(), "ticker": r["ticker"],
                     **feats})
    return pl.DataFrame(rows) if rows else pl.DataFrame(schema={"date": pl.Date,
                                                                "ticker": pl.Utf8})


def feature_signs(feats: list[str]) -> dict[str, int]:
    """Signs declared before scoring (Nile 2026-12-07): evaluation.text_features_ic_sign for the
    LLM features, evaluation.control_ic_sign for the similarity control (sim_change_*). The
    pass rule uses signed IC. A feature without a declared sign raises."""
    declared = dict(decisions.get("evaluation.text_features_ic_sign"))
    out = {}
    for f in feats:
        if f.startswith("sim_change_"):
            out[f] = int(decisions.get("evaluation.control_ic_sign"))
        elif f in declared:
            out[f] = int(declared[f])
        else:
            raise KeyError(f"{f}: no declared sign in evaluation.text_features_ic_sign")
        if out[f] not in (-1, 1):
            raise ValueError(f"{f}: sign must be -1 or 1")
    return out


def outcome_column() -> str:
    return f"fwd_ret_{int(decisions.get('llm_roles.text_features.horizon_days'))}d"


def score_ic(features: pl.DataFrame, outcomes: pl.DataFrame) -> pl.DataFrame:
    """One row per numeric feature: groups with a defined IC, mean IC, std, t-stat, hit rate
    (share of groups with IC > 0). Each feature is multiplied by its declared sign first."""
    method = decisions.get("llm_roles.text_features.ic_method")
    grouping = decisions.get("llm_roles.text_features.ic_grouping")
    sealed = int(decisions.get("evaluation.sealed_year"))
    y = outcome_column()
    if method not in ("spearman", "pearson"):
        raise ValueError(f"llm_roles.text_features.ic_method: unknown value {method!r}")
    if grouping not in ("month", "date"):
        raise ValueError(f"llm_roles.text_features.ic_grouping: unknown value {grouping!r}")
    for name, df in (("features", features), ("outcomes", outcomes)):
        if df.height and (df["date"].dt.year() == sealed).any():
            raise SealedYearError(f"{name} contain rows in the sealed year {sealed}")
    df = features.join(outcomes.select("date", "ticker", y), on=["date", "ticker"], how="inner")
    group = pl.col("date").dt.truncate("1mo") if grouping == "month" else pl.col("date")
    df = df.with_columns(group.alias("_g"))
    feats = [c for c, t in features.schema.items()
             if c not in ("date", "ticker") and (t.is_numeric() or t == pl.Boolean)]
    df = df.with_columns([pl.col(c).cast(pl.Int8) for c in feats
                          if features.schema[c] == pl.Boolean])  # true/false fields as 1/0
    signs = feature_signs(feats)
    df = df.with_columns([(pl.col(c).cast(pl.Float64) * signs[c]).alias(c) for c in feats])
    out = []
    for f in feats:
        ics = []
        for _, g in df.drop_nulls([f, y]).group_by("_g"):
            a, b = g[f], g[y]
            if method == "spearman":
                a, b = a.rank("average"), b.rank("average")
            ic = pl.DataFrame({"a": a, "b": b}).select(pl.corr("a", "b"))[0, 0]
            if ic is not None and not math.isnan(ic):
                ics.append(float(ic))
        n = len(ics)
        mean = sum(ics) / n if n else float("nan")
        sd = (math.sqrt(sum((x - mean) ** 2 for x in ics) / (n - 1)) if n > 1 else float("nan"))
        t = mean / (sd / math.sqrt(n)) if n > 1 and sd > 0 else float("nan")
        hit = sum(x > 0 for x in ics) / n if n else float("nan")
        out.append({"feature": f, "groups": n, "mean_ic": mean, "std_ic": sd, "t_stat": t,
                    "hit_rate": hit, "method": method, "grouping": grouping, "outcome": y})
    return pl.DataFrame(out)


def incremental_ic(df: pl.DataFrame, feature: str, controls: list[str], outcome: str
                   ) -> dict[str, float]:
    """IC of `feature` after the controls (the similarity control, the V1 factors): per calendar
    month, the feature's ranks are regressed on the controls' ranks (OLS with an intercept) and
    the residual is rank-correlated with the outcome. The feature carries its declared sign.
    Months with too few rows for the regression give no IC. Mean, t-stat and hit rate over
    months."""
    import numpy as np

    sign = feature_signs([feature])[feature]  # signed IC, as the pass rule asks
    d = (df.drop_nulls([feature, *controls, outcome])
         .with_columns(pl.col("date").dt.truncate("1mo").alias("_g")))
    ics = []
    for _, g in d.group_by("_g"):
        if g.height <= len(controls) + 2:
            continue
        x = np.column_stack([np.ones(g.height)] + [g[c].rank("average").to_numpy()
                                                   for c in controls])
        f = (g[feature].cast(pl.Float64) * sign).rank("average").to_numpy()
        resid = f - x @ np.linalg.lstsq(x, f, rcond=None)[0]
        r = pl.DataFrame({"a": resid, "b": g[outcome]}).select(
            pl.corr("a", "b", method="spearman"))[0, 0]
        if r is not None and not math.isnan(r):
            ics.append(float(r))
    n = len(ics)
    mean = sum(ics) / n if n else float("nan")
    sd = math.sqrt(sum((v - mean) ** 2 for v in ics) / (n - 1)) if n > 1 else float("nan")
    return {"feature": feature, "groups": n, "mean_ic": mean,
            "t_stat": mean / (sd / math.sqrt(n)) if n > 1 and sd > 0 else float("nan"),
            "hit_rate": sum(v > 0 for v in ics) / n if n else float("nan")}


CONTROL_COLUMNS = ("sim_change_risk_factors", "sim_change_mdna")


def baseline_table(ic: pl.DataFrame) -> pl.DataFrame:
    """Each change score in evaluation.control_baseline_features next to the TF-IDF control
    (Nile 2026-12-07): one row per feature with its signed mean IC, t-stat, hit rate and groups,
    and the same for each control column (Item 1A, MD&A), from `score_ic` output. No
    residualized IC here."""
    feats = list(decisions.get("evaluation.control_baseline_features"))
    rows = {r["feature"]: r for r in ic.iter_rows(named=True)}
    missing = [f for f in [*feats, *CONTROL_COLUMNS] if f not in rows]
    if missing:
        raise KeyError(f"no IC row for {missing}")
    stats = ("mean_ic", "t_stat", "hit_rate", "groups")
    out = []
    for f in feats:
        rec: dict[str, Any] = {"feature": f, **{k: rows[f][k] for k in stats}}
        for c in CONTROL_COLUMNS:
            rec.update({f"{c}_{k}": rows[c][k] for k in stats})
        out.append(rec)
    return pl.DataFrame(out)
