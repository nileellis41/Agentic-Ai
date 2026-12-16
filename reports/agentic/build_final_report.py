"""Final report (Word) for the Agentic AI for Risk Management VIP, fall 2026.

Every number comes from the files named in the section it appears in (see the 'Sources' lines);
the final LLM numbers are from the complete Llama 3.3 70B Torch run scored on 2026-12-15
(reports/scores/llama33_full_20261215, reports/experiments/equity_llm/llama33_full_20261215).
Numbers from the 2026-12-10 presentation are quoted from its slides and their stated sources.

Run: uv run --no-project --with python-docx python reports/agentic/build_final_report.py
"""
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor, Inches

HERE = Path(__file__).resolve().parent
OUT = HERE / "Agentic_AI_Final_Report.docx"
PURPLE = RGBColor(0x57, 0x06, 0x8C)

doc = Document()
st = doc.styles["Normal"]
st.font.name = "Calibri"
st.font.size = Pt(11)
for lvl in (1, 2):
    h = doc.styles[f"Heading {lvl}"]
    h.font.color.rgb = PURPLE
    h.font.name = "Calibri"
for s in doc.sections:
    s.left_margin = s.right_margin = Inches(1)


def shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def table(rows, widths=None, note=None):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            c = t.cell(i, j)
            c.text = ""
            run = c.paragraphs[0].add_run(str(v))
            run.font.size = Pt(9.5)
            if i == 0:
                run.bold = True
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                shade(c, "57068C")
    if widths:
        for row in t.rows:
            for c, w in zip(row.cells, widths):
                c.width = Inches(w)
    if note:
        p = doc.add_paragraph()
        r = p.add_run(note)
        r.italic = True
        r.font.size = Pt(8.5)
    else:
        doc.add_paragraph()


def para(text, bold_lead=None):
    p = doc.add_paragraph()
    if bold_lead:
        p.add_run(bold_lead).bold = True
    p.add_run(text)
    return p


def bullets(items):
    for it in items:
        doc.add_paragraph(it, style="List Bullet")


# ---------------------------------------------------------------- title
t = doc.add_paragraph()
t.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = t.add_run("Given the Right Environment, Can an LLM Evaluate Risk?")
r.bold = True
r.font.size = Pt(20)
r.font.color.rgb = PURPLE
t = doc.add_paragraph()
t.alignment = WD_ALIGN_PARAGRAPH.CENTER
t.add_run("Final Report, Agentic AI for Risk Management VIP, Fall 2026\n").bold = True
t.add_run("Nile Ellis, NYU Tandon. December 15, 2026")

# ---------------------------------------------------------------- 1
doc.add_heading("1. Summary", 1)
para("This project asks whether a large language model's evaluation of unstructured text "
     "(company filings, Federal Reserve statements) adds information to risk decisions out of "
     "sample, once the model is placed in a controlled environment. The environment is the main "
     "build of the semester: a LangGraph multi-agent system (gate, Bull, Bear, Portfolio Manager, "
     "Risk Manager, Auditor), open-weight models with published training cutoffs run on NYU's "
     "Torch cluster, a decision register in which every setting is approved before use, hashed "
     "and frozen inputs before any scored result, point-in-time data, and a sealed 2025 hold-out.")
para("Since the December 10 presentation, the Llama 3.3 70B run on Torch completed (all 3,051 "
     "filings), and its final results replace the preliminary ones. The answer is unchanged:")
bullets([
    "H1 Information: every LLM filing feature points in the direction registered before scoring "
    "(information coefficient +0.036 to +0.111, while a non-LLM text control points the wrong "
    "way), but none passes the pre-registered rule of t > 2 in each year. One feature, 'new risk "
    "factor', adds information beyond the quant factors (incremental IC +0.124, t = 2.89). "
    "Verdict: directional, not significant.",
    "H2 Integration: adding the LLM's evidence to the rule-based stock book earned 10.5% vs 6.3% "
    "in 2026 (Sharpe 0.84 vs 0.60) and 13.8% vs 15.9% in 2024 (Sharpe 1.05 vs 1.12), with about "
    "a third less turnover. Verdict: mixed, better in 2026.",
    "H3 Autonomy: an AI desk (LLM Bull, Bear and PM) for bonds, FX and high yield beat the rules "
    "in 2026 for US rates (+0.9% vs -0.2%) and FX (+4.2% vs 0.0%), and lost on 2024 bonds (US "
    "rates -5.4% vs +3.3%) because it followed the Fed's words, which lagged the market. "
    "Verdict: mixed; failure mode identified from the audit trail.",
    "The two pre-registered primary models (Llama 3.1 70B, Qwen2.5 72B) did not finish on Torch "
    "(37% and 42% of filings at the 4-hour job limit), so there is no pre-registered verdict from "
    "the primaries. All results here are from one model and ten post-cutoff months.",
])

# ---------------------------------------------------------------- 2
doc.add_heading("2. Research question and hypotheses", 1)
para("Given a controlled environment, does LLM evaluation of unstructured text add information "
     "to risk decisions out of sample?", "Question. ")
table([
    ["Hypothesis", "Claim", "Test (post-cutoff years only)"],
    ["H1 Information", "LLM reading of 10-K/10-Q changes predicts 60-day excess returns",
     "Signed monthly Spearman IC > 0, t > 2 each year; incremental IC over quant factors"],
    ["H2 Integration", "LLM evidence in a rule-based multi-agent book improves it",
     "Version C (rules + LLM) vs B (rules): return, Sharpe, turnover; same names and dates"],
    ["H3 Autonomy", "AI Bull, Bear and PM manage duration, FX and credit better than rules",
     "AI desk vs rules vs hold, 2024 and 2026"],
], widths=[1.2, 2.6, 2.7])
para("Identification. Temporal contamination is the central threat: a model may 'predict' "
     "outcomes it saw in training. Results therefore count only for years after each model's "
     "published training cutoff (2024 and 2026 for the Llama 3.x models), 2025 is sealed and was "
     "never read, every rule is pre-registered and frozen, data are point-in-time, Sharpe ratios "
     "are deflated across trials, and every decision is kept in an audit trail.")

# ---------------------------------------------------------------- 3
doc.add_heading("3. How the project got here", 1)
table([
    ["Period", "Stage", "What we learned"],
    ["Sep-Nov", "One analyst agent (Claude) reads earnings",
     "66% directional accuracy in 2024, but a commercial model's training data are unknown, so "
     "it may remember outcomes"],
    ["Nov-Dec 6", "Free-acting LLM overlay on a stock book",
     "Lowered Sharpe in 2024 and 2026; timing no better than placebo"],
    ["Dec 6-8", "The environment", "LangGraph, decision register, freeze, open-weight models"],
    ["Dec 8-15", "Two systems", "Equities one-agent system on Torch; AI desk for bonds, FX, HY"],
], widths=[0.9, 2.3, 3.3])

# ---------------------------------------------------------------- 4
doc.add_heading("4. The environment", 1)
para("All agents run as one LangGraph StateGraph (tc.control.event_graph). Each node is a rule "
     "or one LLM call answering one fixed question with a fixed schema; edges set the order; a "
     "shared state (the case file) passes between nodes.")
bullets([
    "Gate, then Bull and Bear in parallel build evidence; the Portfolio Manager nets it into a "
    "position; the Risk Manager can only shrink it; the Auditor checks; the book records.",
    "The LLM never sets size, weight, timing or direction: an action table in the register maps "
    "its answer to what the book does. Every answer must quote its evidence from the input.",
    "Controls: temperature 0 and seed 1234; decision register (config/decisions.yaml) with "
    "approved / pending / confirm status, read through decisions.get; 210 files hashed in the v2 "
    "freeze before the first score; strict and loose validity reported; full audit trail.",
])
para("Two systems share the graph. Equities: one LLM agent reads each 10-K/10-Q change against "
     "the prior year and answers six fixed questions (guidance change, new risk factor, "
     "impairment or restructuring, going concern, customer concentration change, tone change); "
     "Bull, Bear and PM stay rules so the LLM's contribution is measured cleanly. Bonds, FX and "
     "HY (the AI desk): Bull, Bear and PM are LLM agents reading Fed statements and minutes plus "
     "the rule's view, with a macro framing (name the regime, then argue); Risk Manager and "
     "Auditor stay rules.")

# ---------------------------------------------------------------- 5
doc.add_heading("5. Models and compute", 1)
para("Six open-weight models with published cutoffs ran on Torch (NYU, H200 GPUs, vLLM), each "
     "reading the same 3,920 events (3,051 filing-change prompts after 591 over the context "
     "limit and other skips; 135 classifier events).")
table([
    ["Model", "Training cutoff", "Role", "Torch full run (text_features answered of 3,051)"],
    ["Llama 3.1 70B", "Dec 2023", "Primary", "1,114 (37%), stopped at 4-hour limit"],
    ["Qwen2.5 72B", "Sep 2024", "Primary", "1,268 (42%), stopped at 4-hour limit"],
    ["Llama 3.3 70B", "Dec 2023", "Robustness", "3,051 (complete); 76% valid, 51% strict"],
    ["gpt-oss-120b", "Jun 2024", "Robustness", "6; crashed at start"],
    ["Llama 3.1 8B", "Dec 2023", "Robustness", "0; crashed at start"],
    ["Llama 4 Scout", "Aug 2024", "Robustness", "0; crashed at start"],
], widths=[1.3, 1.1, 1.0, 3.1],
   note="Sources: config/decisions.yaml (models.primary, models.training_cutoff); "
        "reports/v2_nodes/runs*/*/run_summary.json and node_records.jsonl, checked 2026-12-15.")
para("What went wrong, and what caught it. The home folder hit NYU's 30,000-file limit and "
     "crashed jobs, so caches moved to scratch. Crashed jobs still wrote run summaries reporting "
     "'events_run 3,920'; counting records per node (not trusting the summary) exposed that only "
     "Llama 3.3 70B is complete. The 4-hour time limit (register key hpc.time) stopped both "
     "primaries; answers are cached, so resubmitting resumes. Format errors (numbers as text, "
     "changed characters in quotes) were handled by rules fixed before scoring, with the strict "
     "rate reported alongside.")

# ---------------------------------------------------------------- 6
doc.add_heading("6. The portfolio before any LLM", 1)
para("Before adding any LLM, six rule-based sleeves and a combined risk-parity book were built, "
     "frozen and run. Windows: test 2020-2024, final 2026; 2025 sealed.")
table([
    ["Sleeve (rules, after costs)", "Test 2020-24", "2026", "Profitable?"],
    ["Equity", "9.2%, Sharpe 0.56", "9.2%, 0.75", "Yes"],
    ["Commodities", "5.0%, 0.53", "3.9%, 0.35", "Test, 2026"],
    ["US rates", "1.5%, 0.40", "-0.1%, -0.20", "Barely"],
    ["International bonds", "1.3%, 0.41", "-0.6%, -0.62", "No"],
    ["HY credit", "-0.2%, -0.02", "-4.1%, -1.27", "No"],
    ["FX", "-1.4%, -0.28", "0.0%, 0.02", "No"],
    ["Combined book", "1.0%, 0.30", "0.9%, 0.24", "No"],
], widths=[2.0, 1.6, 1.4, 1.2],
   note="Source: reports/universe_report/bloomberg_test (as presented 2026-12-10).")
para("The stock-picking book earned 24.0% a year vs SPY 14.5% in 2020-24, but the same 95 stocks "
     "cap-weighted with no signals earned 24.2%: the edge was the (survivor) stock list, not the "
     "signals (reports/portfolio/enhanced_index_report.md). No sleeve's timing beat 1,000 random "
     "timings at the 95th percentile.")

# ---------------------------------------------------------------- 7
doc.add_heading("7. Result 1 (H1): the LLM reads filings", 1)
para("Llama 3.3 70B, complete run; filings from 2024 and 2026 only (after its December 2023 "
     "cutoff), 10 scored months. Outcome: 60-day return in excess of the S&P 500. Signs were "
     "registered before scoring.")
table([
    ["Feature", "Mean IC", "t-stat", "Hit rate", "Incremental IC over quant (t)", "Dec 10 partial IC"],
    ["Customer concentration change", "+0.111", "2.08", "60%", "-0.071 (-2.26)", "+0.115"],
    ["Guidance change", "+0.061", "1.51", "70%", "+0.012 (0.33)", "+0.062"],
    ["Impairment or restructuring", "+0.046", "0.85", "70%", "+0.088 (1.24)", "+0.115"],
    ["New risk factor", "+0.045", "0.59", "50%", "+0.124 (2.89)", "+0.074"],
    ["Tone change", "+0.036", "0.47", "50%", "+0.032 (0.61)", "+0.035"],
    ["Control: MD&A text change (non-LLM)", "-0.075", "-1.48", "30%", "n/a", "-0.084"],
], widths=[2.0, 0.7, 0.6, 0.7, 1.4, 1.0],
   note="Sources: reports/scores/llama33_full_20261215/llama-3.3-70b_ic_pooled.csv, "
        "_incremental.csv, _pass.csv; partial: reports/scores/llama33_snapshot_20261210. "
        "Going concern was never flagged in 2017-19 and is not evaluable.")
para("Every LLM feature keeps the registered sign and the control keeps the wrong sign, but the "
     "pass rule (t > 2 in each year) is met by 0 of 5 features. Customer concentration is the "
     "strongest alone, yet its information overlaps with the quant factors (negative incremental "
     "IC). 'New risk factor' is weak alone but adds information the quant factors lack. Scoring "
     "labels this run a robustness model: the verdict rule uses only the primaries, which are "
     "unfinished.")

# ---------------------------------------------------------------- 8
doc.add_heading("8. Result 2 (H2): does the LLM improve the stock book?", 1)
para("Version C feeds the LLM's six answers per filing into the same Bull and Bear agents as "
     "extra evidence (z-scored against 2017-19), so they tilt the same 95-stock book. Same "
     "stocks, rules and dates; the only difference is the LLM evidence.")
table([
    ["Stock book, 95 names", "Rules (B)", "Rules + LLM (C), final", "Rules + LLM (C), Dec 10 partial"],
    ["2024 (counts)", "+15.9%, Sharpe 1.12", "+13.8%, 1.05", "+14.5%, 1.09"],
    ["2026 (counts)", "+6.3%, 0.60", "+10.5%, 0.84", "+8.3%, 0.74"],
    ["2020-23 (contaminated, not evidence)", "+12.1%, 0.69", "+9.0%, 0.56", "+10.1%, 0.61"],
    ["Turnover per month, 2024 / 2026", "0.32 / 0.36", "0.23 / 0.21", "0.24 / 0.24"],
], widths=[2.1, 1.4, 1.5, 1.6],
   note="Annual return after 10 bp costs (monthly ret - turnover x 0.001, compounded; Sharpe = "
        "mean / sd x sqrt 12). Source: reports/experiments/equity_llm/llama33_full_20261215/"
        "equity/{B-95,C-95}/returns.parquet; the same method reproduces the Dec 10 slide.")
para("On the complete run the 2026 gain grew (10.5% vs 6.3%, Sharpe 0.84 vs 0.60) and 2024 is "
     "slightly worse than the rules (13.8% vs 15.9%). The LLM evidence cut trading by about a "
     "third in both years. Over the full 2020-24 test window (which includes contaminated years) "
     "C returned 9.9% vs B 12.8%; in the 2017-19 fit window 12.5% vs 11.7%.")

# ---------------------------------------------------------------- 9
doc.add_heading("9. Result 3 (H3): the AI desk for bonds, FX and HY", 1)
table([
    ["Book, year", "Hold", "Rules", "AI desk"],
    ["US rates 2024", "-3.2%", "+3.3%", "-5.4%"],
    ["US rates 2026", "-4.0%", "-0.2%", "+0.9%"],
    ["Intl bonds 2024", "-0.9%", "+0.6%", "-2.8%"],
    ["Intl bonds 2026", "-9.3%", "-0.6%", "-3.8%"],
    ["FX 2024", "-7.6%", "-3.5%", "-3.0%"],
    ["FX 2026", "-8.4%", "0.0%", "+4.2%"],
    ["HY 2024", "+4.1%", "-3.4%", "-3.3%"],
    ["HY 2026", "-3.5%", "-4.1%", "-4.2%"],
], widths=[1.8, 1.2, 1.2, 1.2],
   note="Llama 3.3 70B via OpenRouter, annual return after costs; 2020-23 not shown (inside the "
        "model's training data). Source: reports/version_c_agents/ (as presented 2026-12-10).")
para("Read from the audit trail: when the Fed's story and the market trend agreed, the desk won "
     "(FX 2026: short foreign currencies all ten months on 'inflation elevated', currencies fell "
     "in 6 of 10 months). When they diverged, the desk followed the Fed's words, which lag the "
     "market, and lost (US rates 2024: short January-August, missed the summer rally, then went "
     "long after the September cut). Bull and Bear rarely disagreed, and in HY the agents mostly "
     "agreed with the rule (Bull invalid in 41 of 309 weeks).")

# ---------------------------------------------------------------- 10
doc.add_heading("10. Answer", 1)
table([
    ["", "Evidence (post-cutoff)", "Verdict"],
    ["H1 Information", "5 of 5 features signed right, IC +0.036 to +0.111; 0 of 5 pass; "
     "new risk factor incremental t 2.89", "Directional, not significant"],
    ["H2 Integration", "2024 13.8% vs 15.9%; 2026 10.5% vs 6.3%; a third less turnover",
     "Mixed; better in 2026"],
    ["H3 Autonomy", "2026 US rates +0.9% vs -0.2%, FX +4.2% vs 0.0%; 2024 bonds -5.4% vs +3.3%",
     "Mixed; failure mode found"],
    ["Environment", "Memory, format errors and infrastructure failures would each have biased "
     "results; each was caught", "Necessary"],
], widths=[1.2, 3.7, 1.6])
para("The LLM can evaluate risk, and the environment decides whether that evaluation pays. Its "
     "readings were directionally right and explainable, and every failure traced to the "
     "environment (lagging inputs, no real debate, format, infrastructure) rather than to its "
     "reading. With ten post-cutoff months, one complete model and the primaries unfinished, the "
     "evidence is not statistically significant; the environment is what makes it measurable.")

# ---------------------------------------------------------------- 11
doc.add_heading("11. Limitations and disclosures", 1)
bullets([
    "No pre-registered verdict: the primary models (Llama 3.1 70B, Qwen2.5 72B) did not finish. "
    "Final results are from Llama 3.3 70B, a robustness model.",
    "Ten post-cutoff months (2024, 2026); 2025 sealed. Low statistical power.",
    "Freeze amendment 3 (2026-12-15): the register changed after amendment 2 when the AI-desk "
    "keys were added (llm_roles.macro_override design, agents, agents_design; commits 153da09 and "
    "2f182d7). Those keys are not read by text_features scoring or equity version C. The change "
    "was recorded with scripts/freeze_v2.py --amend before scoring the complete run, in the same "
    "way as amendments 1 and 2.",
    "Equity version C for the final run uses an experiment override of sleeves.equity.llm_answers "
    "(complete run folder reports/v2_nodes/runs_torch_1215/llama33_70b_26213785); the register "
    "value still names the partial copy used on Dec 10.",
    "The Auditor's memorization multiplier is 1.0 (sleeves.equity.auditor_multiplier, status "
    "confirm, set by Claude, not by Nile): no memorization probes ran in v2.",
    "The 95-name universe is today's index members (survivorship); a point-in-time S&P 500 "
    "universe was not available.",
    "The AI desk ran on OpenRouter (provider-served Llama 3.3 70B), not on Torch.",
])

# ---------------------------------------------------------------- 12
doc.add_heading("12. Next steps", 1)
bullets([
    "Finish the primaries on Torch (resubmit; answers resume from cache), then the three crashed "
    "models; score under the frozen rules; verdict from the two primaries.",
    "AI desk on Torch with all six models; market data (Fed pricing, 2-year yield, CPI, payrolls) "
    "alongside Fed text; a real Bull/Bear rebuttal round; hide dates to separate logic from memory.",
    "Equities: more text (earnings calls, 8-Ks), weight features by 2017-19 power, a "
    "survivorship-free universe, an active Auditor checking quoted evidence.",
    "Open the sealed year 2025 once, when everything else is final.",
])

# ---------------------------------------------------------------- 13
doc.add_heading("13. Code and reproduction", 1)
para("The code is in the project repository (see README.md and docs/CODE_GUIDE.md). Main pieces:")
table([
    ["Piece", "Where"],
    ["Agent graph (LangGraph)", "src/tc/control/event_graph.py, src/tc/agents/"],
    ["Decision register", "config/decisions.yaml, read via tc decisions.get"],
    ["Torch jobs (vLLM)", "hpc/v2_nodes_*.sbatch"],
    ["Freeze", "scripts/freeze_v2.py, reports/v2_nodes/frozen_v2.json"],
    ["Scoring (H1 + equity version C)", "scripts/score_llm.py -> reports/scores/, "
     "reports/experiments/equity_llm/"],
    ["AI desk (H3)", "reports/version_c_agents/"],
    ["This report and the deck", "reports/agentic/build_final_report.py, build_final_tab.py"],
], widths=[2.3, 4.2])
para("Final scoring command: uv run python scripts/score_llm.py "
     "reports/v2_nodes/runs_torch_1215/llama33_70b_26213785 --prompt-tokens "
     "reports/v2_nodes/prompts/prompt_tokens.csv --tag llama33_full_20261215")

doc.add_heading("Appendix: register keys used", 2)
table([
    ["Key", "Value", "Status"],
    ["models.primary", "llama-3.1-70b, qwen2.5-72b", "approved"],
    ["models.training_cutoff", "Llama 3.x 2023-12; Qwen2.5 2024-09; gpt-oss 2024-06; Scout 2024-08",
     "approved"],
    ["evaluation.v2_freeze", "reports/v2_nodes/frozen_v2.json (3 amendments)", "approved"],
    ["hpc.time", "04:00:00", "approved"],
    ["sleeves.equity.llm_answers", "llama33_70b_26213785 (overridden to the complete run for "
     "this experiment)", "approved"],
    ["sleeves.equity.auditor_multiplier", "1.0", "confirm"],
], widths=[2.1, 3.3, 1.0])

doc.save(OUT)
print(OUT)
