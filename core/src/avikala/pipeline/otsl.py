"""A table in **OTSL**, the cell-token notation PaddleOCR-VL answers in, turned
into HTML.

A table is rows of cells, each row ended by ``<nl>``. ``<fcel>`` is a cell with
the text that follows it, ``<ecel>`` an empty cell, ``<lcel>`` part of the cell
to its left, ``<ucel>`` part of the cell above, and ``<xcel>`` part of a cell
that spans both ways. The notation has no header cells, so every cell is a
``td``.

It is read strictly. What does not make one table of rows of one length, with
rectangular merged cells and some text, raises ``OtslError``: nothing is padded,
cut or guessed, so a table that stopped early or lost a token is not passed on
as whole. The toolkit of the recogniser's makers pads and cuts rows instead.
"""

import re
from html import escape

from avikala.pipeline.table_grid import (
    MAX_CHARACTERS,
    MAX_COLUMNS,
    MAX_PLACES,
    MAX_ROWS,
)

_TOKEN = re.compile("(<fcel>|<ecel>|<lcel>|<ucel>|<xcel>|<nl>)")

# The tokens a cell starts with; the others are part of a merged cell.
_STARTS_A_CELL = frozenset({"<fcel>", "<ecel>"})

# A tag that raises, lowers or strikes out text, which a table keeps (C28), as it
# reads once a cell's text is escaped.
_MARK = re.compile("&lt;(/?)(sup|sub|strike|s|del)&gt;")

_Rows = list[list[tuple[str, str]]]
"""The mark (its token) and the text of each place of each row."""


class OtslError(ValueError):
    """An answer that is not one whole table. Its message quotes nothing of
    the answer."""


def _rows(answer: str) -> _Rows:
    parts = _TOKEN.split(answer.strip())
    if len(parts) == 1:
        raise OtslError("it has no table token")
    if parts[0]:
        raise OtslError("there is text before its first token")
    rows: _Rows = []
    row: list[tuple[str, str]] = []
    for mark, after in zip(parts[1::2], parts[2::2], strict=True):
        text = after.strip()
        if text and mark != "<fcel>":
            raise OtslError("there is text where no cell takes it")
        if mark != "<nl>":
            row.append((mark, text))
            if len(row) > MAX_COLUMNS:
                raise OtslError("it is too large")
            continue
        if not row:
            raise OtslError("a row has no cell")
        rows.append(row)
        row = []
        if len(rows) > MAX_ROWS:
            raise OtslError("it is too large")
    if row:
        raise OtslError("its last row is not ended")
    if len({len(places) for places in rows}) > 1:
        raise OtslError("its rows are not of one length")
    if len(rows) * len(rows[0]) > MAX_PLACES:
        raise OtslError("it is too large")
    if not any(text for places in rows for _, text in places):
        raise OtslError("no cell has text")
    return rows


def _cell_html(text: str) -> str:
    """``text`` of a cell as HTML: escaped, but for the tags that mark it where
    they open and close in order. Any other stays printed characters."""
    escaped = escape(text, quote=False)
    open_tags: list[re.Match[str]] = []
    paired: set[int] = set()
    for tag in _MARK.finditer(escaped):
        if not tag[1]:
            open_tags.append(tag)
        elif open_tags and open_tags[-1][2] == tag[2]:
            paired |= {open_tags.pop().start(), tag.start()}
    return _MARK.sub(
        lambda tag: f"<{tag[1]}{tag[2]}>" if tag.start() in paired else tag[0], escaped
    )


def otsl_to_html(answer: str) -> str:
    """The HTML of the table ``answer`` writes. Raises ``OtslError`` if it is
    not one whole table, or is larger than ``table_grid`` reads, as answered or
    as HTML."""
    if len(answer) > MAX_CHARACTERS:
        raise OtslError("it is too large")
    rows = _rows(answer)
    height, width = len(rows), len(rows[0])
    # The places a cell covers. No two cells can cover one: a token says which
    # part of a cell its place is, and each part leads back to one start.
    covered: set[tuple[int, int]] = set()
    written = ["<table>"]
    for top in range(height):
        written.append("<tr>")
        for left in range(width):
            mark, text = rows[top][left]
            if mark not in _STARTS_A_CELL:
                continue
            right = left + 1
            while right < width and rows[top][right][0] == "<lcel>":
                right += 1
            bottom = top + 1
            while bottom < height and rows[bottom][left][0] == "<ucel>":
                bottom += 1
            if any(
                rows[y][x][0] != "<xcel>"
                for y in range(top + 1, bottom)
                for x in range(left + 1, right)
            ):
                raise OtslError("a merged cell is not a rectangle")
            covered.update(
                (y, x) for y in range(top, bottom) for x in range(left, right)
            )
            spans = ""
            if right - left > 1:
                spans += f' colspan="{right - left}"'
            if bottom - top > 1:
                spans += f' rowspan="{bottom - top}"'
            written.append(f"<td{spans}>{_cell_html(text)}</td>")
        written.append("</tr>")
    if len(covered) < height * width:
        raise OtslError("part of a merged cell belongs to no cell")
    written.append("</table>")
    html = "".join(written)
    if len(html) > MAX_CHARACTERS:
        raise OtslError("it is too large")
    return html
