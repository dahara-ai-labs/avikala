"""What a reader's output says, in one form for ``result.v1`` JSON and for
Markdown: the words of each page, the rows of its tables, its headings, its list
items and its marks.

Only what is form is made alike (``words``): spaces and line breaks, the variants
of a few characters, dot leaders and, by reading Markdown as Markdown, its marks.
Case, punctuation, digits and separators are compared as they are.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser

from markdown_it import MarkdownIt

from avikala.pipeline.figure_lines import (
    FIGURE_LINE,
    NOTE_MARKER,
    PRINT_LINE,
    TABLE_LINE,
)
from avikala.result import Element, ElementStatus, Result, TextFormat
from avikala_bench.failures.answers import Box

_VARIANTS = str.maketrans(
    {
        # Ligatures.
        "\ufb00": "ff",
        "\ufb01": "fi",
        "\ufb02": "fl",
        "\ufb03": "ffi",
        "\ufb04": "ffl",
        # Quotation marks and apostrophes.
        "\u2018": "'",
        "\u2019": "'",
        "\u201a": "'",
        "\u201b": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u201e": '"',
        "\u201f": '"',
        # Hyphens, dashes and the minus sign.
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u2026": "...",
        # What shows as nothing: the soft hyphen and zero-width characters.
        "\u00ad": None,
        "\u200b": None,
        "\u200c": None,
        "\u200d": None,
        "\ufeff": None,
    }
)

# Four or more dots, with or without spaces between them, as between the entry
# and the page number of a contents page. An ellipsis, three, is left alone.
_LEADERS = re.compile(r"(?:\.\s*){4,}|(?:\u00b7\s*){4,}")

LONGEST_LEADER = 300
"""More dots than a line of a page holds. A longer run is not a leader but a
reader that has lost its way, and is left in."""


def _leader(run: re.Match[str]) -> str:
    return " " if len("".join(run[0].split())) <= LONGEST_LEADER else run[0]


def words(text: str) -> list[str]:
    """``text`` as the words that are compared."""
    text = unicodedata.normalize("NFC", text).translate(_VARIANTS)
    return _LEADERS.sub(_leader, text).split()


@dataclass(frozen=True)
class Mark:
    """A part a reader says it did not read. ``result.v1`` gives its page and
    box; Markdown gives only its place among the words."""

    page: int | None = None
    box: Box | None = None
    position: int = 0


@dataclass(frozen=True)
class TableRow:
    cells: tuple[str, ...]
    """One for each column of the table; "" where a merged cell reaches."""

    start: int
    """The row's words are ``start`` to ``end`` of its page's words."""

    end: int
    head: bool = False
    """The markup says that the row is part of the table's head."""


@dataclass
class Reading:
    pages: dict[int | None, list[str]] = field(
        default_factory=dict[int | None, list[str]]
    )
    """The words of each page in reading order. Markdown says nothing of pages,
    so it has one, under ``None``."""

    tables: list[list[TableRow]] = field(default_factory=list[list[TableRow]])
    headings: list[tuple[int, tuple[str, ...]]] = field(
        default_factory=list[tuple[int, tuple[str, ...]]]
    )
    """Level and words."""

    items: list[tuple[int, tuple[str, ...]]] = field(
        default_factory=list[tuple[int, tuple[str, ...]]]
    )
    """Depth, 1 for the outermost list, and the item's own words."""

    marks: list[Mark] = field(default_factory=list[Mark])
    refused: bool = False
    """The reader said that it could not read the document at all."""

    @property
    def paged(self) -> bool:
        """Whether the reading says which page each word is on."""
        return None not in self.pages

    def on(self, page: int) -> list[str]:
        """The words a passage of page ``page`` is looked for in."""
        return self.pages.get(page if self.paged else None, [])

    def in_order(self) -> list[str]:
        return [
            word
            for _, page in sorted(self.pages.items(), key=lambda item: item[0] or 0)
            for word in page
        ]


@dataclass
class _Table:
    rows: list[TableRow] = field(default_factory=list[TableRow])
    cells: dict[int, str] = field(default_factory=dict[int, str])
    """The row being read, by column."""

    cell: tuple[int, int] | None = None
    """The column of the open cell, and where its words start."""

    reaching: dict[int, int] = field(default_factory=dict[int, int])
    """The rows still to come that a merged cell of an earlier row reaches into,
    by column."""

    column: int = 0
    width: int = 0
    start: int = 0
    open: bool = False
    in_head: bool = False
    """Inside ``thead``."""

    data: bool = False
    """The open row has a ``td``."""


# The tags at which a word ends.
_BLOCK_TAGS = (
    "p div h1 h2 h3 h4 h5 h6 ul ol li table thead tbody tfoot tr td th caption "
    "pre blockquote br hr"
)
_BLOCKS = frozenset(_BLOCK_TAGS.split())
_HEADINGS = frozenset(f"h{level}" for level in range(1, 7))

_MARK = re.compile(r"\s*element \S+ failed\s*")


def _span(value: str | None) -> int:
    return max(1, min(int(value), 1000)) if value and value.isdecimal() else 1


class _Html(HTMLParser):
    """Reads HTML, ours or what Markdown renders to, into ``reading``, as words
    of page ``page``."""

    def __init__(self, reading: Reading, page: int | None, *, marks: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.reading = reading
        self.words = reading.pages.setdefault(page, [])
        self.marks = marks
        self.text: list[str] = []
        self.tables: list[_Table] = []
        self.heading_start = 0
        # The number of the next item of each open list; None for a bullet list.
        self.lists: list[int | None] = []
        self.open_items: list[tuple[int, list[str]]] = []

    def flush(self) -> None:
        found = words("".join(self.text))
        self.text = []
        self.words += found
        if self.open_items:
            self.open_items[-1][1].extend(found)

    def handle_data(self, data: str) -> None:
        self.text.append(data)

    def handle_comment(self, data: str) -> None:
        if self.marks and _MARK.fullmatch(data):
            self.flush()
            self.reading.marks.append(Mark(position=len(self.words)))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _BLOCKS:
            return
        self.flush()
        values = dict(attrs)
        if tag == "table":
            self.tables.append(_Table())
        elif tag == "thead" and self.tables:
            self.tables[-1].in_head = True
        elif tag in ("tr", "td", "th") and self.tables:
            table = self.tables[-1]
            if tag == "tr" or not table.open:
                self._end_row(table)
                table.open, table.column, table.start = True, 0, len(self.words)
                table.data = False
            if tag != "tr":
                table.data = table.data or tag == "td"
                self._start_cell(table, values)
        elif tag in _HEADINGS:
            self.heading_start = len(self.words)
        elif tag in ("ul", "ol"):
            start = values.get("start")
            first = int(start) if start and start.isdecimal() else 1
            self.lists.append(first if tag == "ol" else None)
        elif tag == "li":
            if self.lists and (number := self.lists[-1]) is not None:
                # A printed number that Markdown takes as the list's own.
                self.words.append(f"{number}.")
                self.lists[-1] = number + 1
            self.open_items.append((max(1, len(self.lists)), []))

    def _start_cell(self, table: _Table, values: dict[str, str | None]) -> None:
        self._end_cell(table)  # HTML lets a cell go unclosed.
        while table.reaching.get(table.column, 0) > 0:
            table.column += 1
        across, down = _span(values.get("colspan")), _span(values.get("rowspan"))
        table.cell = (table.column, len(self.words))
        for column in range(table.column, table.column + across):
            if down > 1:
                # One more than the rows below, as the row's end takes one.
                table.reaching[column] = down
        table.column += across
        table.width = max(table.width, table.column)

    def handle_endtag(self, tag: str) -> None:
        if tag not in _BLOCKS:
            return
        self.flush()
        if tag in ("td", "th") and self.tables:
            self._end_cell(self.tables[-1])
        elif tag == "tr" and self.tables:
            self._end_row(self.tables[-1])
        elif tag == "thead" and self.tables:
            self._end_row(self.tables[-1])
            self.tables[-1].in_head = False
        elif tag == "table" and self.tables:
            self._end_table()
        elif tag in _HEADINGS:
            heading = tuple(self.words[self.heading_start :])
            self.reading.headings.append((int(tag[1]), heading))
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag == "li" and self.open_items:
            depth, own = self.open_items.pop()
            self.reading.items.append((depth, tuple(own)))

    def _end_cell(self, table: _Table) -> None:
        if table.cell:
            column, start = table.cell
            table.cells[column] = " ".join(self.words[start:])
            table.cell = None

    def _end_row(self, table: _Table) -> None:
        if not table.open:
            return
        self._end_cell(table)
        cells = tuple(table.cells.get(column, "") for column in range(table.width))
        head = table.in_head or not table.data
        table.rows.append(TableRow(cells, table.start, len(self.words), head))
        table.cells, table.open = {}, False
        table.reaching = {
            column: left - 1 for column, left in table.reaching.items() if left > 1
        }

    def _end_table(self) -> None:
        table = self.tables.pop()
        self._end_row(table)
        self.reading.tables.append(table.rows)

    def finish(self) -> None:
        self.close()
        self.flush()
        while self.tables:  # A table that was cut off is read as far as it goes.
            self._end_table()


def _read_html(
    reading: Reading, page: int | None, html: str, *, marks: bool = False
) -> None:
    parser = _Html(reading, page, marks=marks)
    parser.feed(html)
    parser.finish()


def _render(markdown: str) -> str:
    return MarkdownIt("commonmark", {"html": True}).enable("table").render(markdown)


# The lines that say where a figure stands, where print was not read, or that a
# table may have lost a column.
_ADDED_LINES = re.compile(f"{FIGURE_LINE}|{PRINT_LINE}|{TABLE_LINE}", re.MULTILINE)
# The markers of footnotes and side text, which stand before what was read.
_ADDED_MARKERS = re.compile(NOTE_MARKER, re.MULTILINE)


def from_markdown(markdown: str) -> Reading:
    """A reader's Markdown. Its marks are comments of the form
    ``<!-- element <id> failed -->``, as ``avikala parse`` writes. The lines it
    writes where a figure stands, where print was not read or under a table, and
    its markers of notes, are not words of the page."""
    reading = Reading()
    # In a marker's place stands a space that starts no list: "1." stays text.
    own = _ADDED_MARKERS.sub("&#32;", _ADDED_LINES.sub("", markdown))
    _read_html(reading, None, _render(own), marks=True)
    return reading


def _read_element(reading: Reading, element: Element) -> None:
    text = element.text or ""
    match element.text_format:
        case TextFormat.HTML:
            _read_html(reading, element.page, text)
        case TextFormat.MARKDOWN:
            _read_html(reading, element.page, _render(text))
        case _:
            reading.pages.setdefault(element.page, []).extend(words(text))


def from_result(result: Result) -> Reading:
    """A ``result.v1``. Its words are its elements', page furniture included, and
    its marks its failed elements. Heading levels and list depths are in its
    Markdown alone, so they are read from that."""
    reading = Reading()
    for element in sorted(result.elements, key=lambda one: one.reading_order):
        if element.status is ElementStatus.FAILED:
            reading.marks.append(Mark(element.page, element.bounding_box))
        else:
            _read_element(reading, element)
    outline = from_markdown(result.markdown)
    reading.headings, reading.items = outline.headings, outline.items
    return reading
