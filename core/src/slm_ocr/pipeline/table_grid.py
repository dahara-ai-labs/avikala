"""A table as a grid: its rows and cells, with ``rowspan`` and ``colspan``
resolved, each cell with its text as read.

The text of a table is whatever a recogniser wrote, so reading it is bounded: a
table of more characters, rows, columns or grid places than the limits below is
not read at all, and nothing here raises for what a text holds.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from html.parser import HTMLParser

from slm_ocr.pipeline._table_html import keeping_digits_apart, reduce_table_html
from slm_ocr.result import TextFormat

MAX_CHARACTERS = 200_000
"""Of a table's text. A recogniser's token limit keeps an answer well under it."""

MAX_ROWS = 2_000
MAX_COLUMNS = 200

MAX_PLACES = 20_000
"""Places of the grid that cells cover: a cell that spans counts each of them."""


@dataclass(frozen=True, slots=True)
class Cell:
    row: int
    """0 for the first row."""

    column: int
    """0 for the first column."""

    row_span: int
    column_span: int

    text: str
    """As read, without the space around it. A line break between two digits
    stays one; every other run of spaces and breaks is one space."""

    header: bool
    """A ``th`` cell, or one in ``thead``."""


@dataclass(frozen=True)
class Table:
    cells: tuple[Cell, ...]
    """In row order, and from left to right in a row."""

    row_count: int
    column_count: int

    header_rows: int
    """The rows at the top whose cells are all header cells."""

    caption: str

    overhanging: tuple[int, ...]
    """The rows of the cells whose ``rowspan`` ran past the last row."""

    clipped: tuple[int, ...]
    """The rows of the cells whose ``colspan`` ran into a cell from above. Such
    a cell ends before it: no two cells cover one place."""

    left_out: tuple[str, ...] = ()
    """The pieces of the text that are in no cell and not in the caption: runs of
    lines of Markdown before or after the table, a further table among them, or of
    text of HTML outside its cells. The lines of a run are parted by line
    breaks."""

    @cached_property
    def _places(self) -> dict[tuple[int, int], Cell]:
        return {
            (row, column): cell
            for cell in self.cells
            for row in range(cell.row, cell.row + cell.row_span)
            for column in range(cell.column, cell.column + cell.column_span)
        }

    def at(self, row: int, column: int) -> Cell | None:
        """The cell that covers the place, whether or not it starts there."""
        return self._places.get((row, column))

    def grid(self) -> list[list[Cell | None]]:
        """``row_count`` rows of ``column_count`` places."""
        return [
            [self.at(row, column) for column in range(self.column_count)]
            for row in range(self.row_count)
        ]

    @cached_property
    def widths(self) -> tuple[int, ...]:
        """For each row, the columns that cells cover in it."""
        widths = [0] * self.row_count
        for row, _ in self._places:
            widths[row] += 1
        return tuple(widths)


@dataclass(frozen=True, slots=True)
class _Written:
    """A cell as the text has it, before it has a place."""

    text: str
    row_span: int
    column_span: int
    header: bool


def read_table(text: str, text_format: TextFormat) -> Table | None:
    """The first table of ``text``, or ``None`` if there is none that can be
    read: no cell in it, or past a limit."""
    if len(text) > MAX_CHARACTERS:
        return None
    if text_format is TextFormat.HTML:
        return _from_html(text)
    if text_format is TextFormat.MARKDOWN:
        return _from_markdown(text)
    return None


# The space of HTML, so that a space that does not break a line, as between the
# thousands of a number, stays as read.
_SPACE = re.compile(r"[ \t\n\f\r]+")


def _one_space(gap: re.Match[str]) -> str:
    kept = keeping_digits_apart(gap)
    return kept if kept == "\n" else " "


class _Rows(HTMLParser):
    """The rows of the outermost table of what ``reduce_table_html`` wrote.

    A table inside a cell is part of that cell's text.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[_Written]] = []
        self.caption: list[str] = []
        self.outside: list[list[str]] = []  # Runs, each up to the next cell.
        self._run_open = False
        self._tables = 0
        self._in_head = False
        self._in_caption = False
        self._row_open = False
        # The cell being read: its attributes and the pieces of its text.
        self._cell: tuple[int, int, bool] | None = None
        self._pieces: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("td", "th", "caption"):
            self._run_open = False
        if tag == "table":
            self._tables += 1
        if self._tables > 1:
            self._pieces.append("\n")  # A table inside a cell: its cells stay apart.
        elif tag == "thead":
            self._in_head = True
        elif tag == "caption":
            self._in_caption = True
        elif tag == "tr":
            self._end_cell()
            self.rows.append([])
            self._row_open = True
        elif tag in ("td", "th"):
            self._end_cell()
            if not self._row_open:
                self.rows.append([])
                self._row_open = True
            given = dict(attrs)
            self._cell = (
                max(int(given.get("rowspan") or 1), 1),
                max(int(given.get("colspan") or 1), 1),
                tag == "th" or self._in_head,
            )

    def handle_endtag(self, tag: str) -> None:
        if tag == "table":
            self._tables -= 1
        if self._tables > 1 or (tag == "table" and self._tables == 1):
            self._pieces.append("\n")
        elif tag == "thead":
            self._in_head = False
        elif tag == "caption":
            self._in_caption = False
        elif tag in ("td", "th"):
            self._end_cell()
        elif tag in ("tr", "table"):
            self._end_cell()
            self._row_open = False

    def handle_data(self, data: str) -> None:
        if self._in_caption:
            self.caption.append(data)
        elif self._cell is not None:
            self._pieces.append(data)
        elif text := _SPACE.sub(" ", data).strip():
            if not self._run_open:
                self.outside.append([])
                self._run_open = True
            self.outside[-1].append(text)

    def _end_cell(self) -> None:
        if self._cell is not None:
            row_span, column_span, header = self._cell
            text = _SPACE.sub(_one_space, "".join(self._pieces).strip(" \t\n\f\r"))
            self.rows[-1].append(_Written(text, row_span, column_span, header))
            self._cell = None
        self._pieces = []


def _from_html(html: str) -> Table | None:
    # The reduced text is a table of nothing but table tags, all of them closed,
    # with spans of at most four digits.
    parser = _Rows()
    parser.feed(reduce_table_html(html))
    parser.close()
    return _placed(
        parser.rows,
        caption=_SPACE.sub(" ", "".join(parser.caption)).strip(),
        left_out=tuple("\n".join(run) for run in parser.outside),
    )


_PIPE = re.compile(r"(?<!\\)\|")
_DELIMITER_CELL = re.compile(r":?-+:?")


def _fields(line: str) -> list[str]:
    """The cells of a line of a Markdown table."""
    fields = _PIPE.split(line.strip())
    if len(fields) > 1 and not fields[0]:
        del fields[0]
    if len(fields) > 1 and not fields[-1]:
        del fields[-1]
    return [field.strip().replace("\\|", "|") for field in fields]


def _runs(lines: Sequence[str]) -> list[str]:
    """``lines`` in runs that blank lines part."""
    return [run for run in re.split("\n{2,}", "\n".join(lines).strip("\n")) if run]


def _from_markdown(markdown: str) -> Table | None:
    lines = [line.strip() for line in markdown.split("\n")]
    for at in range(len(lines) - 1):
        delimiters = _fields(lines[at + 1])
        if "|" in lines[at] and all(map(_DELIMITER_CELL.fullmatch, delimiters)):
            break
    else:
        return None
    body: list[str] = []
    for line in lines[at + 2 :]:
        if "|" not in line or len(body) > MAX_ROWS:
            break
        body.append(line)
    rows = [
        [_Written(field, 1, 1, header=number == 0) for field in _fields(line)]
        for number, line in enumerate([lines[at], *body])
    ]
    # The line between the header and the body is the table's syntax.
    runs = [*_runs(lines[:at]), *_runs(lines[at + 2 + len(body) :])]
    return _placed(rows, caption="", left_out=tuple(runs))


def _placed(
    rows: Sequence[Sequence[_Written]], *, caption: str, left_out: tuple[str, ...]
) -> Table | None:
    """The table of ``rows``, each cell in the first place of its row that no
    cell from above covers."""
    if not any(rows) or len(rows) > MAX_ROWS:
        return None
    covered: set[tuple[int, int]] = set()
    cells: list[Cell] = []
    overhanging: list[int] = []
    clipped: list[int] = []
    for row, written in enumerate(rows):
        column = 0
        for cell in written:
            while (row, column) in covered:
                column += 1
            row_span = min(cell.row_span, len(rows) - row)
            if row_span < cell.row_span:
                overhanging.append(row)
            if column + cell.column_span > MAX_COLUMNS:
                return None
            # A cell from above that covers a place of a later row of this cell
            # covers one of its first row too, so that row alone is looked at.
            column_span = 1
            while (
                column_span < cell.column_span
                and (row, column + column_span) not in covered
            ):
                column_span += 1
            if column_span < cell.column_span:
                clipped.append(row)
            if len(covered) + row_span * column_span > MAX_PLACES:
                return None
            covered.update(
                (down, across)
                for down in range(row, row + row_span)
                for across in range(column, column + column_span)
            )
            cells.append(
                Cell(row, column, row_span, column_span, cell.text, cell.header)
            )
            column += column_span
    header_rows = 0
    for written in rows:
        if not written or not all(cell.header for cell in written):
            break
        header_rows += 1
    return Table(
        cells=tuple(cells),
        row_count=len(rows),
        column_count=max(column for _, column in covered) + 1,
        header_rows=header_rows,
        caption=caption,
        overhanging=tuple(overhanging),
        clipped=tuple(clipped),
        left_out=left_out,
    )
