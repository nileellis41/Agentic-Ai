from tc.data.text import html_to_text, merge_cell_fragments

RELEASE = """
<html><head><style>p {color: red}</style><title>t</title></head><body>
<p>Apple reports first quarter results&nbsp;today.</p>
<script>var x = 1;</script>
<table>
  <tr><td></td><td>Q1 2019</td><td></td><td>Q1 2018</td></tr>
  <tr><td>Net sales</td><td>$</td><td>84,310</td><td>$</td><td>88,293</td></tr>
  <tr><td>Gross margin</td><td>38.0</td><td>%</td><td>(1.2</td><td>)</td></tr>
  <tr><td></td><td></td></tr>
</table>
<div>Guidance follows.</div>
</body></html>
"""


def test_tables_become_pipe_text_and_noise_is_dropped() -> None:
    text = html_to_text(RELEASE)
    assert "Apple reports first quarter results today." in text
    assert "| Q1 2019 | Q1 2018 |" in text
    assert "| Net sales | $84,310 | $88,293 |" in text
    assert "| Gross margin | 38.0% | (1.2) |" in text
    assert "var x" not in text and "color" not in text
    assert "Guidance follows." in text
    assert "| |" not in text


def test_merge_cell_fragments() -> None:
    assert merge_cell_fragments(["", "$", "1.05", "", "(", "3", ")", "%"]) == ["$1.05", "(3)%"]
