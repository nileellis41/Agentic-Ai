# ruff: noqa: E501
"""Build reports/agentic/Agentic_AI_Presentation*.pptx from the APM midterm deck, plus script.md.

Structure first (duplicate and reorder template slides with the pptx skill's add_slide.py), then
content: every run is edited in place so the template's fonts, sizes and colors carry over. All
numbers come from figures_data.load(); the speaker notes and script.md share one text.

    python reports/agentic/build_deck.py
"""

from __future__ import annotations

import copy
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from figures_data import load  # noqa: E402

TEMPLATE = ROOT / "docs" / "reference" / "Nile_VIP_Midterm_Presentation.pptx"
OUT = HERE / os.environ.get("DECK_OUT", "Agentic_AI_Presentation.pptx")
SCRIPT = HERE / "script.md"
FIG = HERE / "outputs" / "figures"
SKILL = Path(os.environ.get("PPTX_SKILL", ""))
NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
A = "{" + NS["a"] + "}"
# Deck slide -> template slide, in final order. Keys like "7b" are copies made by structure().
# Story (2026-11-12 revamp): Claude is the subject; every other arm is a test of it.
ORDER = [1, 6, 9, 7, "7c", 4, "7d", 5, "7e", "4b", "7f", "7g", 3, "9b"]
COPIES = ["9b", "7c", "7d", "7e", "7f", "7g", "4b"]


# ---------- structure ----------

def _copy(unpacked: Path, src: int) -> int:
    done = subprocess.run([sys.executable, str(SKILL / "scripts" / "add_slide.py"), str(unpacked),
                           f"slide{src}.xml"], check=True, capture_output=True, text=True)
    return int(re.search(r"slide(\d+)\.xml from", done.stdout).group(1))


def structure(tmp: Path) -> Path:
    unpacked = tmp / "unpacked"
    zipfile.ZipFile(TEMPLATE).extractall(unpacked)
    copies = {key: _copy(unpacked, int(key[:-1])) for key in COPIES}
    order = [copies[x] if isinstance(x, str) else x for x in ORDER]
    pres = unpacked / "ppt" / "presentation.xml"
    rels = unpacked / "ppt" / "_rels" / "presentation.xml.rels"
    rel_tree = etree.parse(str(rels))
    target_by_id = {r.get("Id"): r.get("Target") for r in rel_tree.getroot()}
    tree = etree.parse(str(pres))
    lst = tree.getroot().find("p:sldIdLst", NS)
    by_num = {}
    for sid in list(lst):
        target = target_by_id[sid.get("{" + NS["r"] + "}id")]
        by_num[int(re.search(r"slide(\d+)\.xml", target).group(1))] = sid
        lst.remove(sid)
    for num in order:
        lst.append(by_num[num])
    tree.write(str(pres), xml_declaration=True, encoding="UTF-8", standalone=True)
    subprocess.run([sys.executable, str(SKILL / "scripts" / "clean.py"), str(unpacked)], check=True)
    out = tmp / "structured.pptx"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(unpacked.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(unpacked).as_posix())
    return out


# ---------- content helpers ----------

def shape(slide, sid: int):
    return next(s for s in slide.shapes if s.shape_id == sid)


def drop(slide, *sids: int) -> None:
    for sid in sids:
        el = shape(slide, sid)._element
        el.getparent().remove(el)


def _set_runs(p_el, segments: list[tuple[str, bool | None]]) -> None:
    runs = p_el.findall(A + "r")
    protos = runs or [etree.SubElement(p_el, A + "r")]
    for r in runs:
        p_el.remove(r)
    for br in p_el.findall(A + "br"):
        p_el.remove(br)
    end = p_el.find(A + "endParaRPr")
    for i, (text, bold) in enumerate(segments):
        r = copy.deepcopy(protos[min(i, len(protos) - 1)])
        t = r.find(A + "t")
        if t is None:
            t = etree.SubElement(r, A + "t")
        t.text = text
        rpr = r.find(A + "rPr")
        if bold is not None:
            if rpr is None:
                rpr = etree.Element(A + "rPr")
                r.insert(0, rpr)
            rpr.set("b", "1" if bold else "0")
        if end is not None:
            end.addprevious(r)
        else:
            p_el.append(r)


def fill(sh, items: list) -> None:
    """items: (proto_paragraph_index, text) or (proto_index, [(text, bold), ...])."""
    body = sh.text_frame._txBody
    paras = body.findall(A + "p")
    protos = [copy.deepcopy(p) for p in paras]
    for p in paras:
        body.remove(p)
    for idx, content in items:
        p = copy.deepcopy(protos[idx])
        segs = [(content, None)] if isinstance(content, str) else content
        _set_runs(p, segs)
        body.append(p)


def no_autonumber(sh) -> None:
    for p in sh.text_frame._txBody.findall(A + "p"):
        ppr = p.find(A + "pPr")
        if ppr is not None:
            for tag in ("buAutoNum", "buChar", "buNone"):
                for el in ppr.findall(A + tag):
                    ppr.remove(el)
            ppr.append(etree.Element(A + "buNone"))


def set_table(sh, header: list[str], rows: list[list[str]], widths: list[float],
              row_h: float | None = None) -> None:
    tbl = sh._element.find(".//" + A + "tbl")
    grid = tbl.find(A + "tblGrid")
    trs = tbl.findall(A + "tr")
    head_proto, body_proto = copy.deepcopy(trs[0]), copy.deepcopy(trs[1])
    for tr in trs:
        tbl.remove(tr)
    cols = grid.findall(A + "gridCol")
    for gc in cols[1:]:
        grid.remove(gc)
    for _ in widths[1:]:
        grid.append(copy.deepcopy(cols[0]))
    for gc, w in zip(grid.findall(A + "gridCol"), widths, strict=True):
        gc.set("w", str(int(Inches(w))))

    def make(proto, values):
        tr = copy.deepcopy(proto)
        tcs = tr.findall(A + "tc")
        for tc in tcs:
            tr.remove(tc)
        for i, v in enumerate(values):
            tc = copy.deepcopy(tcs[min(i, len(tcs) - 1)])
            txb = tc.find(A + "txBody")
            ps = txb.findall(A + "p")
            for extra in ps[1:]:
                txb.remove(extra)
            _set_runs(ps[0], [(v, None)])
            tr.append(tc)
        return tr

    tbl.append(make(head_proto, header))
    for row in rows:
        tbl.append(make(body_proto, row))
    if row_h is not None:
        for tr in tbl.findall(A + "tr"):
            tr.set("h", str(int(Inches(row_h))))
        sh.height = Inches(row_h * (len(rows) + 1))
    sh.width = Inches(sum(widths))


def part(slide, sid: int, label: str) -> None:
    fill(shape(slide, sid), [(0, label)])


BRACKET_RPR: list = []  # the template's lighter bracket style, captured before any edit


def title(slide, sid: int, main: str, bracket: str | None = None) -> None:
    sh = shape(slide, sid)
    sh.width = Inches(9.2)
    if not bracket:
        fill(sh, [(0, main)])
        return
    fill(sh, [(0, [(main + " ", None), ("[" + bracket + "]", None)])])
    runs = sh.text_frame._txBody.find(A + "p").findall(A + "r")
    if len(runs) == 2:
        old = runs[1].find(A + "rPr")
        if old is not None:
            runs[1].remove(old)
        runs[1].insert(0, copy.deepcopy(BRACKET_RPR[0]))


def picture(slide, pic_sid: int, path: Path) -> None:
    pic = shape(slide, pic_sid)
    x, y, w, h = pic.left, pic.top, pic.width, pic.height
    el = pic._element
    el.getparent().remove(el)
    new = slide.shapes.add_picture(str(path), x, y, width=w, height=h)
    new.name = path.stem


def notes(slide, text: str) -> None:
    tf = slide.notes_slide.notes_text_frame
    tf.clear()
    tf.paragraphs[0].text = text


def font(sh, pt: float) -> None:
    """Set one font size on every run in a text box or table."""
    for tag in ("rPr", "endParaRPr"):
        for el in sh._element.iter(A + tag):
            el.set("sz", str(int(pt * 100)))


# ---------- script (speaker notes and script.md share it) ----------
# Numbers not in figures_data are hard-coded from the reports named beside each slide below.

HEADS = [
    "Title and the question", "Why contamination matters",
    "How the agent works: temperature 0 and the point-in-time check",
    "The job and how it thinks", "Right and wrong: six calls", "Tools the agent picks",
    "One agent, five tests", "Common setup",
    "Test 1: does it beat a formula? (quant arm and audit)", "Test 2: the investigator",
    "Test 3: can it be traded? (windows and trade rules)",
    "Test 4: skill or memory? (six models)", "Test 5: live", "What would settle it",
]


def script(n: dict[str, str]) -> list[str]:
    model = n["model_model"].replace("claude-sonnet-4-6", "Claude Sonnet 4.6")
    return [
        # 1 title
        "Today's question: when a large language model reads an earnings report and predicts "
        "how the stock will move, is it reasoning, or remembering? An LLM, the kind of AI "
        "behind chat assistants, learns from a huge amount of text, and that text includes news "
        "about past stock moves. At the center of this project is one agent, Claude, acting as "
        "an equity analyst. I'll show how it works and how it thinks, then five tests that each "
        "ask it something different. The tests matter as much as the agent: each one could have "
        "said no. I'm Nile Ellis.",
        # 2 why contamination matters
        "Every model has a knowledge cutoff, the date its training text stops. For "
        f"{model}, Anthropic publishes a reliable cutoff of "
        f"{n['model_reliable_knowledge_cutoff']}. For events before that, the model may have "
        "read what happened, so when shown the report again it can 'predict' a move it already "
        "knows. That is temporal contamination: a backtest would score memory, not skill, and a "
        "Sharpe ratio built on it cannot repeat. So we test three things: does the edge survive "
        "the cutoff, can the model recall outcomes when asked, and does hiding names and dates "
        "remove the memorized part.",
        # 3 how the agent works: temperature 0 and the point-in-time check
        "Here is the whole system. In the middle is the agent, Claude Sonnet 4.6. Inside, text "
        "is cut into tokens, small pieces of words, and attention lets each token weigh every "
        "earlier one, so it can link a revenue figure to a guidance line far down the release. "
        "It learned by predicting the next token over text up to its cutoff, which is how "
        "well-covered facts, like a stock jumping after earnings, end up stored in it. "
        f"Two settings keep the test honest. First, temperature {n['model_temperature']}. The "
        "model writes one token at a time, picking from a list of likely next tokens. At a "
        "higher temperature it samples from that list, so the same question can get different "
        "answers. At zero it always takes the most likely token, so the same release gets the "
        "same score. That lets us compare masked against unmasked, or one model against "
        "another, without randomness getting in the way. It is nearly repeatable, not "
        "perfectly: tiny differences on the provider's servers can flip a close call, and there "
        "is no seed, so we can rerun events to measure stability. "
        "Second, the point-in-time check, the box on the left. Every time the agent asks a tool "
        "for data, the code compares the dates in the request with the decision time. A request "
        "that reaches past it gets nothing back and is logged as a leak attempt. In plain "
        "terms, it stops the tools from handing the model the answer. For example, one model "
        "scoring Boeing asked for returns through the day after its decision date; the guard "
        "refused it. This lives in the code, not the prompt, so the model cannot talk its way "
        "around it. What it cannot do is remove what the model already learned in training, "
        "and that is the memory question the rest of this talk tests. "
        "On the right, the answer must be valid JSON or it is rejected, with no repair. Above "
        f"it all, 2025 stays sealed and cost is capped at ${n['model_cost_cap_usd']}. JEV, "
        "TypeSafe AI's guardrail model, is not plugged in yet; our own code fills both roles.",
        # 4 the job and how it thinks (CSCO, reports/agentic_arm_2024_unmasked_runs.jsonl)
        "Here is the job, and one full run. The prompt says one thing about the role: you are "
        "an equity analyst. It gets the press release and the consensus and must predict the "
        "move against the market, as one JSON answer: a score from minus one to one, where the "
        "sign is the call; a separate confidence; the EPS and revenue it read; the guidance "
        "change; and a reason in at most 80 words. No rubric, no weights, no examples: the "
        "judgment is the model's own. Now Cisco, February 2024, straight from the log. The "
        "headline is a beat, EPS of 87 cents against 84. But the same release cuts full-year "
        "revenue guidance by about two and a half billion dollars. It checks earnings history "
        "(last quarter beat too) and three months of returns. Then: score minus 0.65, guidance "
        "lowered, 'the significant guidance cut dominates.' The stock opened 4.2 percent below "
        "the market: the right call. But notice it calls next quarter's guidance 'well below "
        "expectations', and we never gave it that consensus. That belief came from its own "
        "knowledge, which is exactly why we test for memory.",
        # 5 right and wrong (same log; returns from the event table)
        "One example can flatter, so here are six from 2024: three right, three wrong. Right: "
        "Cisco's guidance cut; Microsoft, small beats but Azure slowing, called down; Boeing, "
        "numbers pre-announced two weeks earlier, so it stayed near zero. Wrong: JPMorgan, where "
        "it saw through a 7.9 billion dollar Visa gain and still called up; Amazon, a 22 percent "
        "EPS beat, called strongly up, and the stock opened 8 percent below the market; and "
        "Chevron, where it wrote 'beat' for a 13 percent miss but still scored down, so the slip "
        "was in the words, not the call. Look at day 0: Cisco and Amazon bounced after the open. "
        "The reading shows up in the overnight gap, which matters later. Across 2024 it called "
        "the direction right 66 percent of the time.",
        # 6 tools (counts from the run logs; investigator from reports/investigator_2024.md)
        "Each turn the agent either calls a tool or answers. It has four tools: list past "
        "releases, read one, EPS and revenue history against consensus, and daily returns, all "
        "behind the point-in-time check. Over 142 events it averaged about one call, almost "
        "always earnings history and recent returns, and made zero requests for future data. "
        "The new row, company fundamentals, hands the agent the quant arm's industry measures "
        "from SEC filings. The investigator variant had it, and used it 5 times in 48 events.",
        # 7 one agent, five tests
        "The rest of the talk is five tests of this one agent. Each was set before its results, "
        "run once, and could say no. One: does it beat a formula? Two: does more digging help? "
        "Three: can it be traded? Four: is it skill or memory? Five: does it hold up live? The "
        "right column is the answer so far, and I'll take them in turn.",
        # 8 common setup
        f"The common setup. From 2015 to 2024 we have {n['pre_events']} events across "
        f"{n['n_names']} companies, all before the cutoff; Claude scored 2023 and 2024 in full, "
        f"95 events. 2025 is sealed: {n['sealed_total']} events nobody has looked at. January to "
        "October 2026 is after the cutoff: 42 scored. Then the live window. We measure the move "
        "two ways. The overnight gap, prior close to open, shows whether the model understood "
        "the news, but it happens before anyone can trade. Day 0 and day 1, from the open, are "
        "what a trade can earn. The metric is IC, the rank correlation between score and move; "
        "zero means no information.",
        # 9 test 1: quant arm and audit (reports/quant_v2.md, llm_capability_audit.md)
        "Test one: does it beat a formula? We built two benchmarks with no LLM. One is a "
        "beat-or-miss rule. The other is the quant arm: company financials from SEC filings, "
        "with measures chosen per industry, like deposit growth for banks or inventory against "
        "sales for retailers, signs fixed in advance and fit only on 2016 to 2019. Its best "
        "version reads the overnight gap at 0.27 on 287 events it never saw. Here is 2024, the "
        "same 47 events for every signal. On the gap Claude is best, 0.43, against 0.29 for "
        "beat-or-miss. Its clearest value is ranking the beats: 37 of the 47 events were double "
        "beats, which beat-or-miss can't tell apart, and inside that group Claude's IC is 0.49. "
        "It also reads the numbers right, the EPS beat or miss on 43 of 46. But from the open, "
        "day 0 and day 1, it is about zero, and on day 1 the formulas do better. 2024 is before "
        "the cutoff, so the LLM rows are upper bounds.",
        # 11 investigator (reports/investigator_2024.md)
        "Test two: does more digging help? The investigator is Claude with a stricter process: "
        "first a digest of facts and open questions, then tool calls that each name their "
        "question, then each question marked answered or not. The code sends it back if it "
        "claims an answer with no tool call behind it. The questions are good, like whether "
        "Microsoft's 29 percent Azure growth met expectations, but our tools can't answer them: "
        "100 of 215 stayed unanswered, and 42 of 48 events needed a correction. Twice the calls "
        "and a slightly worse ranking, 0.36 against 0.44, within the noise. No gain. What it "
        "wants, guidance against consensus and what management said, needs earnings-call Q&A, "
        "our next data source.",
        # 11 test 3: windows and trade rules (event_windows.md, day1_arm.md, trade_opt.md)
        "Test three: can it be traded? First, where the move happens, over 494 events. The gap "
        "is about three times a normal day's move, day 0 is 1.7 times, day 1 is 1.3, then "
        "normal, and the market explains only 8 percent of the gap: it is company news. Minute "
        "bars show 57 to 62 percent of the gap is done before the SEC filing even posts, "
        "because the newswire goes first. The gap continues only on day 1: following it earns "
        "0.25 percent a trade after costs in the test years, a t of 2.3, though weaker in the "
        "fit years. Claude's day-1 IC is 0.06. Then we tried better execution: 9 entry, exit "
        "and sizing rules, 17 variants, all fixed in advance. The 2024 winners, waiting 30 "
        "minutes and hedging with SPY, beat the baseline in only 7 and 5 of 13 periods: coin "
        "flips. Entering after hours lost in 10 of 13. The one encouraging number: in 2026, "
        "after the cutoff, the confident calls earned a Sharpe of 1.31 against 0.97 for holding "
        "the 13 names, but on 20 trades, so it is a lead, not a result.",
        # 12 test 4: skill or memory (run logs; reports/cross_model_ic.md)
        "Test four: skill or memory. We ran the same 142 events, prompt and tools through six "
        "models from six companies, with different training cutoffs. Every model reads 2023 "
        "best, from 0.19 to 0.46. In 2024 five of six fall near zero; only Claude, trained "
        "latest, holds. Was 2024 just harder? No: beat-or-miss, which remembers nothing, did "
        "better in 2024. What fits is memory: by training time 2023 earnings had a year or more "
        "of coverage, 2024 much less. Six of six showing it would happen by chance about 3 "
        "percent of the time, but each model alone is within the noise, so this is strong "
        "evidence, not proof. After its own cutoff Claude falls to 0.25 on the gap, while day 1 "
        "rises to 0.32: borderline, a lead. On the right, how they behave. Claude is the only "
        "steady tool user and the least overconfident. All of them lean up: in 2026 they said "
        "up on 84 to 98 percent of releases when only a third opened up, which is why we rank "
        "by IC, not hit rate. And the guard refused Gemini's three future-date requests. Which "
        "brings us to the real test.",
        # 16 live
        "The real test is live: real releases, after the cutoff, scored before the open. "
        "Nothing can be remembered or rerun. Claude scored 5 before the November 5 open, "
        "Expedia, Qualcomm, McKesson, AppLovin and TKO, all beats with raised guidance, so that "
        f"batch is one-sided. Then things broke. Our data plan prices only {n['n_names']} "
        f"companies, so the backtest runs on {n['n_names']} large survivors. The API credit ran "
        "out on November 5 and we missed 16 releases. From tonight, starting with Cisco, the "
        "live agent is Qwen3, about a tenth of a cent per release against five cents for "
        "Claude. It is a weaker reader, it never called a tool and said up on 41 of 44 in 2026, "
        "so its scores are kept apart. Nasdaq started blocking our scripts, so the calendar and "
        "consensus come from FMP and by hand. And the scheduled runs need my laptop on. Every "
        "failure was counted and logged, never patched.",
        # 17 what would settle it
        "What would settle it? First, keep scoring live through December 11, and settle the "
        "scores with a price source we're allowed to use: the only sample that cannot be rerun. "
        "Second, the leak checks: planted leak, shuffled labels, look-ahead trap and recall "
        "probes. Third, decide which return each hypothesis uses, gap or tradable days, before "
        "more post-cutoff results come in. Last, more post-cutoff events, models and data: the "
        "2025 holdout once everything is frozen, pinned reasoning modes, call Q&A for the "
        "investigator, then the full universe with JEV and a CNN for trade timing. So, does the "
        "edge survive the cutoff? Partly. Claude reads the news better than a formula and ranks "
        "the beats, but the read weakens after each model's cutoff, and the market prices it "
        "before we can trade. We can trust that answer because the setup is point-in-time, "
        "sealed, logged, and it fails closed.",
    ]


# ---------- slides ----------

def cards(sl, items: list[tuple[str, str]], foot: str, lift: float = 0.12) -> None:
    """Fill the three cards (172-174) and the footnote (171) of a template-7/8 slide."""
    for sid in (172, 173, 174):
        shape(sl, sid).top += Inches(lift)
    for sid, (head, body) in zip((172, 173, 174), items, strict=True):
        fill(shape(sl, sid), [(0, head), (1, body)])
    fill(shape(sl, 171), [(0, foot)])


def panel(sl, purpose: str, left: tuple[str, list[str]], right: tuple[str, list[str]]) -> None:
    """Fill the purpose line (127) and the two bullet blocks (128, 130) of a template-3/4 slide."""
    fill(shape(sl, 127), [(0, [("Purpose:", None), (" " + purpose, None)])])
    for sid, (head, lines) in ((128, left), (130, right)):
        fill(shape(sl, sid), [(0, head)] + [(1, x) for x in lines])


def build(n: dict[str, str]) -> None:
    tmp = Path(tempfile.mkdtemp())
    prs = Presentation(str(structure(tmp)))
    s = prs.slides
    talk = script(n)
    assert len(talk) == len(ORDER) == len(HEADS)
    BRACKET_RPR.append(copy.deepcopy(
        shape(s[5], 126).text_frame._txBody.find(A + "p").findall(A + "r")[1].find(A + "rPr")))
    p1, p2, p3 = "P A R T   0 1", "P A R T   0 2", "P A R T   0 3"

    # 1 title
    sl = s[0]
    fill(shape(sl, 110), [(0, "Does an LLM's Earnings Edge Survive Its Training Cutoff?")])
    fill(shape(sl, 112), [(0, "Nile Ellis | Agentic AI for Risk Management VIP")])
    fill(shape(sl, 111), [(0, "Update, Nov 12th, 2026")])

    # 2 why contamination matters (template 6)
    sl = s[1]
    part(sl, 157, p1)
    title(sl, 158, "Why Contamination Matters", "Memory or reasoning?")
    fill(shape(sl, 160), [(0, "1. What the model can know")])
    set_table(shape(sl, 159), ["Event date", "Model memory"], [
        ["Before Aug 2025", "May recall the outcome"],
        ["Aug 2025 to Jan 2026", "Partial: between published cutoffs"],
        ["After Jan 2026", "Cannot recall; must reason"],
        ["Live, Nov to Dec 2026", "Cannot recall; scored before the open"],
    ], [1.25, 2.03])
    fill(shape(sl, 161), [
        (0, "2. How memory inflates a backtest"),
        (1, "The model read news of past moves in training."),
        (1, "Shown the report again, it can predict a move it remembers."),
        (1, "Pre-cutoff hit rate and Sharpe then overstate live skill."),
    ])
    shape(sl, 161).top = Inches(1.2)
    shape(sl, 162).top = Inches(2.95)
    fill(shape(sl, 162), [
        (0, "3. What we test"),
        (1, "Does the edge survive past the cutoff? (H1, H2)"),
        (1, "Can the model recall outcomes when asked? (H3)"),
        (1, "Does masking names and dates remove the memorized part?"),
        (1, "Clean evidence: post-cutoff and live events only."),
    ])

    # 3 how the agent works: architecture + the LLM (template 9)
    sl = s[2]
    part(sl, 180, p1)
    title(sl, 181, "How the Agent Works", "Three processes around one LLM")
    pic = sl.shapes.add_picture(str(FIG / "architecture.png"), Inches(0.3), Inches(1.12),
                                width=Inches(6.4))
    pic.name = "architecture diagram"
    sh = shape(sl, 182)
    sh.left, sh.top, sh.width, sh.height = Inches(6.85), Inches(1.05), Inches(2.85), Inches(4.2)
    fill(sh, [
        (0, "Inside the LLM"),
        (1, "Tokens and attention link a revenue line to guidance far below. Trained on text "
            f"to a cutoff (reliable to {n['model_reliable_knowledge_cutoff']}), so it can "
            "remember."),
        (0, f"Temperature {n['model_temperature']}"),
        (1, "Always takes the most likely next token: same release, same score. Nearly "
            "repeatable, not perfectly."),
        (0, "Point-in-time check"),
        (1, "Tool requests dated past the decision are refused and logged: the tools can't "
            "hand it the answer. Memory from training is what we test."),
    ])
    no_autonumber(sh)
    for p_el in sh.text_frame._txBody.findall(A + "p"):
        ppr = p_el.find(A + "pPr")
        if ppr is not None:
            ppr.set("marL", "0")
            ppr.set("indent", "0")
    font(sh, 10.5)

    # 5 how it thinks: CSCO 2024-02-15 (template 7 copy). From the saved transcript.
    sl = s[3]
    part(sl, 167, p1)
    title(sl, 168, "The Job and How It Thinks", "One run: Cisco, Feb 2024")
    set_table(shape(sl, 169), ["Step", "What Claude did", "What it found"], [
        ["1  Read", "Release plus consensus", "EPS $0.87 vs $0.84, revenue $12.8B vs $12.7B: small beats"],
        ["2  Read", "Same release, outlook section", "FY24 revenue guide cut ~$2.5B at the midpoint"],
        ["3  Tool", "earnings_history, Nov 2023 to now", "Last quarter beat too: EPS $1.11 vs $1.03"],
        ["4  Tool", "return_history, 3 months to the release", "Daily returns into the print"],
        ["5  Answer", "Score -0.65, confidence 0.82, guidance \"lowered\"",
         "\"The significant guidance cut dominates\""],
    ], [1.05, 3.6, 4.6], row_h=0.33)
    cards(sl, [
        ("The job", "\"You are an equity analyst.\" One JSON answer: score -1 to 1, "
                    "confidence, EPS, revenue, guidance, a reason. No rubric."),
        ("Looks past the headline", "Beat on EPS and revenue, yet scored strongly down: the "
                                    "guidance cut outweighs the beat."),
        ("A belief we never gave it", "Calls the next-quarter guide \"well below "
                                      "expectations\": no such consensus was in its input."),
    ], "CSCO opened 4.2% below the market: right call. Steps from the saved run log; quotes "
       "are the model's own words.", lift=0.08)

    # 6 right and wrong (template 7 copy). Scores from the run log, returns from the event table.
    sl = s[4]
    part(sl, 167, p1)
    title(sl, 168, "Right and Wrong", "Six 2024 calls, three each way")
    set_table(shape(sl, 169),
              ["Event", "What the release said", "Claude's read", "Score", "Gap", "Day 0", "Call"], [
                  ["CSCO Feb 15", "Small beats, FY guide cut ~$2.5B", "Guidance cut dominates",
                   "-0.65", "-4.2%", "+1.1%", "Right"],
                  ["MSFT Jul 31", "Small beats, Azure 31% to 29%", "Short of high hopes", "-0.20",
                   "-1.9%", "-0.8%", "Right"],
                  ["BA Oct 23", "Numbers pre-announced Oct 11", "Already priced in", "+0.10",
                   "+0.4%", "-1.3%", "Right"],
                  ["JPM Jul 12", "EPS incl. $7.9B Visa gain", "Core business healthy", "+0.20",
                   "-1.9%", "+0.0%", "Wrong"],
                  ["AMZN Aug 2", "EPS +22%, revenue miss", "Strong profitability", "+0.55",
                   "-8.1%", "+1.2%", "Wrong"],
                  ["CVX Aug 2", "EPS 13% miss", "Wrote \"beat\", scored down", "-0.45", "+0.4%",
                   "-1.2%", "Wrong"],
              ], [1.25, 2.6, 2.1, 0.7, 0.8, 0.8, 1.0], row_h=0.27)
    font(shape(sl, 169), 9.5)
    cards(sl, [
        ("Right for the right reason", "Guidance, a slowing segment, a pre-announcement: it "
                                       "reads past the headline."),
        ("Wrong in readable ways", "One-off gains and big beats it over-trusted; one slip in "
                                   "words, not in the call."),
        ("The gap, not the day", "CSCO and AMZN bounced after the open. Hit rate over 47 "
                                 "events in 2024: 66%."),
    ], "Gap = prior close to open, minus SPY (not tradable). Day 0 = open to close, minus SPY.", lift=0.24)

    # 7 tools the agent picks (template 4)
    sl = s[5]
    part(sl, 125, p1)
    title(sl, 126, "Tools the Agent Picks", "It chooses, the code checks")
    panel(sl, "the agent picks its evidence; code limits what it sees.",
          ("How a turn works", ["Reply is a tool call or the final JSON",
                                f"Up to {n['model_max_tool_calls']} calls; dates checked in code",
                                "Masked runs: tools locked to one company, no dates"]),
          ("What it actually does", ["About 1 call per event: past beats, recent returns.",
                                     "Quant KPIs as a tool: 5 calls in 48 events.",
                                     "Future-data requests: 0 in 142 events."]))
    set_table(shape(sl, 129), ["Claude's calls", "2023", "2024", "2026", "Inv. 24"], [
        ["earnings_history", "33", "32", "22", "48"],
        ["return_history", "26", "24", "24", "69"],
        ["list_releases", "1", "0", "0", "2"],
        ["read_release", "1", "0", "0", "0"],
        ["company_fundamentals", "-", "-", "-", "5"],
        ["Calls per event", "1.22", "1.17", "1.05", "2.6"],
        ["Events", "50", "48", "44", "48"],
    ], [1.55, 0.52, 0.52, 0.52, 0.6], row_h=0.38)
    shape(sl, 129).left, shape(sl, 129).top = Inches(5.8), Inches(1.15)
    font(shape(sl, 129), 9)

    # 8 one agent, five tests (template 7 copy)
    sl = s[6]
    part(sl, 167, p2)
    title(sl, 168, "One Agent, Five Tests", "Each one could say no")
    set_table(shape(sl, 169), ["Test", "The question", "How we test it", "Answer so far"], [
        ["1", "Does it beat a formula?", "Quant arm and beat/miss, no LLM",
         "Reads the news better: gap IC +0.43 vs +0.29"],
        ["2", "Does more digging help?", "Investigator: lists unknowns, then looks",
         "No: twice the calls, IC +0.36 vs +0.44"],
        ["3", "Can it be traded?", "Event windows, 17 trade rules",
         "Not yet: the market prices it first"],
        ["4", "Skill or memory?", "Six models; 2023, 2024, 2026",
         "Memory fits: all six read 2023 best"],
        ["5", "Does it hold live?", "Scored before the open, Nov-Dec 2026",
         "Running: 5 by Claude, then Qwen3"],
    ], [0.6, 2.25, 3.0, 3.4], row_h=0.33)
    cards(sl, [
        ("Claude is the subject", "Every arm asks the same agent a different question."),
        ("Set before the results", "Rules fixed in config, each run once, always vs a no-LLM "
                                   "baseline."),
        ("Same guard everywhere", "Point-in-time tools, 2025 sealed, every call logged."),
    ], "Pre-cutoff numbers are upper bounds: skill and memory look the same until after the "
       "cutoff.")

    # 9 common setup (template 5)
    sl = s[7]
    part(sl, 146, p2)
    title(sl, 147, "Common Setup")
    drop(sl, *range(151, 160))  # ticks
    pre, sealed, live = shape(sl, 148), shape(sl, 149), shape(sl, 150)
    post_el = copy.deepcopy(pre._element)
    pre._element.addnext(post_el)
    post = next(x for x in sl.shapes if x._element is post_el)
    for shp, x, w in [(pre, 0.5, 3.9), (sealed, 4.4, 1.7), (post, 6.1, 1.7), (live, 7.8, 1.7)]:
        shp.left, shp.width = Inches(x), Inches(w)
    post.fill.solid()
    post.fill.fore_color.rgb = RGBColor(0xE8, 0xDC, 0xF3)
    fill(pre, [(0, "Pre-cutoff"), (1, "2015-2024")])
    fill(sealed, [(0, "Sealed holdout"), (1, "2025")])
    fill(post, [(0, "Post-cutoff"), (1, "Jan-Oct 2026")])
    fill(live, [(0, "Live"), (1, "Nov 4-Dec 11, 2026")])
    c_pre, c_sealed, c_live = shape(sl, 160), shape(sl, 161), shape(sl, 162)
    c_post_el = copy.deepcopy(c_pre._element)
    c_pre._element.addnext(c_post_el)
    c_post = next(x for x in sl.shapes if x._element is c_post_el)
    for shp, x, w, text in [
        (c_pre, 0.5, 3.9, f"{n['pre_events']} events, {n['n_names']} names. 2023-24: 95 scored"),
        (c_sealed, 4.4, 1.7, f"{n['sealed_total']} events, never read. Reliable cutoff: "
                             f"{n['model_reliable_knowledge_cutoff']}"),
        (c_post, 6.1, 1.7, "42 of 44 scored, 6 models"),
        (c_live, 7.8, 1.7, f"{n['live_scored']} scored (Claude); Qwen3 from CSCO"),
    ]:
        shp.left, shp.width = Inches(x), Inches(w)
        fill(shp, [(0, text)])
    fill(shape(sl, 163), [
        (0, [("Inputs:  ", None), ("8-K press release (EDGAR Ex-99.1) plus up to "
             f"{n['model_max_tool_calls']} point-in-time tool calls", None)]),
        (1, [("Target:  ", None), ("move vs SPY: overnight gap (not tradable), day 0 and day 1 "
             "from the open", None)]),
        (2, [("Metrics:  ", None), ("IC (rank correlation) with 95% bootstrap CI, hit rate; "
             "always vs a no-LLM baseline", None)]),
        (3, [("Leakage:  ", None), ("point-in-time tool guard, 2025 sealed, masked twin of "
             f"each event, temperature {n['model_temperature']}", None)]),
    ])

    # 11 test 1: what the LLM adds (template 7 copy). reports/llm_capability_audit.md
    sl = s[8]
    part(sl, 167, p2)
    title(sl, 168, "Test 1: Does It Beat a Formula?", "Claude vs no-LLM benchmarks, 2024")
    set_table(shape(sl, 169),
              ["Same 47 events, IC [95% CI]", "Gap (not tradable)", "3-day", "Day 0 (tradable)",
               "Day 1 (tradable)"], [
                  ["Claude agent", "+0.43 [+0.17, +0.66]*", "+0.36 [+0.06, +0.62]*",
                   "+0.07 [-0.22, +0.33]", "+0.06 [-0.26, +0.35]"],
                  ["Investigator", "+0.36 [+0.09, +0.59]*", "+0.29 [+0.01, +0.52]*",
                   "+0.04 [-0.22, +0.29]", "+0.03 [-0.27, +0.30]"],
                  ["All-tools", "+0.37 [+0.09, +0.61]*", "+0.27 [-0.02, +0.53]",
                   "+0.03 [-0.25, +0.29]", "-0.01 [-0.31, +0.30]"],
                  ["Beat/miss (no LLM)", "+0.29 [+0.08, +0.50]*", "+0.42 [+0.22, +0.61]*",
                   "+0.01 [-0.25, +0.27]", "+0.36 [+0.13, +0.56]*"],
                  ["Quant v4 (no LLM)", "+0.08 [-0.17, +0.33]", "+0.29 [+0.03, +0.55]*",
                   "-0.02 [-0.31, +0.29]", "+0.33 [+0.07, +0.58]*"],
              ], [2.25, 1.75, 1.75, 1.75, 1.75], row_h=0.33)
    cards(sl, [
        ("The quant arm", "No LLM: SEC-filing measures by industry, fit on 2016-19. v4 gap IC "
                          "on 287 unseen events: +0.27*."),
        ("Ranks the beats", "37 of 47 were double beats, which beat/miss can't separate: Claude "
                            "+0.49*. EPS read right 43 of 46."),
        ("Not from the open", "Day 0 and day 1 about zero. The day-1 follow-through belongs to "
                              "beat/miss and quant."),
    ], "2024 is before the cutoff, so LLM rows are upper bounds. * = interval excludes 0.")

    # 12 test 2: the investigator (template 4 copy). reports/investigator_2024.md
    sl = s[9]
    part(sl, 125, p2)
    title(sl, 126, "Test 2: The Investigator", "Does more digging help?")
    panel(sl, "make the agent say what it doesn't know, then go look.",
          ("How it works", ["Digest first: facts and open questions",
                            "Each tool call names its question",
                            "Ends by marking each question answered or not"]),
          ("Takeaway", ["Good questions, e.g. \"Was 29% Azure in line?\"",
                        "Our tools can't answer them: no gain.",
                        "Next source: earnings-call Q&A."]))
    set_table(shape(sl, 129), ["2024", "Plain", "Investigator"], [
        ["Tool calls per event", "1.2", "2.6"],
        ["Open questions per event", "-", "4.6"],
        ["Questions unanswered", "-", "100 of 215"],
        ["Events needing a fix", "-", "42 of 48"],
        ["Gap IC, 46 paired", "+0.44", "+0.36"],
        ["Hit rate, paired", "65%", "63%"],
        ["Same direction", "-", "41 of 46"],
    ], [1.75, 0.65, 1.0], row_h=0.38)
    shape(sl, 129).left, shape(sl, 129).top = Inches(5.95), Inches(1.15)
    font(shape(sl, 129), 9.5)

    # 13 test 3: trading windows (template 7 copy). reports/event_windows.md, day1_arm.md
    sl = s[10]
    part(sl, 167, p2)
    title(sl, 168, "Test 3: Can It Be Traded?", "Windows and 17 trade rules")
    set_table(shape(sl, 169),
              ["Window, 494 events", "Size vs normal day", "Share from market",
               "Gap continues? (IC)", "Claude IC, 2024"], [
                  ["Gap: close to open", "2.9x", "8%", "(itself)", "+0.43*"],
                  ["Day 0: open to close", "1.7x", "23%", "+0.08", "+0.07"],
                  ["Day 1", "1.3x", "34%", "+0.22*", "+0.06"],
                  ["Days 2-5", "1.0x", "40%", "-0.01", "+0.16"],
                  ["Days 6-20", "1.0x", "40%", "-0.03", "+0.36*"],
                  ["Days 21-60", "1.1x", "41%", "+0.02", "+0.07"],
              ], [2.45, 1.6, 1.7, 1.95, 1.55], row_h=0.27)
    font(shape(sl, 169), 9.5)
    cards(sl, [
        ("Priced before the filing", "57-62% of the gap is done when the SEC filing posts: "
                                     "the newswire is first (392 events)."),
        ("Only day 1 continues", "Follow the gap: +0.25% a trade after 10 bp, t 2.3 in test "
                                 "years. Claude's day-1 IC: +0.06."),
        ("Better execution? No", "2024 winners beat the baseline in 7 and 5 of 13 periods. 2026 "
                                 "Sharpe 1.31 vs 0.97: 20 trades, a lead."),
    ], "Returns minus SPY. Share from the market = variance explained by beta x SPY. "
       "* = interval excludes 0.", lift=0.24)

    # 15 test 4: model metrics (template 7 copy). Run logs + event table, 2026-11-12.
    sl = s[11]
    part(sl, 167, p2)
    title(sl, 168, "Test 4: Skill or Memory?", "Same 142 events, six models")
    set_table(shape(sl, 169),
              ["Model (cutoff)", "Gap IC 2023", "Gap IC 2024", "Gap IC 2026",
               "Tools/event", "Confidence", "'Up' calls 2026"], [
                  ["Claude Sonnet 4.6 (Aug 25)", "+0.46*", "+0.43*", "+0.25", "1.15", "0.66", "86%"],
                  ["Gemini 2.5 Flash (Jan 25)", "+0.43*", "+0.17", "+0.05", "0.90", "0.90", "86%"],
                  ["DeepSeek V3 (~mid 24)", "+0.30*", "+0.11", "+0.04", "0", "0.82", "84%"],
                  ["Llama 4 Scout (Aug 24)", "+0.26", "+0.05", "+0.02", "0", "0.80", "98%"],
                  ["GPT-4.1-mini (Jun 24)", "+0.22", "-0.04", "+0.06", "0.12", "0.87", "86%"],
                  ["Qwen3 235B (~2025)", "+0.19", "-0.06", "+0.12", "0", "0.87", "93%"],
              ], [2.45, 1.1, 1.1, 1.1, 1.15, 1.15, 1.2], row_h=0.27)
    font(shape(sl, 169), 9.5)
    cards(sl, [
        ("Every model reads 2023 best", "6 of 6 drop in 2024, yet beat/miss did better in "
                                        "2024: not a harder year. Fits memory."),
        ("Claude holds longest", "Trained latest: +0.43* in 2024. After its cutoff: gap +0.25, "
                                 "day 1 +0.32 (borderline)."),
        ("How they behave", "Claude: steadiest tools, lowest confidence. All lean 'up' (only 34% "
                            "of 2026 stocks did)."),
    ], "Gap IC = rank correlation of score with the overnight move. * = interval excludes 0. "
       "Called 'up' = share of 2026 releases scored > 0.", lift=0.24)

    # 17 test 5: live (template 3 copy)
    sl = s[12]
    part(sl, 125, p3)
    title(sl, 126, "Test 5: Live", "The real test, and what broke")
    panel(sl, "score releases the model cannot have seen, before the open.",
          ("Live so far", [f"{n['live_scored']} scored by Claude before the Nov 5 open",
                           "All 5 beat EPS and raised guidance",
                           "From CSCO, Nov 12: Qwen3 via OpenRouter, ~$0.001 vs $0.05 a release"]),
          ("Takeaway", ["Every failure was counted, not patched.",
                        "Qwen reads weaker: 41 of 44 'up' in 2026.",
                        "It is still the only clean test."]))
    set_table(shape(sl, 129), ["Challenge", "Effect", "Fix"], [
        [f"FMP prices only {n['n_names']} names", "No full universe", "WRDS requested"],
        ["API credit ran out Nov 5", "16 releases missed, Nov 6-10", "Live moved to Qwen3"],
        ["Nasdaq blocks our scripts", "No calendar or prices", "FMP and hand entry"],
        ["Laptop off or asleep", "Scheduled runs skipped", "Keep it on, logged in"],
    ], [1.25, 1.1, 1.04])

    # 18 what would settle it (template 9 copy)
    sl = s[13]
    part(sl, 180, p3)
    title(sl, 181, "What Would Settle It")
    sh = shape(sl, 182)
    fill(sh, [
        (0, "1. Keep scoring live through Dec 11"),
        (1, "CSCO first, Nov 12, on Qwen3. Settle with a permitted price source."),
        (0, "2. Run the leak checks"),
        (1, "Planted leak, shuffled labels, look-ahead trap, recall probes, full masked 2024 run."),
        (0, "3. Fix the target per hypothesis"),
        (1, "Gap or tradable days for each hypothesis, decided before post-cutoff results."),
        (0, "4. More post-cutoff events, models and data"),
        (1, "2025 holdout, pinned reasoning, call Q&A for the investigator; WRDS universe, JEV, "
            "CNN timing."),
    ])
    no_autonumber(sh)

    for slide, text in zip(s, talk, strict=True):
        notes(slide, text)

    cp = prs.core_properties
    cp.author = "Nile Ellis"
    cp.last_modified_by = "Nile Ellis"
    cp.title = "Does an LLM's Earnings Edge Survive Its Training Cutoff?"
    cp.subject = "Agentic AI for Risk Management VIP"
    cp.comments = ""
    cp.keywords = ""
    prs.save(str(OUT))
    shutil.rmtree(tmp, ignore_errors=True)

    words = sum(len(t.split()) for t in talk)
    md = ["# Script: Does an LLM's Earnings Edge Survive Its Training Cutoff?", "",
          f"About {words} words, roughly {round(words / 140)} minutes. Same text as the speaker notes.", ""]
    for i, (head, text) in enumerate(zip(HEADS, talk, strict=True), 1):
        md += [f"## Slide {i}: {head}", "", text, ""]
    SCRIPT.write_text("\n".join(md), encoding="utf-8", newline="\n")
    print("wrote", OUT, "and", SCRIPT, f"({words} words)")


if __name__ == "__main__":
    if not (SKILL / "scripts" / "add_slide.py").exists():
        sys.exit("set PPTX_SKILL to the pptx skill directory")
    build(load())
