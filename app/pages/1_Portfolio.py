import polars as pl
import streamlit as st
from _common import PATHS, line_chart, page

from tc.app_data import (
    BOOKS,
    PERIOD_LABELS,
    PERIODS,
    SERIES_LABELS,
    VERSIONS,
    curves,
    load_books,
    split_book_id,
    stats,
)

page("Portfolio", "How each portfolio grew, compared with its simpler versions and the market. "
     "All returns are after trading costs.")

books = load_books(PATHS)
if books.is_empty():
    st.info("No portfolio has been run yet.", icon=":material/hourglass_empty:")
    st.stop()

ids = books["book_id"].unique().sort().to_list()
have = [b for b in BOOKS if any(split_book_id(i)[0] == b for i in ids)]
pick = st.radio("Portfolio", have, format_func=lambda b: BOOKS[b]["name"], horizontal=True)
info = BOOKS[pick]
st.markdown(f"**What it holds:** {info['holds']}  \n**How it decides:** {info['how']}  \n"
            f"**Role:** {info['role']}")

periods = [split_book_id(i)[1] for i in ids if split_book_id(i)[0] == pick]
order = ["calibration", "fit", "test", "final"]
periods = sorted(set(periods), key=lambda x: order.index(x) if x in order else 9)
period = st.radio("Period", periods, format_func=lambda x: PERIOD_LABELS.get(x, x),
                  horizontal=True, index=periods.index("test") if "test" in periods else 0)
matches = [i for i in ids if split_book_id(i)[:2] == (pick, period)]
if len(matches) > 1:
    book_id = st.radio("Version", matches, horizontal=True,
                       format_func=lambda i: SERIES_LABELS.get(split_book_id(i)[2],
                                                               split_book_id(i)[2]))
else:
    book_id = matches[0]
b = books.filter(pl.col("book_id") == book_id).with_columns(
    pl.col("series").replace(SERIES_LABELS))
freq = "weekly" if pick == "H" else "daily"

names = b["series"].unique(maintain_order=True).to_list()
cols = st.columns(len(names))
for col, name in zip(cols, names, strict=True):
    s = stats(b.filter(pl.col("series") == name)["ret"], periods=PERIODS[freq])
    col.markdown(f"**{name}**")
    col.metric("Return per year", "n/a" if s["ann_return"] is None else f"{s['ann_return']:.1%}")
    col.metric("Sharpe (return per unit of risk)",
               "n/a" if s["sharpe"] is None else f"{s['sharpe']:.2f}")
    col.metric("Worst fall from a peak", "n/a" if s["max_dd"] is None else f"{s['max_dd']:.1%}")

c = curves(b)
st.altair_chart(line_chart(c.with_columns(pl.col("growth") - 1), x="date", y="growth",
                           series="series", y_title="cumulative return"), width="stretch")
st.altair_chart(line_chart(c, x="date", y="drawdown", series="series",
                           y_title="fall from previous peak", height=200), width="stretch")

with st.expander("What the versions mean"):
    for _, (label, text) in VERSIONS.items():
        st.markdown(f"- **{label}:** {text}")
    st.markdown("- **S&P 500 / 60/40:** the market, shown for comparison.")
    st.caption("Sharpe here is computed on raw returns; the Home page table uses returns in "
               "excess of cash, so the two can differ slightly.")
with st.expander("Table view"):
    st.dataframe(c.to_pandas(), width="stretch", hide_index=True)
