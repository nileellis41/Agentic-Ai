# ruff: noqa: E501
"""Build reports/agentic/Agentic_AI_Presentation.pptx from the APM midterm deck, plus script.md.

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
OUT = HERE / "Agentic_AI_Presentation.pptx"
SCRIPT = HERE / "script.md"
FIG = HERE / "outputs" / "figures"
SKILL = Path(os.environ.get("PPTX_SKILL", ""))
NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
A = "{" + NS["a"] + "}"
# Deck slide -> template slide. Copies made by structure(): "9b" (next steps), and the agent
# slides "7b" (the agent's job), "4b" (tools) and "3b" (LLM vs NLP sentiment).
ORDER = [1, 6, 9, 2, "7b", "4b", "3b", 5, 4, 7, 8, 3, "9b"]


# ---------- structure ----------

def _copy(unpacked: Path, src: int) -> int:
    done = subprocess.run([sys.executable, str(SKILL / "scripts" / "add_slide.py"), str(unpacked),
                           f"slide{src}.xml"], check=True, capture_output=True, text=True)
    return int(re.search(r"slide(\d+)\.xml from", done.stdout).group(1))


def structure(tmp: Path) -> Path:
    unpacked = tmp / "unpacked"
    zipfile.ZipFile(TEMPLATE).extractall(unpacked)
    copies = {f"{src}b": _copy(unpacked, src) for src in (9, 7, 4, 3)}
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


# ---------- script (speaker notes and script.md share it) ----------

def script(n: dict[str, str]) -> list[str]:
    return [
        # 1
        "Today's question is simple to state. When a large language model reads a company's "
        "earnings report and predicts how the stock will move, is it reasoning, or is it "
        "remembering? A large language model, or LLM, is the kind of AI behind chat assistants. "
        "It learns from a huge amount of text, and that text includes news about past stock "
        "moves. If the model remembers outcomes, every backtest we run on past events is "
        "inflated. I'm Nile Ellis, and this is a draft of where that study stands.",
        # 2
        "Here is why it matters. Every model has a knowledge cutoff, the date its training "
        f"text stops. For {n['model_model'].replace('claude-sonnet-4-6', 'Claude Sonnet 4.6')}, the "
        f"model we use, Anthropic publishes a reliable cutoff of {n['model_reliable_knowledge_cutoff']}. "
        "For events before that date, the model may have read what happened. Show it the report "
        "again and it can predict a move it already knows. That is temporal contamination. A "
        "backtest, which replays a strategy on past data, would then score memory, not skill. "
        "Anyone sizing capital on that Sharpe ratio would be sizing on a number that cannot "
        "repeat. So we test three things: does the edge survive the cutoff, can the model "
        "recall outcomes when asked, and does hiding names and dates remove the memorized part.",
        # 3
        "This is the architecture. It follows the JEV process map: three processes around one "
        "agent. On the left, the inbound guardrail controls what the model may see. Every tool "
        "call is checked against the decision time, so no data from after the event gets "
        "through. In masked runs, company names and dates are replaced with placeholders. In "
        "the middle is the agent. It reads the press release, chooses which tools to call, and "
        "returns one JSON object, a fixed machine-readable format. On the right, outbound "
        "evaluation checks that object against a schema and rejects anything malformed, with no "
        "repair. Above it all, a control plane keeps 2025 sealed and enforces a "
        f"${n['model_cost_cap_usd']} cost cap. JEV itself, TypeSafe AI's guardrail model, is not "
        "plugged in yet. Our own code fills both of its roles.",
        # 4
        "A quick look inside the model shows why contamination happens. Text is cut into "
        "tokens, small pieces of words. Attention lets each token weigh every earlier token, so "
        "the model can link a revenue figure to a guidance line far away in the document. In "
        "pretraining, the model learns to predict the next token over a huge body of text, and "
        "well-covered facts, like a stock jumping after earnings, end up stored in it. Our agent "
        f"runs at temperature {n['model_temperature']}, the least random setting, so the same "
        f"input gives nearly the same answer. It may call up to {n['model_max_tool_calls']} "
        "tools, then returns a score from minus one to one. The sign of that score is its "
        "call: up or down.",
        # 4b the agent's job
        "Here is the job we give the model. The system prompt opens with one line: you are an "
        "equity analyst. It gets the 8-K press release, the consensus EPS and revenue, and the "
        "prior quarter's release, and it must predict the stock's move against the market. It "
        "answers in a fixed JSON format. The score runs from minus one to one: the sign is the "
        "call, the size is the strength. Confidence is a separate number from zero to one. It "
        "also pulls out the reported EPS and revenue, classifies guidance as raised, maintained, "
        f"lowered, withdrawn or none, and explains itself in at most 80 words. Notice what the "
        "prompt does not have: no rubric, no weights, no worked examples. The judgment is the "
        "model's own. Here is a real output. Chevron, August 2024: EPS of "
        f"{n['ex_eps']} against a consensus of {n['ex_cons']}, a {n['ex_miss'].lstrip('-')} miss. "
        f"Score {n['ex_score']}, confidence {n['ex_conf']}. The stock actually rose "
        f"{n['ex_ret']} against the market, so the call was wrong. I show it because it is a "
        "fair example, not a flattering one.",
        # 4c tools
        "The agent picks its own evidence. Each turn it either calls a tool or gives its final "
        "answer. In normal runs it has four tools: list a company's past releases, read one, "
        "pull EPS and revenue history against consensus, and pull daily returns. In masked runs "
        "it gets three tools locked to the one company, with no names or dates: an older "
        "release, past surprise percentages, and recent returns. It may make up to "
        f"{n['model_max_tool_calls']} calls. The code, not the model, checks every date: a "
        "request past the decision time is refused and logged as a leak attempt. In the pilot, "
        f"unmasked runs averaged {n['tu_unmasked_per_run']} calls: earnings history "
        f"{n['tu_earnings_history']} times, returns {n['tu_return_history']} times, and it never "
        "opened an older release. It made no requests for future data.",
        # 4d LLM vs NLP sentiment
        "How is this different from classic sentiment analysis? NLP sentiment counts positive "
        "and negative words, or scores sentences for tone. It ignores the numbers, treats "
        "guidance as tone, and cannot go look for more data. Our agent reads the whole release, "
        "checks results against consensus, classifies guidance, picks its own evidence and "
        "explains its call. Chevron shows the difference. Its release had upbeat news: record "
        "Permian production and $6 billion returned to shareholders. A word count could read "
        f"that as good news. The agent weighed the {n['ex_miss'].lstrip('-')} EPS miss and "
        "called it down. The flip side is that a word list cannot remember 2024, and our agent "
        "might. That is exactly what this study measures. To be clear, we have not run a "
        "sentiment baseline yet, so this is a design comparison, not a result.",
        # 5
        f"This timeline is the common setup. From 2015 to 2024 we have {n['pre_events']} events "
        f"across {n['n_names']} companies, all before the cutoff. We scored {n['pilot_events']} "
        f"of them from 2024 as a pilot. 2025 is a sealed holdout: {n['sealed_total']} events "
        "nobody has looked at, and the reliable cutoff falls inside it. After January 2026, the "
        "training-data cutoff, the model has seen nothing. The live window, November 4 to "
        "December 11, is where we score real releases before the market opens. "
        f"{n['live_scored']} are scored so far. The target is the stock's move against the "
        "market from the prior close to the next open. The main metric is AUC: the chance that "
        "a real up move gets a higher score than a down move. 0.5 is a coin flip.",
        # 6
        "Before trusting any result, we have to show the setup can catch a leak. The plan "
        "copies my earlier validation work: plant the answer in the context, shuffle the "
        "labels, and set a look-ahead trap with unmasked dates. To be clear, none of these has "
        "run yet. They are pending. What has run is the point-in-time tool guard: "
        f"{n['ops_refusals']} refusals in {n['ops_tools']} tool calls, meaning the agent never "
        f"even asked for future data. And the schema gate rejected {n['ops_schema']} of "
        f"{n['ops_runs']} runs instead of patching it. Until a planted leak is caught, I won't "
        "trust a null result.",
        # 7
        f"Here are the results on the {n['u_n']} scored 2024 events. The model ranks events "
        f"well, with an AUC of {n['u_auc']}. But the 95% interval runs from {n['u_auc_lo']} to "
        f"{n['u_auc_hi']}, so it includes chance. It called up on {n['u_pred_up']} of "
        f"{n['u_n']} events, and its accuracy of {n['u_acc']} is below simply always guessing "
        f"up, at {n['majority_acc']}. Masking names and dates lowered the rank correlation from "
        f"{n['mk_ic_u']} to {n['mk_ic_m']} on {n['mk_n']} paired events. Rank correlation, or "
        "IC, measures whether higher scores go with bigger moves. But that gap's interval, "
        f"{n['mk_gap_lo']} to {n['mk_gap_hi']}, touches zero, and before the cutoff it mixes "
        "memory with real information that masking removes. The number that matters, the "
        "contamination gap, pre-cutoff minus post-cutoff, is still pending.",
        # 8
        "Now the backtest. The quant sleeve has run. It uses no LLM: a regression of the "
        "stock's reaction on the EPS surprise and the revenue surprise, fit only on 2016 to "
        f"2019, {n['q_fit']} events. Outside that window it made {n['q_trades']} trades and got "
        f"the direction right {n['q_hit']} of the time. Its Sharpe ratio is "
        f"{n['q_sharpe_gross']} before costs and {n['q_sharpe_net']} after, so on these "
        f"{n['n_names']} large companies the surprise numbers alone have no edge after costs. "
        "That is the bar the LLM has to clear. The LLM and risk arms have not run: the risk "
        "manager sizes from LLM scores for 2016 to 2019, which have not been run, and from "
        "Auditor and mixed-band settings we have not fixed yet. "
        "The live test has started. Before the November "
        f"5 open we scored {n['live_scored']} releases: Expedia at {n['lv_EXPE_score']}, "
        f"Qualcomm {n['lv_QCOM_score']}, McKesson {n['lv_MCK_score']}, AppLovin "
        f"{n['lv_APP_score']} and TKO {n['lv_TKO_score']}. All {n['lv_beat']} beat earnings "
        "estimates and raised guidance, so this first batch is one-sided. Each live score cost "
        f"{n['lv_cost_event']}, with {n['lv_schema']} schema failures and {n['lv_refusals']} "
        "attempts to look ahead.",
        # 9
        "Most problems were data access. Our data plan only priced "
        f"{n['n_names']} companies, so the pilot runs on {n['n_names']} large survivors: a "
        "plumbing test, not a hypothesis test. Microsoft's answer was cut off at "
        f"{int(n['model_max_output_tokens_pilot']):,} tokens, so we raised the limit to "
        f"{int(n['model_max_output_tokens_live']):,}. Our first live window was missed because "
        "those companies filed the day before. The tools found no history for the live names, "
        "so the agent scored from the press release alone. And the API credit ran out. Each "
        "failure was counted and logged, never patched.",
        # 10
        "Next steps. First, settle the live scores every day through December 11. This is the "
        "only clean sample, and it cannot be rerun. Second, run the cheap checks: the rest of "
        f"2024 for about {n['est_rest_cost']}, recall probes, and the planted leak. Third, "
        "run the LLM and risk arms in the backtest, against the quant sleeve. Last, one full "
        "rerun on the full universe, with JEV built into "
        "the guardrails and a CNN side arm, where the LLM makes a yes or no call and a "
        "convolutional network makes the trade. So, does the edge survive the cutoff? We don't "
        "know yet. But we will be able to trust the answer, because the setup is point-in-time, "
        "sealed, logged, stable, and it fails closed.",
    ]


# ---------- slides ----------

def build(n: dict[str, str]) -> None:
    tmp = Path(tempfile.mkdtemp())
    prs = Presentation(str(structure(tmp)))
    s = prs.slides
    talk = script(n)
    BRACKET_RPR.append(copy.deepcopy(
        shape(s[5], 126).text_frame._txBody.find(A + "p").findall(A + "r")[1].find(A + "rPr")))

    # 1 title
    sl = s[0]
    fill(shape(sl, 110), [(0, "Does an LLM's Earnings Edge Survive Its Training Cutoff?")])
    fill(shape(sl, 112), [(0, "Nile Ellis | Agentic AI for Risk Management VIP")])
    fill(shape(sl, 111), [(0, "Draft, Nov 5th, 2026")])

    # 2 why contamination matters (template slide 6)
    sl = s[1]
    part(sl, 157, "P A R T   0 1")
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

    # 3 architecture (template slide 9)
    sl = s[2]
    part(sl, 180, "P A R T   0 1")
    title(sl, 181, "Architecture", "Three processes, one agent")
    drop(sl, 182)
    pic = sl.shapes.add_picture(str(FIG / "architecture.png"), Inches(1.3), Inches(1.08),
                                width=Inches(7.4))
    pic.name = "architecture diagram"

    # 4 the LLM (template slide 2)
    sl = s[3]
    part(sl, 117, "P A R T   0 1")
    title(sl, 118, "The LLM", "How it reads, why it remembers")
    cards = [
        (119, 120, "tokens", "Tokens",
         "Text is cut into small pieces called tokens. The model reads and writes tokens, "
         "not words."),
        (121, 122, "attention", "Attention",
         "Each token weighs every earlier one to decide what matters, linking facts across a "
         "long release."),
        (123, 124, "cutoff", "Pretraining and cutoff",
         f"Learns to predict the next token from text up to a cutoff. Sonnet 4.6: reliable to "
         f"{n['model_reliable_knowledge_cutoff']}, data to {n['model_training_data_cutoff']}."),
        (125, 126, "agent", "Our agent",
         f"Claude Sonnet 4.6, temperature {n['model_temperature']}. Up to "
         f"{n['model_max_tool_calls']} tool calls, then JSON with a score from -1 to 1. "
         "Call = sign(score)."),
    ]
    for pic_id, txt_id, img, head, body in cards:
        picture(sl, pic_id, FIG / f"card_{img}.png")
        fill(shape(sl, txt_id), [(0, head), (1, body)])

    # 5 the agent's job (copy of template slide 7)
    sl = s[4]
    part(sl, 167, "P A R T   0 1")
    title(sl, 168, "The Agent's Job", "An equity analyst that answers in JSON")
    ex_day = "Aug 2, 2024"
    set_table(shape(sl, 169), ["Output field", "What it means", f"{n['ex_symbol']}, {ex_day}"], [
        ["score", "-1 strong down, 0 no view, +1 strong up", n["ex_score"]],
        ["confidence", "0 to 1, separate from the score", n["ex_conf"]],
        ["eps_actual", "Reported EPS, read from the release", f"{n['ex_eps']} vs {n['ex_cons']} consensus"],
        ["guidance_change", "raised, maintained, lowered, withdrawn, none", n["ex_guidance"]],
        ["rationale", "At most 80 words", f"\"EPS ... missed consensus ... by ~{n['ex_miss'].lstrip('-')}\""],
    ], [2.0, 4.15, 3.1], row_h=0.33)
    for sid in (171, 172, 173, 174):
        shape(sl, sid).top += Inches(0.08)
    fill(shape(sl, 172), [(0, "Role"),
                          (1, "Prompt: \"You are an equity analyst.\" Reads the 8-K release and "
                              "consensus; predicts the move vs the market.")])
    fill(shape(sl, 173), [(0, "Score guide"),
                          (1, "Call = sign(score); strength = size. We read P(up) as "
                              "(score + 1) / 2 for AUC and Brier.")])
    fill(shape(sl, 174), [(0, "No rubric"),
                          (1, "The prompt sets the scale only: no weights, checklist or examples. "
                              "The judgment is the model's.")])
    fill(shape(sl, 171), [(0, f"{n['ex_symbol']} rose {n['ex_ret']} vs the market: this call was "
                              "wrong. Chosen as a fair example, not a flattering one.")])

    # 6 tools the agent picks (copy of template slide 4)
    sl = s[5]
    part(sl, 125, "P A R T   0 1")
    title(sl, 126, "Tools the Agent Picks", "It chooses, the code checks")
    fill(shape(sl, 127), [(0, [("Purpose:", None), (" the agent picks its evidence; code limits "
                               "what it sees.", None)])])
    fill(shape(sl, 128), [
        (0, "How a turn works"),
        (1, "Reply is a tool call or the final JSON"),
        (1, f"Up to {n['model_max_tool_calls']} calls; dates checked in code"),
        (1, "Masked runs: tools locked to one company, no dates"),
    ])
    fill(shape(sl, 130), [
        (0, "Pilot behavior"),
        (1, f"Unmasked: {n['tu_unmasked_per_run']} calls per event."),
        (1, "Never opened an older release."),
        (1, f"Future-data requests: {n['ops_refusals']} in {n['ops_tools']} calls."),
    ])
    set_table(shape(sl, 129), ["Tool", "Runs", "Calls"], [
        ["earnings_history", "Normal", n["tu_earnings_history"]],
        ["return_history", "Normal", n["tu_return_history"]],
        ["list_releases", "Normal", n["tu_list_releases"]],
        ["read_release", "Normal", n["tu_read_release"]],
        ["past_surprises", "Masked", n["tu_past_surprises"]],
        ["recent_returns", "Masked", n["tu_recent_returns"]],
        ["prior_release", "Masked", n["tu_prior_release"]],
    ], [1.85, 0.95, 0.75], row_h=0.42)
    shape(sl, 129).left, shape(sl, 129).top = Inches(5.95), Inches(1.2)

    # 7 LLM vs NLP sentiment (copy of template slide 3)
    sl = s[6]
    part(sl, 125, "P A R T   0 1")
    title(sl, 126, "Not Sentiment Scoring", "Reads like an analyst")
    fill(shape(sl, 127), [(0, [("Purpose:", None), (" sentiment scores tone; the agent predicts "
                               "the price reaction.", None)])])
    fill(shape(sl, 128), [
        (0, f"Example: {n['ex_symbol']}, {ex_day}"),
        (1, "Upbeat words: record production, $6B returned"),
        (1, f"Agent weighed the {n['ex_miss'].lstrip('-')} EPS miss: score {n['ex_score']}"),
        (1, f"Stock rose {n['ex_ret']} vs market: wrong call"),
    ])
    fill(shape(sl, 130), [
        (0, "Takeaway"),
        (1, "A word list cannot remember 2024; an LLM can."),
        (1, "That memory is what this study measures."),
        (1, "No sentiment baseline run yet: design, not result."),
    ])
    set_table(shape(sl, 129), ["", "NLP sentiment", "LLM agent"], [
        ["Reads", "Words, phrases", "Whole release"],
        ["Numbers", "Ignored", "Vs consensus"],
        ["Guidance", "Tone only", "Classified"],
        ["Evidence", "Fixed input", "Picks tools"],
        ["Output", "Polarity", "Score, reason"],
        ["Memory", "None", "May recall"],
    ], [1.1, 1.25, 1.25], row_h=0.45)
    shape(sl, 129).left, shape(sl, 129).top = Inches(5.9), Inches(1.2)

    # 8 common setup (template slide 5)
    sl = s[7]
    part(sl, 146, "P A R T   0 1")
    title(sl, 147, "Common Setup")
    drop(sl, *range(151, 160))  # ticks
    pre, sealed, live = shape(sl, 148), shape(sl, 149), shape(sl, 150)
    post_el = copy.deepcopy(pre._element)
    pre._element.addnext(post_el)
    post = next(x for x in sl.shapes if x._element is post_el)
    segs = [(pre, 0.5, 3.9), (sealed, 4.4, 1.7), (post, 6.1, 1.7), (live, 7.8, 1.7)]
    for shp, x, w in segs:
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
    caps = [
        (c_pre, 0.5, 3.9, f"{n['pre_events']} events, {n['n_names']} names. 2024 pilot: "
         f"{n['pilot_events']} scored"),
        (c_sealed, 4.4, 1.7, f"{n['sealed_total']} events, never read. Reliable cutoff: "
         f"{n['model_reliable_knowledge_cutoff']}"),
        (c_post, 6.1, 1.7, f"Training-data cutoff: {n['model_training_data_cutoff']}. "
         "Not ingested"),
        (c_live, 7.8, 1.7, f"{n['live_scored']} scored before the open so far"),
    ]
    for shp, x, w, text in caps:
        shp.left, shp.width = Inches(x), Inches(w)
        fill(shp, [(0, text)])
    fill(shape(sl, 163), [
        (0, [("Inputs:  ", None), ("8-K press release (EDGAR Ex-99.1) plus up to "
             f"{n['model_max_tool_calls']} point-in-time tool calls", None)]),
        (1, [("Target:  ", None), ("sign of the stock's move vs SPY, prior close to next open",
             None)]),
        (2, [("Metrics:  ", None), ("AUC with 95% bootstrap CI, balanced accuracy, Brier, IC; "
             "always vs the majority class", None)]),
        (3, [("Leakage:  ", None), ("point-in-time tool guard, 2025 sealed, masked twin of "
             f"each event, temperature {n['model_temperature']}", None)]),
    ])

    # 9 pipeline checks (template slide 4)
    sl = s[8]
    part(sl, 125, "P A R T   0 2")
    title(sl, 126, "Pipeline Checks", "Can it be fooled?")
    fill(shape(sl, 127), [(0, [("Purpose:", None), (" show a null gap would be a finding, not a "
                               "blind setup.", None)])])
    fill(shape(sl, 128), [
        (0, "Method"),
        (1, "Plant the actual move in the context (planted leak)"),
        (1, "Score against shuffled returns"),
        (1, "Unmask dates or add post-event text (look-ahead trap)"),
    ])
    fill(shape(sl, 130), [
        (0, "Takeaway"),
        (1, "None of the three has run yet."),
        (1, f"The tool guard held: {n['ops_refusals']} refusals in {n['ops_tools']} calls."),
        (1, f"Bad output is rejected, not repaired: {n['ops_schema']} of {n['ops_runs']} runs."),
    ])
    set_table(shape(sl, 129), ["Test", "Result"], [
        ["Planted leak", "pending"],
        ["Shuffled labels", "pending"],
        ["Look-ahead trap", "pending"],
        ["Point-in-time guard", f"{n['ops_refusals']} of {n['ops_tools']} calls refused"],
        ["Schema gate", f"{n['ops_schema']} of {n['ops_runs']} runs rejected"],
    ], [1.5, 1.78])

    # 10 results (template slide 7)
    sl = s[9]
    part(sl, 167, "P A R T   0 2")
    title(sl, 168, "Results", "Skill and contamination gap")
    ci = lambda v: f"{n[v + '_auc']} [{n[v + '_auc_lo']}, {n[v + '_auc_hi']}]"  # noqa: E731
    set_table(shape(sl, 169),
              ["2024 pilot", "Events", "Accuracy", "Balanced acc", "AUC [95% CI]", "Brier", "IC"], [
                  ["Unmasked", n["u_n"], n["u_acc"], n["u_bacc"], ci("u"), n["u_brier"], n["u_ic"]],
                  ["Masked", n["m_n"], n["m_acc"], n["m_bacc"], ci("m"), n["m_brier"], n["m_ic"]],
                  ["Always up", n["u_n"], n["majority_acc"], "0.500", "0.500", n["brier_const"], "n/a"],
                  ["Gap, pre minus post", "pending", "pending", "pending", "pending", "pending",
                   "pending"],
              ], [1.6, 0.9, 1.15, 1.25, 1.85, 1.0, 1.5])
    fill(shape(sl, 172), [(0, "Ranks, does not call"),
                          (1, f"AUC {n['u_auc']}, CI {n['u_auc_lo']} to {n['u_auc_hi']}. Called up "
                              f"on {n['u_pred_up']} of {n['u_n']}; accuracy {n['u_acc']} vs "
                              f"{n['majority_acc']} always-up.")])
    fill(shape(sl, 173), [(0, "Masking: small gap"),
                          (1, f"{n['mk_n']} paired events: IC {n['mk_ic_u']} vs {n['mk_ic_m']}, "
                              f"gap {n['mk_gap']} [{n['mk_gap_lo']}, {n['mk_gap_hi']}]. "
                              f"{n['mk_flips']} calls changed.")])
    fill(shape(sl, 174), [(0, "Gap: pending"),
                          (1, f"{n['post_hist']} settled post-cutoff events. The first "
                              f"{n['live_scored']} live scores settle after the Nov 5 close.")])
    fill(shape(sl, 171), [(0, f"{n['u_n']} events of 2024, {n['n_names']} large survivors, all "
                              "before the cutoff: a plumbing test, not a hypothesis test.")])

    # 11 backtest and live (template slide 8)
    sl = s[10]
    part(sl, 167, "P A R T   0 2")
    title(sl, 168, "Backtest and Live", "The bar to clear")
    set_table(shape(sl, 169),
              ["KPI", "Quant sleeve, no LLM", "LLM, pre-cutoff (2024)", "Post-cutoff", "Live"], [
                  ["Signal hit rate", n["q_hit"], n["u_hit"], "pending", "pending"],
                  ["P/L after costs", n["q_ret_net"], "pending", "pending", "pending"],
                  ["Sharpe, before / after costs",
                   f"{n['q_sharpe_gross']} / {n['q_sharpe_net']}", "pending", "pending", "pending"],
                  ["Max drawdown", n["q_dd_net"], "pending", "pending", "pending"],
              ], [2.75, 2.0, 2.0, 1.25, 1.25])
    fill(shape(sl, 172), [(0, "Quant sleeve: no edge"),
                          (1, f"OLS on EPS and revenue surprise, fit on {n['q_fit']} events "
                              f"(2016-2019). Out of sample: {n['q_trades']} trades; gone after "
                              "costs.")])
    fill(shape(sl, 173), [(0, f"Live: {n['live_scored']} scored before the open"),
                          (1, f"{n['lv_list']}. All {n['lv_beat']} beat EPS and raised "
                              "guidance.")])
    fill(shape(sl, 174), [(0, "LLM and risk arms: not run"),
                          (1, "Risk sizing needs LLM scores for 2016-2019 plus Auditor and "
                              "mixed-band settings.")])
    fill(shape(sl, 171), [(0, f"Quant: outside the 2016-2019 fit, {n['n_names']} names, 5-10 bp "
                              "costs. LLM: 2024 pilot.")])

    # 12 challenges (template slide 3)
    sl = s[11]
    part(sl, 125, "P A R T   0 3")
    title(sl, 126, "Challenges", "What went wrong")
    fill(shape(sl, 127), [(0, [("Purpose:", None), (" list what broke and how each was handled, "
                               "with no silent fixes.", None)])])
    fill(shape(sl, 128), [
        (0, "Also"),
        (1, f"Releases cut at 12,000 characters ({n['lv_truncated_docs']} of "
            f"{n['live_scored']} live)"),
        (1, "Live set hand-picked, not seeded"),
        (1, "Cutoff published, not measured; API credit ran out"),
    ])
    fill(shape(sl, 130), [
        (0, "Takeaway"),
        (1, "Every failure was counted, not patched."),
        (1, "Most limits are data access, not the method."),
        (1, "None of them blocks the live test."),
    ])
    set_table(shape(sl, 129), ["Challenge", "Effect", "Fix"], [
        [f"FMP prices only {n['n_names']} names", "No full universe", "WRDS requested"],
        [f"Output cut at {int(n['model_max_output_tokens_pilot']):,} tokens",
         f"{n['ops_trunc']} runs lost", f"Raised to {int(n['model_max_output_tokens_live']):,}"],
        ["Nov 4 list filed Nov 3", "First live window missed", "Pull calendar a day early"],
        ["Live tools empty", f"{n['lv_tools']} of {n['lv_tools']} not_found",
         "Ingest live names"],
    ], [1.25, 1.1, 1.04])

    # 13 next steps (template slide 9 copy)
    sl = s[12]
    part(sl, 180, "P A R T   0 3")
    title(sl, 181, "Next Steps")
    sh = shape(sl, 182)
    fill(sh, [
        (0, "1. Settle and keep scoring live"),
        (1, "Every release through Dec 11. The only clean post-cutoff sample; it cannot be rerun."),
        (0, "2. Run the cheap checks"),
        (1, f"Rest of 2024 (about {n['est_rest_cost']}), recall probes, planted leak, shuffled "
            "labels, look-ahead trap."),
        (0, "3. Run the LLM and risk arms"),
        (1, "Score 2016-2019, set the open thresholds, backtest against the quant sleeve."),
        (0, "4. Full rerun with JEV and the CNN arm"),
        (1, "WRDS 2015 universe, JEV in boxes 1 and 3, LLM yes/no gating a CNN trade, recall "
            "ladder for the cutoff."),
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
    heads = ["Title and the question", "Why contamination matters", "Architecture",
             "The LLM and how we use it", "The agent's job", "Tools the agent picks",
             "Not sentiment scoring", "Common setup", "Pipeline checks", "Results",
             "Backtest and live scoring", "Challenges", "Next steps"]
    for i, (h, t) in enumerate(zip(heads, talk, strict=True), 1):
        md += [f"## Slide {i}: {h}", "", t, ""]
    SCRIPT.write_text("\n".join(md), encoding="utf-8", newline="\n")
    print("wrote", OUT, "and", SCRIPT, f"({words} words)")


if __name__ == "__main__":
    if not (SKILL / "scripts" / "add_slide.py").exists():
        sys.exit("set PPTX_SKILL to the pptx skill directory")
    build(load())
