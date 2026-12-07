"""Audit of the LLM overlay's decisions (v1, OpenRouter runs).

Reads the frozen prompts and the logged decisions; computes nothing that feeds back into any
book. Outputs reports/portfolio/overlay/audit/audit.json and example tables.

What it checks:
  1. what the model did, by decision type
  2. whether the evidence it quoted is actually in its input (grounding)
  3. why it cut (themes in its stated reasons) and whether it broke its own instructions
  4. what drove the cuts (the stock's recent return and volatility)
  5. what happened next (the cut name's next-20-day return vs SPY; next week after gross cuts)
  6. whether the two models agree, and which names were cut most

Rule 2: no 2025 price is read. Forward windows stop at the period's end (2024-12-31, or the last
2026 bar), so late-period decisions have shorter windows (counted).
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OV = ROOT / "reports/portfolio/overlay"
OUT = OV / "audit"
BARS = ROOT / "data/parquet/core_bars"
PERIODS = {"y2024": ("2024-01-02", "2024-12-31"), "y2026": ("2026-01-02", "2026-12-31")}
MODELS = ["llama", "qwen"]
HORIZON = 20

THEMES = {
    "guidance / outlook": r"guidance|outlook|forecast|expects? (?:lower|weaker)",
    "falling results": r"declin|decreas|drop|fell|lower (?:revenue|sales|earnings|margin)|miss",
    "margins / costs": r"margin|cost|expense|pressure",
    "stock price / volatility": r"volatil|20-day return|stock (?:has )?(?:fallen|declined|dropped)|price",
    "negative news / downgrades": r"downgrad|lawsuit|investigat|probe|recall|news|headline",
    "legal / regulatory": r"regulat|antitrust|legal|litigation|DOJ|FTC|SEC ",
    "impairment / restructuring": r"impair|restructur|layoff|write-?down|charge",
    "general uncertainty": r"uncertain|uncertainty|could|may (?:weigh|impact)|potential",
    "macro / Fed": r"inflation|fed|rate|recession|tariff|economy|macro",
}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w%.$,+\- ]", " ", s.lower())).strip()


def words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9.%$]+", s.lower()) if len(w) > 2]


def numbers(s: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*\.?\d*", s) if len(n.replace(",", "")) >= 2}


def grounding(ev: str, prompt_norm: str, prompt_words: set[str], prompt_nums: set[str]) -> str:
    e = norm(ev)
    if e and e in prompt_norm:
        return "verbatim"
    missing_nums = numbers(ev) - prompt_nums
    if missing_nums:
        return "number not in input"
    w = words(ev)
    cov = sum(x in prompt_words for x in w) / len(w) if w else 0
    return "close paraphrase" if cov >= 0.8 else "not found in input"


def load_prices() -> pd.DataFrame:
    frames = []
    for f in BARS.glob("*.parquet"):
        d = pd.read_parquet(f, columns=["symbol", "date", "close"])
        frames.append(d)
    p = pd.concat(frames)
    p["date"] = pd.to_datetime(p["date"])
    p = p[p["date"].dt.year != 2025]  # rule 2
    return p.pivot(index="date", columns="symbol", values="close").sort_index()


def fwd_excess(px: pd.DataFrame, sym: str, date: str, end: str) -> tuple[float | None, int]:
    """Return of sym minus SPY from the next close (when the trade fills) over HORIZON days."""
    if sym not in px:
        return None, 0
    idx = px.index[(px.index > pd.Timestamp(date)) & (px.index <= pd.Timestamp(end))]
    if len(idx) < 2:
        return None, 0
    win = idx[: HORIZON + 1]
    a, b = win[0], win[-1]
    r = px.at[b, sym] / px.at[a, sym] - 1
    m = px.at[b, "SPY"] / px.at[a, "SPY"] - 1
    return float(r - m), len(win) - 1


def fwd_spy(px: pd.DataFrame, date: str, end: str, n: int) -> float | None:
    idx = px.index[(px.index > pd.Timestamp(date)) & (px.index <= pd.Timestamp(end))][: n + 1]
    if len(idx) < 2:
        return None
    return float(px.at[idx[-1], "SPY"] / px.at[idx[0], "SPY"] - 1)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    px = load_prices()
    inputs = {}
    for per in PERIODS:
        for l in open(OV / f"inputs/inputs_{per}.jsonl", encoding="utf-8"):
            r = json.loads(l)
            inputs[r["id"]] = r

    rows = []
    for model in MODELS:
        for per, (_, end) in PERIODS.items():
            last = str(px.index.max().date()) if per == "y2026" else end
            for l in open(OV / f"decisions/{model}_{per}_openrouter.jsonl", encoding="utf-8"):
                d = json.loads(l)
                inp = inputs[d["id"]]
                user = inp["messages"][1]["content"]
                m = re.search(r"20-day return ([+-]?\d+\.?\d*)%, 20-day annualized volatility (\d+)%", user)
                p = d.get("parsed") or {}
                kind = d["kind"]
                action = (str(p.get("gross")) if kind == "weekly" else p.get("action")) if p else "no valid answer"
                cut = (kind != "weekly" and action in ("trim", "veto")) or (kind == "weekly" and action not in ("1.0", "1", "no valid answer"))
                pn = norm(user)
                pw, pnums = set(words(user)), numbers(user)
                ev = p.get("evidence") or []
                g = [grounding(e, pn, pw, pnums) for e in ev if isinstance(e, str)]
                row = dict(
                    model=model, period=per, id=d["id"], kind=kind, symbol=d.get("symbol"),
                    date=d["date"], action=action, cut=cut, reason=p.get("reason", ""),
                    evidence=ev, grounding=g,
                    ret20=float(m.group(1)) if m else None, vol20=float(m.group(2)) if m else None,
                    vix=None,
                )
                if kind == "weekly":
                    mv = re.search(r"VIX: ([\d.]+)", user)
                    row["vix"] = float(mv.group(1)) if mv else None
                    row["fwd_spy_5d"] = fwd_spy(px, d["date"], last, 5)
                    row["fwd_spy_20d"] = fwd_spy(px, d["date"], last, 20)
                else:
                    x, n = fwd_excess(px, d["symbol"], d["date"], last)
                    row["fwd_excess_20d"], row["fwd_days"] = x, n
                rows.append(row)

    df = pd.DataFrame(rows)
    res: dict = {}

    # 1. actions
    res["actions"] = (
        df.groupby(["model", "period", "kind", "action"]).size().rename("n").reset_index().to_dict("records")
    )

    # 2. grounding (all evidence, and cuts only)
    g = df.explode("grounding").dropna(subset=["grounding"])
    res["grounding_all"] = g.groupby(["model", "grounding"]).size().unstack(fill_value=0).to_dict("index")
    res["grounding_cuts"] = g[g.cut].groupby(["model", "grounding"]).size().unstack(fill_value=0).to_dict("index")
    bad = g[g.cut & g.grounding.isin(["number not in input", "not found in input"])]
    examples_bad = []
    for _, r in df[df.id.isin(bad.id)].iterrows():
        for e, gg in zip(r.evidence, r.grounding):
            if gg in ("number not in input", "not found in input"):
                examples_bad.append(dict(model=r.model, id=r.id, action=r.action, evidence=e, check=gg))
    res["ungrounded_cut_evidence"] = examples_bad

    # 3. reasons
    single = df[df.kind != "weekly"]
    cuts = single[single.cut]
    theme_counts = {}
    for model in MODELS:
        c = Counter()
        sub = cuts[cuts.model == model]
        for reason in sub.reason:
            for t, pat in THEMES.items():
                if re.search(pat, reason or "", re.I):
                    c[t] += 1
        theme_counts[model] = {t: round(c[t] / max(len(sub), 1), 3) for t in THEMES}
    res["cut_reason_themes_share"] = theme_counts
    res["cuts_citing_uncertainty"] = (
        cuts.assign(u=cuts.reason.str.contains(r"uncertain", case=False, na=False))
        .groupby("model").u.mean().round(3).to_dict()
    )
    # pre-earnings delivery-figure releases treated as earnings (TSLA etc.)
    res["post_earnings_cuts_with_no_prior_release"] = int(
        cuts[(cuts.kind == "post_earnings")].reason.str.contains("no previous|not provided|lack of", case=False, na=False).sum()
    )

    # 4. drivers: cut rate by prior 20-day return and volatility
    s = single.dropna(subset=["ret20"]).copy()
    s["ret_bucket"] = pd.cut(s.ret20, [-100, -10, -5, 0, 5, 10, 100], labels=["< -10%", "-10 to -5%", "-5 to 0%", "0 to 5%", "5 to 10%", "> 10%"])
    s["vol_bucket"] = pd.qcut(s.vol20, 4, labels=["vol Q1 (low)", "Q2", "Q3", "Q4 (high)"])
    res["cut_rate_by_ret20"] = s.groupby(["model", "ret_bucket"], observed=True).cut.mean().round(3).unstack().to_dict("index")
    res["cut_rate_by_vol20"] = s.groupby(["model", "vol_bucket"], observed=True).cut.mean().round(3).unstack().to_dict("index")

    # 5. outcomes
    o = single.dropna(subset=["fwd_excess_20d"])
    out = o.groupby(["model", "period", "kind", "cut"]).agg(
        n=("fwd_excess_20d", "size"),
        mean_excess=("fwd_excess_20d", "mean"),
        share_underperformed=("fwd_excess_20d", lambda x: (x < 0).mean()),
    ).round(4).reset_index()
    res["outcome_single_name"] = out.to_dict("records")
    hit = o[o.cut].groupby(["model", "period"]).fwd_excess_20d.apply(lambda x: (x < 0).mean()).round(3)
    res["cut_hit_rate"] = {f"{a}_{b}": v for (a, b), v in hit.items()}

    w = df[df.kind == "weekly"]
    res["weekly"] = (
        w.groupby(["model", "period", "action"]).agg(
            n=("id", "size"), avg_vix=("vix", "mean"), spy_next_5d=("fwd_spy_5d", "mean"), spy_next_20d=("fwd_spy_20d", "mean")
        ).round(4).reset_index().to_dict("records")
    )
    res["weekly_cut_list"] = w[w.cut][["model", "date", "action", "vix", "fwd_spy_5d", "fwd_spy_20d", "reason"]].to_dict("records")

    # 6. agreement and names
    piv = df.pivot_table(index="id", columns="model", values="action", aggfunc="first").dropna()
    piv["kind"] = piv.index.str.split(":").str[1]
    agree = {}
    for k, sub in piv.groupby("kind"):
        both_cut = ((sub.llama != "hold") & (sub.qwen != "hold") & (sub.llama != "1.0") & (sub.qwen != "1.0")).sum()
        any_cut = (((sub.llama != "hold") & (sub.llama != "1.0")) | ((sub.qwen != "hold") & (sub.qwen != "1.0"))).sum()
        agree[k] = dict(n=len(sub), same_action=round((sub.llama == sub.qwen).mean(), 3),
                        cuts_by_either=int(any_cut), cuts_by_both=int(both_cut))
    res["model_agreement"] = agree
    res["most_cut_names"] = (
        cuts.groupby(["model", "symbol"]).size().rename("n").reset_index()
        .sort_values(["model", "n"], ascending=[True, False]).groupby("model").head(10).to_dict("records")
    )
    res["no_valid_answer"] = df[df.action == "no valid answer"].groupby(["model", "period"]).size().to_dict()
    res["no_valid_answer"] = {f"{a}_{b}": int(v) for (a, b), v in res["no_valid_answer"].items()}

    # examples: best and worst single-name cuts (by what followed)
    ex = o[o.cut].sort_values("fwd_excess_20d")
    keep = ["model", "date", "symbol", "kind", "action", "fwd_excess_20d", "reason", "evidence"]
    res["best_cuts"] = ex.head(8)[keep].to_dict("records")
    res["worst_cuts"] = ex.tail(8)[keep].to_dict("records")

    (OUT / "audit.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    df.drop(columns=["evidence"]).to_parquet(OUT / "decisions_flat.parquet")
    print(json.dumps({k: v for k, v in res.items() if k not in ("best_cuts", "worst_cuts", "ungrounded_cut_evidence", "weekly_cut_list", "actions")}, indent=1, default=str))
    print("ungrounded cut evidence:", len(examples_bad))


if __name__ == "__main__":
    main()
