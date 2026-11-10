"""Draw the report and deck diagrams (original drawings, PIL only). No data is read except the

event and live counts printed on the timeline, which come from outputs/cutoff_split.csv.



    python reports/agentic/make_figures.py

"""

from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent / "outputs" / "figures"

SPLIT = Path(__file__).resolve().parent / "outputs" / "cutoff_split.csv"

FONT_DIR = Path("C:/Windows/Fonts")


PURPLE = (87, 6, 140)

LILAC = (232, 220, 243)

GREEN = (141, 194, 111)

GREEN_L = (226, 240, 217)

GREY = (89, 89, 89)

GREY_L = (230, 230, 230)

INK = (33, 33, 33)

WHITE = (255, 255, 255)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:

    return ImageFont.truetype(str(FONT_DIR / ("arialbd.ttf" if bold else "arial.ttf")), size)


def text_c(d: ImageDraw.ImageDraw, xy: tuple[float, float], s: str, f, fill=INK) -> None:

    d.text(xy, s, font=f, fill=fill, anchor="mm")


def arrow(d, x0, y0, x1, y1, fill=GREY, w=5, head=18) -> None:

    d.line([(x0, y0), (x1, y1)], fill=fill, width=w)

    import math

    a = math.atan2(y1 - y0, x1 - x0)

    p1 = (x1 - head * math.cos(a - 0.45), y1 - head * math.sin(a - 0.45))

    p2 = (x1 - head * math.cos(a + 0.45), y1 - head * math.sin(a + 0.45))

    d.polygon([(x1, y1), p1, p2], fill=fill)


def box(d, x0, y0, x1, y1, title, lines, *, fill, edge, title_fill=PURPLE, foot=None, size=32):

    d.rounded_rectangle([x0, y0, x1, y1], radius=22, fill=fill, outline=edge, width=4)

    text_c(d, ((x0 + x1) / 2, y0 + 44), title, font(size + 6, True), title_fill)

    y = y0 + 96

    for ln in lines:
        d.text((x0 + 24, y), ln, font=font(size), fill=INK)

        y += size + 12

    if foot:
        d.text((x0 + 24, y1 - 58), foot, font=font(size - 2, True), fill=PURPLE)


def architecture() -> None:

    w, h = 2000, 1000

    im = Image.new("RGB", (w, h), WHITE)

    d = ImageDraw.Draw(im)

    d.rounded_rectangle([20, 10, w - 20, 80], radius=18, fill=GREY_L)

    text_c(
        d,
        (w / 2, 45),
        "Control plane: phase gates · 2025 sealed · $100 cost cap · schema breaker at 10%",
        font(32, True),
        GREY,
    )

    # event and logs strip

    d.rounded_rectangle([20, 110, 980, 190], radius=18, fill=GREEN_L, outline=GREEN, width=3)

    text_c(d, (500, 150), "Earnings event: 8-K press release, consensus EPS", font(30, True), INK)

    d.rounded_rectangle([1020, 110, w - 20, 190], radius=18, fill=GREY_L)

    text_c(d, (1500, 150), "Log: prompt hash, raw output, tokens, cost", font(30, True), INK)

    top, bot = 250, 810

    xs = [(20, 620), (700, 1300), (1380, 1980)]

    box(
        d,
        xs[0][0],
        top,
        xs[0][1],
        bot,
        "1  Inbound guardrail",
        [
            "Point-in-time check on",
            "every tool call",
            "Masking: name -> [COMPANY],",
            "dates -> [DATE]",
            "2025 returns withheld",
            "Caps: 5 tool calls,",
            "6,000 chars per result",
        ],
        fill=LILAC,
        edge=PURPLE,
        foot="Blocks: future data, identity",
    )

    box(
        d,
        xs[1][0],
        top,
        xs[1][1],
        bot,
        "2  LLM agent",
        [
            "Claude Sonnet 4.6",
            "Temperature 0",
            "Chooses which tools to call,",
            "reads, then scores",
            "One JSON action per step",
            "At most 7 steps",
        ],
        fill=WHITE,
        edge=PURPLE,
        foot="Out: score -1 to 1, confidence",
    )

    box(
        d,
        xs[2][0],
        top,
        xs[2][1],
        bot,
        "3  Outbound evaluation",
        [
            "Schema gate (pydantic),",
            "no repair, no salvage",
            "Failures logged:",
            "schema, truncated",
            "Score vs. realized return",
            "Auditor: masking gap,",
            "stability, recall probes",
        ],
        fill=LILAC,
        edge=PURPLE,
        foot="Blocks: invalid output",
    )

    arrow(d, 320, 190, 320, 245)

    arrow(d, 1680, 250, 1680, 195)

    mid = (top + bot) / 2

    arrow(d, 620, mid - 40, 695, mid - 40, fill=PURPLE)

    arrow(d, 695, mid + 40, 625, mid + 40, fill=PURPLE)

    text_c(d, (660, mid - 75), "call", font(24), PURPLE)

    text_c(d, (660, mid + 75), "result", font(24), PURPLE)

    arrow(d, 1300, mid, 1375, mid)

    text_c(
        d,
        (w / 2, 870),
        "Every tool call passes the inbound guardrail. Nothing is logged "
        "without passing the outbound gate.",
        font(30),
        GREY,
    )

    text_c(
        d,
        (w / 2, 930),
        "JEV (TypeSafe AI) would sit in boxes 1 and 3; it is not integrated in this run.",
        font(30),
        GREY,
    )

    im.save(OUT / "architecture.png")


def timeline() -> None:

    rows = {r["period"]: r for r in csv.DictReader(SPLIT.open(encoding="utf-8"))}

    pre = rows["pre-cutoff, open (2015-2024)"]["events"]

    sealed = int(rows["pre-cutoff, sealed 2025"]["events"]) + int(
        rows["gray zone, sealed 2025"]["events"]
    )

    live = rows["live (Nov 4 - Dec 11, 2026)"]["scored"]

    w, h = 2800, 560

    im = Image.new("RGB", (w, h), WHITE)

    d = ImageDraw.Draw(im)

    segs = [
        (
            60,
            1500,
            GREY_L,
            INK,
            "Pre-cutoff, open",
            "2015-2024",
            f"{pre} events; 2024 pilot: 10 scored",
        ),
        (1500, 1950, PURPLE, WHITE, "Sealed holdout", "2025", f"{sealed} events, never read"),
        (1950, 2350, LILAC, INK, "Post-cutoff", "Jan-Oct 2026", "not ingested"),
        (2350, 2740, GREEN, INK, "Live", "Nov 4-Dec 11, 2026", f"{live} scored so far"),
    ]

    for x0, x1, fill, ink, t, sub, note in segs:
        d.rectangle([x0, 150, x1, 330], fill=fill)

        text_c(d, ((x0 + x1) / 2, 210), t, font(34, True), ink)

        text_c(d, ((x0 + x1) / 2, 268), sub, font(28), ink)

        text_c(d, ((x0 + x1) / 2, 380), note, font(26), GREY)

    for x, label in (
        (1500 + (1950 - 1500) * 7 / 12, "Aug 2025: reliable knowledge cutoff"),
        (1950, "Jan 2026: training-data cutoff"),
    ):
        d.line([(x, 105), (x, 146)], fill=INK, width=5)

        d.polygon([(x - 14, 132), (x + 14, 132), (x, 150)], fill=INK)

        text_c(d, (x, 80 if "Aug" in label else 40), label, font(26, True), INK)

    text_c(
        d,
        (w / 2, 480),
        "Cutoffs as published by Anthropic for Claude Sonnet 4.6. "
        "Only the live window is both post-cutoff and scored.",
        font(26),
        GREY,
    )

    im.save(OUT / "timeline.png")


def card(name: str, draw) -> None:

    im = Image.new("RGB", (640, 400), WHITE)

    d = ImageDraw.Draw(im)

    draw(d)

    im.save(OUT / f"card_{name}.png")


def tokens(d) -> None:

    words = ["EPS", " rose", " 12", "%", " to", " $9"]

    x = 20

    for t in words:
        wdt = 92

        d.rounded_rectangle([x, 120, x + wdt, 200], radius=10, fill=LILAC, outline=PURPLE, width=3)

        text_c(d, (x + wdt / 2, 160), t.strip(), font(30, True), PURPLE)

        text_c(d, (x + wdt / 2, 235), "id", font(22), GREY)

        x += wdt + 9

    text_c(d, (320, 50), "text is split into tokens", font(26), GREY)

    text_c(d, (320, 320), "each token becomes an id the model reads", font(24), GREY)


def attention(d) -> None:

    xs = [110 + i * 70 for i in range(7)]

    for i, x in enumerate(xs):
        fill = PURPLE if i == 6 else LILAC

        d.ellipse([x - 26, 250, x + 26, 302], fill=fill, outline=PURPLE, width=3)

    for i, x in enumerate(xs[:-1]):
        wgt = [2, 3, 9, 4, 12, 6][i]

        x1 = xs[-1]

        d.arc([x, 276 - (x1 - x) / 2, x1, 276 + (x1 - x) / 2], 180, 360, fill=PURPLE, width=wgt)

    text_c(d, (320, 345), "each token weighs every earlier token", font(24), GREY)

    text_c(d, (320, 30), "attention: which words matter", font(26), GREY)


def cutoff(d) -> None:

    for i in range(9):
        x = 40 + i * 50

        hgt = 40 + i * 18

        d.rectangle([x, 300 - hgt, x + 36, 300], fill=GREEN if i < 7 else GREY_L)

    d.line([(395, 60), (395, 320)], fill=PURPLE, width=5)

    text_c(d, (395, 40), "cutoff", font(26, True), PURPLE)

    text_c(d, (200, 350), "trained on: may remember", font(22), INK)

    text_c(d, (520, 350), "never seen", font(22), GREY)

    text_c(d, (520, 200), "?", font(90, True), GREY)


def agent(d) -> None:

    d.ellipse([40, 110, 220, 290], fill=LILAC, outline=PURPLE, width=4)

    text_c(d, (130, 200), "agent", font(30, True), PURPLE)

    d.rounded_rectangle([420, 60, 610, 160], radius=14, fill=GREY_L)

    text_c(d, (515, 110), "tools", font(28, True), INK)

    d.rounded_rectangle([380, 240, 630, 340], radius=14, fill=GREEN_L, outline=GREEN, width=3)

    text_c(d, (505, 290), '{"score": 0.65}', font(26, True), INK)

    arrow(d, 220, 160, 415, 105, fill=PURPLE, w=4)

    arrow(d, 420, 135, 225, 185, fill=GREY, w=4)

    arrow(d, 220, 240, 375, 285, fill=PURPLE, w=4)

    text_c(d, (320, 370), "temperature 0, JSON out", font(24), GREY)


def main() -> None:

    OUT.mkdir(parents=True, exist_ok=True)

    architecture()

    timeline()

    card("tokens", tokens)

    card("attention", attention)

    card("cutoff", cutoff)

    card("agent", agent)

    print(sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
