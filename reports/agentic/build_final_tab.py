"""Final presentation = the deck presented on 2026-12-10 (v3, slides 1-16 untouched) plus a
"Final Results" tab (slides 17-19) from the complete Llama 3.3 70B Torch run (job 26213785),
scored 2026-12-15 under the v2 freeze (amendment 3).

Sources:
  reports/scores/llama33_full_20261215/llama-3.3-70b_ic_pooled.csv, _incremental.csv, _pass.csv
  reports/experiments/equity_llm/llama33_full_20261215/equity/{B-95,C-95}/returns.parquet
    (per-year return and Sharpe after 10 bp costs: ret - turnover * 0.001, monthly, Sharpe x sqrt 12;
     the same method reproduces the 12-10 snapshot slide exactly)
  reports/v2_nodes/runs_torch_1215/*/run_summary.json, node_records.jsonl (run status)

Run: uv run --no-project --with python-pptx python reports/agentic/build_final_tab.py
"""
import copy
from pathlib import Path

from pptx import Presentation

HERE = Path(__file__).resolve().parent
SRC = HERE / "Agentic_AI_Research_Question_v3.pptx"
OUT = HERE / "Agentic_AI_Final_Presentation.pptx"
LABEL = "F I N A L   R E S U L T S"


def clone(prs, idx):
    src = prs.slides[idx]
    new = prs.slides.add_slide(src.slide_layout)
    for ph in list(new.placeholders):
        ph._element.getparent().remove(ph._element)
    for sh in src.shapes:
        new.shapes._spTree.append(copy.deepcopy(sh._element))
    return new


def set_tf(tf, paras):
    """paras: list of str or list[str] (one string per run); keeps run formatting."""
    ps = list(tf.paragraphs)
    while len(ps) < len(paras):
        el = copy.deepcopy(ps[-1]._p)
        ps[-1]._p.addnext(el)
        ps = list(tf.paragraphs)
    for p in ps[len(paras):]:
        p._p.getparent().remove(p._p)
    for p, txt in zip(tf.paragraphs, paras):
        runs_txt = [txt] if isinstance(txt, str) else txt
        runs = list(p.runs)
        while len(runs) < len(runs_txt):
            runs[-1]._r.addnext(copy.deepcopy(runs[-1]._r))
            runs = list(p.runs)
        for r in runs[len(runs_txt):]:
            r._r.getparent().remove(r._r)
        for r, t in zip(p.runs, runs_txt):
            r.text = t


def shape(slide, name):
    return next(s for s in slide.shapes if s.name == name)


def set_table(tbl, rows):
    tr = tbl._tbl.tr_lst
    while len(tr) < len(rows):
        tr[-1].addnext(copy.deepcopy(tr[-1]))
        tr = tbl._tbl.tr_lst
    for extra in tr[len(rows):]:
        extra.getparent().remove(extra)
    for row, vals in zip(tbl.rows, rows):
        for cell, v in zip(row.cells, vals):
            set_tf(cell.text_frame, [v])


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


prs = Presentation(SRC)

# 17: Final Result 1, filings (clone of slide 8)
s = clone(prs, 7)
set_tf(shape(s, "Title 1").text_frame,
       [["Final Result 1: The LLM Reads Filings ", "[Llama 3.3 70B, complete run]"]])
set_tf(shape(s, "TextBox 2").text_frame, [LABEL])
set_tf(shape(s, "Rounded Rectangle 3").text_frame, ["3,051", "of 3,051 filings read (complete)"])
set_tf(shape(s, "Rounded Rectangle 4").text_frame, ["10", "months that count (2024, 2026)"])
set_tf(shape(s, "Rounded Rectangle 5").text_frame, ["76% / 51%", "valid answers, loose / strict"])
set_table(next(x for x in s.shapes if x.has_table).table, [
    ["Feature (sign set before scoring)", "Mean IC", "t-stat", "Hit rate", "Beyond quant (t)"],
    ["Customer concentration change", "+0.111", "2.08", "60%", "-0.071 (-2.26)"],
    ["Guidance change", "+0.061", "1.51", "70%", "+0.012 (0.33)"],
    ["Impairment or restructuring", "+0.046", "0.85", "70%", "+0.088 (1.24)"],
    ["New risk factor", "+0.045", "0.59", "50%", "+0.124 (2.89)"],
    ["Tone change", "+0.036", "0.47", "50%", "+0.032 (0.61)"],
    ["Non-LLM control: MD&A text change", "-0.075", "-1.48", "30%", "n/a"],
])
set_tf(shape(s, "TextBox 7").text_frame, [
    "Right direction on all five features; control points the wrong way. Pass rule (t > 2 in "
    "each year): 0 of 5. 'New risk factor' adds information beyond the quant factors (t 2.89)."])
notes(s, "Final results, from the complete run. Since the tenth, Llama 3.3 70B finished on Torch: "
      "all 3,051 filings, 76 percent valid answers, 51 percent under the strict rule. Every LLM "
      "feature still points the way we registered before scoring, between plus 0.036 and plus "
      "0.111 information coefficient, while the non-LLM text control points the wrong way. None "
      "passes the pre-registered rule of t above 2 in each year. The new finding: 'new risk "
      "factor' adds information beyond the quant factors, incremental IC plus 0.124 with a t of "
      "2.89. Customer concentration is the strongest alone but overlaps with the quant factors.")

# 18: Final Result 2, stock book (clone of slide 9)
s = clone(prs, 8)
set_tf(shape(s, "Title 1").text_frame,
       [["Final Result 2: Does the LLM Improve the Stock Book? ", "[Full]"]])
set_tf(shape(s, "TextBox 2").text_frame, [LABEL])
set_table(next(x for x in s.shapes if x.has_table).table, [
    ["Stock book, 95 names", "Rules (B)", "Rules + LLM (C)"],
    ["2024 (evidence)", "+15.9%, Sharpe 1.12", "+13.8%, 1.05"],
    ["2026 (evidence)", "+6.3%, 0.60", "+10.5%, 0.84"],
    ["2020-23 (contaminated)", "+12.1%, 0.69", "+9.0%, 0.56"],
    ["Turnover per month, 2024 / 2026", "0.32 / 0.36", "0.23 / 0.21"],
])
set_tf(shape(s, "TextBox 4").text_frame, [
    "Since Dec 10", "The run finished: every filing read (was ~2/3).",
    "Result", "2026 gain grew: +10.5% vs +6.3%, Sharpe 0.84 vs 0.60. 2024 slightly worse. "
    "Trades about a third less.",
    "Caveats", "One model, not a primary; 10 post-cutoff months; no significance claim."])
set_tf(shape(s, "TextBox 5").text_frame, [
    "Annual return after 10 bp costs, equity sleeve on the LLM's 95 names. "
    "Run reports/experiments/equity_llm/llama33_full_20261215."])
notes(s, "The stock book on the complete run. Same 95 stocks, same rules, same dates; the only "
      "difference is the LLM's evidence. In 2026 the LLM version now earns 10.5 percent versus "
      "6.3 for the rules, Sharpe 0.84 versus 0.60, a bigger gain than on the partial run. In "
      "2024 it is slightly worse, 13.8 versus 15.9. It trades about a third less in both years. "
      "This is one model, not one of the two primaries, over ten post-cutoff months, so it is "
      "evidence, not a verdict.")

# 19: Final answer (clone of slide 15)
s = clone(prs, 14)
set_tf(shape(s, "Title 1").text_frame,
       [["Final Answer ", "[Same answer, now on a complete run]"]])
set_tf(shape(s, "TextBox 2").text_frame, [LABEL])
set_table(next(x for x in s.shapes if x.has_table).table, [
    ["", "Evidence (post-cutoff, complete Llama 3.3 70B run)", "Verdict"],
    ["H1 Information", "5 of 5 features signed right, IC +0.036 to +0.111; 0 of 5 pass "
     "t > 2 each year; new risk factor beyond quant t 2.89", "Directional, not significant"],
    ["H2 Integration", "Stock book with LLM: 2024 13.8% vs 15.9%; 2026 10.5% vs 6.3%; "
     "about a third less turnover", "Mixed; better in 2026"],
    ["H3 Autonomy", "AI desk 2026: US rates +0.9% vs -0.2%, FX +4.2% vs 0.0%; "
     "2024 bonds -5.4% vs +3.3%", "Mixed; failure mode found"],
    ["Runs on Torch", "Llama 3.3 70B complete; primaries 37-42% (4-hour limit); 3 jobs "
     "crashed yet wrote 'complete' summaries, caught by record checks", "No primary verdict"],
])
set_tf(shape(s, "TextBox 4").text_frame, [
    "Bottom line: the LLM can evaluate risk; the environment decides whether it pays",
    "The complete run confirms the Dec 10 answer: the LLM's reading is directionally right and "
    "explainable, and helped the stock book in 2026, but does not clear the significance bar. "
    "The primaries (Llama 3.1 70B, Qwen2.5 72B) did not finish, so no pre-registered verdict."])
notes(s, "The final answer is the same as on the tenth, now on a complete run. H1: directional, "
      "not significant. H2: mixed, with a clearer gain in 2026. H3: unchanged, the AI desk won "
      "in 2026 and lost on 2024 bonds by following the Fed's words. On the cluster, only Llama "
      "3.3 70B finished; the two primary models reached 37 and 42 percent of filings before "
      "the four-hour limit, and three jobs crashed while writing summaries that looked "
      "complete; our record checks caught that. So there is no verdict from the primaries yet. "
      "Thank you.")

prs.save(OUT)
print(OUT, len(prs.slides), "slides")
