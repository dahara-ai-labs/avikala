r"""What was read on a page, made into the blocks the browser shows (C310).

Text is data and never markup: an element's text becomes runs of text and of math,
code and LaTeX are kept as they are, and nothing of a result is parsed as HTML or
Markdown. Which text is math is the pipeline's own rule (docs/pipeline.md, "Which
text is math"): ``\(…\)``, ``\[…\]``, ``$$…$$`` and its two kinds of single-dollar
span.

A table, written as HTML or as Markdown, is read by ``read_table``, the one
function that reads tables in the whole project, so that a cell has the same row
and column here as in a check. It is drawn as a grid only where the grid holds all
of the text: what it leaves out is shown as well, or else the table as it was read.
A page read whole (a single-stage recogniser's one element for a page, C325) is one
element, marked ``whole_page``, with a block for each part of its text
(``split.py``).
"""

import gc
import re
import threading
from collections import Counter
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from html import unescape
from html.parser import HTMLParser

from slm_ocr.pipeline.normalisation import SPACED_SPAN, TIGHT_SPAN
from slm_ocr.pipeline.table_grid import MAX_CHARACTERS, Table, read_table
from slm_ocr.result import Element as Read
from slm_ocr.result import ElementStatus, ElementType, Result, TextFormat
from slm_ocr_app.shapes import (
    Block,
    Cell,
    CodeBlock,
    Element,
    FormulaBlock,
    MathRun,
    Page,
    SourceBlock,
    TableBlock,
    TextBlock,
    TextRun,
    written,
)
from slm_ocr_app.shapes import Table as Grid
from slm_ocr_app.split import Code, Formula, Heading, Paragraph, Part, TableText, split

# Read in this order: an escaped character opens nothing.
_SPANS = re.compile(
    rf"""
      \\\( (?P<round> (?: \\ [^()] | [^\\] )*? ) \\\)
    | \\\[ (?P<square> (?: \\ [^\[\]] | [^\\] )*? ) \\\]
    | \\.
    | \$\$ (?P<double> (?: \\. | [^\\$] | \$(?!\$) )+? ) \$\$
    | (?P<single> {TIGHT_SPAN} | {SPACED_SPAN} )
    """,
    re.VERBOSE | re.DOTALL,
)

_NO_GRID = "This table cannot be read as a grid, so it is shown as it was read."
_TOO_LARGE = (
    "This table is too large to be drawn as a grid, so it is shown as it was read."
)
_MORE = "This table holds more than its cells, so it is shown as it was read."


def runs(text: str) -> list[TextRun | MathRun]:
    """``text`` as runs of text and of math, without the math's delimiters."""
    # Every kind of math starts with one of these, and most text has neither.
    if "$" not in text and "\\" not in text:
        return [TextRun(text=text)] if text else []
    made: list[TextRun | MathRun] = []
    written = 0
    for span in _SPANS.finditer(text):
        math = span["round"] or span["square"] or span["double"]
        if span["single"]:
            math = span["single"][1:-1]
        if math is None:
            continue
        if span.start() > written:
            made.append(TextRun(text=text[written : span.start()]))
        made.append(MathRun(math=math))
        written = span.end()
    if written < len(text):
        made.append(TextRun(text=text[written:]))
    return made


def text_block(text: str, heading: int | None = None) -> TextBlock:
    """``text`` as a block, with its source where its runs are not it."""
    parts = runs(text)
    source = None if written(parts) == text else text
    return TextBlock(kind="text", heading=heading, runs=parts, source=source)


# The tags and attributes of a table and of the text in its cells. A grid shows the
# text and drops the markup; a table that holds any other markup is shown as read,
# so that nothing of it goes unseen.
_TABLE_MARKUP = frozenset(
    {
        "table",
        "caption",
        "colgroup",
        "col",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "th",
        "td",
        "br",
        "b",
        "strong",
        "i",
        "em",
        "u",
        "s",
        "sup",
        "sub",
        "p",
        "span",
        "div",
    }
)
_TABLE_ATTRIBUTES = frozenset(
    {
        "colspan",
        "rowspan",
        "align",
        "valign",
        "width",
        "height",
        "border",
        "cellpadding",
        "cellspacing",
        "scope",
    }
)


# A tag as the pipeline writes a table's, and as most others do: of that markup, a
# table's text is what is left, which is found far faster than by parsing it.
_PLAIN_TAG = re.compile(
    rf"""</?(?:{"|".join(sorted(_TABLE_MARKUP))})
    (?:\ (?:{"|".join(sorted(_TABLE_ATTRIBUTES))})="[^"<>]*")*/?>""",
    re.VERBOSE,
)


class _Markup(HTMLParser):
    """The text of a table's HTML, and whether it holds anything but a table."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.letters: Counter[str] = Counter()
        self.other = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _TABLE_MARKUP or any(
            name not in _TABLE_ATTRIBUTES for name, _ in attrs
        ):
            self.other = True

    def handle_data(self, data: str) -> None:
        self.letters.update("".join(data.split()))

    def handle_comment(self, data: str) -> None:
        self.other = True

    def handle_decl(self, decl: str) -> None:
        self.other = True

    def handle_pi(self, data: str) -> None:
        self.other = True

    def unknown_decl(self, data: str) -> None:
        self.other = True


def _holds_all(html: str, table: Table) -> bool:
    """Whether the grid shows all of the text of ``html``, which holds nothing
    but a table."""
    left = _PLAIN_TAG.sub(" ", html)
    if "<" in left:
        markup = _Markup()
        markup.feed(html)
        markup.close()
        if markup.other:
            return False
        letters = markup.letters
    else:
        letters = Counter("".join(unescape(left).split()))
    shown = Counter(
        "".join("".join([table.caption, *(cell.text for cell in table.cells)]).split())
    )
    return not letters - shown


def _grid(table: Table) -> TableBlock:
    """``table`` as the block the browser draws, counted from 1."""
    return TableBlock(
        kind="table",
        table=Grid(
            rows=table.row_count,
            columns=table.column_count,
            header_rows=table.header_rows,
            caption=table.caption or None,
            cells=[
                Cell(
                    row=cell.row + 1,
                    column=cell.column + 1,
                    text=cell.text,
                    header=cell.header or None,
                    row_span=cell.row_span if cell.row_span > 1 else None,
                    column_span=cell.column_span if cell.column_span > 1 else None,
                )
                for cell in table.cells
            ],
        ),
    )


def _as_read(text: str, why: str) -> SourceBlock:
    return SourceBlock(kind="source", text=text, why=why)


def _part(part: Part) -> Block:
    """One part of a text that was split, as a block."""
    match part:
        case Heading(level=level, text=text):
            return text_block(text, level)
        case Code(text=text):
            return CodeBlock(kind="code", text=text)
        case Formula(latex=latex):
            return FormulaBlock(kind="formula", latex=latex)
        case TableText(source, text_format):
            table = read_table(source, text_format)
            if table is None:
                return _as_read(source, _NO_GRID)
            if text_format is TextFormat.HTML and not _holds_all(source, table):
                return _as_read(source, _MORE)
            return _grid(table)
        case Paragraph(source):
            return text_block(source)


def _parts(text: str) -> list[Block]:
    return [_part(part) for part in split(text)]


def _table(text: str, text_format: TextFormat) -> list[Block]:
    """A table element's text: its grid, and what stands after the table. The grid
    is the first block, as a check and a correction take it to be, so text ahead of
    the table is put in its caption, as the pipeline does with that of an HTML
    table."""
    table = read_table(text, text_format)
    if table is None:
        why = _TOO_LARGE if len(text) > MAX_CHARACTERS else _NO_GRID
        return [_as_read(text, why)]
    grid = _grid(table)
    if text_format is TextFormat.HTML and _holds_all(text, table):
        return [grid]
    parts = split(text)
    at = next(
        (at for at, part in enumerate(parts) if isinstance(part, TableText)), None
    )
    # The table that was read stands whole among them, after nothing but lines of
    # text, or nothing is cut up.
    ahead = [] if at is None else parts[:at]
    if (
        at is None
        or _part(parts[at]) != grid
        or not all(isinstance(part, Paragraph) for part in ahead)
    ):
        return [_as_read(text, _MORE)]
    if ahead:
        said = " ".join(" ".join(part.source.split()) for part in ahead)
        caption = f"{said} {table.caption}".strip()
        grid = grid.model_copy(
            update={"table": grid.table.model_copy(update={"caption": caption})}
        )
    return [grid, *(_part(part) for part in parts[at + 1 :])]


def _whole_page(element: Read) -> bool:
    """Whether the element is a whole page read at once: it has no region, so no
    layout label, and its box is the page's."""
    return (
        element.layout_label is None
        and element.type is ElementType.OTHER
        and element.bounding_box == (0, 0, 1, 1)
    )


def _blocks(element: Read, whole: bool) -> list[Block]:
    text = element.text
    if not text:
        return []
    if whole:
        return _parts(text)
    if element.type is ElementType.TABLE or (
        element.text_format is TextFormat.HTML and text.startswith("<table")
    ):
        return _table(text, element.text_format or TextFormat.HTML)
    if element.type is ElementType.FORMULA or element.text_format is TextFormat.LATEX:
        return [FormulaBlock(kind="formula", latex=text)]
    if element.type is ElementType.CODE:
        return [CodeBlock(kind="code", text=text)]
    if element.text_format is TextFormat.MARKDOWN:
        # Of no known type: its text can hold what a page's can.
        return _parts(text)
    return [text_block(text)]


def _element(element: Read) -> Element:
    whole = _whole_page(element)
    failed = element.status is ElementStatus.FAILED
    # Made without checking it again: the result was checked as it was read, and a
    # page may hold a hundred thousand elements.
    return Element.model_construct(
        id=element.id,
        type=element.type.value,
        label=element.layout_label,
        box=list(element.bounding_box),
        status="failed" if failed else "succeeded",
        error=element.error.message if element.error else None,
        whole_page=True if whole else None,
        blocks=[] if failed else _blocks(element, whole),
    )


def by_page(result: Result) -> list[list[Read]]:
    """The elements of each page, in reading order."""
    pages: list[list[Read]] = [[] for _ in result.pages]
    for element in sorted(result.elements, key=lambda one: one.reading_order):
        pages[element.page - 1].append(element)
    return pages


class _Pauses:
    """How many are making objects now, so that the last to be done turns the
    collector on again, whichever began first."""

    lock = threading.Lock()
    open = 0
    was_enabled = False


@contextmanager
def uncollected() -> Generator[None]:
    """Without the collector of reference cycles, while very many objects are made
    that hold none: for a result of a hundred thousand elements it is most of the
    time it takes."""
    with _Pauses.lock:
        if not _Pauses.open:
            _Pauses.was_enabled = gc.isenabled()
            gc.disable()
        _Pauses.open += 1
    try:
        yield
    finally:
        with _Pauses.lock:
            _Pauses.open -= 1
            if not _Pauses.open and _Pauses.was_enabled:
                gc.enable()


def page_of(number: int, elements: Sequence[Read]) -> Page:
    """Page ``number``, holding these elements of a result, in reading order."""
    with uncollected():
        return Page.model_construct(
            number=number,
            elements=[_element(element) for element in elements],
            findings=[],
        )
