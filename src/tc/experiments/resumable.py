"""Resumable, parallel run of the presentation items and the rule study (Nile 2026-12-08).

    uv run python scripts/run_queue.py [--tag substitute] [--workers N]

1. Resume: every item writes to its own folder and is complete when its last file exists
   (rule-study items: manifest.json with the current register hash; placebo batches:
   sharpes.json; written last, atomically). A restart skips complete items; finished work is
   never rerun.
2. Parallel: items run in a process pool of (CPU cores - 1) workers.
3. Shared setup: each worker loads a sleeve's panel and its fit-window scaler and band once and
   reuses them for every rule variant (the fit reads no rule). The combined book of a variant
   is built from the six sleeves' saved return series of that variant, not rerun.
4. Placebo: tc.experiments.fast_placebo, after its exactness gate per sleeve; a sleeve whose
   gate fails runs its batches through the graph.
5. Order: the presentation items (versions A and B per sleeve and the combined book:
   scripts/run_universe.py; the placebos) first; rule-study items start when none is left.
6. Logs: reports/queue/<tag>/main.log and worker_<pid>.log, one timestamped line per
   completed item; status.json is rewritten after every item.

Outputs are the paths the presentation already reads: reports/universe_report/<tag>/
placebo_<sleeve>.json and reports/experiments/rule_study/<tag>/comparison.csv.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
EXPERIMENT = ROOT / "experiments" / "rule_study.yaml"
PLACEBO_SLEEVES = ("hy", "us_rates", "intl_bonds", "fx", "commodities", "equity")
BATCH = 50  # draws per placebo batch (work split only; Claude's choice, not a register value)

FAMILY_SUFFIX_ENV = "TC_FAMILY_SUFFIX"  # e.g. _bloomberg_test: a swap test's own trial family

_LOG: Path | None = None
_CACHE: dict[str, Any] = {}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def log(msg: str, path: Path | None = None) -> None:
    p = path or _LOG
    line = f"{now()} {msg}"
    if p is not None:
        with p.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    print(line, flush=True)


def atomic_json(path: Path, obj: Any) -> None:  # noqa: ANN401
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


def load_exp() -> dict[str, Any]:
    """The rule study, its family suffixed by TC_FAMILY_SUFFIX (set by run_queue.py
    --family-suffix; inherited by the workers)."""
    from tc.experiments import runner
    exp = runner.load(EXPERIMENT)
    exp["family"] += os.environ.get(FAMILY_SUFFIX_ENV, "")
    return exp


# ------------------------------------------------------------------------- paths


class Paths:
    def __init__(self, tag: str) -> None:
        self.tag = tag
        self.sub = ROOT / "reports" / "universe_report" / tag
        self.work = self.sub / "_placebo_batches"
        self.runs = ROOT / "reports" / "experiments"
        self.rule = self.runs / "rule_study" / tag
        self.logs = ROOT / "reports" / "queue" / tag


# ------------------------------------------------------------------------- workers


def _init_worker(log_dir: str) -> None:
    global _LOG
    _LOG = Path(log_dir) / f"worker_{os.getpid()}.log"
    log(f"worker start pid={os.getpid()}")


def _windows_no_fit(sleeve: str) -> dict:
    from tc.agents.sleeves import windows
    return {w: v for w, v in windows(sleeve).items() if w != "fit"}


def _placebo_panel(sleeve: str) -> pl.DataFrame:
    key = ("placebo_panel", sleeve)
    if key not in _CACHE:
        from tc.experiments import fast_placebo as fp
        from tc.experiments.books import get_book
        _CACHE[key] = fp.hy_panel() if sleeve == "hy" else get_book(sleeve).prepared_panel()
    return _CACHE[key]


def job_universe(tag: str) -> dict:
    t = time.time()
    subprocess.run([sys.executable, str(ROOT / "scripts" / "run_universe.py"), "--tag", tag],
                   cwd=ROOT, check=True, capture_output=True)
    log(f"done universe A vs B + combined ({time.time() - t:.1f} s)")
    return {"seconds": time.time() - t}


def job_gate(tag: str, sleeve: str) -> dict:
    from tc.experiments import fast_placebo as fp
    from tc.experiments.books import get_book
    t = time.time()
    res = fp.exact_check(_placebo_panel(sleeve), sleeve, _windows_no_fit(sleeve),
                         get_book(sleeve).periods_per_year)
    res["method"] = "fast" if res["exact"] else "graph"
    atomic_json(Paths(tag).work / sleeve / "gate.json", res)
    log(f"done placebo gate {sleeve}: exact={res['exact']} -> {res['method']} "
        f"({time.time() - t:.1f} s)")
    return {"seconds": time.time() - t}


def job_batch(tag: str, sleeve: str, b: int, method: str, n: int) -> dict:
    from tc.experiments import fast_placebo as fp
    from tc.experiments.books import get_book
    t = time.time()
    draws = list(range(b * BATCH, min((b + 1) * BATCH, n)))
    panels = fp.draw_panels(_placebo_panel(sleeve), sleeve, draws)
    f = fp.sharpes_fast if method == "fast" else fp.sharpes_graph
    sh = f(panels, sleeve, _windows_no_fit(sleeve), get_book(sleeve).periods_per_year)
    atomic_json(Paths(tag).work / sleeve / f"batch_{b:03d}" / "sharpes.json",
                {"draws": draws, "method": method, "sharpes": sh, "created": now()})
    log(f"done placebo {sleeve} batch {b} draws {draws[0]}-{draws[-1]} [{method}] "
        f"({time.time() - t:.1f} s)")
    return {"seconds": time.time() - t}


def _rule_returns(book_name: str, v: dict) -> pl.DataFrame:
    """The sleeve's full return series under the variant (date, ret, turnover, net, ...). The
    panel and its fit are loaded once per worker; a variant with register overrides is run
    without the cache (an override may change the fit)."""
    import decisions
    from tc.experiments.books import get_book
    from tc.experiments.runner import rules_for
    book = get_book(book_name)
    rules = rules_for(v)
    if v.get("overrides"):
        with decisions.overrides(v["overrides"]):
            return book.returns(rules)
    key = ("fit", book_name)
    if key not in _CACHE:
        if book_name == "hy":
            panel = book.panel()
            _CACHE[key] = (panel, book.fit(book.with_ts(panel)))
        else:
            from tc.agents.sleeves import fit
            panel = book.prepared_panel()
            _CACHE[key] = (panel, fit(panel, book_name))
    panel, fitted = _CACHE[key]
    return book.returns(rules, panel=panel, fitted=fitted)


def job_rule(tag: str, book_name: str, v: dict, reg: str) -> dict:
    from tc.experiments import runner
    t = time.time()
    exp = load_exp()
    out = Paths(tag).rule
    full = _rule_returns(book_name, v)
    d = out / book_name / v["name"]
    d.mkdir(parents=True, exist_ok=True)
    full.write_parquet(d / "sleeve_returns.parquet")  # with net: the combined book reads it
    runner.write_item(out, exp, tag, reg, book_name, v, full.select("date", "ret", "turnover"))
    log(f"done rule {book_name}/{v['name']} ({time.time() - t:.1f} s)")
    return {"seconds": time.time() - t}


def combined_from_saved(out: Path, vname: str, rules: Any) -> pl.DataFrame:  # noqa: ANN401
    """Combined.run(rules) from the sleeves' saved series of this variant. Items written by the
    serial runner have no sleeve_returns.parquet (no `net`): a macro sleeve (combine reads its
    net) is recomputed in memory, and its ret and turnover must equal the saved returns.parquet
    exactly (the finished item is not rewritten); any other sleeve gets net = null, which
    combine never reads for an unscaled sleeve."""
    from tc.agents.sleeves import MACRO, combine
    from tc.experiments.books import Combined, to_monthly
    from tc.experiments.runner import load
    comb = Combined()
    variant = next(v for v in [{"name": "base"}, *load(EXPERIMENT)["variants"]]
                   if v["name"] == vname)
    rets = {}
    for m in comb.members:
        d = out / m / vname
        if (d / "sleeve_returns.parquet").is_file():
            r = pl.read_parquet(d / "sleeve_returns.parquet")
        elif m in MACRO:
            # ret must be identical; turnover may differ in the last bit between processes
            # (sleeve_returns sums turnover over a Python set of names: hash-seed order)
            new = _rule_returns(m, variant)
            saved = pl.read_parquet(d / "returns.parquet")
            tdiff = float((new["turnover"] - saved["turnover"]).abs().max())
            if not (new["date"].equals(saved["date"]) and new["ret"].equals(saved["ret"])
                    and tdiff <= 1e-12):
                raise RuntimeError(f"{d}: recomputed series differs from returns.parquet")
            r = saved.with_columns(new["net"])
            log(f"combined/{vname}: {m} net recomputed; ret identical to saved, turnover max "
                f"diff {tdiff:.1e}; saved ret and turnover used")
        elif m == "hy":  # hy_monthly needs the weekly weights
            raise FileNotFoundError(f"{d}: no sleeve_returns.parquet (HY weights needed)")
        else:
            r = pl.read_parquet(d / "returns.parquet").with_columns(
                pl.lit(None, dtype=pl.Float64).alias("net"))
        rets[m] = to_monthly(m, r)
    return combine(rets, scaled=tuple(m for m in comb.members if m in MACRO)).select(
        "date", "ret", "turnover")


def job_combined(tag: str, v: dict, reg: str) -> dict:
    from tc.experiments import runner
    from tc.experiments.books import get_book
    t = time.time()
    p = Paths(tag)
    exp = load_exp()
    rules = runner.rules_for(v)
    df = combined_from_saved(p.rule, v["name"], rules)
    how = "from saved sleeve series"
    if v["name"] == "base":  # check: equals the combined book of run_universe (base rules)
        ref = p.sub / "combined_returns.parquet"
        if ref.is_file() and not pl.read_parquet(ref).select("date", "ret", "turnover").equals(df):
            log("combined base from saved series differs from combined_returns.parquet: "
                "rerunning through Combined.run")
            df = get_book("combined").run(rules)
            how = "Combined.run (fallback)"
        elif ref.is_file():
            how += ", identical to combined_returns.parquet"
    runner.write_item(p.rule, exp, tag, reg, "combined", v, df)
    log(f"done rule combined/{v['name']} [{how}] ({time.time() - t:.1f} s)")
    return {"seconds": time.time() - t}


# ------------------------------------------------------------------------- main


class Queue:
    def __init__(self, tag: str, workers: int) -> None:
        import decisions
        from tc.experiments import runner
        self.p = Paths(tag)
        self.tag = tag
        self.workers = workers
        self.n_draws = int(decisions.get("evaluation.placebo_draws"))
        self.exp = load_exp()
        self.reg = runner.register_hash()
        self.variants = [{"name": "base"}, *self.exp["variants"]]
        self.times: dict[str, list[float]] = {}

    # completion tests
    def universe_done(self) -> bool:
        return all((self.p.sub / f).is_file() for f in
                   ("a_vs_b.csv", "combined.csv", "pass_fail.csv", "combined_returns.parquet",
                    "run.json"))

    def placebo_done(self, s: str) -> bool:
        return (self.p.sub / f"placebo_{s}.json").is_file()

    def gate(self, s: str) -> dict | None:
        f = self.p.work / s / "gate.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None

    def n_batches(self) -> int:
        return -(-self.n_draws // BATCH)

    def batch_done(self, s: str, b: int) -> bool:
        return (self.p.work / s / f"batch_{b:03d}" / "sharpes.json").is_file()

    def rule_done(self, book: str, vname: str) -> bool:
        from tc.experiments.runner import item_done
        return item_done(self.p.rule, book, vname, self.reg)

    def ready(self) -> tuple[list[tuple], list[tuple], int]:
        """(presentation items ready, rule items ready, presentation items not yet done)."""
        pres, rule, open_pres = [], [], 0
        if not self.universe_done():
            pres.append(("universe",))
            open_pres += 1
        for s in PLACEBO_SLEEVES:
            if self.placebo_done(s):
                continue
            open_pres += 1
            g = self.gate(s)
            if g is None:
                pres.append(("gate", s))
                continue
            todo = [b for b in range(self.n_batches()) if not self.batch_done(s, b)]
            open_pres += len(todo)
            pres += [("batch", s, b, g["method"]) for b in todo]
            if not todo:
                pres.append(("summary", s))
        books = [b for b in self.exp["books"] if b != "combined"]
        for v in self.variants:
            for b in books:
                if not self.rule_done(b, v["name"]):
                    rule.append(("rule", b, v["name"]))
            if "combined" in self.exp["books"] and not self.rule_done("combined", v["name"]) \
                    and all(self.rule_done(b, v["name"]) for b in books):
                rule.append(("combined", v["name"]))
        if not rule and all(self.rule_done(b, v["name"]) for b in self.exp["books"]
                            for v in self.variants) \
                and not (self.p.rule / "comparison.csv").is_file():
            rule.append(("finalize",))
        return pres, rule, open_pres

    def summary(self, s: str) -> None:
        from tc.experiments.evaluate import summarize
        g = self.gate(s)
        sims = []
        for b in range(self.n_batches()):
            f = self.p.work / s / f"batch_{b:03d}" / "sharpes.json"
            sims += json.loads(f.read_text(encoding="utf-8"))["sharpes"]
        if len(sims) != self.n_draws:
            raise RuntimeError(f"placebo {s}: {len(sims)} draws, expected {self.n_draws}")
        atomic_json(self.p.sub / f"placebo_{s}.json", summarize(g["actual"], sims))
        log(f"done placebo summary {s} ({g['method']}) -> placebo_{s}.json")

    def finalize(self) -> None:
        from tc.experiments import runner
        results = {(b, v["name"]): pl.read_parquet(self.p.rule / b / v["name"] /
                                                   "returns.parquet")
                   for b in self.exp["books"] for v in self.variants}
        runner.finalize(EXPERIMENT, self.exp, self.p.rule, self.p.runs, self.tag, self.reg,
                        results, {})
        log(f"done rule study finalize -> {self.p.rule / 'comparison.csv'}")

    def submit(self, pool: ProcessPoolExecutor, item: tuple) -> Future:
        kind = item[0]
        if kind == "universe":
            return pool.submit(job_universe, self.tag)
        if kind == "gate":
            return pool.submit(job_gate, self.tag, item[1])
        if kind == "batch":
            return pool.submit(job_batch, self.tag, item[1], item[2], item[3], self.n_draws)
        if kind == "rule":
            v = next(x for x in self.variants if x["name"] == item[2])
            return pool.submit(job_rule, self.tag, item[1], v, self.reg)
        if kind == "combined":
            v = next(x for x in self.variants if x["name"] == item[1])
            return pool.submit(job_combined, self.tag, v, self.reg)
        raise KeyError(kind)

    def status(self, inflight: dict, pres_open: int, rule_left: int) -> None:
        avg = {k: sum(v) / len(v) for k, v in self.times.items() if v}
        atomic_json(self.p.logs / "status.json", {
            "updated": now(), "pid": os.getpid(), "workers": self.workers,
            "in_flight": [list(i) for i in inflight.values()],
            "presentation_items_open": pres_open, "rule_items_left": rule_left,
            "mean_seconds_per_item": avg})

    def run(self) -> None:
        inflight: dict[Future, tuple] = {}
        with ProcessPoolExecutor(self.workers, initializer=_init_worker,
                                 initargs=(str(self.p.logs),)) as pool:
            while True:
                pres, rule, pres_open = self.ready()
                busy = set(inflight.values())
                summaries = [i for i in pres if i[0] == "summary"]
                for it in summaries:
                    self.summary(it[1])
                if summaries:
                    continue  # recount what is open
                pres = [i for i in pres if i not in busy]
                if not pres and pres_open == 0 and rule == [("finalize",)] and not inflight:
                    self.finalize()
                    continue
                todo = pres if (pres or pres_open) else [i for i in rule if i[0] != "finalize"]
                todo = [i for i in todo if i not in busy]
                while todo and len(inflight) < self.workers:
                    it = todo.pop(0)
                    inflight[self.submit(pool, it)] = it
                self.status(inflight, pres_open, len(rule))
                if not inflight:
                    if not pres and not rule and pres_open == 0:
                        log("all items complete")
                        return
                    if not todo:
                        log(f"nothing runnable; open: {pres} {rule}")
                        return
                    continue
                done, _ = wait(inflight, return_when=FIRST_COMPLETED)
                for f in done:
                    it = inflight.pop(f)
                    try:
                        self.times.setdefault(it[0], []).append(f.result()["seconds"])
                    except Exception as exc:  # noqa: BLE001  (logged; the item stays open)
                        log(f"FAILED {it}: {type(exc).__name__}: {exc}")
                        raise


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True,
                             text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def main(tag: str, workers: int | None) -> None:
    global _LOG
    p = Paths(tag)
    p.logs.mkdir(parents=True, exist_ok=True)
    _LOG = p.logs / "main.log"
    lock = p.logs / "queue.pid"
    if lock.is_file() and _alive(int(lock.read_text())):
        log(f"another queue is running (pid {lock.read_text()}); exiting")
        return
    lock.write_text(str(os.getpid()))
    try:
        w = workers or max(1, (os.cpu_count() or 2) - 1)
        log(f"queue start pid={os.getpid()} tag={tag} workers={w} "
            f"family={load_exp()['family']}")
        Queue(tag, w).run()
    finally:
        lock.unlink(missing_ok=True)
