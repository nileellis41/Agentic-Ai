"""HTML to plain text with tables kept as pipe text.

Stdlib port of Ada's clean_html / extract_tables_from_html / _table_to_markdown (no bs4).
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

BLOCK_TAGS = frozenset(
    {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article"}
)
SKIP_TAGS = frozenset({"script", "style", "head", "title"})
# Fragments EDGAR tables split into their own cells: "$" before a number, ")" or "%" after.
_PREFIX_FRAGMENTS = frozenset({"$", "("})
_SUFFIX_FRAGMENTS = frozenset({")", "%", ")%", "%)"})


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def merge_cell_fragments(cells: list[str]) -> list[str]:
    """Drop empty cells and glue currency/percent fragments onto their numbers."""
    out: list[str] = []
    pending_prefix = ""
    for cell in (c.strip() for c in cells):
        if not cell:
            continue
        if cell in _PREFIX_FRAGMENTS:
            pending_prefix += cell
            continue
        if cell in _SUFFIX_FRAGMENTS and out:
            out[-1] += cell
            continue
        out.append(pending_prefix + cell)
        pending_prefix = ""
    if pending_prefix:
        out.append(pending_prefix)
    return out


def rows_to_pipe_text(rows: list[list[str]]) -> str:
    lines = []
    for row in rows:
        cells = merge_cell_fragments(row)
        if cells:
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


class _Converter(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0
        # Stack of open tables; each is a list of rows, each row a list of cell texts.
        self._tables: list[list[list[str]]] = []
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIP_TAGS:
            self._skip += 1
        elif tag == "table":
            self._tables.append([])
        elif tag == "tr" and self._tables:
            self._tables[-1].append([])
        elif tag in ("td", "th") and self._tables:
            self._cell = []
        elif tag in BLOCK_TAGS and not self._tables:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in ("td", "th") and self._tables and self._cell is not None:
            if not self._tables[-1]:
                self._tables[-1].append([])
            self._tables[-1][-1].append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "table" and self._tables:
            rendered = rows_to_pipe_text(self._tables.pop())
            if self._tables and self._cell is not None:
                self._cell.append(" " + rendered.replace("\n", " ") + " ")
            elif rendered:
                self.parts.append("\n\n" + rendered + "\n\n")
        elif tag in BLOCK_TAGS and not self._tables:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._tables:
            if self._cell is not None:
                self._cell.append(data)
            return
        self.parts.append(data)


def html_to_text(html: str) -> str:
    conv = _Converter()
    conv.feed(html)
    conv.close()
    return normalize_text("".join(conv.parts))
