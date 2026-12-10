"""Semester story deck in the NYU format of Agentic_AI_Presentation_story_v2.pptx."""
import copy

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

PURPLE = RGBColor(0x57, 0x06, 0x8C)
LAV = RGBColor(0x9A, 0x6A, 0xBA)
LIGHT = RGBColor(0xE3, 0xDF, 0xE9)
DARK = RGBColor(0x33, 0x33, 0x33)
TEAL = RGBColor(0x00, 0x7E, 0x8A)
ORANGE = RGBColor(0xE9, 0x73, 0x00)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREY = RGBColor(0x6B, 0x6B, 0x6B)

prs = Presentation("template.pptx")
title_slide = prs.slides[0]
# drop every slide but the title
ids = prs.slides._sldIdLst
for sid in list(ids)[1:]:
    prs.part.drop_rel(sid.get(qn("r:id")))
    ids.remove(sid)
LAYOUT = prs.slide_layouts[9]  # CAPTION_ONLY, as the content slides of the old deck


def set_title_slide(main, who, when):
    sh = {s.name: s for s in title_slide.shapes}
    for name, text in (("Google Shape;110;p19", main), ("Google Shape;112;p19", who),
                       ("Google Shape;111;p19", when)):
        tf = sh[name].text_frame
        r = tf.paragraphs[0].runs
        r[0].text = text
        for extra in r[1:]:
            extra.text = ""


def new_slide(part, main, sub, notes):
    s = prs.slides.add_slide(LAYOUT)
    tb = s.shapes.add_textbox(Emu(338977), Emu(253941), Emu(2436000), Emu(307200))
    r = tb.text_frame.paragraphs[0].add_run()
    r.text = part
    r.font.size, r.font.bold, r.font.name = Pt(7), True, "Montserrat"
    r.font.color.rgb = LAV
    t = s.shapes.title
    t.left, t.top, t.width, t.height = Emu(294150), Emu(437905), Emu(8412480), Emu(605100)
    p = t.text_frame.paragraphs[0]
    a = p.add_run()
    a.text, a.font.bold = main + " ", True
    b = p.add_run()
    b.text = f"[{sub}]"
    s.notes_slide.notes_text_frame.text = notes
    return s


def block(s, x, y, w, h, items, size=10.5, color=DARK):
    """items: list of (header, [lines]) ; header may be None."""
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    first = True
    for head, lines in items:
        if head:
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            first = False
            p.space_before = Pt(8)
            r = p.add_run()
            r.text, r.font.bold, r.font.size = head, True, Pt(size)
            r.font.color.rgb = PURPLE
        for ln in lines:
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            first = False
            p.line_spacing = 1.1
            r = p.add_run()
            r.text, r.font.size = ln, Pt(size)
            r.font.color.rgb = color
    return tb


def table(s, x, y, w, rows, widths, size=9, head_size=8, height=None, hl=None):
    nr, nc = len(rows), len(rows[0])
    gf = s.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w),
                            Inches(height or 0.3 * nr))
    tbl = gf.table
    tblPr = tbl._tbl.tblPr
    for c in list(tblPr):
        tblPr.remove(c)
    for k in ("firstRow", "bandRow"):
        tblPr.attrib.pop(k, None)
    etree.SubElement(tblPr, qn("a:noFill"))
    sid = etree.SubElement(tblPr, qn("a:tableStyleId"))
    sid.text = "{D98FF4E6-EE0B-41AB-B44C-D485A3BCC9AE}"
    tot = sum(widths)
    for j, wd in enumerate(widths):
        tbl.columns[j].width = Inches(w * wd / tot)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.margin_left = cell.margin_right = Inches(0.06)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if j else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = str(val)
            r.font.size = Pt(head_size if i == 0 else size)
            r.font.bold = i == 0 or (hl is not None and (i, j) in hl)
            r.font.color.rgb = WHITE if i == 0 else DARK
            if i == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = PURPLE
            elif hl is not None and (i, j) in hl:
                cell.fill.solid()
                cell.fill.fore_color.rgb = LIGHT
            else:
                cell.fill.background()
            tcPr = cell._tc.get_or_add_tcPr()
            for side in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
                ln = etree.SubElement(tcPr, qn(side), w="9525", cap="flat", cmpd="sng")
                sf = etree.SubElement(ln, qn("a:solidFill"))
                etree.SubElement(sf, qn("a:srgbClr"), val="000000")
            # schema order: borders before fill
            fills = [c for c in tcPr if c.tag in (qn("a:solidFill"), qn("a:noFill"))]
            for f in fills:
                tcPr.remove(f)
                tcPr.append(f)
    for i in range(nr):
        tbl.rows[i].height = Inches((height or 0.3 * nr) / nr)
    return gf


def stat(s, x, y, w, h, big, small, color=PURPLE):
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w),
                             Inches(h))
    box.adjustments[0] = 0.12
    box.fill.solid()
    box.fill.fore_color.rgb = LIGHT
    box.line.fill.background()
    box.shadow.inherit = False
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.08)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text, r.font.size, r.font.bold = big, Pt(24), True
    r.font.color.rgb = color
    p2 = tf.add_paragraph()
    p2.alignment = PP_ALIGN.CENTER
    r2 = p2.add_run()
    r2.text, r2.font.size = small, Pt(9)
    r2.font.color.rgb = DARK
    return box


def node(s, x, y, w, h, text, fill=PURPLE, fg=WHITE, size=9, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    b = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        b.adjustments[0] = 0.2
    b.fill.solid()
    b.fill.fore_color.rgb = fill
    b.line.fill.background()
    b.shadow.inherit = False
    tf = b.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    lines = text.split("\n")
    for k, ln in enumerate(lines):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text, r.font.size = ln, Pt(size if k == 0 else size - 1.5)
        r.font.bold = k == 0
        r.font.color.rgb = fg
    return b


def arrow(s, x1, y1, x2, y2, color=GREY):
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2),
                               Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(1.25)
    ln = c.line._get_or_add_ln()
    etree.SubElement(ln, qn("a:tailEnd"), type="triangle", w="med", len="med")
    return c


def caption(s, text, y=5.12):
    tb = s.shapes.add_textbox(Inches(0.35), Inches(y), Inches(9.3), Inches(0.3))
    tf = tb.text_frame
    tf.word_wrap = True
    r = tf.paragraphs[0].add_run()
    r.text, r.font.size, r.font.italic = text, Pt(8), True
    r.font.color.rgb = GREY


# ---------------------------------------------------------------------------------------------
set_title_slide("Given the Right Environment, Can an LLM Evaluate Risk?",
                "Nile Ellis | Agentic AI for Risk Management VIP", "Final, Dec 10th, 2026")
title_slide.notes_slide.notes_text_frame.text = (
    "The question of the semester: given the right environment, can a language model's "
    "evaluation of text be trusted in risk management? I will state the question and the "
    "hypotheses, describe the environment we built to test them, show the evidence from three "
    "experiments, and give an answer: what is supported, what is not yet, and why.")

# 1b. research question ------------------------------------------------------------------------
s = new_slide("Q U E S T I O N", "Research Question", "Can LLM evaluation support risk decisions?",
              "The research question: given a controlled environment, does a large language model's "
              "evaluation of unstructured text add information to risk decisions out of sample? "
              "Three hypotheses, from weakest to strongest claim. H1, information: the model's reading "
              "of changes in 10-K and 10-Q filings carries signed cross-sectional information about "
              "60-day excess returns, beyond the quant factors. H2, integration: adding that evidence "
              "to a rule-based multi-agent book improves risk-adjusted returns. H3, autonomy: a desk "
              "of AI agents, Bull, Bear and PM, manages macro risk, duration, currency and credit, "
              "better than systematic rules. Identification is the hard part: these models have read "
              "the past, so only years after each model's training cutoff count, 2025 is sealed as a "
              "final hold-out, every rule is pre-registered and frozen before scoring, and repeated "
              "trials are penalised with the deflated Sharpe ratio.")
q = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.4), Inches(1.15), Inches(9.2),
                       Inches(0.85))
q.adjustments[0] = 0.15
q.fill.solid(); q.fill.fore_color.rgb = PURPLE; q.line.fill.background(); q.shadow.inherit = False
tf = q.text_frame; tf.word_wrap = True; tf.margin_left = tf.margin_right = Inches(0.2)
tf.vertical_anchor = MSO_ANCHOR.MIDDLE
r = tf.paragraphs[0].add_run()
r.text = ("Given a controlled environment, does LLM evaluation of unstructured text add "
          "information to risk decisions out of sample?")
r.font.size, r.font.bold = Pt(14), True
r.font.color.rgb = WHITE
table(s, 0.4, 2.2, 9.2, [
    ["Hypothesis", "Claim", "Test (post-cutoff years only)"],
    ["H1 Information", "LLM reading of 10-K/10-Q changes predicts 60-day excess returns",
     "Signed monthly Spearman IC > 0, t > 2 each year; incremental IC over quant factors"],
    ["H2 Integration", "LLM evidence in a rule-based multi-agent book improves it",
     "Version C vs B: return, Sharpe, turnover; same names and dates"],
    ["H3 Autonomy", "AI Bull, Bear and PM manage duration, FX and credit better than rules",
     "AI desk vs rules vs hold, 2024 and 2026"]], [1.5, 3.8, 3.9], size=9, height=1.75)
block(s, 0.4, 4.1, 9.2, 0.8, [(None, [
    "Identification: post-cutoff years only (contamination), 2025 sealed hold-out, pre-registered "
    "and frozen rules, point-in-time data, deflated Sharpe across trials, full audit trail."])],
      size=10, color=GREY)

# 2. journey and where we started ---------------------------------------------------------------
s = new_slide("P A R T   0 1", "The Journey", "From one analyst to an agentic desk",
              "Briefly, how we got here. We started with one agent, Claude as an equity analyst; it "
              "called direction right 66 percent of the time in 2024, but it may remember outcomes "
              "from training. A free-acting LLM overlay then lowered the Sharpe ratio in both years. "
              "That pushed us to build a proper environment: open-weight models with known cutoffs, "
              "a LangGraph, rules frozen in advance, and NYU's supercomputer. On it we tested two "
              "systems: a one-agent system for equities and an AI desk for bonds, FX and high yield.")
steps = [("Sep-Nov", "One analyst", "Claude reads earnings: 66% right in 2024, but may remember"),
         ("Nov-Dec 6", "Overlay failed", "Free-acting LLM lowered Sharpe in 2024 and 2026"),
         ("Dec 6-8", "The environment", "LangGraph, register, freeze, open-weight models"),
         ("Dec 8-10", "Two systems", "Equities one-agent (HPC); AI desk for bonds, FX, HY")]
for k, (when, h, b) in enumerate(steps):
    cy = 1.25 + k * 0.92
    node(s, 0.45, cy, 0.55, 0.55, str(k + 1), shape=MSO_SHAPE.OVAL, size=13)
    block(s, 1.15, cy - 0.1, 1.3, 0.6, [(None, [when])], size=10, color=LAV)
    block(s, 2.45, cy - 0.1, 7.1, 0.75, [(h, [b])], size=10.5)

# 5. the environment: LangGraph and rules ------------------------------------------------------
s = new_slide("P A R T   0 2", "The Environment", "What makes LLM evaluation testable",
              "This is the 'right environment' in the question. The agents run as a LangGraph: each "
              "box is a node, a rule or an LLM call; arrows are the order; a shared state, like a "
              "case file, passes between them. Gate, Bull and Bear build evidence, the PM nets it into "
              "a position, the Risk Manager can only shrink it, the Auditor checks, the book records. "
              "Around the graph sit the controls: temperature zero and a fixed seed, so the same input "
              "gives the same answer; every setting in a decision register approved before use; 2025 "
              "sealed; only post-cutoff years count; 210 files hashed and frozen before the first "
              "score; every LLM answer must quote its evidence; strict and loose validity both "
              "reported; and every decision in an audit trail.")
y = 1.35
node(s, 0.35, y + 0.55, 0.85, 0.55, "Gate", fill=LAV)
node(s, 1.45, y, 0.9, 0.5, "Bull")
node(s, 1.45, y + 1.15, 0.9, 0.5, "Bear")
node(s, 2.6, y + 0.55, 0.9, 0.55, "PM")
node(s, 3.75, y + 0.55, 1.0, 0.55, "Risk Mgr")
node(s, 1.35, y + 1.95, 1.2, 0.55, "LLM node\nfeeds Bull & Bear", fill=ORANGE)
node(s, 3.75, y + 1.45, 1.0, 0.5, "Auditor")
node(s, 3.75, y + 2.25, 1.0, 0.5, "Book", fill=TEAL)
arrow(s, 1.2, y + 0.75, 1.45, y + 0.25)
arrow(s, 1.2, y + 0.9, 1.45, y + 1.4)
arrow(s, 2.35, y + 0.25, 2.6, y + 0.75)
arrow(s, 2.35, y + 1.4, 2.6, y + 0.9)
arrow(s, 3.5, y + 0.82, 3.75, y + 0.82)
arrow(s, 4.25, y + 1.1, 4.25, y + 1.45)
arrow(s, 4.25, y + 1.95, 4.25, y + 2.25)
arrow(s, 1.95, y + 1.95, 1.95, y + 1.65)
block(s, 0.35, 4.25, 4.6, 0.8, [(None, ["Node = a rule or one LLM call; edge = order; state = the "
                                       "case file passed along."])], size=9.5, color=GREY)
block(s, 5.2, 1.2, 4.4, 3.9, [
    ("Controls", ["Temperature 0, seed 1234: same input, same answer.",
                  "Decision register: every setting approved before use.",
                  "Sealed 2025; only post-cutoff years count.",
                  "210 files frozen before the first score.",
                  "Every answer quotes its evidence; strict and loose validity.",
                  "Audit trail of every decision."])], size=10.5)

# 8. HPC and what went wrong -------------------------------------------------------------------
s = new_slide("P A R T   0 2", "Six Models on NYU's HPC", "And what went wrong",
              "Briefly: six open-weight models with published cutoffs ran on Torch, NYU's H200 "
              "cluster, each reading the same 3,920 events. The 55-event test runs showed mostly "
              "format errors, numbers written as text, odd hyphens in quotes, which we handled with "
              "rules set before scoring, reporting strict validity too. What went wrong: NYU's home "
              "folder limit of 30,000 files filled with tool caches and crashed five of six full-run "
              "jobs; a crashed job wrote a summary that looked complete; the four-hour job limit stops "
              "the big models halfway. All fixed or worked around, and all logged.")
table(s, 0.4, 1.3, 4.6, [
    ["Model", "Cutoff", "Valid / strict (of 53)"],
    ["Llama 3.3 70B", "Dec 2023", "41 / 25"],
    ["Llama 4 Scout", "Aug 2024", "32 / 0"],
    ["gpt-oss-120b", "Jun 2024", "31 / 14"],
    ["Qwen2.5 72B", "Sep 2024", "31 / 2"],
    ["Llama 3.1 70B", "Dec 2023", "30 / 1"],
    ["Llama 3.1 8B", "Dec 2023", "23 / 3"]], [1.7, 1.1, 1.8], size=9, height=2.45)
block(s, 0.4, 3.95, 4.6, 0.9, [(None, ["3,920 events per model; H200 GPUs; vLLM; test runs of "
                                       "55 events first."])], size=9.5, color=GREY)
block(s, 5.25, 1.2, 4.35, 3.9, [
    ("What went wrong", ["Home folder hit NYU's 30,000-file limit: 5 of 6 jobs crashed; caches moved "
                         "to scratch.",
                         "Crashed jobs wrote 'complete' summaries; scoring now checks events.",
                         "4-hour time limit: resubmit, answers resume from cache.",
                         "Format errors (numbers as text, odd hyphens): rules set before "
                         "scoring, strict rate reported."])], size=10)

# 10. what went well ---------------------------------------------------------------------------
s = new_slide("P A R T   0 2", "What Went Well", "A system we can trust",
              "What went well is the system itself. Every LLM call is one node in a LangGraph, "
              "answering one fixed question. Every setting is in the register, approved before use. "
              "The full pipeline ran end to end on a stub model over all 3,920 events before any "
              "real model touched it, and the stub's random answers fail the pass rule, as they "
              "should. We froze 210 files before the first score. And when things broke, the "
              "safeguards caught it: the freeze refused to score after a register change until "
              "we recorded an amendment.")
items = [("LangGraph agent", "Every node a testable function; regression test reproduces the old pipeline exactly"),
         ("Decision register", "Every setting approved before use; nothing defaulted silently"),
         ("End-to-end dry run", "All 3,920 events with a stub model; random answers fail, as they should"),
         ("Freeze and amendment", "210 files hashed; scoring refused a changed register until recorded"),
         ("Six models, one rule set", "Same events, same parsing, same quote check for every model"),
         ("AI desk in an afternoon", "Bull, Bear, PM as AI agents in the same graph; 513 passes in the audit trail")]
for k, (h, b) in enumerate(items):
    cx = 0.45 + (k % 3) * 3.07
    cy = 1.35 + (k // 3) * 1.55
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(cx), Inches(cy), Inches(2.9),
                             Inches(1.35))
    box.adjustments[0] = 0.08
    box.fill.solid(); box.fill.fore_color.rgb = LIGHT; box.line.fill.background()
    box.shadow.inherit = False
    node(s, cx + 0.12, cy + 0.15, 0.36, 0.36, str(k + 1), shape=MSO_SHAPE.OVAL, size=10)
    block(s, cx + 0.5, cy + 0.05, 2.35, 1.25, [(h, [b])], size=10)

# 7. base strategies --------------------------------------------------------------------------
s = new_slide("P A R T   0 3", "The Portfolio Before Any LLM", "Six sleeves, rules only",
              "Before adding any LLM, we built six rule-based sleeves and a combined risk-parity "
              "book. Equities make money in every window; commodities in the test years and "
              "2026. HY, US rates, international bonds and FX do not: the momentum-plus-carry "
              "rules lose less than holding bonds in the 2020 to 2024 rate rise, but losing less is "
              "not making money. The combined book earns about one percent a year and fails against "
              "SPY and 60/40 in every window, and no sleeve's timing beats random placebo timing. "
              "This is the honest baseline the LLM has to improve on.")
table(s, 0.4, 1.3, 5.6, [
    ["Sleeve (rules, after costs)", "Test 2020-24", "2026", "Profitable?"],
    ["Equity", "9.2%, Sharpe 0.56", "9.2%, 0.75", "Yes"],
    ["Commodities", "5.0%, 0.53", "3.9%, 0.35", "Test, 2026"],
    ["US rates", "1.5%, 0.40", "-0.1%, -0.20", "Barely"],
    ["International bonds", "1.3%, 0.41", "-0.6%, -0.62", "No"],
    ["HY credit", "-0.2%, -0.02", "-4.1%, -1.27", "No"],
    ["FX", "-1.4%, -0.28", "0.0%, 0.02", "No"],
    ["Combined book", "1.0%, 0.30", "0.9%, 0.24", "No"]], [2.0, 1.4, 1.25, 0.95], size=9,
      height=2.95, hl={(1, 3), (2, 3)})
block(s, 6.25, 1.2, 3.35, 3.9, [
    ("Equities", ["The stock-picking book: 24.0% a year vs SPY 14.5% (2020-24). But the same "
                  "95 stocks cap-weighted with no signals do 24.2%: the edge is the stock list."]),
    ("Bonds, HY, FX", ["Lost less than holding in the 2020-24 rate rise (US rates +1.5% vs -2.7%), "
                       "but no profit: carry said stay long, momentum turned late."]),
    ("Placebo", ["No sleeve beats 1,000 random timings at the 95th percentile."])], size=10)
caption(s, "Windows: test 2020-2024, final 2026; 2025 sealed. Source: reports/universe_report/bloomberg_test, reports/portfolio/enhanced_index_report.md", y=4.4)

# 11. LLM result 1 -----------------------------------------------------------------------------
s = new_slide("P A R T   0 4", "Result 1: The LLM Reads Filings", "Llama 3.3 70B, preliminary",
              "First real result, preliminary. Llama 3.3 70B on Torch read how each 10-K and 10-Q "
              "changed from a year earlier and answered six fixed questions: did guidance change, "
              "is there a new risk factor, an impairment, and so on. We take what it said about "
              "2024 and 2026 filings only, after its training cutoff, and check whether it "
              "predicts the next 60 days' return against the S&P 500. Every feature points the way "
              "we predicted before scoring, while the non-LLM text control points the wrong way. "
              "But with ten months of data, none is statistically significant, so this is "
              "direction, not proof. The run is two-thirds done; the full run replaces this.")
stat(s, 0.45, 1.3, 2.0, 1.05, "2,723", "of 3,920 events (run still going)")
stat(s, 0.45, 2.5, 2.0, 1.05, "10", "months that count (2024, 2026)")
stat(s, 0.45, 3.7, 2.0, 1.05, "76% / 51%", "valid answers, loose / strict")
table(s, 2.8, 1.3, 6.8, [
    ["Feature (sign set before scoring)", "Months", "Mean IC", "t-stat", "Hit rate"],
    ["Impairment or restructuring", "10", "+0.115", "1.13", "50%"],
    ["Customer concentration change", "4", "+0.115", "1.59", "75%"],
    ["New risk factor", "10", "+0.074", "0.77", "60%"],
    ["Guidance change", "10", "+0.062", "0.91", "80%"],
    ["Tone change", "10", "+0.035", "0.39", "50%"],
    ["Non-LLM control: MD&A text change", "10", "-0.084", "-1.39", "50%"]],
      [2.8, 0.8, 1.0, 0.9, 0.9], size=9, height=2.6, hl={(6, 0), (6, 2)})
block(s, 2.8, 4.0, 6.8, 0.9, [(None, [
    "Right direction on every feature; none significant (pass rule needs t > 2 each year). "
    "No verdict yet: partial run, and the primary models are still running."])], size=10)

# 11b. equity version C -------------------------------------------------------------------------
s = new_slide("P A R T   0 4", "Result 2: Does the LLM Improve the Stock Book?",
              "Equity version C",
              "This is the core question of the semester and of the HPC run: does the LLM make the "
              "pre-LLM equity portfolio better? Version C feeds Llama 3.3 70B's answers about each "
              "company's filings into the same Bull and Bear agents as extra evidence, so they tilt "
              "the same stock book. Same 95 stocks, same rules, same dates; the only difference is "
              "the LLM's evidence. In 2024 the LLM version earned a bit less, 14.5 versus 15.9 "
              "percent; in 2026 a bit more, 8.3 versus 6.3 percent, with a better Sharpe ratio. It "
              "also trades less. So: no clear improvement yet, one year each way, on a partial run. "
              "Years before 2024 are shown but marked contaminated, because they are inside the "
              "model's training data.")
table(s, 0.4, 1.3, 5.6, [
    ["Stock book, 95 names", "Rules (B)", "Rules + LLM (C)"],
    ["2024 (evidence)", "+15.9%, Sharpe 1.12", "+14.5%, 1.09"],
    ["2026 (evidence)", "+6.3%, 0.60", "+8.3%, 0.74"],
    ["2020-23 (contaminated)", "+12.1%, 0.69", "+10.1%, 0.61"],
    ["Turnover per month", "0.32", "0.27"]], [2.0, 1.8, 1.8], size=9.5, height=2.0,
      hl={(2, 2)})
block(s, 6.25, 1.2, 3.35, 3.9, [
    ("What changes", ["Llama's answers on each filing (guidance, new risks, impairments, tone) "
                      "become extra Bull/Bear evidence. Same stocks, rules and dates."]),
    ("Result", ["2024 slightly worse, 2026 better; trades ~15% less. No clear gain yet."]),
    ("Caveats", ["Partial run (first ~2/3 of tickers); one model; 'going concern' never "
                 "flagged in 2017-19, so it was left out."])], size=10)
caption(s, "Annual return after costs, equity sleeve (equal-weight index) on the LLM's 95 names. Run reports/experiments/equity_llm/llama33_snapshot_20261210b.", y=3.55)

# 11c. equities audit trail ---------------------------------------------------------------------
s = new_slide("P A R T   0 4", "Equities Audit Trail", "One filing, end to end",
              "The equities system has its own audit trail on the HPC, record by record. Here is one "
              "real example: Masco, its 10-K filed February 8, 2024, read by Llama 3.3 70B. The record "
              "keeps the prompt's fingerprint, the exact model revision, the raw answer, whether it "
              "was valid under our rules and under strict rules, and the token count. The model "
              "answered six fixed questions and quoted the filing for each. The rules then turn each "
              "answer into a number, true is 1, false is 0, and the change scores stay minus one, "
              "zero or plus one, and apply the direction we fixed before scoring: guidance raised "
              "counts for the Bull, a new risk factor, an impairment and a weaker tone count for the "
              "Bear. Each is then standardised against 2017 to 2019, so rarer answers count more. "
              "Here the LLM's evidence leans bearish, net minus two before scaling, so it pulls "
              "Masco's tilt down. Going concern was left out because it was never flagged in "
              "2017 to 2019.")
table(s, 0.4, 1.2, 5.5, [
    ["Question", "LLM answer", "Number", "Sign", "Goes to"],
    ["Guidance change", "raised", "+1", "+", "Bull +1"],
    ["New risk factor", "yes", "1", "-", "Bear +1"],
    ["Impairment / restructuring", "yes", "1", "-", "Bear +1"],
    ["Tone change", "worse", "-1", "+", "Bear +1"],
    ["Customer concentration", "no change", "0", "-", "none"],
    ["Going concern", "no", "0", "-", "left out"]], [2.0, 0.9, 0.75, 0.6, 1.25], size=9,
      height=2.45)
block(s, 0.4, 3.75, 5.5, 1.2, [("Net LLM signal: -2 (bearish)", [
    "Then z-scored against 2017-19 and added to momentum, revisions and surprise: Masco's tilt "
    "goes down."])], size=10)
block(s, 6.15, 1.15, 3.45, 3.9, [
    ("The record (HPC)", ["MAS 10-K, filed 2024-02-08; Llama 3.3 70B, revision hf-6f6073b4; "
                          "prompt 0fc92cc1...; valid (loose), not strict; 209 output tokens."]),
    ("Quoted evidence", ["\"Our net sales for 2023 were $7,967 million, which decreased eight "
                         "percent compared to 2022.\"",
                         "\"...the impaired other indefinite-lived intangible asset had a "
                         "remaining net carrying value of $28 million.\""])], size=9.5)
# 12a. two systems ------------------------------------------------------------------------------
s = new_slide("P A R T   0 4", "Two Agent Systems, One LangGraph", "Equities vs the AI desk",
              "We built two systems on the same LangGraph. Top: equities, the one-agent system we "
              "ran on NYU's supercomputer. One AI agent reads each company's 10-K and 10-Q and "
              "answers six fixed questions with quotes; the Bull, Bear and PM are rules that turn "
              "those answers into a tilt, because equities are hard to price and we wanted the AI's "
              "contribution measured cleanly. Bottom: the AI desk for bonds, FX and high yield. Here "
              "the Bull, the Bear and the PM are all AI agents with their own prompts and a macro "
              "mindset: they name the regime, rising rates, falling rates, stagflation, recession or "
              "goldilocks, argue both sides with quotes from the Fed's statement and minutes, and "
              "the PM decides. In both, the Risk Manager stays a rule that caps size, and every "
              "decision is written to an audit trail.")
block(s, 0.35, 1.12, 9.3, 0.35, [(None, ["Equities (HPC): one AI agent, rule-based desk"])],
      size=11, color=PURPLE)
y1 = 1.55
node(s, 0.35, y1, 1.2, 0.6, "AI agent\nreads 10-K/10-Q", fill=ORANGE)
node(s, 1.85, y1, 1.2, 0.6, "Bull + Bear\n(rules)")
node(s, 3.35, y1, 1.05, 0.6, "PM (rule)\ntilts stock")
node(s, 4.7, y1, 1.15, 0.6, "Risk Mgr\n(rule)")
node(s, 6.15, y1, 1.0, 0.6, "Auditor\n(rule)")
node(s, 7.45, y1, 1.0, 0.6, "Book", fill=TEAL)
for x in (1.55, 3.05, 4.4, 5.85, 7.15):
    arrow(s, x, y1 + 0.3, x + 0.3, y1 + 0.3)
block(s, 8.55, y1 - 0.05, 1.15, 0.7, [(None, ["1 AI agent"])], size=10, color=ORANGE)
block(s, 0.35, 2.4, 9.3, 0.35, [(None, ["Bonds, FX, HY (OpenRouter): the AI desk"])],
      size=11, color=PURPLE)
y2 = 3.25
node(s, 0.35, y2, 1.2, 0.6, "Fed statement\n+ minutes + rule", fill=LIGHT, fg=PURPLE)
node(s, 1.85, y2 - 0.42, 1.2, 0.55, "Bull (AI)", fill=ORANGE)
node(s, 1.85, y2 + 0.47, 1.2, 0.55, "Bear (AI)", fill=ORANGE)
node(s, 3.35, y2, 1.05, 0.6, "PM (AI)\ndecides", fill=ORANGE)
node(s, 4.7, y2, 1.15, 0.6, "Risk Mgr\n(rule)")
node(s, 6.15, y2, 1.0, 0.6, "Auditor\n(rule)")
node(s, 7.45, y2, 1.0, 0.6, "Book", fill=TEAL)
arrow(s, 1.55, y2 + 0.2, 1.85, y2 - 0.15)
arrow(s, 1.55, y2 + 0.4, 1.85, y2 + 0.75)
arrow(s, 3.05, y2 - 0.15, 3.35, y2 + 0.2)
arrow(s, 3.05, y2 + 0.75, 3.35, y2 + 0.4)
for x in (4.4, 5.85, 7.15):
    arrow(s, x, y2 + 0.3, x + 0.3, y2 + 0.3)
block(s, 8.55, y2 - 0.05, 1.15, 0.7, [(None, ["3 AI agents"])], size=10, color=ORANGE)
block(s, 0.35, 4.35, 9.3, 0.6, [(None, [
    "Same LangGraph, same Risk Manager and audit trail. Macro mindset: name the regime (rising "
    "rates, falling rates, stagflation, recession, goldilocks), then argue."])], size=10)

# 12d. AI desk: performance ------------------------------------------------------------------
s = new_slide("P A R T   0 4", "Result 3: How the AI Desk Performed", "Annual return after costs",
              "Here is every version side by side for the years that count, 2024 and 2026. Hold is "
              "simply owning the asset, Rules is our momentum and carry book, and the AI desk is "
              "the three AI agents. In 2026 the AI desk gives the "
              "best results yet for US rates, plus 0.9 percent where the rules lost, and "
              "for FX, plus 4.2 percent. In 2024 it did badly on bonds, minus 5.4 percent on US "
              "rates, and the next slide shows exactly why, from the audit trail. High yield barely "
              "changed: the agents mostly agreed with the rule. One year of wins, one year of losses: "
              "not yet a verdict, but a working AI desk we can now diagnose and improve.")
table(s, 0.4, 1.25, 6.4, [
    ["Book, year", "Hold", "Rules", "AI desk"],
    ["US rates 2024", "-3.2%", "+3.3%", "-5.4%"],
    ["US rates 2026", "-4.0%", "-0.2%", "+0.9%"],
    ["Intl bonds 2024", "-0.9%", "+0.6%", "-2.8%"],
    ["Intl bonds 2026", "-9.3%", "-0.6%", "-3.8%"],
    ["FX 2024", "-7.6%", "-3.5%", "-3.0%"],
    ["FX 2026", "-8.4%", "0.0%", "+4.2%"],
    ["HY 2024", "+4.1%", "-3.4%", "-3.3%"],
    ["HY 2026", "-3.5%", "-4.1%", "-4.2%"]],
      [1.9, 1.4, 1.4, 1.4], size=9.5, height=3.3, hl={(2, 3), (6, 3)})
block(s, 7.25, 1.2, 2.4, 3.9, [
    ("Wins", ["2026: US rates +0.9% and FX +4.2%, where the rules made nothing."]),
    ("Losses", ["2024 bonds: US rates -5.4%, intl bonds -2.8%."]),
    ("No change", ["HY: agents mostly agreed with the rule."])], size=10)
caption(s, "Llama 3.3 70B via OpenRouter; 2020-2023 not shown (inside the model's training data). reports/version_c_agents/", y=4.7)

# 12e. why the AI desk won and lost ------------------------------------------------------------
s = new_slide("P A R T   0 4", "Why the AI Desk Won and Lost", "Read from the audit trail",
              "Every agent's reasoning is in the audit trail, so we can explain each result. FX "
              "2026, the best result: the PM called rising rates in all ten months, inflation "
              "elevated, and stayed short foreign currencies, long the dollar; currencies fell in six "
              "of the ten months, plus 4.2 percent. US rates 2026: short duration from June on the "
              "same story, which caught the June and August selloffs but was hurt in the September rally, plus 0.9 percent. US rates "
              "2024: right to be short early in the year, but it stayed short from April to August "
              "while bonds rallied, then went long after the Fed's first cut just before bonds fell: "
              "late at both turns. International bonds 2026: long in the first quarter on expected "
              "rate cuts while bonds fell, and it switched regime four times. High yield: the agents "
              "mostly agreed with the rule and had the most invalid answers. The pattern: when the "
              "Fed's story and the market trend agreed, the desk won; when they diverged, it followed "
              "the Fed's words, which lag the market, and lost.")
table(s, 0.4, 1.2, 9.2, [
    ["Book, year", "AI desk vs rules", "What the agents did (audit trail)", "Why"],
    ["FX 2026", "+4.2% vs 0.0%", "Short foreign currencies all 10 months: \"inflation elevated\"",
     "Dollar call matched the trend: currencies fell 6 of 10 months"],
    ["US rates 2026", "+0.9% vs -0.2%", "Short Jun-Oct: \"inflation remains elevated\"",
     "Caught Jun and Aug selloffs (-2.0%, -3.2%); hurt in the Sept rally"],
    ["US rates 2024", "-5.4% vs +3.3%", "Short Jan-Aug, then long after the Sept cut",
     "Late at both turns: stayed short in the summer rally (~+6%)"],
    ["Intl bonds 2026", "-3.8% vs -0.6%", "Long Jan-Mar: \"expected rate cuts\"; 4 regime switches",
     "Bet on cuts while bonds fell; flip-flopped"],
    ["HY 2024, 2026", "about the same", "Mostly agreed with the rule",
     "Little independent view; Bull invalid 41 of 309 weeks"]],
      [1.3, 1.4, 3.4, 3.1], size=8.5, height=2.85, hl={(1, 1), (2, 1)})
block(s, 0.4, 4.2, 9.2, 0.8, [("Pattern", [
    "When the Fed's story and the market trend agreed, the desk won; when they diverged, it "
    "followed the Fed's words, which lag the market, and lost. Bull and Bear rarely disagreed "
    "(both 8/10)."])], size=10)
# 12f. what could improve -------------------------------------------------------------------------
s = new_slide("P A R T   0 5", "What Could Improve", "Both books",
              "What would make this better. For the AI desk: give the agents market data, not just "
              "Fed words: what the market is pricing for the Fed, the 2-year yield, inflation and "
              "jobs data, so they stop being late. Require the PM to respect the price trend unless "
              "the evidence is strong. Make Bull and Bear actually debate: each answers the other's "
              "case before the PM decides, and score them against each other. Put the better bond "
              "rules in as evidence. Turn the Auditor into an AI agent that checks each claim. Fix the "
              "invalid answers with retries and a stricter format. Run all six models on Torch, and "
              "hide the dates to separate logic from memory. For equities: finish the full runs and "
              "all six models, add earnings-call transcripts and 8-Ks as text, weight the LLM features "
              "by how predictive they were in 2017 to 2019 instead of equally, use a survivorship-free "
              "universe, and make the Auditor an active check on the LLM's evidence.")
for cx in (0.3, 5.05):
    card = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(cx), Inches(1.15), Inches(4.65),
                              Inches(2.55))
    card.adjustments[0] = 0.06
    card.fill.solid(); card.fill.fore_color.rgb = LIGHT; card.line.fill.background()
    card.shadow.inherit = False
block(s, 0.4, 1.2, 4.5, 3.9, [
    ("AI desk: bonds, FX, HY", [
        "Market data, not just Fed words: Fed pricing, 2-year yield, CPI, payrolls.",
        "PM respects the price trend unless evidence is strong.",
        "A real debate: Bull and Bear rebut each other before the PM.",
        "Better bond rules (trend, Fed cycle) as evidence.",
        "AI Auditor checks each claim; retries cut invalid answers.",
        "Six models on Torch; hide dates to test logic vs memory."])], size=10)
block(s, 5.15, 1.2, 4.45, 3.9, [
    ("Equities: the one-agent system", [
        "Finish the full runs; all six models; verdict from the primaries.",
        "More text: earnings-call transcripts and 8-Ks.",
        "Weight each LLM feature by its 2017-19 predictive power, not equally.",
        "Survivorship-free universe (point-in-time S&P 500).",
        "Active Auditor that checks the LLM's quoted evidence."])], size=10)

# 13. the answer -------------------------------------------------------------------------------
s = new_slide("A N S W E R", "Can an LLM Evaluate Risk?", "Yes, if the environment is robust",
              "So, the answer. H1, information: every LLM feature points the way we predicted, signed "
              "IC between 0.035 and 0.115 against a negative non-LLM control, but with ten "
              "post-cutoff months none is significant: directionally supported, not established. H2, "
              "integration: adding LLM evidence to the stock book was worse in 2024 and better in "
              "2026, with lower turnover: mixed. H3, autonomy: the AI desk had the best 2026 results "
              "in US rates and FX, but lost on bonds in 2024 because it followed the Fed's words, "
              "which lag the market, and its Bull and Bear rarely disagreed: mixed, with an "
              "identified failure mode. And the environment itself proved necessary: memory, format "
              "errors and infrastructure each would have biased the result without it. The honest "
              "conclusion: yes, an LLM can evaluate risk, but only a robust environment makes that "
              "evaluation usable and measurable; with ten post-cutoff months it is not yet "
              "statistically significant, and we know exactly what to fix.")
table(s, 0.4, 1.25, 9.2, [
    ["", "Evidence (post-cutoff)", "Verdict"],
    ["H1 Information", "All 5 features signed IC +0.035 to +0.115; t 0.4-1.6; 10 months; control -0.084",
     "Directional, not significant"],
    ["H2 Integration", "Stock book with LLM: 2024 14.5% vs 15.9%; 2026 8.3% vs 6.3%; less turnover",
     "Mixed"],
    ["H3 Autonomy", "AI desk 2026: US rates +0.9% vs -0.2%, FX +4.2% vs 0.0%; 2024 bonds -5.4% vs +3.3%",
     "Mixed; failure mode found"],
    ["Environment", "Memory, format errors and infrastructure would each have biased results",
     "Necessary"]], [1.6, 5.6, 2.0], size=9, height=2.3, hl={(4, 2)})
block(s, 0.4, 3.75, 9.2, 1.2, [
    ("Bottom line: the LLM can evaluate risk; the environment decides whether it pays", [
        "Its evaluations were directionally right and explainable; every failure traced to the "
        "environment (lagging inputs, no real debate, format, infrastructure), not to its reading. "
        "Not yet statistically significant (10 post-cutoff months): a robust environment makes it "
        "measurable."])], size=10.5)

# 14. next steps -------------------------------------------------------------------------------
s = new_slide("N E X T", "Next Steps", "From preliminary to final",
              "Next: finish the six full runs on Torch and score them under the frozen rules, then rerun the equity version C on the full runs; the "
              "verdict comes from the two primary models, Llama 3.1 70B and Qwen. Run version C on "
              "Torch with all six models, and hide dates and names in its prompts to separate the "
              "model's logic from its memory. Pre-register a trend or duration rule for bonds, "
              "tested only on 2026. And the last step, once everything else is final, is the one "
              "look at the sealed year, 2025. Thank you.")
steps = [("Finish the runs", "Six models on Torch; score the full runs; verdict from the two primaries"),
         ("AI desk on Torch", "Six models; market data; Bull/Bear debate; hide dates to test logic vs memory"),
         ("Better base rules", "Pre-register a trend or duration rule for bonds; test on 2026 only"),
         ("The final look", "Open the sealed year 2025, once, when everything is frozen")]
for k, (h, b) in enumerate(steps):
    cx = 0.45 + k * 2.33
    node(s, cx, 1.4, 2.15, 0.65, h, size=11)
    block(s, cx - 0.05, 2.2, 2.2, 2.0, [(None, [b])], size=10.5)
    if k < 3:
        arrow(s, cx + 2.15, 1.72, cx + 2.33, 1.72, color=LAV)

prs.save("Agentic_AI_Semester_Story.pptx")
print("saved", len(prs.slides), "slides")
