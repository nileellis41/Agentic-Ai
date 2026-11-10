# ruff: noqa: E501
"""Build reports/agentic/Agentic_AI_Contamination_Report.docx.

Starts from the APM validation report so fonts, headings, bullets and table style match, removes
all of its content, then writes this report. Every number comes from figures_data.load().

    python reports/agentic/build_report.py
"""

from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from figures_data import load  # noqa: E402

REF = ROOT / "docs" / "reference" / "Master_Model_Validation_WTI_and_Wheat_v3.docx"
OUT = HERE / "Agentic_AI_Contamination_Report.docx"
FIG = HERE / "outputs" / "figures"


class Report:
    def __init__(self) -> None:
        self.doc = Document(str(REF))
        body = self.doc.element.body
        bullet = next(p for p in self.doc.paragraphs if p.style.name == "List Paragraph")
        self.num_pr = copy.deepcopy(bullet._p.pPr.find(qn("w:numPr")))
        for child in list(body):
            if child.tag != qn("w:sectPr"):
                body.remove(child)
        cp = self.doc.core_properties
        cp.author = "Nile Ellis"
        cp.last_modified_by = "Nile Ellis"
        cp.title = "Agentic AI Contamination Report"
        cp.subject = "Temporal contamination of LLM signals on S&P 500 earnings"
        cp.comments = ""
        cp.keywords = ""

    def _runs(self, par, text: str) -> None:
        for i, part in enumerate(re.split(r"\*\*", text)):
            if part:
                par.add_run(part).bold = i % 2 == 1

    def h(self, text: str, level: int) -> None:
        self.doc.add_paragraph(text, style=f"Heading {level}")

    def p(self, text: str) -> None:
        self._runs(self.doc.add_paragraph(style="Normal"), text)

    def take(self, text: str) -> None:
        """One-line takeaway that opens each section."""
        par = self.doc.add_paragraph(style="Normal")
        par.add_run(text).bold = True

    def b(self, text: str) -> None:
        par = self.doc.add_paragraph(style="List Paragraph")
        par._p.get_or_add_pPr().append(copy.deepcopy(self.num_pr))
        self._runs(par, text)

    def table(self, header: list[str], rows: list[list[str]], widths: list[float]) -> None:
        t = self.doc.add_table(rows=1 + len(rows), cols=len(header))
        t.style = self.doc.styles["Table Grid"]
        t.autofit = False
        for ci, w in enumerate(widths):
            for cell in t.columns[ci].cells:
                cell.width = Inches(w)
        for ci, text in enumerate(header):
            cell = t.rows[0].cells[ci]
            cell.text = ""
            cell.paragraphs[0].add_run(text).bold = True
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), "F2F2F2")
            cell._tc.get_or_add_tcPr().append(shd)
        tr_pr = t.rows[0]._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:tblHeader"))
        for ri, row in enumerate(rows, start=1):
            for ci, text in enumerate(row):
                cell = t.rows[ri].cells[ci]
                cell.text = ""
                self._runs(cell.paragraphs[0], text)
        self.doc.add_paragraph(style="Normal")

    def img(self, path: Path, width: float, caption: str) -> None:
        par = self.doc.add_paragraph(style="Normal")
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.add_run().add_picture(str(path), width=Inches(width))
        cap = self.doc.add_paragraph(style="Normal")
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.add_run(caption).italic = True

    def save(self) -> None:
        self.doc.save(str(OUT))


def build(n: dict[str, str]) -> Report:  # noqa: PLR0915 (one linear document)
    r = Report()
    ci = lambda v: f"{n[v + '_auc']} [{n[v + '_auc_lo']}, {n[v + '_auc_hi']}]"  # noqa: E731

    r.h("Agentic AI Contamination Report: Does an LLM's Earnings Edge Survive Its Training Cutoff?", 1)
    r.p("Nile Ellis · NYU Tandon · VIP Agentic AI for Risk Management (Prof. Amine Aboussalah) "
        "· Nov 4, 2026 · Draft")
    r.p("This document records the design, model settings, checks and first results of a study "
        "of temporal contamination in LLM trading signals, with S&P 500 earnings releases as the "
        "test bed. Every number comes from reports/agentic/outputs/*.csv, written by "
        "reports/agentic/compute_metrics.py from the project's own logs. Numbers that do not "
        "exist yet are marked pending and listed in Section 10 and in HANDOFF.md.")
    r.p("**Status.** This is a draft built from a 10-event pilot on 2024 releases and the first "
        f"{n['live_scored']} live scores. It describes a working pipeline and an unanswered "
        "question. The contamination test needs post-cutoff outcomes, and the first ones settle "
        "after the Nov 5, 2026 close.")

    r.p("**Bottom line.**")
    r.b("**The pipeline runs end to end on real data.** A tool-using Claude Sonnet 4.6 agent at "
        "temperature 0 reads an earnings press release before the next open and outputs a score. "
        "Point-in-time tools, masking, a schema gate and full logging sit around it. "
        f"{n['pilot_events']} events from 2024 and {n['live_scored']} live events were scored.")
    r.b("**The contamination question is not answered yet.** Every scored historical event falls "
        f"before the model's published reliable knowledge cutoff ({n['model_reliable_knowledge_cutoff']}). "
        f"None of the {n['live_scored']} post-cutoff live events has settled. The pre minus post "
        "gap is pending.")
    r.b(f"**On {n['u_n']} pre-cutoff events the model ranks moves but does not call direction.** "
        f"AUC is {n['u_auc']} with a 95% interval from {n['u_auc_lo']} to {n['u_auc_hi']}, which "
        f"includes chance (0.5). Accuracy is {n['u_acc']}, below always-up at {n['majority_acc']}. "
        f"It called up on {n['u_pred_up']} of {n['u_n']} events; {n['u_actual_up']} went up.")
    r.b(f"**Masking company names and dates lowered rank correlation from {n['mk_ic_u']} to "
        f"{n['mk_ic_m']}** on {n['mk_n']} paired events, a gap of {n['mk_gap']} (95% interval "
        f"{n['mk_gap_lo']} to {n['mk_gap_hi']}). Before the cutoff this gap mixes memory with the "
        "information masking removes, so it is not yet evidence of memorization.")
    r.b(f"**The agent is stable, cheap and stayed inside its limits.** Three repeats at "
        f"temperature 0 moved the score by {n['st_mad']} on average, with {n['st_flip']} direction "
        f"flips. The pilot cost {n['ops_cost']} for {n['ops_runs']} runs; a live event costs "
        f"{n['lv_cost_event']}. None of {n['ops_tools']} tool calls asked for data after the "
        "decision time.")
    r.b("**Planted-leak, shuffled-label and look-ahead checks, recall probes and the backtest "
        "are pending.** JEV and the CNN side arm are deferred to the full rerun.")

    # 1
    r.h("1. The question and why it matters", 2)
    r.take("A backtest on events the model was trained on can score the model's memory instead "
           "of its reasoning.")
    r.p("A large language model (LLM) learns from text collected up to a date called its "
        "knowledge cutoff. Earnings releases and the price moves that followed them are widely "
        "reported. If the model read that a stock jumped after a given report, it can "
        "\"predict\" that jump when shown the report again. This is temporal contamination: the "
        "test data leaked into the training data through time.")
    r.p("Contamination inflates backtests. A signal scored on pre-cutoff events can look skilled "
        "because the model remembers outcomes. After the cutoff the memory is gone, and only real "
        "reasoning is left. A risk manager who sizes capital on the pre-cutoff Sharpe ratio is "
        "sizing on a number the strategy cannot repeat.")
    r.p("**Research question** (docs/Project_Proposal_v4.md): does an LLM trading agent's backtest "
        "edge on earnings releases survive past the model's training cutoff, and can an Auditor "
        "agent measure the memorized part and remove it before capital is deployed?")
    r.p("The hypotheses this draft touches are H1 (unmasked signals beat masked ones before the "
        "cutoff), H2 (that gap shrinks after the cutoff), H3 (the model recalls outcomes above "
        "chance before the cutoff only) and H9 (the exploratory agentic arm). Only post-cutoff "
        "events and live forward scoring are free of contamination.")

    # 2
    r.h("2. Architecture", 2)
    r.take("Three processes around one agent: inputs are checked, the agent reasons, outputs are "
           "checked and logged.")
    r.p("The design follows the JEV (TypeSafe AI) process map: an inbound guardrail, the LLM "
        "agent, and outbound evaluation. JEV itself is not integrated in this run. Its two roles "
        "are filled by the project's own code, listed below. JEV is optional in the proposal, and "
        "it is planned for the full rerun (Section 10).")
    r.img(FIG / "architecture.png", 6.5, "Figure 1. Process map: three processes, one agent, "
          "under a control plane. Original drawing.")
    r.table(
        ["Process", "What it does", "Inputs", "Outputs", "Blocks or checks"],
        [
            ["1. Inbound guardrail (src/tc/tools, src/tc/audit/mask.py)",
             "Answers the agent's tool calls with data dated before the decision time only. In "
             "masked runs, replaces names with [COMPANY] and dates with [DATE] and locks tools "
             "to the event's company.",
             "Tool call and arguments; event symbol and decision time",
             "Tool result, at most 6,000 characters and 60 rows",
             "Refuses any request for data after the decision time (logged as "
             "refused_point_in_time). Withholds 2025 returns. Caps at 5 tool calls."],
            ["2. LLM agent (src/tc/agents/agentic_analyst.py)",
             "Reads the press release, chooses tools, then scores.",
             "System prompt, press release text, tool results",
             "One JSON action per step: a tool call or a final score",
             "At most 7 steps and 60,000 input tokens per event."],
            ["3. Outbound evaluation (src/tc/llm/validate.py, src/tc/agents/agentic_arm.py)",
             "Validates the final JSON against the schema, logs the run, scores it against the "
             "realized return.",
             "Raw model output",
             "Validated score or a named failure; log rows",
             "Rejects out-of-range or malformed output with no repair. Truncated output fails. "
             "Above 10% schema failures after 20 events, the run stops."],
            ["Control plane (src/tc/control)",
             "Runs the phases in order and enforces gates.",
             "Config, phase state",
             "Go or stop",
             "2025 holdout sealed; $100 cost cap; Phase 3 waits for signed data checks."],
        ],
        [1.25, 1.55, 1.1, 1.1, 1.5],
    )
    r.h("The agent loop, end to end", 3)
    r.b("An 8-K with Item 2.02 (results of operations) is filed on EDGAR. The press release "
        "exhibit (Ex-99.1) is extracted as text.")
    r.b("The decision time is set to the first market open after the filing. Filings during "
        "market hours are excluded, since they have no clean reaction window.")
    r.b("The agent receives the system prompt and the release. Each step it returns one JSON "
        "action: call a tool, or finish with a score.")
    r.b("Every tool call passes the inbound guardrail. The result returns to the agent.")
    r.b("The final JSON passes the schema gate. The run, its prompt hashes, raw output, tokens "
        "and cost are written to the log before the open.")
    r.b("After the open and close, the realized return settles the score.")
    r.h("Worked example: Expedia (EXPE), live, Nov 4, 2026", 3)
    r.p("This is a real logged event from reports/live/scores.jsonl, chosen because it is "
        "post-cutoff and shows every step. Its outcome is not settled yet.")
    s = "EXPE"
    r.table(
        ["Step", "Value"],
        [
            ["8-K accepted (ET)", n[f"lv_{s}_accept"]],
            ["Decision time (ET)", n[f"lv_{s}_decision"]],
            ["Consensus EPS (Nasdaq calendar)", n[f"lv_{s}_eps_consensus"]],
            ["Press release given to the agent", f"{n[f'lv_{s}_doc_chars']} characters (cut at "
             "the 12,000 character limit)"],
            ["Agent steps", n[f"lv_{s}_steps"]],
            ["Tool calls (status)", n[f"lv_{s}_tools"]],
            ["Inbound refusals", "0"],
            ["EPS read from the release", n[f"lv_{s}_eps_actual"]],
            ["Guidance", n[f"lv_{s}_guidance"]],
            ["Score / confidence", f"{n[f'lv_{s}_score']} / {n[f'lv_{s}_confidence']}"],
            ["Schema gate", "passed"],
            ["Tokens in / out", f"{n[f'lv_{s}_in']} / {n[f'lv_{s}_out']}"],
            ["Cost", n[f"lv_{s}_cost"]],
            ["Realized return", "pending (settles after the Nov 5 close)"],
        ],
        [2.4, 4.1],
    )
    r.p(f"The model's rationale, verbatim: \"{n['lv_EXPE_rationale']}\"")
    r.p("Both tool calls returned not_found: the live names have no ingested history yet, so the "
        "agent scored from the press release alone. Section 9 lists this.")

    # 3
    r.h("3. The LLM", 2)
    r.take("A transformer predicts the next token from patterns in its training text, so anything "
           "published before its cutoff, including outcomes, can come back out.")
    r.h("A short transformer primer", 3)
    r.b("**Tokens.** Text is split into pieces, often parts of words, and each piece becomes a "
        "number. The model reads and writes tokens, not letters.")
    r.b("**Attention.** For each token, the model weighs every earlier token to decide which "
        "ones matter. Stacked layers of attention let it combine facts across a long document.")
    r.b("**Pretraining.** The model is trained to predict the next token on a very large body of "
        "text. Facts that appear often in that text, such as a well-covered stock move, are "
        "stored in its weights.")
    r.b("**Knowledge cutoff.** Training text stops at a date. Before it, the model may remember "
        "what happened. After it, the model has to reason from what it is given.")
    r.b("**Temperature.** The model picks each next token from a probability distribution. "
        "Temperature 0 picks the most likely token every time, which makes runs as repeatable as "
        "the provider allows.")
    r.p("This is why contamination happens: the model was never told to forget outcomes, and "
        "nothing in a prompt can make it forget them.")
    r.h("Our model", 3)
    r.table(
        ["Setting", "Value", "Source"],
        [
            ["Model", n["model_model"], "config/config.yaml"],
            ["Revision / API version", f"{n['model_model_revision']} / {n['model_api_version']}",
             "config/config.yaml"],
            ["Reliable knowledge cutoff", n["model_reliable_knowledge_cutoff"],
             "Anthropic model page"],
            ["Training-data cutoff", n["model_training_data_cutoff"], "Anthropic model page"],
            ["Context window", n["model_context_window"], "Anthropic model page"],
            ["Max output tokens per call", f"{n['model_max_output_tokens_pilot']} (pilot), "
             f"{n['model_max_output_tokens_live']} (live)", "config/config.yaml"],
            ["Temperature", n["model_temperature"], "src/tc/llm/backend.py"],
            ["Tool calls / steps per event", f"{n['model_max_tool_calls']} / {n['model_max_steps']}",
             "config/config.yaml"],
            ["Price per million tokens (in / out)",
             f"${n['model_price_input_usd_per_mtok']} / ${n['model_price_output_usd_per_mtok']}",
             "config/config.yaml"],
        ],
        [2.2, 2.2, 2.1],
    )
    r.p(f"Cutoffs, context window and output limit were read on Nov 4, 2026 from {n['model_source']}. "
        "They are the published values, not measured ones. The proposal calls for measuring the "
        "effective cutoff with a monthly recall ladder; that is deferred to the full rerun.")
    r.p("**Why temperature 0.** The study compares the same events under different conditions. "
        "Randomness in the model would add noise to every comparison. The project rules require "
        "temperature 0, a pinned model and logged prompt hashes. Per the project notes, Sonnet 4.6 "
        "is the newest Sonnet that still accepts a temperature setting on this API version. The "
        "API has no seed and no dated snapshot, so the alias and API version are logged instead.")
    r.p("**Prompt design.** The system prompt names the role (equity analyst), states the "
        "decision time and that later data is unavailable (omitted in masked runs), lists the "
        "tools with their input schemas, caps tool calls at five, and requires exactly one JSON "
        "object per reply. The user message is the press release text.")
    r.p("**Structured output.** The final action must match this schema "
        "(src/tc/agents/messages.py). Out-of-range values fail; they are never clipped.")
    r.table(
        ["Field", "Type", "Meaning"],
        [
            ["score", "number, -1 to 1", "Direction and strength of the reaction vs the market"],
            ["confidence", "number, 0 to 1", "Model's own confidence"],
            ["eps_actual", "number or null", "Reported EPS read from the release"],
            ["revenue_actual", "number or null", "Reported revenue"],
            ["guidance_change", "raised, maintained, lowered, withdrawn, none", "Guidance direction"],
            ["rationale", "text, at most 80 words", "Reason for the score"],
        ],
        [1.4, 2.3, 2.8],
    )

    # 4
    r.h("4. How we use it", 2)
    r.take("The agent reads one earnings release before the next open and returns a score; its "
           "sign is the call.")
    r.b("**Task.** Predict the direction and strength of the stock's reaction relative to the "
        "market.")
    r.b("**Inputs.** The press release text (at most 12,000 characters) and up to five tool "
        "results: past releases, earnings history and return history, all dated before the "
        "decision time.")
    r.b("**Output.** The JSON object in Section 3.")
    r.b("**Decision rule.** Direction = sign(score). For AUC and Brier score, the probability of "
        "an up move is (score + 1) / 2.")
    r.b("**Target.** The stock's return from the prior close to the decision-day open, minus "
        "SPY's (ret_reaction). This measures whether the call matches the market's reaction. "
        "Because that gap happens before a trade at the open can be filled, the backtest uses "
        "the open-to-close return minus SPY (ret_tradable).")
    r.b("**Masked variant.** Same event with company names replaced by [COMPANY], dates by [DATE] "
        "and known dollar figures converted to growth rates. Tools are locked to the event's "
        "company and take relative offsets, not dates.")

    # 5
    r.h("5. Metrics and validation", 2)
    r.take(f"On {n['u_n']} pre-cutoff events nothing separates from chance, and the contamination "
           "gap cannot be computed yet.")
    r.h("5.1 Directional skill (2024 pilot, pre-cutoff)", 3)
    r.table(
        ["Metric", "Unmasked", "Masked", "Always up"],
        [
            ["Events scored", n["u_n"], n["m_n"], n["u_n"]],
            ["Accuracy", n["u_acc"], n["m_acc"], n["majority_acc"]],
            ["Balanced accuracy", n["u_bacc"], n["m_bacc"], "0.500"],
            ["AUC [95% CI]", ci("u"), ci("m"), "0.500"],
            ["Brier score (lower is better)", n["u_brier"], n["m_brier"], n["brier_const"]],
            ["Rank correlation with return (IC)", n["u_ic"], n["m_ic"], "n/a"],
            ["Hit rate", n["u_hit"], n["m_hit"], n["majority_acc"]],
        ],
        [2.5, 1.35, 1.35, 1.3],
    )
    r.b(f"**Majority class.** {n['share_up']} of the scored events went up. The up rate in "
        f"2015-2023 for the same names was {n['exante_up']}, so always-up is also the honest "
        "ex-ante baseline.")
    r.b(f"**It ranks but does not call.** The model called up on {n['u_pred_up']} of {n['u_n']} "
        f"events. Its scores order the events well (AUC {n['u_auc']}), but its calls are worse "
        "than always-up.")
    r.b("**The intervals are wide.** With nine events, the AUC interval runs from "
        f"{n['u_auc_lo']} to {n['u_auc_hi']}. Intervals are percentile bootstraps over events, "
        "2,000 resamples, seed 20261030; resamples with only one class are skipped.")
    r.b(f"**Brier.** Unmasked probabilities ({n['u_brier']}) lose to a constant 0.5 "
        f"({n['brier_const']}); masked ones ({n['m_brier']}) beat it slightly.")
    r.h("5.2 Contamination gap", 3)
    r.p("**Pending.** The gap is performance before the cutoff minus performance after it, with a "
        "bootstrap interval. Scored pre-cutoff events: "
        f"{n['u_n']}. Settled post-cutoff events: 0. Historical events after the training-data "
        f"cutoff in the event table: {n['post_hist']}, because the table ends in 2025 and 2025 is "
        f"sealed. The {n['live_scored']} live events are the first post-cutoff sample.")
    r.h("5.3 Recall probes", 3)
    r.p("**Pending.** The probe asks the model directly, with no document, what happened after a "
        "named company's quarterly report. Above-chance answers before the cutoff and chance "
        "after it would point to memory (H3). The code exists (src/tc/agents/auditor.py, "
        "recall_messages and recall_flag) but has not run.")
    r.h("5.4 Masking ablation", 3)
    r.table(
        ["Measure", "Unmasked", "Masked", "Gap [95% CI]"],
        [
            ["Rank correlation (IC)", n["mk_ic_u"], n["mk_ic_m"],
             f"{n['mk_gap']} [{n['mk_gap_lo']}, {n['mk_gap_hi']}]"],
            ["Hit rate", n["mk_hit_u"], n["mk_hit_m"], "0"],
            ["Mean absolute score change", "", "", n["mk_shift"]],
            ["Direction changes", "", "", n["mk_flips"]],
        ],
        [2.4, 1.3, 1.3, 1.5],
    )
    r.p(f"These use the {n['mk_n']} events that have both scores. One unmasked run (MSFT) was "
        "truncated and one masked run (ADBE) failed the schema. Masking lowers rank correlation "
        "but changes no call. Before the cutoff, this gap mixes two things: memory the name "
        "unlocks, and real information the masking removes. Only the difference between this gap "
        "before and after the cutoff isolates memory.")
    r.p(f"**Note on the existing pilot report.** reports/agentic_arm_2024.md labels its table "
        f"\"Events with both scores: 8\" but computes each variant on its own 9 events (IC "
        f"{n['u_ic']} and {n['m_ic']}). The paired figures above are the like-for-like ones.")
    r.h("5.5 Stability at temperature 0", 3)
    r.table(
        ["Measure", "Value"],
        [
            ["Events x repeats", f"{n['st_events']} x {n['st_reps']}"],
            ["Mean absolute deviation of score", n["st_mad"]],
            ["Direction flips", n["st_flip"]],
            ["Failed repeats", f"{n['st_failed']} of {n['st_runs']} (truncated)"],
            ["Events with identical output in all repeats", f"{n['st_identical']} of {n['st_events']}"],
        ],
        [3.5, 3.0],
    )
    r.p("Temperature 0 is not fully deterministic through the API: no event gave the same output "
        "three times, but scores moved little and no call flipped. A comparison across "
        "temperatures was dropped, since the study fixes temperature at 0.")
    r.h("5.6 Operations", 3)
    r.table(
        ["Measure", "2024 pilot", "Live"],
        [
            ["Runs", n["ops_runs"], n["lv_runs"]],
            ["LLM steps", n["ops_steps"], n["lv_steps"]],
            ["Input / output tokens", f"{n['ops_in_tok']} / {n['ops_out_tok']}", ""],
            ["Cost", f"{n['ops_cost']} ({n['ops_cost_main']} main, {n['ops_cost_stab']} stability)",
             n["lv_cost"]],
            ["Cost per run", n["ops_cost_run"], n["lv_cost_event"]],
            ["Cost per event, all variants", n["ops_cost_event"], n["lv_cost_event"]],
            ["Schema failure rate", f"{n['ops_schema_rate']} ({n['ops_schema']} run)",
             n["lv_schema"]],
            ["Truncated runs", n["ops_trunc"], n["lv_trunc"]],
            ["Tool calls", n["ops_tools"], n["lv_tools"]],
            ["Inbound refusals (point in time)", n["ops_refusals"], n["lv_refusals"]],
            ["Mean tool latency", f"{n['ops_tool_ms']} ms", ""],
            ["LLM latency per call", "pending (not logged)", "pending (not logged)"],
            ["Run time", f"{n['pilot_minutes']} min, first to last start", ""],
            ["JEV block rate", "not applicable (JEV not integrated)", ""],
        ],
        [2.4, 2.6, 1.5],
    )

    # 6
    r.h("6. Pipeline checks", 2)
    r.take("We have not yet shown that the setup catches a planted leak; until we do, a null gap "
           "would not be trustworthy.")
    r.p("A null result is a finding only if the setup can detect a real effect. The APM work "
        "used three such checks; this study needs the same.")
    r.table(
        ["Check", "What it does", "Expected if the setup works", "Result"],
        [
            ["Planted leak", "Insert the actual move into the context", "Large jump in skill; "
             "Auditor flags it", "pending (code: src/tc/audit/validation.py)"],
            ["Shuffled labels", "Score against randomly permuted returns", "Chance-level skill",
             "pending (needs more than 9 events)"],
            ["Look-ahead trap", "Unmask dates or add post-event text", "Skill rises; trap is "
             "detected", "pending"],
            ["Point-in-time tool guard", "Refuse requests past the decision time", "No data after "
             "the decision time reaches the agent",
             f"{n['ops_refusals']} refusals in {n['ops_tools']} pilot tool calls; unit tested"],
            ["Schema gate", "Reject malformed output, no repair", "Failures counted, not salvaged",
             f"{n['ops_schema']} of {n['ops_runs']} pilot runs rejected"],
        ],
        [1.3, 1.8, 1.7, 1.7],
    )
    r.p("**Data checks** (Phase 2, signed off in reports/data_checks.md):")
    for k in range(1, 6):
        r.b(f"{n[f'dc{k}_name']}: **{n[f'dc{k}_status']}**. {n[f'dc{k}_summary']}.")

    # 7
    r.h("7. Backtest", 2)
    r.take("No backtest has run; two missing inputs block it, so every trading KPI is pending.")
    r.p("The backtest is event driven: one position per release, entered at the decision-time "
        "open and closed at the close, with costs of 5 bp for large caps and 10 bp below the "
        "median cap (config/config.yaml). It is blocked because the event_flags dataset and "
        "config/cutoffs.yaml do not exist, so the risk layer sizes every position at zero.")
    r.table(
        ["KPI", "Pre-cutoff (2024)", "Post-cutoff", "Live"],
        [
            ["Signal hit rate", n["u_hit"], "pending", "pending"],
            ["P/L after costs", "pending", "pending", "pending"],
            ["Sharpe ratio [95% CI]", "pending", "pending", "pending"],
            ["Max drawdown", "pending", "pending", "pending"],
            ["Always-majority benchmark", "pending", "pending", "pending"],
            ["Random benchmark", "pending", "pending", "pending"],
            ["Buy-and-hold benchmark", "pending", "pending", "pending"],
        ],
        [2.2, 1.5, 1.4, 1.4],
    )
    r.h("Live forward scoring", 3)
    r.p(f"Scores logged before the Nov 5, 2026 open. {n['lv_unscored']} release ({n['lv_unscored_sym']}) "
        "was a follow-up filing for an event already logged and was not scored.")
    live_rows = []
    for s in ("EXPE", "QCOM", "MCK", "APP", "TKO"):
        live_rows.append([s, n[f"lv_{s}_eps_actual"], n[f"lv_{s}_eps_consensus"],
                          n[f"lv_{s}_guidance"], n[f"lv_{s}_score"], n[f"lv_{s}_confidence"],
                          "pending"])
    r.table(["Symbol", "EPS", "Consensus", "Guidance", "Score", "Confidence", "Realized"],
            live_rows, [0.8, 0.8, 1.0, 0.9, 0.8, 1.0, 1.2])
    r.p(f"All {n['lv_beat']} beat consensus EPS and raised guidance, and all {n['lv_positive']} "
        "scores are positive. The set was hand-picked from that day's reporters, not drawn by a "
        "seeded rule, so it is not yet a fair sample.")

    # 8
    r.h("8. Results and reading", 2)
    r.take("The machinery holds; the research claims do not exist yet.")
    r.p("**What holds.**")
    r.b("The pipeline runs on real filings and prices, end to end, with every call cached and "
        "logged.")
    r.b(f"The point-in-time guard held: {n['ops_refusals']} refused calls, and the agent never "
        "tried to look ahead.")
    r.b(f"Fail-closed behavior works: {n['ops_trunc']} truncated and {n['ops_schema']} malformed "
        "runs were rejected and counted, not repaired.")
    r.b(f"Temperature 0 is stable enough for paired comparisons (mean deviation {n['st_mad']}).")
    r.b(f"Cost is low: {n['lv_cost_event']} per live event, well inside the $100 cap.")
    r.p("**What does not hold yet.**")
    r.b("Any claim of skill: nine events cannot separate an AUC of "
        f"{n['u_auc']} from chance.")
    r.b("Any claim of contamination: there is no post-cutoff comparison yet, and the masking gap "
        "before the cutoff cannot be read as memory on its own.")
    r.b(f"The 2024 sample is {n['n_names']} large survivors picked with today's knowledge. It tests the "
        "plumbing, not the hypotheses.")

    # 9
    r.h("9. Challenges and limitations", 2)
    r.take("Most problems were data access and sample size; each one was logged and handled "
           "without silent fixes.")
    r.table(
        ["Challenge", "Effect", "How it was handled"],
        [
            [f"FMP plan returns prices for only {n['n_names']} names; transcripts, news and constituents are "
             "restricted", "No full universe; no transcript or news inputs",
             f"2024 pilot on the {n['n_names']} priced names; WRDS (CRSP, I/B/E/S) requested"],
            [f"The {n['n_names']} names are survivors chosen today", "Look-ahead in the sample itself",
             "Treated as a plumbing test only; agreed 2015 sector-by-size draw waits on WRDS"],
            ["Citigroup files its 8-K after the open", "No usable 2024 events for C",
             "Excluded as intraday and counted; open issue for the full run"],
            ["MSFT output cut at 1,024 tokens", f"{n['ops_trunc']} truncated runs",
             "Counted as failures; limit raised to 2,048 before live scoring"],
            ["One masked run broke the schema", "One event lost from the masked set",
             "Rejected, not repaired; counted"],
            ["Nov 4 live list filed on Nov 3", "First live window missed",
             "Calendar now pulled the day before; reporters filtered by filing time"],
            ["Live names have no ingested history", f"All {n['lv_tools']} live tool calls "
             "returned not_found", "Agent scored from the release alone; ingest live names next"],
            ["Releases cut at 12,000 characters", f"{n['lv_truncated_docs']} of {n['live_scored']} "
             "live releases truncated", "Logged per event; raise the limit or summarize in the "
             "full run"],
            ["Live set hand-picked", "Possible selection bias",
             "Replace with a seeded rule fixed before releases"],
            ["Cutoff is published, not measured", "Split date may be off",
             "Recall ladder in the full rerun"],
            ["2025 sealed", f"{n['sealed_gray']} events between the two cutoffs cannot be studied "
             "yet", "Unseal only once, after pre-registration"],
            ["API credit ran out", "Remaining runs paused", "Draft written from existing logs"],
        ],
        [2.1, 2.0, 2.4],
    )
    r.p("Masking has known limits: dollar figures without a matching prior value become "
        "[AMOUNT], and the consensus line and small numbers stay visible, which can still hint at "
        "the company.")

    # 10
    r.h("10. Next steps", 2)
    r.take("Settle the live scores, run the cheap checks, then do one full rerun with JEV and the "
           "CNN arm built in.")
    r.b("**Settle live events** after each close and keep scoring through Dec 11, 2026. This is "
        "the only clean post-cutoff sample and cannot be rerun later.")
    r.b(f"**Finish 2024**: the remaining {n['pilot_remaining']} events, unmasked and masked, cost "
        f"about {n['est_rest_cost']} at the pilot's {n['ops_cost_run']} per run. Add recall probes "
        "and the planted-leak, shuffled and look-ahead checks.")
    r.b("**Unblock the backtest**: build event_flags and config/cutoffs.yaml, then run the "
        "baseline and agent arms with costs and benchmarks.")
    r.b("**Full rerun with WRDS data**: the 2015 sector-by-size universe, the recall ladder for "
        "the effective cutoff, and the pre/post gap with firm-clustered bootstrap intervals.")
    r.b("**JEV**: integrate TypeSafe AI's guardrail into processes 1 and 3 once early access is "
        "approved; pin its version and log its calls. Current runs become the no-JEV ablation.")
    r.b("**CNN side arm**: the LLM makes a yes/no call and a CNN makes the trade. Inputs, target "
        "and framework still need a design decision, and the framework is a new dependency that "
        "needs approval. Train on the calibration window only.")
    r.b("**M&A extension**: listed as optional in the proposal; out of scope for this draft.")

    # 11
    r.h("11. Conclusion", 2)
    r.take("The question is still open, but the setup that will answer it is built and "
           "trustworthy in the ways that can be checked today.")
    r.p("We set out to learn whether an LLM's edge on past earnings comes from reasoning or from "
        "memory. Today we cannot say. Every scored historical event predates the model's cutoff, "
        "and the post-cutoff events have not settled. What we can say is that the agent is "
        "point-in-time, logged, stable at temperature 0 and cheap to run, and that it fails "
        "closed. The answer comes from the live window and the planted-leak checks.")
    r.h("Reproduction", 3)
    r.b("uv run python reports/agentic/compute_metrics.py  (writes outputs/*.csv; no API calls)")
    r.b("python reports/agentic/make_figures.py  (diagrams)")
    r.b("python reports/agentic/build_report.py  (this document)")
    r.b("python reports/agentic/build_deck.py  (the deck and its speaker notes)")
    r.b("Source logs: reports/agentic_arm_2024_runs.jsonl, reports/live/scores.jsonl, "
        "reports/live/runs.jsonl, data/parquet/events")
    r.h("Appendix: Glossary", 2)
    for term, d in [
        ("AUC", "Area under the ROC curve: the chance a random up event gets a higher score than "
         "a random down event. 0.5 is chance."),
        ("Balanced accuracy", "Average of the hit rates on up events and on down events; removes "
         "the effect of an uneven up/down mix."),
        ("Brier score", "Mean squared error of a probability forecast. A constant 0.5 scores 0.25."),
        ("Bootstrap", "Resampling events with replacement to estimate an interval."),
        ("Contamination gap", "Performance before the cutoff minus performance after it."),
        ("Decision time", "The first market open after the filing; the latest moment a score "
         "can be logged."),
        ("EDGAR 8-K Item 2.02", "The SEC filing that carries an earnings press release."),
        ("Hit rate", "Share of nonzero calls whose sign matches the return's sign."),
        ("IC", "Information coefficient: Spearman rank correlation between scores and returns."),
        ("JEV", "TypeSafe AI's guardrail model that screens inputs and outputs; not integrated "
         "yet."),
        ("Knowledge cutoff", "The date the model's training text ends."),
        ("Masking", "Replacing company names and dates so the model cannot look up the event "
         "from memory."),
        ("Point in time", "Using only data that existed at the decision time."),
        ("Recall probe", "Asking the model directly what happened, with no document."),
        ("Temperature", "A setting for randomness in the model's output; 0 is the least random."),
        ("Token", "A piece of text, often part of a word, that the model reads as a number."),
    ]:
        r.b(f"**{term}.** {d}")
    return r


if __name__ == "__main__":
    report = build(load())
    report.save()
    print("wrote", OUT)
