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
set_title_slide("From an Earnings Agent to an Agentic Portfolio: One Semester",
                "Nile Ellis | Agentic AI for Risk Management VIP", "Final, Dec 10th, 2026")
title_slide.notes_slide.notes_text_frame.text = (
    "This is the story of the semester: where the project started, why it changed direction, "
    "what we built, what went wrong, what went well, and the results we have today. The short "
    "version: we started with one AI analyst reading earnings reports, and ended with a "
    "disciplined, multi-asset portfolio system where language models are one carefully "
    "controlled part, run on NYU's supercomputer.")

# 2. timeline --------------------------------------------------------------------------------
s = new_slide("O V E R V I E W", "The Journey", "Four phases, one question",
              "Four phases. First, one AI agent, Claude, acting as an equity analyst on earnings "
              "releases, and the question of memory versus reasoning. Second, tests and pivots: "
              "contamination tests, an 8-K prediction idea, an options idea. Third, the turn "
              "to risk management: the LLM as one controlled part of a systematic portfolio, "
              "built as a LangGraph agent graph across six asset classes. Fourth, running six "
              "open-weight models on NYU's Torch supercomputer, which is where we are today.")
phases = [("Sep to Nov 12", "One earnings agent", "Claude as an equity analyst; is its edge memory or reasoning?"),
          ("Nov 12 to Dec 1", "Tests and pivots", "Five contamination tests; 8-K prediction; event-vol straddles"),
          ("Dec 6 to Dec 8", "An agentic portfolio", "LLM as a risk overlay; LangGraph; six asset sleeves; rules in a register"),
          ("Dec 8 to today", "Six models on Torch", "Open-weight models with known cutoffs on NYU's HPC; first results")]
y0, x0, step = 2.35, 0.55, 2.3
line = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x0 + 0.25), Inches(y0 + 0.23),
                          Inches(step * 3), Inches(0.04))
line.fill.solid(); line.fill.fore_color.rgb = LAV; line.line.fill.background()
for k, (when, head, body) in enumerate(phases):
    x = x0 + k * step
    node(s, x, y0, 0.5, 0.5, str(k + 1), shape=MSO_SHAPE.OVAL, size=14)
    block(s, x - 0.1, 1.85, 2.2, 0.4, [(None, [when])], size=10, color=LAV)
    block(s, x - 0.1, 2.95, 2.15, 1.8, [(head, [body])], size=10.5)

# 3. where we started -------------------------------------------------------------------------
s = new_slide("P A R T   0 1", "Where We Started", "One agent reading earnings",
              "We began with a single agent: Claude Sonnet 4.6, told only 'you are an equity "
              "analyst'. It read an earnings release and the consensus, could call a few "
              "point-in-time tools, and returned a score for the stock's move. In 2024 it "
              "called the direction right 66 percent of the time over 47 events, and it read past "
              "headlines, like Cisco's guidance cut. But Claude's training text runs to August "
              "2025, so it may simply remember what happened. That question, memory or "
              "reasoning, shaped everything that followed: we moved to open-weight models with "
              "published cutoffs, and we only count results after each model's cutoff.")
stat(s, 0.45, 1.35, 2.0, 1.15, "66%", "direction right, 47 events in 2024")
stat(s, 0.45, 2.7, 2.0, 1.15, "~1", "tool call per event, 0 requests for future data")
block(s, 2.8, 1.2, 6.6, 3.8, [
    ("The agent", ["Claude Sonnet 4.6 as an equity analyst: reads the release and consensus, "
                   "may call point-in-time tools, answers in JSON (score, confidence, reason)."]),
    ("What it did well", ["Read past headlines: Cisco beat on EPS but cut guidance by ~$2.5B; it "
                          "called the stock down, and it opened 4.2% below the market."]),
    ("The problem", ["Its training text runs to Aug 2025, so a backtest can score memory, not "
                     "skill. It even cited a consensus we never gave it."]),
    ("What we kept", ["Only results after a model's training cutoff count. Open-weight models "
                      "with published cutoffs. Everything decided before scoring."])])

# 4. the pivot ---------------------------------------------------------------------------------
s = new_slide("P A R T   0 2", "The Pivot", "From stock picker to risk manager",
              "In early December the first overlay, where the LLM could cut positions in a "
              "portfolio, was scored, and it failed: lower Sharpe than the plain strategy in both "
              "2024 and 2026, for both models, and no better than random. So we changed the "
              "role. The LLM no longer picks stocks or sets sizes. It answers one fixed question "
              "with a fixed answer, quoting its evidence, and a table we approve decides what the "
              "portfolio does with that answer. The rules do the trading; the LLM adds evidence.")
table(s, 0.45, 1.4, 4.4, [
    ["Overlay v1 (Dec 7)", "2024 Sharpe", "2026 Sharpe"],
    ["Base strategy (V1)", "1.80", "0.46"],
    ["+ Llama overlay", "1.72", "0.30"],
    ["+ Qwen overlay", "1.70", "0.41"]], [1.8, 1, 1], height=1.4)
caption_tb = block(s, 0.45, 2.95, 4.4, 1.0, [(None, ["Both LLM overlays lowered the Sharpe ratio; "
                                                     "a placebo with random timing did as well."])],
                   size=9.5, color=GREY)
block(s, 5.2, 1.25, 4.3, 3.7, [
    ("Before", ["The LLM made the call: direction, size, timing."]),
    ("After", ["One fixed question per call, a fixed answer set, every answer quotes the input.",
               "A table we approve maps the answer to an action.",
               "The LLM never sets size, weight, timing or direction."]),
    ("Why", ["Testable, repeatable, auditable: if the LLM adds nothing, we can see it."])])

# 5. LangGraph ---------------------------------------------------------------------------------
s = new_slide("P A R T   0 2", "What LangGraph Is", "The agent as a graph of steps",
              "LangGraph is an open-source library for building AI agents as graphs. Each box "
              "is a node: a plain function, either a rule or one LLM call. The arrows are the "
              "order they run in, and a shared state, like a case file, is passed from node to "
              "node. For each event or week, the graph runs once: a gate decides whether to look "
              "at all; a Bull and a Bear agent each build evidence; the portfolio manager nets "
              "them into a position; the Risk Manager can only shrink it; the Auditor checks the "
              "LLM's evidence; and the book records the trade. The LLM text node feeds evidence "
              "in before the cases are built. Because the graph is code, it is deterministic and "
              "testable: our regression test reproduces the earlier pipeline record by record.")
# diagram
node(s, 0.35, 2.55, 1.05, 0.6, "Event / week", fill=LIGHT, fg=PURPLE)
node(s, 1.65, 2.55, 0.85, 0.6, "Gate", fill=LAV)
node(s, 1.6, 1.35, 1.0, 0.65, "LLM node\nreads text", fill=ORANGE)
node(s, 2.85, 1.85, 0.9, 0.55, "Bull")
node(s, 2.85, 3.3, 0.9, 0.55, "Bear")
node(s, 4.05, 2.55, 0.95, 0.6, "PM\nnets the case")
node(s, 5.25, 2.55, 1.0, 0.6, "Risk Mgr\nonly shrinks")
node(s, 6.5, 2.55, 0.9, 0.6, "Auditor")
node(s, 7.65, 2.55, 0.95, 0.6, "Book\nposition", fill=TEAL)
arrow(s, 1.4, 2.85, 1.65, 2.85)
arrow(s, 2.5, 2.75, 2.85, 2.15)
arrow(s, 2.5, 2.95, 2.85, 3.55)
arrow(s, 2.6, 1.7, 2.85, 1.95)
arrow(s, 3.75, 2.15, 4.05, 2.75)
arrow(s, 3.75, 3.55, 4.05, 2.95)
arrow(s, 5.0, 2.85, 5.25, 2.85)
arrow(s, 6.25, 2.85, 6.5, 2.85)
arrow(s, 7.4, 2.85, 7.65, 2.85)
block(s, 0.35, 4.1, 9.3, 1.0, [(None, [
    "Node = one function (a rule or one LLM call). Edge = the order. State = the case file passed "
    "along. Same graph for every sleeve; the LLM node is switched on only in version C."])],
      size=10.5)

# 6. temperature and discipline -----------------------------------------------------------------
s = new_slide("P A R T   0 2", "Temperature and the Rules", "Keeping the LLM honest",
              "Temperature controls randomness. A language model writes one token at a time, "
              "choosing from a list of likely next words. At a high temperature it samples, so the "
              "same question can get different answers. At temperature zero it always takes the "
              "most likely token, so the same filing gets the same answer, and with a fixed seed "
              "we can rerun and compare models fairly. Around that sit the rules: every setting "
              "lives in a decision register that only I approve; 2025 is sealed as a hold-out "
              "year; results count only after each model's training cutoff; everything is hashed "
              "and frozen before the first score; and every answer must quote its evidence.")
stat(s, 0.45, 1.35, 2.1, 1.3, "T = 0", "always the most likely token: same input, same answer")
stat(s, 0.45, 2.85, 2.1, 1.3, "seed 1234", "fixed, so runs can be repeated and compared")
block(s, 2.9, 1.2, 3.25, 3.8, [
    ("Decision register", ["Every setting in one file; code reads only approved values; "
                           "pending values stop the run."]),
    ("Sealed 2025", ["Never read or scored: the final hold-out year."]),
    ("Cutoff-aware", ["A model's results count only for years after its training cutoff."])])
block(s, 6.35, 1.2, 3.2, 3.8, [
    ("Freeze before scoring", ["210 files hashed (code, data, rules) before the first score; "
                               "scoring refuses if anything changed."]),
    ("Quoted evidence", ["Every answer must quote the input; invented quotes are invalid."]),
    ("Strict vs loose", ["We report both, so format errors cannot hide."])])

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
    ("Bonds, HY, FX", ["Rules lost less than holding in the 2020-24 rate rise (US rates +1.5% vs "
                       "-2.7%), but did not make money."]),
    ("Placebo", ["No sleeve beats 1,000 random timings at the 95th percentile."])], size=10)
caption(s, "Windows: test 2020-2024, final 2026; 2025 sealed. Source: reports/universe_report/bloomberg_test, reports/portfolio/enhanced_index_report.md", y=4.4)

# 8. HPC and the six models --------------------------------------------------------------------
s = new_slide("P A R T   0 4", "Six Models on NYU's Supercomputer", "Torch HPC, H200 GPUs",
              "To test whether this generalizes beyond one model, we run six open-weight models "
              "with published training cutoffs on Torch, NYU's GPU cluster, using vLLM. Each "
              "model reads the same 3,920 events: 3,051 filings within the token limit and 135 "
              "8-K events. A 55-event test job per model came first. It showed the models make "
              "mostly format mistakes, writing numbers as text, changing a hyphen in a quote, "
              "and some real ones, changing words in their evidence. We set the rules for both "
              "before scoring anything, and applied them identically to every model.")
table(s, 0.4, 1.3, 5.2, [
    ["Model", "Cutoff", "Test job: valid of 53 (loose / strict)"],
    ["Llama 3.3 70B", "Dec 2023", "41 / 25"],
    ["Llama 4 Scout", "Aug 2024", "32 / 0"],
    ["gpt-oss-120b", "Jun 2024", "31 / 14"],
    ["Qwen2.5 72B (primary)", "Sep 2024", "31 / 2"],
    ["Llama 3.1 70B (primary)", "Dec 2023", "30 / 1"],
    ["Llama 3.1 8B", "Dec 2023", "23 / 3"]], [2.0, 1.0, 2.2], size=9, height=2.45)
stat(s, 5.95, 1.3, 1.75, 1.1, "3,920", "events per model")
stat(s, 7.85, 1.3, 1.75, 1.1, "6", "open-weight models")
block(s, 5.9, 2.6, 3.7, 2.4, [
    ("Rules set before scoring", ["Quotes match on letters and digits, so typography is not "
                                  "a failure; changed words still are.",
                                  "\"0\" read as 0; one JSON object pulled from extra text.",
                                  "Strict rate reported next to every result."])], size=10)

# 9. what went wrong ---------------------------------------------------------------------------
s = new_slide("P A R T   0 4", "What Went Wrong", "And what each one taught us",
              "Honest list. The biggest: our first full run on Torch failed. NYU limits each "
              "user's home folder to 30,000 files, and two tools, uv and vLLM, quietly wrote "
              "their caches there. When it filled, five of six jobs crashed; one ran to the "
              "four-hour time limit. Worse, a crashed job still wrote a summary that looked "
              "complete, and I reported two models as done when they were not. We moved the "
              "caches to scratch storage, fixed the summary check, and resubmitted. Earlier "
              "issues: the strict quote check was rejecting curly quotes and odd hyphens, models "
              "wrote numbers as text, Qwen's context was too small for longer answers, and the "
              "cluster's login nodes rotate security keys.")
table(s, 0.4, 1.3, 9.2, [
    ["What went wrong", "Effect", "Fix"],
    ["Home folder hit NYU's 30,000-file limit (tool caches)", "5 of 6 full-run jobs crashed",
     "All caches moved to scratch; job files fixed"],
    ["Crashed job wrote a summary that looked complete", "Two runs wrongly reported done",
     "Scoring now checks events recorded vs planned"],
    ["4-hour job time limit", "Big models stop halfway", "Resubmit; answers resume from cache"],
    ["Quote check rejected typography (hyphens, curly quotes)", "Up to 18 of 53 answers lost",
     "Letters-and-digits match, set before scoring"],
    ["Models wrote numbers as text (\"0\")", "Up to 46 of 53 rejected",
     "Exact text forms accepted; strict rate reported"],
    ["Qwen's 32,768-token context", "No room for 2,048-token answers",
     "Qwen keeps 1,024; others 2,048"],
    ["Rules failed on bonds, FX and HY", "No profit before any LLM", "Next: pre-registered trend/duration test"]],
      [3.6, 2.6, 3.0], size=8.5, height=3.25)

# 10. what went well ---------------------------------------------------------------------------
s = new_slide("P A R T   0 4", "What Went Well", "A system we can trust",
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
         ("LLM on its own API", "Version C built and run on OpenRouter in an afternoon, HPC next")]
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

# 11. LLM result 1 -----------------------------------------------------------------------------
s = new_slide("P A R T   0 5", "Result 1: The LLM Reads Filings", "Llama 3.3 70B, preliminary",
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
s = new_slide("P A R T   0 5", "Result 2: Does the LLM Improve the Stock Book?",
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

# 12a. two ways the LLM plugged in --------------------------------------------------------------
s = new_slide("P A R T   0 5", "Two Ways the LLM Plugged In", "Inside the graph vs on top of it",
              "We used the LLM in two different ways this semester, and it matters for how to read "
              "the results. In equities, the top row, the LLM is an agent inside the LangGraph: it "
              "reads the filing and hands evidence to the Bull and Bear agents, before the PM. The PM "
              "still sets the position, and the Risk Manager and Auditor still check it, so every "
              "position goes through the full system. In bonds, FX and high yield, the bottom row, "
              "the graph produced the rule's positions as usual, and then, as a quick experiment, a "
              "separate script let the LLM override them for the whole sleeve. That final decision "
              "never passed back through the Risk Manager or the Auditor. Its menu stayed within the "
              "same position limits, but structurally it bypassed the checks. The next step is to "
              "move the bond LLM inside the graph, before the PM, like equities.")
# row 1: equities, inside the graph
block(s, 0.35, 1.15, 9.3, 0.35, [(None, ["Equities (Results 1-2): the LLM is an agent inside the LangGraph"])],
      size=11, color=PURPLE)
y1 = 1.65
node(s, 0.35, y1, 1.15, 0.6, "LLM node\nreads filing", fill=ORANGE)
node(s, 1.8, y1, 1.15, 0.6, "Bull + Bear\n+ LLM evidence")
node(s, 3.25, y1, 1.05, 0.6, "PM\nsets position")
node(s, 4.6, y1, 1.15, 0.6, "Risk Mgr\nonly shrinks")
node(s, 6.05, y1, 1.0, 0.6, "Auditor\nchecks")
node(s, 7.35, y1, 1.0, 0.6, "Book\nfinal position", fill=TEAL)
for x in (1.5, 2.95, 4.3, 5.75, 7.05):
    arrow(s, x, y1 + 0.3, x + 0.3, y1 + 0.3)
block(s, 8.45, y1 - 0.05, 1.25, 0.7, [(None, ["Every check applies"])], size=9.5, color=TEAL)
# row 2: bonds, override on top
block(s, 0.35, 2.6, 9.3, 0.35, [(None, ["Bonds, FX, HY (Result 3): the LLM overrides the graph's output, outside it"])],
      size=11, color=PURPLE)
y2 = 3.1
node(s, 0.35, y2, 1.15, 0.6, "Bull + Bear\nrules only")
node(s, 1.8, y2, 1.05, 0.6, "PM\nrule position")
node(s, 3.15, y2, 1.15, 0.6, "Risk Mgr\nonly shrinks")
node(s, 4.6, y2, 1.0, 0.6, "Auditor")
node(s, 5.9, y2, 1.0, 0.6, "Rule's\nposition", fill=LAV)
node(s, 7.2, y2, 1.15, 0.6, "LLM override\nscript", fill=ORANGE)
for x in (1.5, 2.85, 4.3, 5.6, 6.9):
    arrow(s, x, y2 + 0.3, x + 0.3, y2 + 0.3)
node(s, 8.55, y2, 1.05, 0.6, "Final\nposition", fill=TEAL)
arrow(s, 8.35, y2 + 0.3, 8.55, y2 + 0.3)
graph_box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.25), Inches(y2 - 0.12),
                               Inches(6.75), Inches(0.84))
graph_box.adjustments[0] = 0.1
graph_box.fill.background()
graph_box.line.color.rgb = PURPLE
graph_box.line.width = Pt(1.25)
graph_box.line.dash_style = 4
block(s, 0.25, y2 + 0.74, 6.75, 0.3, [(None, ["inside the LangGraph"])], size=9, color=PURPLE)
block(s, 6.95, y2 + 0.74, 2.75, 0.5, [(None, ["outside: skips Risk Mgr and Auditor"])], size=9,
      color=ORANGE)
block(s, 0.35, 4.3, 9.3, 0.6, [(None, [
    "Next: move the bond LLM inside the graph as an evidence node before the PM, so every position "
    "passes the same checks."])], size=10.5)

# 12. LLM result 2 -----------------------------------------------------------------------------
s = new_slide("P A R T   0 5", "Result 3: The LLM Runs Bonds, FX, HY",
              "Version C",
              "Version C asks: given the right environment, can the LLM manage the sleeves the "
              "rules could not? Each month, weekly for HY, Llama 3.3 70B reads the latest Fed "
              "statement, the rule's proposed positions and their evidence, and two years of "
              "history, then may override the rule: long, half, flat or short, with quoted "
              "evidence. It behaves like a cautious manager: short or flat duration most months, "
              "out of HY more than half the weeks. But in the years that count, 2024 and 2026, it "
              "does not beat the rules: about equal in 2024, better only in international bonds "
              "in 2026. Years before 2024 are shown but marked contaminated, because the model "
              "has read how 2022 ended. We then gave it a specialist portfolio-manager prompt, a rates PM, an FX PM and a credit PM, as a second trial, reported next to the first. It became far more active: it won big in FX in 2024, plus 6.4 versus minus 3.5 percent, but did worse on bonds. So the prompt matters a lot to behaviour, but it was not the fix for bonds; the base rules are.")
table(s, 0.4, 1.3, 6.0, [
    ["Sleeve", "Year", "Hold", "Rules", "LLM v1", "LLM, PM prompt"],
    ["US rates", "2024", "-3.2%", "+3.3%", "+3.2%", "-1.6%"],
    ["", "2026", "-4.0%", "-0.2%", "-1.0%", "-2.2%"],
    ["Intl bonds", "2024", "-0.9%", "+0.6%", "+0.5%", "-1.7%"],
    ["", "2026", "-9.3%", "-0.6%", "+0.6%", "-0.7%"],
    ["FX", "2024", "-7.6%", "-3.5%", "-3.4%", "+6.4%"],
    ["", "2026", "-8.4%", "0.0%", "-0.5%", "-1.2%"],
    ["HY", "2024", "+4.1%", "-3.4%", "-3.4%", "-3.4%"],
    ["", "2026", "-3.5%", "-4.1%", "-4.1%", "-3.3%"]], [1.3, 0.7, 0.9, 0.9, 0.9, 1.3], size=9,
      height=3.05, hl={(4, 4), (5, 5)})
block(s, 6.7, 1.2, 2.9, 3.9, [
    ("How it behaved", ["Short or flat on US rates 36 of 69 months, intl bonds 45 of 66; out of "
                        "HY 177 of 309 weeks."]),
    ("Did it help?", ["v1: matches the rules in 2024, mixed in 2026. A specialist PM prompt (v2) acts far more, wins FX 2024 (+6.4%) but loses on bonds."]),
    ("Why only 2024 and 2026", ["Before 2024 the model has read the outcome (2022's bond crash)."])],
      size=10)
caption(s, "Annual return after costs. Llama 3.3 70B via OpenRouter; Fed statements point in time; invalid answers (2-9%) keep the rule.", y=4.45)

# 12b. bonds: why they lost and what the LLM changed ------------------------------------------
s = new_slide("P A R T   0 5", "Why Bonds Lost", "And what the LLM changed",
              "Why weren't the bond sleeves profitable? From 2020 to 2023 the 10-year Treasury yield "
              "went from about half a percent to about five percent, the worst bond market in "
              "decades, so simply holding bonds lost money: US rates about minus 2.7 percent a "
              "year. Our rule blends two signals. Carry, the extra yield for holding longer bonds, "
              "said stay long in 2020 and 2021 because the curve was steep. Momentum, a 12-month "
              "trend, turned negative only after prices had already fallen. So the rule was late "
              "to go short, then the curve inverted and the two signals fought each other. It lost "
              "less than holding, but it did not make money, and it gave back gains in 2026. "
              "What did the LLM change? Reading the Fed statements, it cut duration far more often: "
              "short or flat in 36 of 69 months on US rates and 45 of 66 on international bonds. "
              "In 2024 that made no difference; in 2026 it helped international bonds, plus 0.6 "
              "versus minus 0.6 percent, and hurt US rates, minus 1.0 versus minus 0.2 percent. "
              "Being defensive is not the same as being right on timing, and that is the honest "
              "result so far.")
block(s, 0.4, 1.2, 4.4, 3.9, [
    ("Why the rules lost", ["10-year yield ~0.5% (2020) to ~5% (2023); holding US bonds lost ~2.7% a year over 2020-24.",
                            "Carry said stay long (steep curve, 2020-21).",
                            "12-month momentum turned short only after prices fell.",
                            "Then the curve inverted: carry and momentum fought each other.",
                            "Result: lost less than holding, but no profit; gave back in 2026."])],
      size=10)
table(s, 5.05, 1.3, 4.55, [
    ["Annual return", "Hold", "Rules", "LLM v1"],
    ["US rates 2024", "-3.2%", "+3.3%", "+3.2%"],
    ["US rates 2026", "-4.0%", "-0.2%", "-1.0%"],
    ["Intl bonds 2024", "-0.9%", "+0.6%", "+0.5%"],
    ["Intl bonds 2026", "-9.3%", "-0.6%", "+0.6%"]], [1.6, 0.95, 0.95, 0.95], size=9,
      height=1.75, hl={(4, 3)})
block(s, 5.05, 3.2, 4.55, 1.9, [
    ("What the LLM changed", ["Read the Fed statements and cut duration far more: short or flat "
                              "36 of 69 months (US rates), 45 of 66 (intl bonds).",
                              "Helped intl bonds in 2026, hurt US rates in 2026, no change in 2024.",
                              "A rates-PM prompt (trial 2) cut duration even more and did worse "
                              "(US rates 2024 -1.6%): the fix is better base rules."])], size=10)

# 12c. AI desk: what we did ------------------------------------------------------------------
s = new_slide("P A R T   0 5", "Result 4: An AI Desk",
              "Bull, Bear and PM as AI agents",
              "This is the multi-agent system the research set out to build. For bonds, FX and high "
              "yield, the Bull, the Bear and the Portfolio Manager are now AI agents, Llama 3.3 70B, "
              "each with its own prompt, running inside the same LangGraph. Each month, weekly for "
              "high yield, they read more text than before: the latest Fed statement and the latest "
              "Fed minutes, plus the rule's momentum and carry evidence and two years of returns. "
              "They think like macro managers: first name the regime, rising rates, falling rates, "
              "stagflation, recession or goldilocks, then argue. The Bull makes the strongest case "
              "for owning the asset, the Bear the strongest case against, each with a 0 to 10 "
              "conviction score and quotes from the text. The PM reads both and picks the position. "
              "The Risk Manager is still a rule and caps the size. Every pass, 513 of them, is "
              "written to an audit trail. Equities stay the one-agent system.")
y = 1.9
node(s, 0.3, y, 1.35, 0.75, "Fed statement\n+ minutes + rule", fill=LIGHT, fg=PURPLE)
node(s, 1.95, y - 0.55, 1.2, 0.65, "Bull (AI)\ncase for owning", fill=ORANGE)
node(s, 1.95, y + 0.65, 1.2, 0.65, "Bear (AI)\ncase against", fill=ORANGE)
node(s, 3.45, y, 1.25, 0.75, "PM (AI)\npicks position", fill=ORANGE)
node(s, 5.0, y, 1.2, 0.75, "Risk Mgr\n(rule) caps size")
node(s, 6.5, y, 1.05, 0.75, "Auditor\n(rule)")
node(s, 7.85, y, 1.15, 0.75, "Book\nposition", fill=TEAL)
arrow(s, 1.65, y + 0.25, 1.95, y - 0.2)
arrow(s, 1.65, y + 0.5, 1.95, y + 0.95)
arrow(s, 3.15, y - 0.2, 3.45, y + 0.25)
arrow(s, 3.15, y + 0.95, 3.45, y + 0.5)
arrow(s, 4.7, y + 0.37, 5.0, y + 0.37)
arrow(s, 6.2, y + 0.37, 6.5, y + 0.37)
arrow(s, 7.55, y + 0.37, 7.85, y + 0.37)
block(s, 0.3, 3.3, 4.5, 1.8, [
    ("Macro mindset in every prompt", ["Name the regime first: rising rates, falling rates, "
                                       "stagflation, recession, goldilocks; then argue.",
                                       "Bull and Bear: conviction 0-10 + quotes. PM: one stance "
                                       "from the fixed menu + reason."])], size=10)
block(s, 5.0, 3.3, 4.6, 1.8, [
    ("Inside the LangGraph, with an audit trail", ["513 graph passes (US rates, intl bonds, FX "
                                                   "monthly; HY weekly).",
                                                   "Each pass logs every agent's answer, the "
                                                   "graph path and the final size."])], size=10)

# 12d. AI desk: performance ------------------------------------------------------------------
s = new_slide("P A R T   0 5", "Result 4: How the AI Desk Performed", "Annual return after costs",
              "Here is every version side by side for the years that count, 2024 and 2026. Hold is "
              "simply owning the asset, Rules is our momentum and carry book, then the single-LLM "
              "override, the specialist PM prompt, and now the AI desk. In 2026 the AI desk gives the "
              "best results yet for US rates, plus 0.9 percent where every other version lost, and "
              "for FX, plus 4.2 percent. In 2024 it did badly on bonds, minus 5.4 percent on US "
              "rates, and the next slide shows exactly why, from the audit trail. High yield barely "
              "changed: the agents mostly agreed with the rule. One year of wins, one year of losses: "
              "not yet a verdict, but a working AI desk we can now diagnose and improve.")
table(s, 0.4, 1.25, 6.6, [
    ["Book, year", "Hold", "Rules", "LLM override", "PM prompt", "AI desk"],
    ["US rates 2024", "-3.2%", "+3.3%", "+3.2%", "-1.6%", "-5.4%"],
    ["US rates 2026", "-4.0%", "-0.2%", "-1.0%", "-2.2%", "+0.9%"],
    ["Intl bonds 2024", "-0.9%", "+0.6%", "+0.5%", "-1.7%", "-2.8%"],
    ["Intl bonds 2026", "-9.3%", "-0.6%", "+0.6%", "-0.7%", "-3.8%"],
    ["FX 2024", "-7.6%", "-3.5%", "-3.4%", "+6.4%", "-3.0%"],
    ["FX 2026", "-8.4%", "0.0%", "-0.5%", "-1.2%", "+4.2%"],
    ["HY 2024", "+4.1%", "-3.4%", "-3.4%", "-3.4%", "-3.3%"],
    ["HY 2026", "-3.5%", "-4.1%", "-4.1%", "-3.3%", "-4.2%"]],
      [1.5, 0.85, 0.85, 1.15, 1.05, 1.0], size=9, height=3.3, hl={(2, 5), (6, 5)})
block(s, 7.25, 1.2, 2.4, 3.9, [
    ("Wins", ["2026: best US rates (+0.9%) and FX (+4.2%) of any version."]),
    ("Losses", ["2024 bonds: US rates -5.4%, intl bonds -2.8%."]),
    ("No change", ["HY: agents mostly agreed with the rule."])], size=10)
caption(s, "Llama 3.3 70B via OpenRouter; 2020-2023 not shown (inside the model's training data). reports/version_c_agents/", y=4.7)

# 12e. why it went wrong ------------------------------------------------------------------------
s = new_slide("P A R T   0 5", "Why the AI Desk Lost on Bonds in 2024", "Read from the audit trail",
              "Because every agent's reasoning is in the audit trail, we can see exactly what went "
              "wrong. From January to March 2024 the PM called the regime rising rates and went half "
              "short duration, citing the Fed's hawkish stance, and that was right: bonds fell. But "
              "it stayed short from April to August while bonds rallied about six percent as markets "
              "priced in cuts. Then, after the Fed's first cut in September, it switched to long, "
              "Fed cutting rates, just before bonds fell 3.5 and 2.9 percent. It read the Fed "
              "correctly but was late at both turns, because the Fed's words lag the market. "
              "Second, the Bull and the Bear both gave 8 out of 10 almost every month, so they gave "
              "the PM no real signal; it simply followed the Fed's tone. Third, the high-yield agents "
              "had the most invalid answers. In 2026 the same habit, reading the Fed's inflation "
              "worries as a reason to favour the dollar, paid off in FX.")
table(s, 0.4, 1.25, 5.6, [
    ["US rates 2024", "PM call", "PM's reason (own words)", "Bonds did"],
    ["Jan-Mar", "half short", "\"Fed maintains hawkish stance\"", "fell: right"],
    ["Apr-Aug", "short", "\"Fed maintains hawkish stance\"", "rallied ~+6%: wrong"],
    ["Sep-Nov", "long", "\"Fed cuts rates, inflation easing\"", "fell -3.5%, -2.9%: wrong"]],
      [1.0, 0.9, 2.2, 1.5], size=9, height=1.7, hl={(2, 3), (3, 3)})
block(s, 0.4, 3.1, 5.6, 1.9, [(None, [
    "It read the Fed correctly, but stayed short through the summer rally, then went long after "
    "the first cut, just before bonds fell: late at both turns."])], size=10.5)
block(s, 6.1, 1.2, 3.5, 3.9, [
    ("1. Following the Fed's words", ["Statements lag the market; the PM read them as the "
                                      "signal."]),
    ("2. Bull and Bear didn't disagree", ["Both scored 8/10 most months: no information for "
                                          "the PM."]),
    ("3. Invalid answers in HY", ["Bull invalid in 41 of 309 weeks: those weeks fell back on "
                                  "the rule."])], size=10)

# 12f. what could improve -------------------------------------------------------------------------
s = new_slide("P A R T   0 6", "What Could Improve", "Both books",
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

# 13. lessons ----------------------------------------------------------------------------------
s = new_slide("P A R T   0 6", "What We Learned", "Six takeaways",
              "Six takeaways. One: memory is the central risk with LLMs in finance, so only post-cutoff results count. Two: the LLM is most useful as a controlled part of a system, not as the trader, and mixed results are real results. Three: most model failures were format, not judgment, so we measure both. Four: the prompt shapes behaviour a lot; a specialist PM prompt made the LLM far more active, winning FX in 2024 but losing on bonds. Five: infrastructure matters as much as models; our biggest setback was a full folder, not a bad prediction. Six: the rules themselves need work before an LLM can add to them, especially bonds, FX and HY.")
lessons = [("Memory is the risk", "Only results after a model's cutoff count"),
           ("LLM as a part, not the trader", "Fixed question, quoted evidence, rules act; mixed results are real results"),
           ("Format errors are not judgment", "Report strict and loose validity"),
           ("The prompt shapes behaviour", "A specialist PM prompt acted far more: won FX 2024, lost on bonds"),
           ("Infrastructure matters", "A full folder cost more than any bad call"),
           ("Fix the rules first", "Bonds, FX, HY need better base rules before an LLM can add to them")]
for k, (h, b) in enumerate(lessons):
    cy = 1.2 + k * 0.63
    node(s, 0.5, cy, 0.5, 0.5, str(k + 1), shape=MSO_SHAPE.OVAL, size=13)
    block(s, 1.15, cy - 0.08, 8.4, 0.7, [(h, [b])], size=11)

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
