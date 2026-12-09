"""Write docs/decision_sheet.md: one row per pending or confirm key of config/decisions.yaml.

    uv run python scripts/make_decision_sheet.py

The rows come from the register itself, so the sheet cannot miss a key: a pending or confirm key
without an entry in INFO below stops the script. Options are listed, never ranked.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "config" / "decisions.yaml"
OUT = ROOT / "docs" / "decision_sheet.md"

GROUPS = ("base book", "graph/gate", "text_features", "event_classifier", "alert_explainer",
          "Auditor", "Risk Manager", "LLM client", "book builder", "evaluation", "HPC",
          "sleeves")

ALL_NODES = "all three LLM nodes (graph placement)"
BB = "book builder (books E, O, H load)"

# key -> (group, what it controls, options, what it blocks, number of things it blocks)
INFO: dict[str, tuple[str, str, list[str], str, int]] = {
    "base_book.book": ("base book", "which book the graph manages",
                       ["V1 enhanced index", "new stock-selection book"],
                       "base book; every scored run of the graph", 9),
    "base_book.bull_evidence": ("base book", "Bull's evidence items for the base book",
                                ["the book's current signals", "a new list"],
                                "base book Bull node; scored runs", 8),
    "base_book.bear_evidence": ("base book", "Bear's evidence items for the base book",
                                ["Bull's items negated", "a separate list (as books O and H)"],
                                "base book Bear node; scored runs", 8),
    "base_book.pm_rule": ("base book", "how the PM turns Bull vs Bear into direction and size",
                          ["net vs band, as books E/O/H", "the base book's own rule"],
                          "base book PM node; scored runs", 8),
    "graph.llm_node_position": ("graph/gate", "where the LLM nodes sit in the event graph",
                                ["text_features before Bull/Bear; the other two between PM and "
                                 "Risk Manager", "all three between gate and Bull/Bear"],
                                ALL_NODES, 10),
    "graph.gate.signal": ("graph/gate", "the signal alert that opens the graph (one gate; also "
                          "the alert_explainer's trigger)",
                          ["a price/volatility alert on the name", "a filing alert",
                           "a market-wide alert"],
                          "graph gate; alert_explainer", 9),
    "graph.gate.thresholds": ("graph/gate", "the gate signal's thresholds",
                              ["fit on the calibration window", "fixed values"],
                              "graph gate; scored runs", 8),
    "llm_roles.prompt_shows_price_data": ("graph/gate", "whether any prompt may show prices",
                                          ["false", "test with and without"],
                                          "nothing built (prompts are text only by code)", 1),
    "llm_roles.text_features.enabled": ("text_features", "turns the node on",
                                        ["true", "false"], "text_features node", 6),
    "llm_roles.text_features.change_method": ("text_features",
                                              "how the year-over-year filing change is shown",
                                              ["sentence_diff: sentences added and removed",
                                               "side_by_side: both texts shown"],
                                              "text_features node; the diff step on the filing "
                                              "table", 6),
    "llm_roles.text_features.max_input_chars": ("text_features",
                                                "character limit per document in the prompt",
                                                ["one limit for all sections",
                                                 "per section (Item 1A, MD&A)"],
                                                "text_features node", 5),
    "llm_roles.text_features.action_map": ("text_features",
                                           "what the book does with each feature value",
                                           ["none: IC report only", "per field: value -> share "
                                            "kept or hold"], "text_features node", 5),
    "llm_roles.text_features.ic_method": ("text_features", "correlation used for the IC",
                                          ["spearman", "pearson"], "IC scoring", 2),
    "llm_roles.text_features.ic_grouping": ("text_features", "cross-section the IC is taken over",
                                            ["month", "date"], "IC scoring", 2),
    "llm_roles.text_features.gate_bypass": ("text_features", "whether the graph's gate runs "
                                            "before text_features in a score-only run",
                                            ["every filing (gate applies to the book only)",
                                             "gate first, as wired"],
                                            "text_features HPC run (runner --check)", 8),
    "llm_roles.text_features.decision_time": ("text_features", "when a filing's event is "
                                              "decided; the forward return starts here",
                                              ["first market close after acceptance",
                                               "next market open after acceptance"],
                                              "text_features events; IC outcome", 8),
    "llm_roles.text_features.horizon_unit": ("text_features", "unit of horizon_days = 60",
                                             ["trading days", "calendar days"],
                                             "IC scoring (forward return)", 3),
    "llm_roles.text_features.control_tfidf_fit": ("text_features", "what the TF-IDF weights of "
                                                  "the similarity control are fit on",
                                                  ["each pair alone",
                                                   "all filings released before the current one"],
                                                  "similarity control; incremental IC", 3),
    "evaluation.text_features_ic_sign": ("evaluation", "how a feature's sign is set before the "
                                         "IC > 0 pass rule", ["each feature as defined",
                                                              "a sign per feature fixed before "
                                                              "scoring"],
                                         "text_features verdict", 3),
    "llm_roles.event_classifier.position": ("event_classifier", "where the classifier sits in "
                                            "the graph", ["pre_cases", "pre_risk"],
                                            "event_classifier case-study run", 5),
    "llm_roles.event_classifier.decision_time": ("event_classifier", "when an 8-K event is "
                                                 "decided", ["first market close after "
                                                             "acceptance", "next market open "
                                                             "after acceptance"],
                                                 "event_classifier case-study run", 5),
    "llm_roles.text_features.outcome_exit": ("text_features", "where the 60-trading-day "
                                             "window ends (entry: next open)",
                                             ["open of the 60th trading day",
                                              "close of the 60th trading day"],
                                             "outcome builder; IC scoring", 4),
    "llm_roles.text_features.outcome_prices": ("text_features", "open prices for the next-open "
                                               "entry (14 of 95 names have them today)",
                                               ["fetch split-adjusted opens for all 95 names",
                                                "score the 14 names with opens only"],
                                               "outcome builder; IC scoring", 4),
    "llm_roles.text_features.outcome_sealed_overlap": ("text_features", "filings whose 60-day "
                                                       "window needs sealed 2025 prices (94)",
                                                       [], "outcome builder; IC scoring", 2),
    "llm_roles.text_features.outcome_incomplete": ("text_features", "filings without 60 trading "
                                                   "days of prices yet (92; cutoff moves with "
                                                   "each price refresh)",
                                                   [], "outcome builder; 2026 IC scoring", 2),
    "llm_roles.text_features.max_input_tokens": ("text_features", "token limit on the rendered "
                                                 "prompt (each model's tokenizer); also sets "
                                                 "vLLM max_model_len",
                                                 ["a number (depends on item 29)"],
                                                 "text_features node; HPC job (max_model_len)", 8),
    "llm_roles.event_classifier.max_input_tokens": ("event_classifier", "token limit on the "
                                                    "rendered prompt (each model's tokenizer); "
                                                    "also sets vLLM max_model_len",
                                                    ["a number (depends on item 29)"],
                                                    "event_classifier node; HPC job "
                                                    "(max_model_len)", 6),
    "llm_roles.text_features.ic_min_cross_section": ("text_features", "thin monthly "
                                                     "cross-sections in the IC",
                                                     [], "IC scoring", 2),
    "llm_roles.event_classifier.going_concern_labels": ("event_classifier", "whether the 37 "
                                                        "going-concern matches are hand-labelled "
                                                        "and compared with the classifier",
                                                        [], "event_classifier role note; a "
                                                        "false-alarm comparison", 1),
    "llm_roles.event_classifier.excerpt_label": ("event_classifier", "header line of a "
                                                 "going-concern excerpt",
                                                 [], "going-concern excerpt header", 1),
    "evaluation.control_ic_sign": ("evaluation", "declared sign of the similarity control",
                                   ["-1 (more change, lower return)", "+1"],
                                   "control IC; text_features verdict", 3),
    "llm_roles.event_classifier.enabled": ("event_classifier", "turns the node on",
                                           ["true", "false"], "event_classifier node", 5),
    "llm_roles.event_classifier.max_input_chars": ("event_classifier",
                                                   "character limit of the filing text shown",
                                                   ["one limit", "no limit (full filing)"],
                                                   "event_classifier node", 5),
    "llm_roles.event_classifier.going_concern_phrases": ("event_classifier",
                                                         "phrases that mark going-concern "
                                                         "language in a 10-K/10-Q",
                                                         ["'substantial doubt' + 'going concern'",
                                                          "the auditor's standard wording only",
                                                          "a longer list"],
                                                         "going-concern trigger; its data search",
                                                         3),
    "llm_roles.event_classifier.going_concern_excerpt": ("event_classifier",
                                                         "which 10-K/10-Q text the classifier "
                                                         "sees on a going-concern match",
                                                         ["paragraphs containing a phrase",
                                                          "the filing from the start, clipped"],
                                                         "going-concern trigger", 2),
    "llm_roles.alert_explainer.enabled": ("alert_explainer", "turns the node on",
                                          ["true", "false"], "alert_explainer node", 6),
    "llm_roles.alert_explainer.answer_enum": ("alert_explainer", "the explainer's answer set",
                                              ["fundamental | one_off | market_wide | unclear",
                                               "another set"], "alert_explainer node", 6),
    "llm_roles.alert_explainer.action_map": ("alert_explainer",
                                             "share kept (or hold) per answer",
                                             ["cut on fundamental only",
                                              "cut on fundamental and unclear"],
                                             "alert_explainer node", 6),
    "llm_roles.alert_explainer.documents": ("alert_explainer", "which text the explainer reads",
                                            ["8-K and news", "8-K only", "news only"],
                                            "alert_explainer node", 5),
    "llm_roles.alert_explainer.lookback_days": ("alert_explainer",
                                                "how far back the text window reaches",
                                                ["5 days", "10 days", "20 days"],
                                                "alert_explainer node", 5),
    "llm_roles.alert_explainer.max_input_chars": ("alert_explainer",
                                                  "character limit per document",
                                                  ["one limit", "per document type"],
                                                  "alert_explainer node", 5),
    "llm_roles.auditor": ("Auditor", "what the Auditor checks",
                          ["memorization check only",
                           "memorization + point-in-time + rule-compliance check"],
                          "Auditor node for LLM evidence; scored LLM runs", 7),
    "auditor.role_for_llm_cuts": ("Auditor", "how the contamination check applies to an LLM cut",
                                  ["multiplier on the cut", "veto the cut if contaminated",
                                   "report only"], "Auditor node; scored LLM runs", 7),
    "risk.trend_asset_set": ("Risk Manager", "assets that can receive freed weight",
                             ["gold, bitcoin, WTI", "gold, trend-following futures"],
                             "Risk Manager node (builds only with it); every run with LLM "
                             "actions", 10),
    "risk.trend_selection_rule": ("Risk Manager", "how freed weight is split across the trend "
                                  "assets", ["strongest trend only", "equal weight over assets "
                                             "in an uptrend", "trend-strength weights"],
                                  "Risk Manager node; every run with LLM actions", 10),
    "evaluation.text_features_pass_rule": ("evaluation", "pass rule for text_features (IC based)",
                                           ["mean IC > 0 with t >= 2", "mean IC > 0 every scored "
                                            "year"], "text_features verdict", 3),
    "evaluation.sealed_year_basis": ("evaluation", "whether the 2025 seal follows the filing date "
                                     "or the period of report",
                                     ["filing date", "period of report"],
                                     "HPC bundle (fails today on 2026-filed fiscal-2025 10-Ks); "
                                     "text tables", 6),
    "evaluation.pass_rule": ("evaluation", "pass rule for the Risk Manager",
                             ["keep current wording", "add a placebo condition"],
                             "Risk Manager verdict", 3),
    "hpc.serving.llama4_scout": ("HPC", "GPUs for Llama 4 Scout (4 x H200 if sbatch "
                                 "--test-only accepts gpu:h200:4, else 2)",
                                 [], "the llama4_scout job file (not rendered until approved)", 2),
    "llm_roles.text_features.cleanup_details": ("text_features", "cleaned-diff details the "
                                                "instruction left open (table cut, pairing, "
                                                "edited-line format)", [],
                                                "text_features prompts (all models)", 7),
    "llm_roles.event_classifier.going_concern_label_unit": ("event_classifier", "one label row "
                                                            "per paragraph; mixed filings apart",
                                                            [], "going-concern comparison", 1),
    "models.training_cutoff": ("evaluation", "training cutoff per model: which years count",
                               [], "every scored LLM result (score_run refuses until approved)",
                               6),
    "evaluation.incremental_ic_controls": ("evaluation", "controls of the incremental IC in the "
                                           "pass rule", [], "text_features verdict", 5),
    "evaluation.pass_rule_unit": ("evaluation", "the pass rule checked per (model, feature)", [],
                                  "text_features verdict", 5),
    "evaluation.chance_pass_method": ("evaluation", "how 'passes expected by chance' is "
                                      "computed", [], "report only (verdict unchanged)", 2),
    "graph.run_state_store": ("graph/gate", "RunStateStore kept as the run graph's resume "
                              "store (old orchestrator retired)", [], "v1 pipeline resume", 1),
    "graph.regression_sample": ("graph/gate", "the samples of the section 3 regression test",
                                [], "regression test only", 1),
    "hpc.token_count_host": ("HPC", "where prompts are rendered and counted before the jobs",
                             [], "submit scripts", 2),
    "sleeves.macro.max_position": ("sleeves", "pm_limits bound of a macro position", [],
                                   "macro sleeves", 3),
    "sleeves.equity.max_tilt": ("sleeves", "pm_limits bound of the equity tilt", [],
                                "equity sleeve", 3),
    "sleeves.equity.tilt": ("sleeves", "the equity tilt formula (net vs band -> weight)", [],
                            "equity version B", 6),
    "sleeves.equity.llm_answers": ("sleeves", "which Torch run's answers version C reads", [],
                                   "equity version C (B3-EQ-C)", 5),
    "sleeves.combined.sleeve_net": ("sleeves", "a macro sleeve's net in the combined book", [],
                                    "combined book", 4),
    "sleeves.combined.vol_window": ("sleeves", "months of the vol target's trailing vol", [],
                                    "combined book", 4),
    "sleeves.windows.hy": ("sleeves", "HY fit/test/final windows", [], "HY sleeve", 5),
    "sleeves.windows.other": ("sleeves", "fit/test/final windows of the other sleeves", [],
                              "every sleeve but HY; combined book", 6),
    "sleeves.benchmarks.spy_standin": ("sleeves", "SPXT standing in for SPY", [],
                                       "equity and combined pass/fail", 3),
    "sleeves.benchmarks.sixty_forty": ("sleeves", "the 60/40 benchmark", [],
                                       "combined book report", 2),
    "llm_roles.evidence_quote_match": ("text_features", "how exactly an evidence quote must "
                                       "match the input", ["word for word (now)",
                                                           "same letters and digits in order",
                                                           "that, plus verbatim pieces joined "
                                                           "with ..."],
                                       "every LLM answer's validity (all nodes)", 9),
    "llm_client.qwen_output_fit": ("text_features", "how 2,048 output tokens fit Qwen2.5-72B's "
                                   "32,768-token context",
                                   ["Qwen keeps 1,024", "max_input_tokens 30,464 for all",
                                    "YaRN for Qwen"],
                                   "llm_client.max_output_tokens; the full run", 9),
    "llm_roles.answer_parsing": ("text_features", "how strictly an answer's JSON is read "
                                 "(numbers and true/false written as text)",
                                 ["strict (now)", "also accept \"0\", \"false\" etc. as text",
                                  "that, plus take the JSON out of text around it"],
                                 "every LLM answer's validity (all nodes)", 9),
    "sleeves.hy_cash": ("sleeves", "short rate HY and the equity stand-in are measured over",
                        ["keep DTB3", "another short rate (state it)"],
                        "HY sleeve, equity excess returns", 4),
    "sleeves.intl.short_fill": ("sleeves", "UK 3-month rate after the series stops (2026-02..10)",
                                ["forward-fill the last value", "drop the UK from those months"],
                                "international bonds carry (UK)", 2),
    "sleeves.intl.mx_unhedged": ("sleeves", "Mexico in international bonds",
                                 ["unhedged (USDMXN spot change)", "hedged once the MXN "
                                  "forward-point scale is verified", "drop Mexico"],
                                 "international bonds", 2),
    "sleeves.macro.fx_pairs": ("sleeves", "FX sleeve instruments",
                               ["the 9 G10 pairs vs USD", "add pairs once their audit passes"],
                               "FX sleeve and its benchmark", 4),
    "sleeves.equity.overlap_tolerance": ("sleeves", "largest mean daily return difference when a "
                                         "name switches price source (20-day overlap)",
                                         ["keep 0.5%", "another tolerance"],
                                         "equity panel (which names pass)", 3),
    "sleeves.equity.fmp_adjustment": ("sleeves", "price adjustment of FMP-filled (delisted) "
                                      "names", ["split-adjusted (no dividends)",
                                                "drop FMP-only names"],
                                      "equity panel returns", 3),
    "sleeves.equity.surprise_filter": ("sleeves", "implausible earnings surprises",
                                       ["treat |surprise| > limit as missing",
                                        "keep every value"], "equity Bull/Bear evidence", 4),
    "sleeves.equity.surprise_filter_limit": ("sleeves", "limit of the surprise filter",
                                             ["keep 10 (1,000%)", "another limit"],
                                             "equity Bull/Bear evidence", 3),
    "sleeves.equity.auditor_multiplier": ("sleeves", "version C's memorization multiplier until "
                                          "probe results exist", ["keep 1 (inactive)",
                                                                  "block version C until probes"
                                                                  " run"],
                                          "equity version C", 4),
    "cases.scaler_min_obs": ("book builder", "fewest fit-window rows per evidence column",
                             ["keep current (20)", "another minimum"],
                             "scaler fit for every book", 4),
    "book_builder.vix_gate_min_days": ("book builder", "fewest VIX days in the gate window",
                                       ["keep current (250)", "another minimum"],
                                       "VIX gate fit (books E, O)", 3),
}

BB_FIELDS = {
    "windows": "fit / test / final windows",
    "vix_gate_window": "window the VIX gate threshold is fit on",
    "ratio_gate": "whether gate condition 2 (implied/historical move) is on",
    "band_on_gated": "whether the PM band is fit on gated events only",
    "gross_cap": "cap on gross exposure per decision date",
    "final_gate": "what the book must pass before the 2026 window is scored",
    "pass_test": "the book's pass test",
    "variants": "pre-registered run variants",
}
LLM_CLIENT = {
    "llm_client.temperature": ("sampling temperature for every LLM node call",
                               ["0", "another value"]),
    "llm_client.seed": ("sampling seed for every LLM node call",
                        ["20261207 (the v1 seed)", "a new seed"]),
    "llm_client.max_output_tokens": ("output token limit per LLM node call",
                                     ["600 (the v1 limit)", "another limit"]),
}


def info(key: str) -> tuple[str, str, list[str], str, int]:
    if key in INFO:
        return INFO[key]
    if key.startswith("book_builder."):
        _, book, field = key.split(".")
        return ("book builder", f"book {book}: {BB_FIELDS[field]}",
                ["keep current value", "change (state the value)"], BB, 5)
    if key in LLM_CLIENT:
        what, opts = LLM_CLIENT[key]
        return ("LLM client", what, opts, "vLLM client; every LLM node call", 9)
    raise KeyError(f"{key}: no sheet entry; add it to scripts/make_decision_sheet.py")


def walk(node: object, path: str, out: list[tuple[str, dict]]) -> None:
    if isinstance(node, dict) and "status" in node:
        if node["status"] in ("pending", "confirm"):
            out.append((path, node))
        return
    if isinstance(node, dict):
        for k, v in node.items():
            walk(v, f"{path}.{k}" if path else k, out)


def cell(v: object) -> str:
    s = "-" if v is None else (v if isinstance(v, str) else json.dumps(v, default=str))
    return s.replace("|", "\\|")


def main() -> None:
    keys: list[tuple[str, dict]] = []
    walk(yaml.safe_load(REGISTER.read_text(encoding="utf-8")), "", keys)
    rows = []
    for key, e in keys:
        group, what, opts, blocks, weight = info(key)
        opts = [str(o) for o in (e.get("options") or opts)][:3]
        rows.append((GROUPS.index(group), -weight, key, group, e["status"], what,
                     e.get("value"), opts, blocks))
    rows.sort()
    lines = ["# Decision sheet", "",
             "Every key in `config/decisions.yaml` that is `pending` (no value) or `confirm` "
             "(a value in use, written by Claude, awaiting sign-off). Generated by "
             "`scripts/make_decision_sheet.py` from the register. Options are listed in no order "
             "of preference. Within a group, the keys that block the most come first.", "",
             f"{sum(r[4] == 'pending' for r in rows)} pending, "
             f"{sum(r[4] == 'confirm' for r in rows)} confirm.", ""]
    group = None
    for _, _, key, g, status, what, value, opts, blocks in rows:
        if g != group:
            lines += ["", f"## {g}", "",
                      "| key | what it controls | current value | options | what it blocks |",
                      "|---|---|---|---|---|"]
            group = g
        cur = f"{status}: {cell(value)}"
        lines.append(f"| `{key}` | {cell(what)} | {cur} | "
                     f"{'<br>'.join(cell(o) for o in opts)} | {cell(blocks)} |")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(rows)} rows -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
