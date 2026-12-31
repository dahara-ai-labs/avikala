"""A table as a grid: its rows and cells, with ``rowspan`` and ``colspan``
resolved, each cell with its text as read.

The text of a table is whatever a recogniser wrote, so reading it is bounded: a
table of more characters, rows, columns or grid places than the limits below is
not read at all, and nothing here raises for what a text holds.
"""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from html import unescape
from html.parser import HTMLParser

from avikala.pipeline._table_html import keeping_digits_apart, reduce_table_html
from avikala.pipeline.table_marks import (
    Part,
    Position,
    figure_of,
    may_hold_a_mark,
    parts_of,
    unfootnoted,
    written,
)
from avikala.result import TextFormat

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
    stays one; every other run of spaces and breaks is one space. The same
    table's text always gives the same, and how it is written is stable: a
    correction of a cell is compared with it letter by letter.

    Where ``parts`` is not empty, their marks are written in it: ``10^6``,
    ``H_2O``, ``~~850.00~~ 900.00``. A page can print ``^``, ``_`` and ``~~``
    themselves, so one is a mark only where ``parts`` says so, and none is in a
    cell with no parts."""

    header: bool
    """A ``th`` cell, or one in ``thead``."""

    parts: tuple[Part, ...] = ()
    """Where some of the cell is raised, lowered or struck out, all of it in
    pieces, in order, with how each is printed; else empty. Joined, their texts
    are every character read, the spaces and line breaks among them, without the
    signs that ``text`` says the marks with. No piece is empty."""

    @property
    def figure(self) -> str | None:
        """What a number may be read from: ``text`` where nothing is marked,
        what stands before a mark that can only be a footnote's (a star, a
        dagger, ``§``, ``#``, ``a`` or ``b``), and ``None`` else: so
        for every raised or lowered digit, which may be a power, pence or a
        note's number, and for struck text, so that a strike wrongly seen never
        chooses an amount. A number is never read from ``text`` itself."""
        return figure_of(self.text, self.parts)

    @property
    def plain(self) -> str:
        """``text`` without a mark raised at its end, as a label or a heading is
        compared."""
        return unfootnoted(self.text, self.parts)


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

    tables: int = 1
    """How many tables of HTML were read as this one: the rows of tables that
    stand one after another are read into one grid."""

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
    parts: tuple[Part, ...] = ()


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


def _read(pieces: Sequence[Part]) -> tuple[str, tuple[Part, ...]]:
    """The text of the ``pieces`` of a cell or a caption, and its parts if
    anything in it is marked."""
    # Most cells hold nothing that could mark them, and are not looked through.
    marked = any(piece.position or piece.struck for piece in pieces) or (
        may_hold_a_mark("".join(piece.text for piece in pieces))
    )
    parts = parts_of(pieces) if marked else ()
    if not parts:
        joined = "".join(piece.text for piece in pieces).strip(" \t\n\f\r")
        return _SPACE.sub(_one_space, joined), ()
    spaced = [replace(part, text=_SPACE.sub(_one_space, part.text)) for part in parts]
    spaced[0] = replace(spaced[0], text=spaced[0].text.lstrip(" \n"))
    spaced[-1] = replace(spaced[-1], text=spaced[-1].text.rstrip(" \n"))
    kept = tuple(part for part in spaced if part.text)
    return written(kept), kept


_MARK_NAMES = frozenset({"sup", "sub", "s", "del", "strike"})
# A mark's tag, as the reduced table and a Markdown table have it.
_MARK_TAG = re.compile(r"<(/?)(sup|sub|s|del|strike)(?:\s[^<>]*)?>", re.IGNORECASE)
_STRUCK = frozenset({"s", "del", "strike"})


class _Marks:
    """The mark tags that are open, and what they make of the text in them."""

    def __init__(self) -> None:
        # Counted, so that any depth of tags takes no longer.
        self._open: Counter[str] = Counter()
        self._last = "sup"  # Which of ``sup`` and ``sub`` opened last.

    def tag(self, name: str, closing: bool) -> None:
        if closing:
            if self._open[name]:
                self._open[name] -= 1
            return
        self._open[name] += 1
        if name in ("sup", "sub"):
            self._last = name

    def piece(self, text: str) -> Part:
        if not self._open:  # No mark has been opened.
            return Part(text)
        raised, lowered = self._open["sup"], self._open["sub"]
        position: Position | None = None
        if raised and (not lowered or self._last == "sup"):
            position = "raised"
        elif lowered:
            position = "lowered"
        return Part(text, position, struck=any(self._open[name] for name in _STRUCK))


# A pair of mark tags that holds nothing but space.
_EMPTY_MARK = re.compile(r"<(sup|sub|s|del|strike)>(\s*)</\1>", re.IGNORECASE)
# The tags of emphasis that a mark in a Markdown table may hold.
_EMPHASIS = re.compile(r"</?(?:b|i|em|strong)>", re.IGNORECASE)


def _unmarked_gap(found: re.Match[str]) -> str:
    """What stands for an empty pair of mark tags: what it held, or between two
    digits a line break, so that it does not join them."""
    before = found.string[found.start() - 1 : found.start()]
    after = found.string[found.end() : found.end() + 1]
    return "\n" if before.isdigit() and after.isdigit() else found[2]


def _tagged(text: str) -> list[Part]:
    """The pieces of a field of a Markdown table, whose tags mark them."""
    text = _EMPTY_MARK.sub(_unmarked_gap, text)
    marks = _Marks()
    pieces: list[Part] = []
    end = 0
    for found in _MARK_TAG.finditer(text):
        pieces.append(marks.piece(text[end : found.start()]))
        marks.tag(found[2].lower(), closing=bool(found[1]))
        end = found.end()
    pieces.append(marks.piece(text[end:]))
    # What a mark holds is read through its entities and its emphasis.
    return [
        replace(piece, text=unescape(_EMPHASIS.sub("", piece.text)))
        if piece.position or piece.struck
        else piece
        for piece in pieces
    ]


class _Rows(HTMLParser):
    """The rows of the outermost table of what ``reduce_table_html`` wrote.

    A table inside a cell is part of that cell's text.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[_Written]] = []
        self.caption: list[Part] = []
        # Runs of lines, each run up to the next cell, each line in its pieces.
        self.outside: list[list[list[Part]]] = []
        self._run_open = False
        self._line_open = False
        self._marks = _Marks()
        self._tables = 0
        # The outermost tables so far, and those of them that hold a cell.
        self._outermost = 0
        self.holding: set[int] = set()
        self._in_head = False
        self._in_caption = False
        self._row_open = False
        # The cell being read: its attributes and the pieces of its text.
        self._cell: tuple[int, int, bool] | None = None
        self._pieces: list[Part] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _MARK_NAMES:
            self._marks.tag(tag, closing=False)
            return
        self._line_open = False
        if tag in ("td", "th", "caption"):
            self._run_open = False
        if tag == "table":
            self._tables += 1
            if self._tables == 1:
                self._outermost += 1
        if self._tables > 1:
            # A table inside a cell: its cells stay apart.
            self._pieces.append(Part("\n"))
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
            self.holding.add(self._outermost)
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
        if tag in _MARK_NAMES:
            self._marks.tag(tag, closing=True)
            return
        self._line_open = False
        if tag == "table":
            self._tables -= 1
        if self._tables > 1 or (tag == "table" and self._tables == 1):
            self._pieces.append(Part("\n"))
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
        piece = self._marks.piece(data)
        if self._in_caption:
            self.caption.append(piece)
        elif self._cell is not None:
            self._pieces.append(piece)
        elif data.strip():
            if not self._run_open:
                self.outside.append([])
                self._run_open = True
                self._line_open = False
            if not self._line_open:
                self.outside[-1].append([])
                self._line_open = True
            self.outside[-1][-1].append(piece)

    def _end_cell(self) -> None:
        if self._cell is not None:
            row_span, column_span, header = self._cell
            text, parts = _read(self._pieces)
            self.rows[-1].append(_Written(text, row_span, column_span, header, parts))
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
        tables=max(len(parser.holding), 1),
        caption=_SPACE.sub(" ", _read(parser.caption)[0]).strip(),
        left_out=tuple(
            "\n".join(_SPACE.sub(" ", _read(line)[0]).strip() for line in run)
            for run in parser.outside
        ),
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


def _markdown_cell(field: str, *, header: bool) -> _Written:
    text, parts = _read(_tagged(field))
    # A field with no mark is as written, its tags among it.
    return _Written(text if parts else field, 1, 1, header, parts)


def markdown_table_lines(
    lines: Sequence[str], start: int = 0
) -> tuple[int, int] | None:
    """Where the first table of ``lines`` of Markdown, from ``start`` on, starts,
    and the line after its last; ``None`` if they hold none."""
    for at in range(start, len(lines) - 1):
        line = lines[at].strip()
        if "|" in line and all(
            map(_DELIMITER_CELL.fullmatch, _fields(lines[at + 1].strip()))
        ):
            break
    else:
        return None
    end = at + 2
    while end < len(lines) and "|" in lines[end] and end - at - 2 <= MAX_ROWS:
        end += 1
    return at, end


def _from_markdown(markdown: str) -> Table | None:
    lines = [line.strip() for line in markdown.split("\n")]
    found = markdown_table_lines(lines)
    if found is None:
        return None
    at, end = found
    body = lines[at + 2 : end]
    rows = [
        [_markdown_cell(field, header=number == 0) for field in _fields(line)]
        for number, line in enumerate([lines[at], *body])
    ]
    # The line between the header and the body is the table's syntax.
    runs = [*_runs(lines[:at]), *_runs(lines[end:])]
    return _placed(rows, caption="", left_out=tuple(runs))


# The most places that the rows above are followed into, so that a span of
# thousands in every row takes no longer than a table of as many cells.
_MOST_FOLLOWED = 10 * MAX_COLUMNS


@dataclass(frozen=True)
class TableLines:
    """The text of a table that is not laid out, however large it is."""

    before: tuple[str, ...]
    """The runs of lines that are in no cell and not in the caption."""

    caption: str

    rows: tuple[str, ...]
    """A line for each row that has a cell, a tab between two places: a cell
    that spans leaves the places it covers empty, so what stands after it stays
    in its column. Each cell's text is as ``read_table`` says it, its marks
    among it."""


def read_lines(text: str, text_format: TextFormat) -> TableLines:
    """The lines of the tables of ``text``. No limit of ``read_table`` holds."""
    if text_format is TextFormat.HTML:
        parser = _Rows()
        parser.feed(reduce_table_html(text))
        parser.close()
        return TableLines(
            before=tuple(
                "\n".join(_SPACE.sub(" ", _read(line)[0]).strip() for line in run)
                for run in parser.outside
            ),
            caption=_SPACE.sub(" ", _read(parser.caption)[0]).strip(),
            rows=tuple(_lines_of(parser.rows)),
        )
    before: list[str] = []
    rows: list[str] = []
    # Of the table being read: its lines so far, and whether the line under
    # its headings has been passed over. No other line of dashes is one.
    seen, passed = 0, False
    for line in text.split("\n"):
        if "|" not in line:
            if line.strip():
                before.append(line.strip())
            seen, passed = 0, False
            continue
        fields = _fields(line)
        seen += 1
        if seen > 1 and not passed and all(map(_DELIMITER_CELL.fullmatch, fields)):
            passed = True
        else:
            cells = [_markdown_cell(field, header=False).text for field in fields]
            rows.append("\t".join(cells))
    return TableLines(tuple(before), "", tuple(rows))


def _lines_of(rows: Sequence[Sequence[_Written]]) -> list[str]:
    made: list[str] = []
    # By column, how many rows a cell from above covers there yet.
    covered: dict[int, int] = {}
    for given in rows:
        places: list[str] = []
        below: dict[int, int] = {}
        for cell in given:
            while len(places) in covered and len(places) < _MOST_FOLLOWED:
                places.append("")
            start = len(places)
            places.append(cell.text.replace("\n", " "))
            wide = min(cell.column_span, max(_MOST_FOLLOWED - start, 1))
            places += [""] * (wide - 1)
            if cell.row_span > 1 and start + wide <= _MOST_FOLLOWED:
                below |= dict.fromkeys(range(start, start + wide), cell.row_span - 1)
        covered = {at: left - 1 for at, left in covered.items() if left > 1} | below
        if given:
            made.append("\t".join(places).rstrip("\t"))
    return made


def _placed(
    rows: Sequence[Sequence[_Written]],
    *,
    caption: str,
    left_out: tuple[str, ...],
    tables: int = 1,
) -> Table | None:
    """The table of ``rows``, each cell in the first place of its row that no
    cell from above covers."""
    if not any(rows) or len(rows) > MAX_ROWS:
        return None
    covered: set[tuple[int, int]] = set()
    cells: list[Cell] = []
    overhanging: list[int] = []
    clipped: list[int] = []
    for row, given in enumerate(rows):
        column = 0
        for cell in given:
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
                Cell(
                    row,
                    column,
                    row_span,
                    column_span,
                    cell.text,
                    cell.header,
                    cell.parts,
                )
            )
            column += column_span
    header_rows = 0
    for given in rows:
        if not given or not all(cell.header for cell in given):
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
        tables=tables,
    )
