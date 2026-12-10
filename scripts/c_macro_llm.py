"""Version C for the bond, FX and HY sleeves: the LLM may override the quant rule
(llm_roles.macro_override, Nile 2026-12-10). OpenRouter now; Torch later.

    uv run python scripts/c_macro_llm.py [--sleeves us_rates intl_bonds fx hy] [--workers 8]

Per decision date (macro sleeves monthly, HY weekly) in the test and final windows, the model
reads the latest FOMC statement released before the date, the rule's proposed positions and the
evidence behind them, and trailing returns (history_months), and picks one stance from a fixed
menu, quoting its evidence. follow_rule keeps the rule; any other stance replaces the positions
of the whole sleeve. Invalid answers keep the rule. Writes reports/version_c_macro/: decisions,
returns and a summary, with 2020-2023 labelled contaminated (inside the model's training data).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import httpx
import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]

import decisions  # noqa: E402
from tc.agents.llm_nodes import QuoteRule, _json_objects, missing_quotes  # noqa: E402
from tc.agents.sleeves import _ts, decide, sleeve_returns  # noqa: E402
from tc.control.event_graph import Rules  # noqa: E402
from tc.experiments.books import HYSleeve, Sleeve  # noqa: E402

DATA = ROOT / "data" / "parquet" / "universe_bloomberg_test"
FOMC = Path(r"C:\dev\NYU\Q2\macro engine\macro_dashboard")
CACHE = ROOT / "data" / "cache" / "c_macro"
OUT = ROOT / "reports" / "version_c_macro"
URL = "https://openrouter.ai/api/v1/chat/completions"
MACRO_POS = {"long": 1.0, "half_long": 0.5, "flat": 0.0, "half_short": -0.5, "short": -1.0}
HY_W = {"full": 1.0, "half": 0.5, "none": 0.0}
WHAT = {"us_rates": "US Treasury bonds by maturity (long = long duration, earns when yields fall)",
        "intl_bonds": "international government bonds (long = long duration)",
        "fx": "currencies against the US dollar (long = long the foreign currency, short USD)"}


def cfg() -> tuple[dict, dict]:
    scope = decisions.get("llm_roles.macro_override.scope")
    design = decisions.get("llm_roles.macro_override.design", allow_confirm=True)
    return scope, design


def windows() -> list[tuple[date, date]]:
    w = decisions.get("sleeves.windows.other")
    return [(date.fromisoformat(str(w[k][0])), date.fromisoformat(str(w[k][1])))
            for k in ("test", "final")]


def in_windows(d: date, ws: list[tuple[date, date]]) -> bool:
    return any(a <= d <= b for a, b in ws)


# --- FOMC statements, point in time ----------------------------------------------------------

def statements() -> pl.DataFrame:
    df = pl.read_parquet(FOMC / "data" / "text" / "fomc" / "documents.parquet")
    df = df.filter(pl.col("doc_type") == "statement").sort("release_ts_utc")
    return df.select("doc_date", "release_ts_utc", "text_path")


def fomc_for(st: pl.DataFrame, ts: datetime) -> tuple[str, str]:
    """Text of the latest statement released before `ts` (first 4,000 characters), and the
    previous statement's date."""
    prior = st.filter(pl.col("release_ts_utc") < ts)
    if not prior.height:
        return "(no statement)", "-"
    last = prior.row(-1, named=True)
    prev = prior.row(-2, named=True)["doc_date"] if prior.height > 1 else "-"
    text = (FOMC / last["text_path"]).read_text(encoding="utf-8", errors="replace")
    return f"FOMC statement released {last['doc_date']}:\n{text[:4000]}", str(prev)


# --- the model -------------------------------------------------------------------------------

def ask(messages: list[dict], design: dict, model: str, key: str) -> str:
    body = {"model": model, "messages": messages, "temperature": design["temperature"],
            "seed": design["seed"], "max_tokens": design["max_output_tokens"]}
    h = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    f = CACHE / f"{h}.json"
    if f.is_file():
        return json.loads(f.read_text(encoding="utf-8"))["text"]
    for attempt in range(4):
        try:
            r = httpx.post(URL, json=body, timeout=120,
                           headers={"Authorization": f"Bearer {key}"})
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"] or ""
            break
        except (httpx.HTTPError, KeyError, IndexError):
            if attempt == 3:
                raise
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"body": body, "text": text}), encoding="utf-8")
    return text


def parse(text: str, menu: list[str], source: str) -> tuple[str | None, str | None]:
    objs, _ = _json_objects(text)
    if len(objs) != 1 or not isinstance(objs[0], dict):
        return None, "not_json"
    o = objs[0]
    stance = o.get("stance")
    if stance not in menu:
        return None, "not_in_menu"
    ev = o.get("evidence")
    if not isinstance(ev, list) or not ev or not all(isinstance(q, str) for q in ev):
        return None, "no_evidence"
    if missing_quotes(ev, source, QuoteRule.from_register(
            decisions.get("llm_roles.evidence_quote_match"))):
        return None, "quote_not_in_input"
    return stance, None


SYSTEM = ("You manage the {what} sleeve of a multi-asset portfolio. At each decision date a "
          "quantitative rule (momentum + carry) proposes positions. You may follow the rule or "
          "override it for the whole sleeve. Choose one stance from: {menu}. {legend} "
          "Use only the information given. Answer with one JSON object and nothing else: "
          '{{"stance": "<one of the menu>", "evidence": ["<exact text>", ...]}}. Each evidence '
          'item must be copied character for character from the input: a sentence of the FOMC '
          'statement or a full instrument line. Do not summarize or rephrase.')


# prompt v2 (Nile 2026-12-10): a specialist PM framing per sleeve, run as a second trial after v1;
# same model, inputs, menu and quote check. v1 results are kept and reported next to v2.
PERSONA = {
    "rates": ("You are an experienced rates portfolio manager. Think like one: the Fed's direction "
              "drives the front end and the trend in yields; in a hiking cycle or when the statement "
              "turns more concerned about inflation, cut duration; in a cutting cycle or when it "
              "turns more concerned about growth and employment, add duration. Respect the recent "
              "trend in prices over 3 to 12 months; carry is worth holding only when the trend "
              "agrees. Changes in the statement's wording from one meeting to the next matter more "
              "than its level. "),
    "fx": ("You are an experienced FX portfolio manager. Think like one: currencies move with "
           "interest-rate differentials and with the Fed's direction relative to other central "
           "banks; a hawkish Fed tends to lift the US dollar, a dovish Fed to weaken it; respect "
           "the recent trend, and hold carry only when the trend agrees. "),
    "hy": ("You are an experienced high-yield credit portfolio manager. Think like one: hold credit "
           "when spreads are wide or tightening, volatility (VIX, MOVE) is calm or falling and the "
           "Fed is not tightening into weakness; move to Treasuries when spreads widen, volatility "
           "jumps or the Fed tightens into a slowing economy. "),
}
SLEEVE_PERSONA = {"us_rates": "rates", "intl_bonds": "rates", "fx": "fx", "hy": "hy"}
PROMPT_VERSION = "v1"


def system_text(sleeve: str, **kw: str) -> str:
    text = SYSTEM.format(**kw)
    return PERSONA[SLEEVE_PERSONA[sleeve]] + text if PROMPT_VERSION == "v2" else text


def pct(x: float | None) -> str:
    return "n/a" if x is None or not np.isfinite(x) else f"{100 * x:+.1f}%"


def trailing(rets: list[float], n: int) -> float | None:
    if len(rets) < n:
        return None
    return float(np.prod([1 + r for r in rets[-n:]]) - 1)


# --- macro sleeves (monthly) -----------------------------------------------------------------

def run_macro(sleeve: str, st: pl.DataFrame, key: str, workers: int) -> dict:
    scope, design = cfg()
    menu = design["macro_answer"]
    panel = Sleeve(sleeve, data=DATA).prepared_panel()
    dec = decide(panel, sleeve, Rules())
    df = panel.join(dec, on=["date", "instrument"]).sort("date", "instrument")
    ws = windows()
    hist = int(scope["history_months"])
    rule_ret = sleeve_returns(panel, dec, sleeve).sort("date")
    jobs = []
    for d in sorted(set(df["date"].to_list())):
        if not in_windows(d, ws):
            continue
        ts = _ts(d)
        g = df.filter(pl.col("date") == d)
        lines = []
        for r in g.iter_rows(named=True):
            past = df.filter((pl.col("instrument") == r["instrument"]) & (pl.col("date") < d)
                             )["ret_next"].to_list()[-hist:]
            lines.append(f"- {r['instrument']}: rule position {r['position']:+.2f}; momentum "
                         f"{r['mom_vol_adj']:+.2f}; carry {r['carry']:+.4f}; 12m vol "
                         f"{100 * r['vol_12m']:.1f}%; trailing 3m {pct(trailing(past, 3))}, "
                         f"12m {pct(trailing(past, 12))}, 24m {pct(trailing(past, 24))}")
        own = rule_ret.filter(pl.col("date") < d)["ret"].to_list()[-hist:]
        fomc, prev = fomc_for(st, ts)
        user = (f"Decision date: {d}\n\n{fomc}\n(Previous statement: {prev})\n\nInstruments "
                f"(the rule's proposal and its evidence):\n" + "\n".join(lines)
                + f"\n\nThe rule's own trailing return: 12m {pct(trailing(own, 12))}, 24m "
                f"{pct(trailing(own, 24))}.")
        legend = ("long = +1 in every instrument, half_long = +0.5, flat = 0, half_short = -0.5, "
                  "short = -1; follow_rule keeps the rule's positions.")
        msgs = [{"role": "system", "content": system_text(sleeve, what=WHAT[sleeve],
                                                          menu=", ".join(menu), legend=legend)},
                {"role": "user", "content": user}]
        jobs.append((d, msgs, user))
    answers = call_all(jobs, menu, design, scope["model"], key, workers)
    over = []
    for r in dec.iter_rows(named=True):
        a = answers.get(r["date"])
        s = a["stance"] if a else "follow_rule"
        over.append({**r, "position": r["position"] if s in (None, "follow_rule")
                     else MACRO_POS[s]})
    dec_c = pl.DataFrame(over)
    passive = dec.with_columns(pl.lit(1.0).alias("position"))
    return {"B": sleeve_returns(panel, dec, sleeve), "C": sleeve_returns(panel, dec_c, sleeve),
            "A": sleeve_returns(panel, passive, sleeve), "answers": answers, "ppy": 12}


# --- HY (weekly) -------------------------------------------------------------------------------

def run_hy(st: pl.DataFrame, key: str, workers: int) -> dict:
    scope, design = cfg()
    menu = design["hy_answer"]
    book = HYSleeve(data=DATA)
    panel = book.panel().sort("date")
    rule = book.returns(Rules()).sort("date")
    df = panel.join(rule.select("date", "weight"), on="date")
    ws = windows()
    weeks = int(scope["history_months"] * 52 / 12)
    jobs, hist = [], []
    for r in df.iter_rows(named=True):
        d = r["date"]
        if in_windows(d, ws):
            fomc, prev = fomc_for(st, _ts(d))
            past = [h for h in hist][-weeks:]
            user = (f"Decision date: {d}\n\n{fomc}\n(Previous statement: {prev})\n\nHY credit "
                    f"inputs: spread level {r['spread_level']:.2f}; spread change 4w "
                    f"{r['spread_chg_4w']:+.2f}; HY trend {r['hy_trend']:+.3f}; VIX "
                    f"{r['vix_level']:.1f} (4w change {r['vix_chg_4w']:+.1f}); MOVE "
                    f"{r['move_level']:.1f}. The rule's proposed HY weight: {r['weight']:.2f} "
                    f"(the rest in Treasuries). Trailing HY return over Treasuries: 13w "
                    f"{pct(trailing(past, 13))}, 52w {pct(trailing(past, 52))}, 104w "
                    f"{pct(trailing(past, 104))}.")
            legend = ("full = 100% HY, half = 50% HY and 50% Treasuries, none = 100% Treasuries; "
                      "follow_rule keeps the rule's weight.")
            msgs = [{"role": "system", "content": system_text(
                "hy", what="high-yield credit (HY vs Treasuries)", menu=", ".join(menu),
                legend=legend)}, {"role": "user", "content": user}]
            jobs.append((d, msgs, user))
        hist.append(r["hy_ret_next"] - r["ust_ret_next"])
    answers = call_all(jobs, menu, design, scope["model"], key, workers)
    rows, held = [], {"A": 1.0, "B": 1.0, "C": 1.0}
    out = {k: [] for k in held}
    for r in df.iter_rows(named=True):
        a = answers.get(r["date"])
        s = a["stance"] if a else "follow_rule"
        w = {"A": 1.0, "B": r["weight"],
             "C": r["weight"] if s in (None, "follow_rule") else HY_W[s]}
        for k in out:
            out[k].append({"date": r["date"], "ret": w[k] * r["hy_ret_next"] + (1 - w[k])
                           * r["ust_ret_next"] - r["cash_next"],
                           "turnover": abs(w[k] - held[k])})
            held[k] = w[k]
    return {**{k: pl.DataFrame(v) for k, v in out.items()}, "answers": answers, "ppy": 52}


def call_all(jobs: list, menu: list[str], design: dict, model: str, key: str,
             workers: int) -> dict:
    def one(j: tuple) -> tuple:
        d, msgs, user = j
        text = ask(msgs, design, model, key)
        stance, why = parse(text, menu, user)
        return d, {"stance": stance, "invalid": why, "raw": text}
    with ThreadPoolExecutor(workers) as ex:
        return dict(ex.map(one, jobs))


# --- summary -----------------------------------------------------------------------------------

def stats(r: pl.DataFrame, ppy: int, bp: float, a: date, b: date) -> dict:
    x = r.filter((pl.col("date") >= a) & (pl.col("date") <= b))
    if x.height < 3:
        return {"n": x.height}
    net = x["ret"].to_numpy() - x["turnover"].to_numpy() * bp / 1e4
    ann = float(np.prod(1 + net) ** (ppy / len(net)) - 1)
    sd = float(np.std(net, ddof=1) * np.sqrt(ppy))
    return {"n": x.height, "ann_return": round(ann, 4),
            "sharpe": round(float(np.mean(net) * ppy / sd), 3) if sd > 0 else None}


PERIODS = [("2020-2023 (contaminated)", date(2020, 1, 1), date(2023, 12, 31)),
           ("2024 (evidence)", date(2024, 1, 1), date(2024, 12, 31)),
           ("2026 (evidence)", date(2026, 1, 1), date(2026, 12, 31)),
           ("test 2020-2024", date(2020, 1, 1), date(2024, 12, 31))]


def api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        for env in (ROOT / ".env", ROOT.parent / ".env"):
            if env.is_file():
                for line in env.read_text(encoding="utf-8").splitlines():
                    if line.startswith("OPENROUTER_API_KEY="):
                        key = line.split("=", 1)[1].strip().strip('"')
    if not key:
        raise SystemExit("OPENROUTER_API_KEY not found")
    return key


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--sleeves", nargs="+", default=["us_rates", "intl_bonds", "fx", "hy"])
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--prompt", choices=["v1", "v2"], default="v1")
    a = p.parse_args()
    global PROMPT_VERSION, OUT
    PROMPT_VERSION = a.prompt
    if a.prompt == "v2":
        OUT = OUT.parent / (OUT.name + "_prompt_v2")
    key = api_key()
    bp = float(decisions.get("evaluation.costs_bp"))
    st = statements()
    OUT.mkdir(parents=True, exist_ok=True)
    rows, dec_rows = [], []
    for s in a.sleeves:
        res = run_hy(st, key, a.workers) if s == "hy" else run_macro(s, st, key, a.workers)
        for d, ans in res["answers"].items():
            dec_rows.append({"sleeve": s, "date": d, "stance": ans["stance"],
                             "invalid": ans["invalid"], "raw": ans["raw"][:2000]})
        for name, a0, b0 in PERIODS:
            for v in ("A", "B", "C"):
                rows.append({"sleeve": s, "period": name, "version": v,
                             **stats(res[v], res["ppy"], bp, a0, b0)})
        print(s, "done:", len(res["answers"]), "decisions,",
              sum(1 for x in res["answers"].values() if x["invalid"]), "invalid")
    summ = pl.DataFrame(rows)
    summ.write_csv(OUT / "summary.csv")
    pl.DataFrame(dec_rows).write_csv(OUT / "decisions.csv")
    print(summ)


if __name__ == "__main__":
    main()
