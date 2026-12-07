"""Shared pieces for the app pages: paths, labels, chart helpers (Altair ships with Streamlit)."""

from __future__ import annotations

import sys
from pathlib import Path

import altair as alt
import polars as pl
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tc.app_data import AppPaths  # noqa: E402

PATHS = AppPaths(ROOT)

# Reference palette (dataviz skill, references/palette.md), DARK steps (the app uses the dark
# theme): the first three categorical slots, which validate all-pairs on the dark surface
# #191919. Fixed order: book, bench 1, bench 2.
SERIES = ["#338ced", "#e76624", "#00a888"]
POS, NEG = "#338ced", "#eb6263"  # diverging poles: supports the agent's side / against it
TEXT_2 = "#9c9c9c"

BOOK_NAMES = {"E": "Equity earnings (day-1)", "O": "Options vol", "H": "High yield"}


def page(title: str, caption: str) -> None:
    st.set_page_config(page_title=f"Agentic AI | {title}", layout="wide")
    st.title(title)
    st.caption(caption)


def demo_banner(is_demo: bool) -> None:
    if is_demo:
        st.warning("DEMO: synthetic events run through the real graph to show the layout. "
                   "These rows are not results.", icon=":material/science:")


def line_chart(df: pl.DataFrame, *, x: str, y: str, series: str, y_title: str,
               fmt: str = ".1%", height: int = 300) -> alt.Chart:
    """Up to three series, fixed colours, legend always, hover crosshair with every series."""
    names = df[series].unique(maintain_order=True).to_list()
    if len(names) > len(SERIES):
        raise ValueError(f"{len(names)} series; the palette allows {len(SERIES)} per chart")
    data = df.select(x, y, series).to_pandas()
    color = alt.Color(f"{series}:N", scale=alt.Scale(domain=names, range=SERIES[: len(names)]),
                      legend=alt.Legend(orient="top", title=None))
    hover = alt.selection_point(fields=[x], nearest=True, on="pointerover", empty=False)
    base = alt.Chart(data).encode(x=alt.X(f"{x}:T", title=None))
    lines = base.mark_line(strokeWidth=2).encode(
        y=alt.Y(f"{y}:Q", title=y_title, axis=alt.Axis(format=fmt, gridOpacity=0.4)),
        color=color)
    pts = base.mark_point(size=60, filled=True).encode(
        y=f"{y}:Q", color=color, opacity=alt.condition(hover, alt.value(1), alt.value(0)))
    rule = base.transform_pivot(series, value=y, groupby=[x]).mark_rule(color=TEXT_2).encode(
        opacity=alt.condition(hover, alt.value(0.5), alt.value(0)),
        tooltip=[alt.Tooltip(f"{x}:T", title="date")]
        + [alt.Tooltip(f"{n}:Q", format=fmt) for n in names],
    ).add_params(hover)
    return (lines + pts + rule).properties(height=height)


def evidence_chart(ev: pl.DataFrame, title: str) -> alt.Chart:
    """Signed z per evidence item, anchored at zero. Blue supports this agent's side."""
    data = ev.with_columns(
        pl.when(pl.col("z") >= 0).then(pl.lit("supports")).otherwise(pl.lit("against"))
        .alias("direction")
    ).to_pandas()
    return alt.Chart(data, title=title).mark_bar(cornerRadiusEnd=4, height=14).encode(
        y=alt.Y("name:N", title=None, sort=None),
        x=alt.X("z:Q", title="signed z (only positive values count)"),
        color=alt.Color("direction:N", scale=alt.Scale(domain=["supports", "against"],
                        range=[POS, NEG]), legend=alt.Legend(orient="top", title=None)),
        tooltip=["name", alt.Tooltip("value:Q", format=".4f"), alt.Tooltip("z:Q", format=".2f"),
                 alt.Tooltip("weight:Q", format=".2f")],
    ).properties(height=36 * max(len(data), 1) + 30)


AGENT_GRAPH = """
digraph G {
  bgcolor="transparent"; rankdir=LR;
  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11,
        color="#474747", fillcolor="#383838", fontcolor="#efefef"];
  edge [color="#9c9c9c"];
  %s
  start [label="event / week", shape=oval, fillcolor="#383838"];
  gate [label="High-vol gate"]; no_trade [label="No trade"];
  bull [label="Bull"]; bear [label="Bear"]; pm [label="Portfolio\\nManager"];
  risk [label="Risk\\nManager"]; audit [label="Auditor"]; out [label="Position", shape=oval];
  start -> gate; gate -> bull; gate -> bear; gate -> no_trade;
  bull -> pm; bear -> pm; pm -> risk; risk -> audit; audit -> out;
}
"""


def graph_dot(visited: set[str] | None = None) -> str:
    """The agents v2 graph (dark). Visited nodes are filled blue, skipped ones stay grey."""
    nodes = ("gate", "no_trade", "bull", "bear", "pm", "risk", "audit")
    if visited is None:
        styles = "".join(f'{n} [fillcolor="#1b64be"];' for n in nodes)
    else:
        styles = "".join(
            f'{n} [fillcolor="{"#1b64be" if n in visited else "#262626"}", '
            f'fontcolor="{"#ffffff" if n in visited else "#9c9c9c"}"];'
            for n in nodes)
    return AGENT_GRAPH % styles
