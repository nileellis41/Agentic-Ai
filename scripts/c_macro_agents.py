"""Multi-agent version C for the bond, FX and HY books (llm_roles.macro_override.agents,
Nile 2026-12-10): Bull, Bear and PM are LLM agents inside the LangGraph
(tc.control.event_graph); the Risk Manager and Auditor stay rule nodes. Equities unchanged.

    uv run python scripts/c_macro_agents.py [--sleeves us_rates intl_bonds fx hy] [--workers 8]

One graph pass per sleeve and decision date (macro monthly, HY weekly) in the test and final
windows. Bull argues for the long side (long duration / long foreign currencies vs USD / long HY),
Bear against, each with a macro regime view, a 0-10 conviction score and quoted evidence. The PM
reads both arguments and the rule's proposal and picks a stance from the fixed menu. Inputs: the
latest FOMC statement and minutes released before the date, the rule's evidence and positions,
trailing returns. Writes reports/version_c_agents/ (decisions with every agent's argument,
returns, summary); 2020-2023 labelled contaminated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import polars as pl

import c_macro_llm as base  # scripts/c_macro_llm.py: data, FOMC, OpenRouter client, stats
import decisions
from tc.agents.legacy.macro_context import minutes_body
from tc.agents.llm_nodes import QuoteRule, _json_objects, missing_quotes
from tc.agents.messages import Case, Evidence, PMDecision
from tc.agents.sleeves import _ts, decide, sleeve_returns
from tc.control.event_graph import EventNodes, Rules, run_event
from tc.experiments.books import HYSleeve, Sleeve

OUT = base.ROOT / "reports" / "version_c_agents"
REGIMES = ["rising_rates", "falling_rates", "stagflation", "recession", "goldilocks"]

MINDSET = (
    "Think like an experienced macro portfolio manager. Identify the regime first: rising rates "
    "(Fed hiking or inflation sticky: short duration, long US dollar, cautious on credit); falling "
    "rates (Fed cutting, inflation easing, growth slowing: long duration); stagflation (inflation "
    "high while growth weakens: short duration, long US dollar, out of high yield); recession "
    "(growth falling fast: long duration, out of high yield); goldilocks (steady growth, calm "
    "inflation: hold carry, own high yield). Changes in the Fed's wording from one statement to the "
    "next and in the minutes matter more than levels. Respect price trends over 3 to 12 months. ")
LONG_SIDE = {"us_rates": "long duration in US Treasuries (earns when yields fall)",
             "intl_bonds": "long duration in international government bonds",
             "fx": "long the foreign currencies against the US dollar (short USD)",
             "hy": "holding high-yield credit instead of Treasuries"}
FORMAT = ("Each evidence item must be copied character for character from the input (a sentence of "
          "the FOMC text or a full instrument line); do not summarize. Answer with one JSON object "
          "and nothing else.")


def side_prompt(sleeve: str, side: str) -> str:
    want = LONG_SIDE[sleeve]
    role = (f"You are the Bull on a macro desk. Make the strongest honest case FOR {want}."
            if side == "bull" else
            f"You are the Bear on a macro desk. Make the strongest honest case AGAINST {want}.")
    return (role + " " + MINDSET + "Score your conviction from 0 (no case) to 10 (very strong). "
            + FORMAT + ' {"score": <0-10>, "regime": "<' + " | ".join(REGIMES)
            + '>", "argument": "<at most 80 words>", "evidence": ["<exact text>", ...]}')


def pm_prompt(sleeve: str, menu: list[str], legend: str) -> str:
    return ("You are the Portfolio Manager of the " + base.WHAT.get(sleeve, "high-yield credit")
            + " sleeve on a macro desk. The Bull and the Bear have argued their cases and a "
            "quantitative rule (momentum + carry) has proposed positions. " + MINDSET
            + "Weigh both arguments and decide. Choose one stance from: " + ", ".join(menu) + ". "
            + legend + " " + FORMAT + ' {"stance": "<one of the menu>", "regime": "<'
            + " | ".join(REGIMES) + '>", "reason": "<at most 60 words>", "evidence": '
            '["<exact text>", ...]}')


def latest_minutes(docs: pl.DataFrame, ts: datetime) -> str:
    prior = docs.filter((pl.col("doc_type") == "minutes") & (pl.col("release_ts_utc") < ts))
    if not prior.height:
        return ""
    last = prior.sort("release_ts_utc").row(-1, named=True)
    text = (base.FOMC / last["text_path"]).read_text(encoding="utf-8", errors="replace")
    return f"\n\nFOMC minutes released {last['doc_date']} (excerpt):\n{minutes_body(text)[:3000]}"


def check(text: str, source: str, keys: dict) -> tuple[dict | None, str | None]:
    objs, _ = _json_objects(text)
    if len(objs) != 1 or not isinstance(objs[0], dict):
        return None, "not_json"
    o = objs[0]
    for k, ok in keys.items():
        if not ok(o.get(k)):
            return None, f"bad_{k}"
    ev = o.get("evidence")
    if not isinstance(ev, list) or not ev or not all(isinstance(q, str) for q in ev):
        return None, "no_evidence"
    if missing_quotes(ev, source, QuoteRule.from_register(
            decisions.get("llm_roles.evidence_quote_match"))):
        return None, "quote_not_in_input"
    return o, None


class Agents:
    """The LLM Bull, Bear and PM nodes for one sleeve; every answer is kept for the report."""

    def __init__(self, sleeve: str, menu: list[str], legend: str, key: str):
        self.sleeve, self.menu, self.legend, self.key = sleeve, menu, legend, key
        _, self.design = base.cfg()
        self.design = {**self.design, "max_output_tokens": 700}
        self.model = decisions.get("llm_roles.macro_override.agents")["model"]
        self.log: dict = {}

    def _ask(self, system: str, user: str) -> str:
        return base.ask([{"role": "system", "content": system}, {"role": "user", "content": user}],
                        self.design, self.model, self.key)

    def case(self, side: str):  # noqa: ANN201
        def node(e: dict) -> Case:
            text = self._ask(side_prompt(self.sleeve, side), e["user"])
            o, why = check(text, e["user"], {
                "score": lambda v: isinstance(v, int | float) and 0 <= v <= 10,
                "regime": lambda v: v in REGIMES})
            self.log.setdefault(e["date"], {})[side] = {"answer": o, "invalid": why,
                                                       "raw": text[:1500]}
            if o is None:
                return Case(side=side, score=0.0, evidence=(), missing=(f"llm_{why}",))
            s = float(o["score"]) / 10
            return Case(side=side, score=s, evidence=(Evidence(
                name=f"llm_{side}", value=float(o["score"]), z=s, weight=1.0,
                asof=e["decision_ts"]),))
        return node

    def pm(self, e: dict, bull: Case, bear: Case, rules: Rules) -> PMDecision:
        lg = self.log.get(e["date"], {})
        def arg(side: str) -> str:
            a = (lg.get(side) or {}).get("answer")
            return ("(no valid case)" if not a else
                    f"score {a['score']}/10, regime {a['regime']}: {a['argument']}")
        user = (e["user"] + f"\n\nBull's case: {arg('bull')}\nBear's case: {arg('bear')}")
        text = self._ask(pm_prompt(self.sleeve, self.menu, self.legend), user)
        o, why = check(text, user, {"stance": lambda v: v in self.menu,
                                    "regime": lambda v: v in REGIMES})
        lg["pm"] = {"answer": o, "invalid": why, "raw": text[:1500]}
        self.log[e["date"]] = lg
        stance = "follow_rule" if o is None else o["stance"]
        if stance == "follow_rule" and self.sleeve != "hy":  # the rule's per-instrument positions
            lg["value"] = None
            return PMDecision(direction="flat", net=bull.score - bear.score, requested_size=0.0,
                              reason="pm: follow_rule (rule positions kept per instrument)")
        if stance == "follow_rule":
            w = e["rule_value"]
        else:
            w = (base.HY_W if self.sleeve == "hy" else base.MACRO_POS)[stance]
        lg["value"] = None if stance == "follow_rule" else w
        net = bull.score - bear.score
        if self.sleeve == "hy":
            return PMDecision(direction="risk_on" if w > 0 else "flat", net=net,
                              requested_size=abs(w), reason=f"pm: {stance}")
        return PMDecision(direction="long" if w > 0 else "short" if w < 0 else "flat",
                          net=net, requested_size=abs(w), reason=f"pm: {stance}")

    def nodes(self) -> EventNodes:
        cap = float(decisions.get("sleeves.macro.max_position"))
        return EventNodes(gate=lambda e: (True, "no gate in the sleeves"),
                          bull=self.case("bull"), bear=self.case("bear"), pm=self.pm,
                          risk=lambda e, d, r: (min(d.requested_size, cap), None),
                          audit=lambda e: 1.0)


def run_graph(agents: Agents, events: list[dict], workers: int) -> dict:
    nodes, rules = agents.nodes(), Rules(highvol_gate=False)

    def one(e: dict) -> tuple:
        st = run_event(nodes, rules, e)
        lg = agents.log.setdefault(e["date"], {})
        lg["input_sha256"] = hashlib.sha256(e["user"].encode()).hexdigest()
        lg["trace"] = list(st.get("trace") or [])
        d = st.get("decision")
        lg["pm_decision"] = None if d is None else d.model_dump()
        lg["final_size_after_risk_manager"] = st.get("final_size")
        return e["date"], st
    with ThreadPoolExecutor(workers) as ex:
        return dict(ex.map(one, events))


def macro_events(sleeve: str, docs: pl.DataFrame, st: pl.DataFrame) -> tuple:
    scope, _ = base.cfg()
    panel = Sleeve(sleeve, data=base.DATA).prepared_panel()
    dec = decide(panel, sleeve, Rules())
    df = panel.join(dec, on=["date", "instrument"]).sort("date", "instrument")
    hist, ws, events = int(scope["history_months"]), base.windows(), []
    rule_ret = sleeve_returns(panel, dec, sleeve).sort("date")
    for d in sorted(set(df["date"].to_list())):
        if not base.in_windows(d, ws):
            continue
        ts, g, lines = _ts(d), df.filter(pl.col("date") == d), []
        for r in g.iter_rows(named=True):
            past = df.filter((pl.col("instrument") == r["instrument"]) & (pl.col("date") < d)
                             )["ret_next"].to_list()[-hist:]
            lines.append(f"- {r['instrument']}: rule position {r['position']:+.2f}; momentum "
                         f"{r['mom_vol_adj']:+.2f}; carry {r['carry']:+.4f}; 12m vol "
                         f"{100 * r['vol_12m']:.1f}%; trailing 3m {base.pct(base.trailing(past, 3))}"
                         f", 12m {base.pct(base.trailing(past, 12))}, 24m "
                         f"{base.pct(base.trailing(past, 24))}")
        own = rule_ret.filter(pl.col("date") < d)["ret"].to_list()[-hist:]
        fomc, prev = base.fomc_for(st, ts)
        user = (f"Decision date: {d}\n\n{fomc}\n(Previous statement: {prev})"
                f"{latest_minutes(docs, ts)}\n\nInstruments (the rule's proposal and its "
                f"evidence):\n" + "\n".join(lines) + f"\n\nThe rule's own trailing return: 12m "
                f"{base.pct(base.trailing(own, 12))}, 24m {base.pct(base.trailing(own, 24))}.")
        events.append({"date": d, "decision_ts": ts, "user": user, "rule_value": None})
    return panel, dec, events


def hy_events(docs: pl.DataFrame, st: pl.DataFrame) -> tuple:
    scope, _ = base.cfg()
    book = HYSleeve(data=base.DATA)
    panel = book.panel().sort("date")
    rule = book.returns(Rules()).sort("date")
    df = panel.join(rule.select("date", "weight"), on="date")
    weeks, ws, events, hist = int(scope["history_months"] * 52 / 12), base.windows(), [], []
    for r in df.iter_rows(named=True):
        d = r["date"]
        if base.in_windows(d, ws):
            ts = _ts(d)
            fomc, prev = base.fomc_for(st, ts)
            past = hist[-weeks:]
            user = (f"Decision date: {d}\n\n{fomc}\n(Previous statement: {prev})"
                    f"{latest_minutes(docs, ts)}\n\nHY credit inputs: spread level "
                    f"{r['spread_level']:.2f}; spread change 4w {r['spread_chg_4w']:+.2f}; HY trend "
                    f"{r['hy_trend']:+.3f}; VIX {r['vix_level']:.1f} (4w change "
                    f"{r['vix_chg_4w']:+.1f}); MOVE {r['move_level']:.1f}. The rule's proposed HY "
                    f"weight: {r['weight']:.2f} (the rest in Treasuries). Trailing HY return over "
                    f"Treasuries: 13w {base.pct(base.trailing(past, 13))}, 52w "
                    f"{base.pct(base.trailing(past, 52))}, 104w {base.pct(base.trailing(past, 104))}.")
            events.append({"date": d, "decision_ts": ts, "user": user,
                           "rule_value": r["weight"]})
        hist.append(r["hy_ret_next"] - r["ust_ret_next"])
    return df, events


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--sleeves", nargs="+", default=["us_rates", "intl_bonds", "fx", "hy"])
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args()
    key = base.api_key()
    _, design = base.cfg()
    bp = float(decisions.get("evaluation.costs_bp"))
    docs = pl.read_parquet(base.FOMC / "data" / "text" / "fomc" / "documents.parquet")
    st = base.statements()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit_trail.jsonl").unlink(missing_ok=True)
    rows, logs = [], []
    for s in a.sleeves:
        if s == "hy":
            menu = design["hy_answer"]
            legend = ("full = 100% HY, half = 50% HY and 50% Treasuries, none = 100% Treasuries; "
                      "follow_rule keeps the rule's weight.")
            df, events = hy_events(docs, st)
            ag = Agents(s, menu, legend, key)
            states = run_graph(ag, events, a.workers)
            out, held = {k: [] for k in "ABD"}, {k: 1.0 for k in "ABD"}
            for r in df.iter_rows(named=True):
                stt = states.get(r["date"])
                wd = r["weight"] if stt is None else float(stt.get("final_size") or 0.0) * (
                    1.0 if stt["decision"].direction == "risk_on" else 0.0)
                w = {"A": 1.0, "B": r["weight"], "D": wd}
                for k in out:
                    out[k].append({"date": r["date"], "ret": w[k] * r["hy_ret_next"]
                                   + (1 - w[k]) * r["ust_ret_next"] - r["cash_next"],
                                   "turnover": abs(w[k] - held[k])})
                    held[k] = w[k]
            res = {k: pl.DataFrame(v) for k, v in out.items()}
            ppy = 52
        else:
            menu = design["macro_answer"]
            legend = ("long = +1 in every instrument, half_long = +0.5, flat = 0, half_short = -0.5, "
                      "short = -1; follow_rule keeps the rule's positions.")
            panel, dec, events = macro_events(s, docs, st)
            ag = Agents(s, menu, legend, key)
            states = run_graph(ag, events, a.workers)
            over = []
            for r in dec.iter_rows(named=True):
                v = (ag.log.get(r["date"]) or {}).get("value")
                stt = states.get(r["date"])
                if v is None or stt is None:
                    pos = r["position"]
                else:  # the graph's final position: direction x size after the Risk Manager
                    sign = {"long": 1.0, "short": -1.0, "flat": 0.0}[stt["decision"].direction]
                    pos = sign * float(stt.get("final_size") or 0.0)
                over.append({**r, "position": pos})
            res = {"A": sleeve_returns(panel, dec.with_columns(pl.lit(1.0).alias("position")), s),
                   "B": sleeve_returns(panel, dec, s),
                   "D": sleeve_returns(panel, pl.DataFrame(over), s)}
            ppy = 12
        with (OUT / "audit_trail.jsonl").open("a", encoding="utf-8") as fa:
            for d, lg in sorted(ag.log.items()):
                fa.write(json.dumps({"sleeve": s, "date": str(d), "model": ag.model,
                                     "run_at": datetime.now().isoformat(timespec="seconds"),
                                     **lg}, default=str) + "\n")
        for d, lg in ag.log.items():
            logs.append({"sleeve": s, "date": str(d),
                         **{f"{k}_{f}": json.dumps((lg.get(k) or {}).get(f))[:1200]
                            for k in ("bull", "bear", "pm") for f in ("answer", "invalid")}})
        for name, a0, b0 in base.PERIODS:
            for v in ("A", "B", "D"):
                rows.append({"sleeve": s, "period": name, "version": v,
                             **base.stats(res[v], ppy, bp, a0, b0)})
        inv = {k: sum(1 for lg in ag.log.values() if (lg.get(k) or {}).get("invalid"))
               for k in ("bull", "bear", "pm")}
        print(s, "done:", len(events), "graph passes; invalid", inv)
    pl.DataFrame(rows).write_csv(OUT / "summary.csv")
    pl.DataFrame(logs).write_csv(OUT / "decisions.csv")
    print(pl.DataFrame(rows))


if __name__ == "__main__":
    main()
