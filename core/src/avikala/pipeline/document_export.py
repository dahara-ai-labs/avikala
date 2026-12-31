r"""What a document written as HTML or as a Word file holds (#386).

``blocks`` gives it, piece by piece, to ``export_html`` and ``export_docx``, so
that the two say the same. It follows the Markdown writer (``markdown``): the
elements it shows, in its order, with its lines for what was not read or is in
doubt, and with each character that is not seen written by its number. A part
that failed, which the Markdown says in a comment only, is said in words.

A table is taken in one place, ``_tables_of``: it is read as ``table_grid``
reads it, and one that is past a limit there, or past ``MAX_CELLS`` of the
document, is given as its lines of text.

The text of a document is untrusted. Nothing here is markup: the writers escape
every text.
"""

import io
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from html import unescape
from itertools import accumulate

from PIL import Image

from avikala.pipeline._table_html import reduce_table_html
from avikala.pipeline.export import ExportError
from avikala.pipeline.figure_lines import (
    COLUMN_CHECK,
    END_OF_LETTERING,
    FOOTNOTE,
    FURNITURE_LETTERING_ELSEWHERE,
    FURNITURE_NOT_READ,
    FURNITURE_READING_FAILED,
    LANGUAGE_CHECK,
    LATIN_LINE,
    LATIN_ONLY,
    LETTERING_FOLLOWS,
    NOT_READ,
    NOTE_NOT_READ,
    READING_FAILED,
    SCRIPT_STATE,
    SIDE_TEXT,
    column_line,
    defused,
    figure_kind,
    figure_line,
    note_marker,
    print_line,
    script_line,
)
from avikala.pipeline.markdown import (
    closed_at,
    is_furniture_picture,
    is_kept_table,
    is_note,
    item_column,
    one_line,
    shown_characters,
    shown_elements,
    table_ends,
)
from avikala.pipeline.normalisation import without_math_delimiters
from avikala.pipeline.table_grid import Cell, Table, markdown_table_lines, read_table
from avikala.pipeline.table_marks import Part
from avikala.pipeline.tables import heading_rows
from avikala.result import (
    Check,
    Element,
    ElementStatus,
    ElementType,
    Finding,
    FindingKind,
    Result,
    TextFormat,
)

MAX_ELEMENTS = 100_000
MAX_CHARACTERS = 20_000_000
"""Of the elements' texts together. A page holds a few thousand."""

MAX_CELLS = 250_000
"""The rows times the columns of the tables laid out, together, as many as a
workbook takes. Tables past it are given as their lines of text."""

MAX_BYTES = 1_000_000_000
"""Of a file, where the caller asks for no other limit."""

TOO_LARGE = "This table is too large to lay out as a table. Its text follows."

# What XML and HTML cannot hold and `shown_characters` leaves: halves of a
# character, and two that are none.
_NO_CHARACTER = re.compile("[\ud800-\udfff\ufffe\uffff]")

_LANGUAGE_TAG = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*")


@dataclass(frozen=True)
class Heading:
    level: int
    text: str


@dataclass(frozen=True)
class Paragraph:
    text: str
    caption: bool = False


@dataclass(frozen=True)
class Note:
    """A footnote or side text, after its marker."""

    marker: str
    text: str


@dataclass(frozen=True)
class Line:
    """What the file says of itself, not what was read."""

    text: str
    kind: str = "line"
    """``top`` at the head of the file, ``page`` where a page begins, else
    ``line``."""


@dataclass(frozen=True)
class ListItem:
    text: str
    level: int = 0
    number: int | None = None
    """``None`` for an item with a bullet."""


@dataclass(frozen=True)
class Code:
    text: str


@dataclass(frozen=True)
class Formula:
    text: str
    """Its LaTeX, without delimiters."""


@dataclass(frozen=True)
class Plain:
    """Lines whose spaces and tabs are kept: a table that is not laid out."""

    text: str


@dataclass(frozen=True)
class Grid:
    table: Table
    head: int
    """The rows at the top that are repeated on each printed page. No cell runs
    from them into the rows below."""


@dataclass(frozen=True)
class Picture:
    """Where the picture of an element goes, if the caller has one of it."""

    element_id: str
    description: str
    width: float
    """Of the element, as a fraction of its page's."""


@dataclass(frozen=True)
class PageBreak:
    pass


type Block = (
    Heading
    | Paragraph
    | Note
    | Line
    | ListItem
    | Code
    | Formula
    | Plain
    | Grid
    | Picture
    | PageBreak
)


def refusal(source: Result | Iterable[Element]) -> str:
    """Why ``source`` is more than one file takes; nothing where it is not. It
    reads no table, so it is cheap to ask."""
    elements = source.elements if isinstance(source, Result) else tuple(source)
    if len(elements) > MAX_ELEMENTS:
        return (
            f"the document has more than {MAX_ELEMENTS:,} elements, which is more "
            "than one file takes"
        )
    if sum(len(element.text or "") for element in elements) > MAX_CHARACTERS:
        return (
            f"the document has more than {MAX_CHARACTERS:,} characters of text, "
            "which is more than one file takes"
        )
    return ""


def language_tag(language: str | None) -> str | None:
    """``language``, checked: a tag such as ``hi`` or ``pa-IN``."""
    if language is not None and not _LANGUAGE_TAG.fullmatch(language):
        raise ValueError("language must be a language tag, such as hi")
    return language


def picture_size(data: bytes) -> tuple[str, int, int]:
    """The kind, ``png`` or ``jpeg``, and the width and height in pixels of the
    picture ``data``."""
    kinds = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpeg"}
    kind = next((name for sign, name in kinds.items() if data.startswith(sign)), None)
    if kind is not None:
        try:
            with Image.open(io.BytesIO(data)) as picture:
                return kind, picture.width, picture.height
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
    raise ValueError("a picture must be a PNG or JPEG that can be read")


def is_right_to_left(text: str) -> bool:
    """Whether the first letter of ``text`` that has a direction is read from
    the right."""
    for character in text:
        direction = unicodedata.bidirectional(character)
        if direction in ("L", "R", "AL"):
            return direction != "L"
    return False


def said(text: str) -> str:
    """``text`` that the file or a caller says, as it is written."""
    return _NO_CHARACTER.sub("\ufffd", shown_characters(text))


def blocks(
    source: Result | Iterable[Element],
    *,
    findings: Iterable[Finding] | None,
    checks: Iterable[Check] | None,
    notes: Sequence[str],
    after: Mapping[str, Sequence[str]] | None,
    page_breaks: bool,
    page_labels: bool,
) -> Iterator[Block]:
    """What a file of ``source`` holds, in order. ``findings`` and ``checks`` are
    a result's own where none are given. Raises ``ExportError`` for more than a
    file takes, before anything is given."""
    if isinstance(source, Result):
        elements = source.elements
        findings = source.findings if findings is None else findings
        checks = source.checks if checks is None else checks
    else:
        elements = tuple(source)
    if why := refusal(elements):
        raise ExportError(why)
    made = _Document(tuple(findings or ()), tuple(checks or ()), after or {})
    return made.of(elements, notes, page_breaks=page_breaks, page_labels=page_labels)


class _Document:
    def __init__(
        self,
        findings: Sequence[Finding],
        checks: Sequence[Check],
        after: Mapping[str, Sequence[str]],
    ) -> None:
        self._short = {
            found.element
            for found in findings
            if found.check == COLUMN_CHECK and found.kind is FindingKind.DOUBTFUL
        }
        self._language_named = any(check.id == LANGUAGE_CHECK for check in checks)
        of_language = [found for found in findings if found.check == LANGUAGE_CHECK]
        self._other_script = {found.element for found in of_language if found.element}
        self._latin = any(found.rule == LATIN_ONLY for found in of_language)
        self._after = after
        self._cells = 0

    def of(
        self,
        elements: Iterable[Element],
        notes: Sequence[str],
        *,
        page_breaks: bool,
        page_labels: bool,
    ) -> Iterator[Block]:
        for note in notes:
            yield Line(said(note), "top")
        if self._latin:
            yield Line(LATIN_LINE)  # Of the whole document, so above it all.
        yield from self._said_under("")
        shown = shown_elements(elements)
        page = 0
        for place, element in enumerate(shown):
            if element.page > page:
                if page_breaks and page:
                    yield PageBreak()
                page = element.page
                if page_labels:
                    yield Line(f"Page {page}", "page")
            if is_furniture_picture(element):
                yield _picture(element, shown, place)
                yield _furniture_line(element)
            elif is_note(element):
                yield from self._note(element)
            else:
                yield from self._element(element, shown, place)
            if not is_furniture_picture(element) and (line := print_line(element)):
                yield Line(line)
            if element.id in self._short:
                yield Line(column_line(element))
            if element.id in self._other_script and not is_note(element):
                yield Line(script_line(element))
            yield from self._said_under(element.id)

    def _said_under(self, key: str) -> Iterator[Block]:
        for line in self._after.get(key, ()):
            yield Line(said(line))

    def _element(
        self, element: Element, shown: Sequence[Element], place: int
    ) -> Iterator[Block]:
        figure = element.type is ElementType.FIGURE
        if figure:
            yield _picture(element, shown, place)
        if element.status is ElementStatus.FAILED:
            if figure:
                yield Line(figure_line(element, READING_FAILED))
            elif print_line(element) is None:
                yield Line(_not_read(element))
            return
        read = list(self._read(element))
        if not figure:
            yield from read
        elif read:
            yield Line(figure_line(element, LETTERING_FOLLOWS))
            yield from read
            yield Line(figure_line(element, END_OF_LETTERING))
        else:
            yield Line(figure_line(element, NOT_READ))

    def _note(self, note: Element) -> Iterator[Block]:
        kind = SIDE_TEXT if note.layout_label == "aside_text" else FOOTNOTE
        if note.status is ElementStatus.FAILED:
            # The line of print that was not read says it where there is one.
            if print_line(note) is None:
                yield Line(note_marker(note, kind, NOTE_NOT_READ))
            return
        state = SCRIPT_STATE if note.id in self._other_script else None
        marker = note_marker(note, kind, state)
        if note.text_format is not None or note.type in (
            ElementType.CODE,
            ElementType.FORMULA,
        ):
            if read := list(self._read(note)):
                yield Line(marker)
                yield from read
        elif text := one_line(_lines(note.text or "")):
            yield Note(marker, self._clean(text))

    def _read(self, element: Element) -> Iterator[Block]:
        """What was read of ``element``, as ``markdown`` takes it."""
        text = _lines(element.text or "")
        if not text.strip():
            return
        if element.type is ElementType.CODE:
            yield Code(self._clean(text.removesuffix("\n")))
            return
        text = text.strip()
        match element.type, element.text_format:
            case ElementType.FORMULA, _:
                yield Formula(self._clean(text))
            case _, TextFormat.LATEX:
                yield Formula(self._clean(without_math_delimiters(text)))
            case _, TextFormat.HTML:
                table = re.sub(r"\n[ \t]*(?=\n)", "", text)
                if is_kept_table(table):
                    yield from self._tables_of(table)
                else:
                    yield Paragraph(self._clean(text))
            case ElementType.TABLE, TextFormat.MARKDOWN:
                yield from self._markdown_tables(text)
            case ElementType.OTHER, TextFormat.MARKDOWN:
                yield from self._page(text)
            case ElementType.TITLE, _:
                yield Heading(1, self._clean(one_line(text)))
            case ElementType.SECTION_HEADING, _:
                yield Heading(2, self._clean(one_line(text)))
            case ElementType.LIST_ITEM, _:
                yield _item(self._clean(text))
            case ElementType.CAPTION, _:
                yield Paragraph(self._clean(text), caption=True)
            case _:
                yield Paragraph(self._clean(text))

    def _clean(self, text: str) -> str:
        """Recognised ``text`` as the Markdown writer writes it: what is not seen
        shown, and nothing in it that would pass for one of the file's lines."""
        return defused(said(text), language_named=self._language_named)[0]

    # Tables are taken here, and nowhere else.

    def _tables_of(self, html: str) -> Iterator[Block]:
        """The tables of ``html``, a table or several that the Markdown keeps,
        with the text between them."""
        done = 0
        for start, end in sorted(table_ends(html).items()):
            if start < done:
                continue  # A table inside another is part of its cell.
            yield from self._between(html[done:start])
            yield from self._table(html[start:end], TextFormat.HTML)
            done = end
        yield from self._between(html[done:])

    def _markdown_tables(self, markdown: str) -> Iterator[Block]:
        lines = markdown.split("\n")
        while (found := markdown_table_lines(lines)) is not None:
            start, end = found
            yield from self._paragraph("\n".join(lines[:start]))
            yield from self._table("\n".join(lines[start:end]), TextFormat.MARKDOWN)
            lines = lines[end:]
        yield from self._paragraph("\n".join(lines))

    def _table(self, source: str, text_format: TextFormat) -> Iterator[Block]:
        table = read_table(source, text_format)
        if table is not None:
            area = table.row_count * table.column_count
            if self._cells + area <= MAX_CELLS:
                self._cells += area
                # What is outside the cells stands before the table, as a
                # browser shows it.
                for piece in table.left_out:
                    yield from self._paragraph(piece)
                yield Grid(self._cleaned(table), _head(table))
                return
        text = _as_lines(source) if text_format is TextFormat.HTML else source
        if text:
            yield Line(TOO_LARGE)
            yield Plain(self._clean(text))

    def _cleaned(self, table: Table) -> Table:
        def cell(one: Cell) -> Cell:
            parts = tuple(
                Part(self._clean(part.text), part.position, part.struck)
                for part in one.parts
            )
            return replace(one, text=self._clean(one.text), parts=parts)

        return replace(
            table,
            caption=self._clean(table.caption),
            cells=tuple(map(cell, table.cells)),
        )

    def _between(self, html: str) -> Iterator[Block]:
        yield from self._paragraph(unescape(re.sub(r"<[^<>]*>", " ", html)))

    def _paragraph(self, text: str) -> Iterator[Block]:
        if text := text.strip():
            yield Paragraph(self._clean(text))

    # A whole page, from a single-stage recogniser.

    def _page(self, markdown: str) -> Iterator[Block]:
        """The headings, lists, tables, code and formulas of a page of
        Markdown, and its other lines as paragraphs."""
        lines = markdown.split("\n")
        offsets = list(accumulate((len(line) + 1 for line in lines), initial=0))
        ends = table_ends(markdown)
        run: list[str] = []  # Of the paragraph being read.
        item: int | None = None  # The content column of the list item being read.
        number = 0

        def paragraph() -> Iterator[Block]:
            if run:
                yield from self._paragraph(_unmarked("\n".join(run)))
                run.clear()

        while number < len(lines):
            line = lines[number]
            stripped = line.strip()
            end = ends.get(offsets[number])
            if end is not None:
                table = reduce_table_html(markdown[offsets[number] : end])
                if is_kept_table(table):
                    yield from paragraph()
                    yield from self._tables_of(table)
                    while offsets[number + 1] < end:
                        number += 1
                    rest = lines[number][end - offsets[number] :].lstrip(" \t")
                    if rest:  # What follows the table on its last line is read next.
                        offsets[number] += len(lines[number]) - len(rest)
                        lines[number] = rest
                    else:
                        number += 1
                    continue
            blank_before = number == 0 or not lines[number - 1].strip()
            item = item_column(line, item, after_blank=blank_before)
            if (closing := closed_at(lines, number, item)) is not None:
                yield from paragraph()
                indent = len(line) - len(line.lstrip())
                code = [one[indent:] for one in lines[number + 1 : closing]]
                yield Code(self._clean("\n".join(code)))
                number = closing + 1
                continue
            if stripped == "$$":
                close = next(
                    (
                        later
                        for later in range(number + 1, len(lines))
                        if lines[later].strip() == "$$"
                    ),
                    None,
                )
                if close is not None:
                    yield from paragraph()
                    latex = "\n".join(lines[number + 1 : close])
                    yield Formula(self._clean(latex))
                    number = close + 1
                    continue
            if "|" in line and markdown_table_lines(lines[number : number + 2]):
                last = number + 2
                while last < len(lines) and "|" in lines[last]:
                    last += 1
                yield from paragraph()
                yield from self._table(
                    "\n".join(lines[number:last]), TextFormat.MARKDOWN
                )
                number = last
                continue
            if heading := re.fullmatch(r" {0,3}(#{1,6})[ \t]+(.*)", line):
                yield from paragraph()
                words = re.sub(r"[ \t]+#+[ \t]*$", "", heading[2])
                yield Heading(len(heading[1]), self._clean(_unmarked(words).strip()))
            elif found := re.fullmatch(_LISTED, line):
                yield from paragraph()
                level = min(len(found[1]) // 2, 3)
                marker = found[2]
                number_of = int(marker[:-1]) if marker[:-1] else None
                text = self._clean(_unmarked(found[3]).strip())
                yield ListItem(text, level, number_of)
            elif not stripped:
                yield from paragraph()
            else:
                run.append(stripped)
            number += 1
        yield from paragraph()


_LISTED = r"([ \t]*)([-+*]|[0-9]{1,9}[.)])[ \t]+(.*)"


def _unmarked(markdown: str) -> str:
    """A line of a page's Markdown without the marks of emphasis and the
    backslashes that a renderer does not show; math is left as it is."""
    if "$" in markdown or "\\(" in markdown or "\\[" in markdown:
        return markdown
    markdown = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", markdown)
    return re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", markdown)


def _item(text: str) -> ListItem:
    """A list item, whose own marker a Markdown renderer takes for a list in
    the list."""
    found = re.match(r"(?:([0-9]{1,9})[.)]|[-+*]) +(?=\S)", text)
    if found is None:
        return ListItem(text)
    number = None if found[1] is None else int(found[1])
    return ListItem(text[found.end() :], number=number)


def _lines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _not_read(element: Element) -> str:
    """What is said of a part that failed, which the Markdown says in a comment
    only."""
    page = element.page
    if element.type is ElementType.TABLE:
        return f"A table on page {page} was not read."
    whole = element.bounding_box == (0.0, 0.0, 1.0, 1.0)
    if whole and element.type is ElementType.OTHER and element.layout_label is None:
        return f"Page {page} was not read."
    return f"A part of page {page} was not read."


def _furniture_line(element: Element) -> Line:
    if element.status is ElementStatus.FAILED:
        return Line(figure_line(element, FURNITURE_READING_FAILED))
    lettered = (element.text or "").strip()
    state = FURNITURE_LETTERING_ELSEWHERE if lettered else FURNITURE_NOT_READ
    return Line(figure_line(element, state))


def _picture(element: Element, shown: Sequence[Element], place: int) -> Picture:
    described = f"{figure_kind(element)} {element.id} on page {element.page}"
    # The caption just after or before it, if it has one.
    for beside in (*shown[place + 1 : place + 2], *shown[max(place - 1, 0) : place]):
        if beside.page == element.page and beside.type is ElementType.CAPTION:
            if caption := one_line(_lines(beside.text or "")):
                described += f": {said(caption)}"
            break
    x0, _, x1, _ = element.bounding_box
    return Picture(element.id, described, x1 - x0)


def _head(table: Table) -> int:
    """The rows of the head of ``table`` that no cell runs out of."""
    head = min(heading_rows(table), table.row_count)
    # The rows before which a cell from above runs on.
    crossed = {
        row
        for cell in table.cells
        for row in range(cell.row + 1, cell.row + cell.row_span)
    }
    while head in crossed:
        head -= 1
    return head


def _as_lines(html: str) -> str:
    """The text of the tables of ``html``, a line for each row and a tab between
    two cells."""
    html = reduce_table_html(html)
    html = re.sub(r"</t[dh]>\s*", "\t", html)
    html = re.sub(r"</(?:tr|caption)>", "\n", html)
    text = unescape(re.sub(r"<[^<>]*>", "", html))
    return "\n".join(
        line.rstrip(" \t") for line in text.split("\n") if line.strip(" \t")
    )
