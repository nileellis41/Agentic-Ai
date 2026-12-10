"""Build reports/v2_report/ (index.md plus PNG charts) from scoring output (scripts/score_run.py),
the token-limit coverage (scripts/token_coverage.py) and the control-only results
(scripts/score_control.py).

    uv run python scripts/make_report.py reports/scores/<name> [--out reports/v2_report]

Sections: event funnel; coverage by year and form; IC by model vs the TF-IDF control (pooled
post-cutoff years, then per year with t-stats); pass/fail per model; invalid and cut-off rates;
the control alone on real outcomes; run settings; limitations. A dry run (stub backend) is
labelled as such on every page and chart.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import polars as pl  # noqa: E402

import decisions  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
# Reference categorical palette, fixed order (dataviz skill, references/palette.md, light mode)
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"


def style(ax: plt.Axes) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=TEXT2, labelsize=8)
    ax.grid(axis="x" if ax.get_ylabel() == "" else "y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def save(fig: plt.Figure, path: Path, title: str, dry: bool) -> None:
    fig.suptitle(title + ("  [DRY RUN: stub answers, no information]" if dry else ""),
                 x=0.01, ha="left", fontsize=10, color=TEXT)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def md(df: pl.DataFrame, floats: int = 3) -> list[str]:
    if not df.height:
        return ["(none)"]
    cols = df.columns

    def f(v: object) -> str:
        if isinstance(v, float):
            return "-" if v != v else f"{v:.{floats}f}"
        if isinstance(v, int) and not isinstance(v, bool):
            return f"{v:,}" if abs(v) >= 10000 else str(v)
        return "-" if v is None else str(v)
    return (["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
            + ["| " + " | ".join(f(v) for v in r) + " |" for r in df.iter_rows()])


def funnel_chart(fun: dict, path: Path, dry: bool) -> None:
    steps = [("filings in table", fun.get("filings_in_table")), ("in scope", fun.get("in_scope")),
             ("events", fun["events"]),
             ("with an input", fun["events"] - sum(fun["no_input"].values())),
             ("within the token limit", fun["ran"]), ("valid answer", fun["valid"]),
             ("scored (outcome ok)", fun["scored"])]
    steps = [(k, v) for k, v in steps if v is not None]
    fig, ax = plt.subplots(figsize=(7, 0.45 * len(steps) + 0.8))
    ax.barh([k for k, _ in steps][::-1], [v for _, v in steps][::-1], color=SERIES[0],
            height=0.55)
    for i, (_, v) in enumerate(steps[::-1]):
        ax.text(v, i, f"  {v:,}", va="center", fontsize=8, color=TEXT)
    ax.set_xlabel("filings (text_features)", color=TEXT2, fontsize=8)
    style(ax)
    save(fig, path, "Event funnel", dry)


def coverage_chart(cov: pl.DataFrame, path: Path) -> None:
    sub = cov.filter((pl.col("node") == "text_features") & (pl.col("limit_kind") == "approved"))
    forms = sorted(set(sub["form"]))
    fig, axes = plt.subplots(1, len(forms), figsize=(4.2 * len(forms), 3), sharey=True)
    axes = [axes] if len(forms) == 1 else axes
    for ax, form in zip(axes, forms, strict=True):
        d = sub.filter(pl.col("form") == form).sort("year")
        x = [str(y) for y in d["year"]]
        ax.bar(x, d["run"], color=SERIES[0], label="runs", width=0.7)
        ax.bar(x, d["skipped_over_limit"], bottom=d["run"], color=SERIES[1],
               label="skipped over the limit", width=0.7, edgecolor="white", linewidth=1)
        ax.set_title(form, fontsize=9, color=TEXT)
        ax.tick_params(axis="x", rotation=45)
        ax.set_ylabel("filings", color=TEXT2, fontsize=8)
        style(ax)
    axes[0].legend(frameon=False, fontsize=8)
    lim = sub["limit"][0]
    save(fig, path, f"text_features coverage at the approved limit ({lim:,} tokens)", False)


def ic_chart(models: dict, path: Path, dry: bool) -> None:
    feats: list[str] = []
    for m in models.values():
        for f in m["pooled"]["feature"].to_list() if m["pooled"].height else []:
            if f not in feats:
                feats.append(f)
    if not feats:
        return
    names = list(models)
    fig, ax = plt.subplots(figsize=(max(7, 1.1 * len(feats) * max(1, len(names)) / 2), 3.6))
    w = 0.8 / len(names)
    for k, name in enumerate(names):
        p = models[name]["pooled"]
        vals = {r["feature"]: r["mean_ic"] for r in p.iter_rows(named=True)}
        xs = [i + (k - (len(names) - 1) / 2) * w for i in range(len(feats))]
        ax.bar(xs, [vals.get(f, float("nan")) for f in feats], width=w * 0.92,
               color=SERIES[k % len(SERIES)], label=name)
    ax.axhline(0, color=TEXT2, linewidth=0.8)
    ax.set_xticks(range(len(feats)), feats, rotation=30, ha="right")
    ax.set_ylabel("signed mean monthly IC", color=TEXT2, fontsize=8)
    ax.legend(frameon=False, fontsize=8, ncol=min(3, len(names)))
    style(ax)
    save(fig, path, "IC by model, post-cutoff years pooled (sim_change_* = TF-IDF control on "
         "the same filings)", dry)


def rates_chart(rates: pl.DataFrame, path: Path, dry: bool) -> None:
    if not rates.height:
        return
    lab = [f"{m}\n{n}" for m, n in zip(rates["model"], rates["node"], strict=True)]
    fig, ax = plt.subplots(figsize=(max(5, 1.3 * len(lab)), 3))
    x = range(len(lab))
    ax.bar([i - 0.2 for i in x], rates["invalid_rate"].fill_null(0), width=0.38,
           color=SERIES[0], label="invalid answer")
    ax.bar([i + 0.2 for i in x], rates["cut_off_rate"].fill_null(0), width=0.38,
           color=SERIES[1], label="cut off (finish_reason length)")
    ax.set_xticks(list(x), lab, fontsize=7)
    ax.set_ylabel("share of calls", color=TEXT2, fontsize=8)
    ax.legend(frameon=False, fontsize=8)
    style(ax)
    save(fig, path, "Invalid and cut-off rates", dry)


def load_scores(folder: Path) -> tuple[dict, dict]:
    js = json.loads((folder / "scores.json").read_text(encoding="utf-8"))
    models = {}
    for model in js["models"]:
        tag = model.replace("/", "_")

        def rd(k: str, tag: str = tag) -> pl.DataFrame:
            f = folder / f"{tag}_{k}.csv"
            return pl.read_csv(f) if f.is_file() else pl.DataFrame()
        models[model] = {"pooled": rd("ic_pooled"), "by_year": rd("ic_by_year"),
                         "control_by_year": rd("control_ic_by_year"), "baseline": rd("baseline"),
                         "incremental": rd("incremental"), "pass": rd("pass")}
    return js, models


def pending_keys() -> list[str]:
    import yaml
    reg = yaml.safe_load(Path(decisions.REGISTER).read_text(encoding="utf-8"))
    out: list[str] = []

    def walk(n: object, path: str) -> None:
        if isinstance(n, dict) and "status" in n:
            if n["status"] in ("pending", "confirm"):
                out.append(f"{path} ({n['status']})")
            return
        if isinstance(n, dict):
            for k, v in n.items():
                walk(v, f"{path}.{k}" if path else k)
    walk(reg, "")
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("scores", type=Path)
    p.add_argument("--coverage", type=Path, default=ROOT / "reports" / "coverage")
    p.add_argument("--control", type=Path, default=ROOT / "reports" / "control")
    p.add_argument("--out", type=Path, default=ROOT / "reports" / "v2_report")
    a = p.parse_args()
    js, models = load_scores(a.scores)
    dry = bool(js["dry_run"])
    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    tag = " (DRY RUN)" if dry else ""
    part = {m: v["partial"] for m, v in js["models"].items() if v.get("partial")}
    if part:
        tag += " (PRELIMINARY SNAPSHOT: PARTIAL RUNS)"
    L = [f"# LLM role v2: text_features results{tag}", ""]
    if part:
        L += ["**Preliminary snapshot (evaluation.preliminary_snapshot).** These runs were still "
              "going when scored: " + "; ".join(f"{m} {p['events_recorded']:,} of "
                                                f"{p['events_planned']:,} events"
                                                for m, p in part.items())
              + ". Events run in order (text_features by ticker, then filing date), so a partial "
              "run covers the first tickers alphabetically, not a random sample. No verdict; the "
              "full runs replace these numbers.", ""]
    if dry:
        L += ["**Dry run.** Every answer below comes from a stub backend that returns random "
              "valid answers with a fixed seed (and invalid and cut-off replies at set rates). "
              "It checks the pipeline and the layout; the numbers carry no information. Keys "
              "still at `confirm` were read for this dry run: "
              f"{', '.join(js['confirm_keys_read'])}.",
              ""]

    first = next(iter(js["models"].values()))
    L += ["## 1. Event funnel", "", "![funnel](funnel.png)", ""]
    funnel_chart(first["funnel"], out / "funnel.png", dry)
    fun = first["funnel"]
    L += [f"No input: {fun['no_input']}. Outcome status of valid answers: "
          f"{fun['outcome_status_of_valid']} (window_in_sealed_year: the 60-day window reaches "
          "2025, which stays sealed; window_past_data_end: 2026 filings without 60 trading days "
          "of prices yet).", ""]

    L += ["## 2. Coverage by year and form", ""]
    cf = a.coverage / "coverage_by_year_form.csv"
    if cf.is_file():
        cov = pl.read_csv(cf)
        coverage_chart(cov, out / "coverage.png")
        L += ["![coverage](coverage.png)", "", f"Full tables: `{a.coverage / 'coverage.md'}`.",
              ""]
        appr = cov.filter(pl.col("limit_kind") == "approved")
        L += md(appr.group_by("node", "form").agg(pl.col("run").sum(),
                                                 pl.col("skipped_over_limit").sum())
                .sort("node", "form")) + [""]

    L += ["## 3. IC by model and year vs the TF-IDF control", "",
          "Signed Spearman IC per calendar month (months with fewer than "
          f"{decisions.get('llm_roles.text_features.ic_min_cross_section')} events skipped and "
          "counted), mean over months; t = mean / (sd / sqrt(months)). Signs declared before "
          "scoring (evaluation.text_features_ic_sign; control -1). Only years after each model's "
          "training cutoff count.", "", "![ic](ic_by_model.png)", ""]
    ic_chart(models, out / "ic_by_model.png", dry)
    keep = ["feature", "groups", "groups_below_min", "mean_ic", "t_stat", "hit_rate"]
    for model, m in models.items():
        L += [f"### {model}: post-cutoff years {js['models'][model]['post_cutoff_years']}", ""]
        by = pl.concat([d for d in (m["by_year"], m["control_by_year"]) if d.height],
                       how="diagonal_relaxed") if (m["by_year"].height) else pl.DataFrame()
        if by.height:
            by = by.with_columns(pl.col("year").cast(pl.Utf8))
            L += md(by.select("year", *keep).sort("year", "feature")) + [""]
        if m["incremental"].height:
            ctl = "; ".join(f"{k}: {', '.join(v)}" for k, v in js["controls"].items())
            L += [f"Incremental IC over the controls ({ctl}; pooled post-cutoff years):",
                  ""] + md(m["incremental"].select("feature", "groups", "mean_ic", "t_stat",
                                                    "hit_rate")) + [""]

    L += ["## 4. Pass / fail per model", "",
          f"Rule (evaluation.text_features_pass_rule): "
          f"{decisions.get('evaluation.text_features_pass_rule')}. The verdict comes from "
          "models.primary; the other models are robustness checks (evaluation.pass_rule_unit). "
          "V1's composite score stands in for the three V1 factors the rule names. Expected by "
          "chance: evaluation.chance_pass_method (tests treated as independent).", ""]
    vrows = [{"set": k, "models": ", ".join(v["models"]) or "-", "tests": v["tests"],
              "passed": v["passed"], "expected by chance": v["expected_by_chance"],
              "passing": "; ".join(v["passing"]) or "-"} for k, v in js["verdict"].items()
             if k != "status"]
    L += [f"**{js['verdict'].get('status', '')}** (evaluation.partial_model_reporting)", ""]
    L += md(pl.DataFrame(vrows)) + [""]
    for model, m in models.items():
        L += [f"**{model}**", ""] + md(m["pass"], floats=4) + [""]

    rates = pl.DataFrame([r for v in js["models"].values() for r in v["rates"]])
    L += ["## 5. Invalid and cut-off rates", "", "![rates](rates.png)", ""] + md(rates) + [""]
    rates_chart(rates, out / "rates.png", dry)

    L += ["## 6. The TF-IDF control alone on real outcomes", ""]
    cy = a.control / "control_ic_by_year.csv"
    if cy.is_file():
        c = pl.read_csv(cy, schema_overrides={"year": pl.Utf8})
        L += ["Non-LLM, sign declared before scoring (-1: more change, lower excess return). "
              "Every scorable in-scope filing.", ""]
        L += md(c.select("year", *keep).sort("feature", "year")) + [""]
        tail = pl.read_csv(a.control / "control_ic_run_vs_skipped.csv")
        L += ["Filings that run vs skipped over the token limit:", ""]
        L += md(tail.select("subset", "filings", *keep)) + [""]

    L += ["## 7. Run settings", ""]
    rows = []
    for model, v in js["models"].items():
        mf = v["manifest"]
        rows.append({"model": model, "label": mf.get("label"), "commit": mf.get("git_commit"),
                     "register": str(mf.get("register_hash"))[:12],
                     "events": mf.get("events"), "event_set": str(mf.get("event_set_hash"))[:12],
                     "max_input_tokens": json.dumps(mf.get("max_input_tokens")),
                     "max_output_tokens": mf.get("max_output_tokens"),
                     "max_model_len": mf.get("max_model_len"),
                     "serving": json.dumps(mf.get("serving"))})
    L += md(pl.DataFrame(rows)) + [""]

    L += ["## 8. Limitations", "",
          "- Universe: the current 95 names, chosen today: survivorship bias (base_book.universe; "
          "until WRDS).",
          "- Skipped tail: filings whose prompt is over the token limit on any model are not "
          "scored by any model; section 6 shows whether the control behaves differently on them.",
          "- 2025 is sealed: no 2025 filing, price or outcome is read; filings whose 60-day "
          "window reaches 2025 have no outcome.",
          "- 2026: filings without 60 trading days of prices yet have no outcome now; they are "
          "scored in a later pass after a price refresh.",
          "- Training cutoffs (models.training_cutoff) are still to be verified on each model "
          "card.",
          "- Register items not yet approved (pending or confirm): "
          + "; ".join(pending_keys()) + "."]
    (out / "index.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"-> {out / 'index.md'}")


if __name__ == "__main__":
    main()
