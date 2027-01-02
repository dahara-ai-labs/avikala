r"""What a document written as HTML or as a Word file holds (#386).

``blocks`` gives it, piece by piece, to ``export_html`` and ``export_docx``, so
that the two say the same. It follows the Markdown writer (``markdown``): the
elements it shows, in its order, with its lines for what was not read or is in
doubt, and with each character that is not seen written by its number. A part
that failed, which the Markdown says in a comment only, is said in words.

What a file says of itself is said for a person: it names a place by its page,
never by an element's ID, which stays in the Markdown.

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
from itertools import accumulate, pairwise

from PIL import Image

from avikala.pipeline._table_html import reduce_table_html
from avikala.pipeline.document_formulas import Latex, Math, inline, parse, simple
from avikala.pipeline.export import ExportError
from avikala.pipeline.figure_lines import (
    COLUMN_CHECK,
    LANGUAGE_CHECK,
    LATIN_LINE,
    LATIN_ONLY,
    LEFT_OUT,
    LEFT_OUT_IN_SEVERAL,
    SEVERAL_UNSURE,
    TOO_LITTLE_READ,
    UNSURE_CHECK,
    defused,
    figure_kind,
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
from avikala.pipeline.numbers import read_number
from avikala.pipeline.table_grid import (
    Cell,
    Table,
    markdown_table_lines,
    read_lines,
    read_table,
)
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

# What is said of a reading that may be wrong (#311), of a part under it, of a
# page at its head and of the document at its head.
UNSURE_PART_SAID = "The reader was not sure of this part. Compare it with the page."
UNSURE_PAGE_SAID = (
    "The reader was not sure of much of the text on page {}. Compare it with the page."
)
UNSURE_PARTS_SAID = (
    "The reader was not sure of several parts of page {}. Compare it with the page."
)
UNSURE_DOCUMENT_SAID = (
    "The reader was not sure of much of this document. Compare it with the pages."
)

LATEX_SAID = "Formulas set in a fixed-width face are LaTeX, as they were read."

_LONGEST_FIGURE = 40
# The mark of a credit or a debit, which stands with a figure.
_CREDIT = re.compile(r"\s?(?:CR|DR|Cr|Dr)$")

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
class PictureLine:
    """The line under a picture's place: ``above`` where the file has the
    picture there, else ``here``."""

    above: str
    here: str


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

    figures: frozenset[tuple[int, int]]
    """The cells, by row and column, that are set to the right: every figure,
    and the heading of a column that is mostly figures."""

    right_to_left: bool
    """Whether most of its words are read from the right."""


@dataclass(frozen=True)
class Picture:
    """Where the picture of an element goes, if the caller has one of it."""

    element_id: str
    description: str
    width: float
    """Of the element, as a fraction of its page's."""

    furniture: bool
    """Whether it is a picture of a page's header or footer."""


@dataclass(frozen=True)
class PageBreak:
    pass


type Block = (
    Heading
    | Paragraph
    | Note
    | Line
    | PictureLine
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


def _direction(text: str) -> bool | None:
    """Whether the first letter of ``text`` that has a direction is read from
    the right; ``None`` if it has none."""
    for character in text:
        direction = unicodedata.bidirectional(character)
        if direction in ("L", "R", "AL"):
            return direction != "L"
    return None


def is_right_to_left(text: str) -> bool:
    """Whether ``text`` is read from the right."""
    return _direction(text) is True


def has_direction(text: str) -> bool:
    """Whether ``text`` has a letter that says from which side it is read."""
    return _direction(text) is not None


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
    sets_maths: bool,
) -> Iterator[Block]:
    """What a file of ``source`` holds, in order. ``findings`` and ``checks`` are
    a result's own where none are given. ``sets_maths`` is whether the file sets
    what is more than sub- and superscripts, or shows its LaTeX. Raises
    ``ExportError`` for more than a file takes, before anything is given."""
    if isinstance(source, Result):
        elements = source.elements
        findings = source.findings if findings is None else findings
        checks = source.checks if checks is None else checks
    else:
        elements = tuple(source)
    if why := refusal(elements):
        raise ExportError(why)
    made = _Document(tuple(findings or ()), tuple(checks or ()), after or {})
    return _saying_latex(
        made.of(elements, notes, page_breaks=page_breaks, page_labels=page_labels),
        sets_maths=sets_maths,
    )


def _saying_latex(made: Iterator[Block], *, sets_maths: bool) -> Iterator[Block]:
    """``made``, with a line before the first formula that is shown as LaTeX."""
    said_already = False
    for block in made:
        if not said_already and _holds_latex(block, sets_maths=sets_maths):
            yield Line(LATEX_SAID)
            said_already = True
        yield block


def _holds_latex(block: Block, *, sets_maths: bool) -> bool:
    match block:
        case Formula():
            node = parse(block.text)
            return node is None or (not sets_maths and simple(node) is None)
        case Heading() | Paragraph() | ListItem() | Note():
            texts = [block.text]
        case Grid():
            cells = [one.text for one in block.table.cells if not one.parts]
            texts = [block.table.caption, *cells]
        case _:
            return False
    shown = Latex if sets_maths else (Latex, Math)
    return any(isinstance(one, shown) for text in texts for one in inline(text))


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
        of_unsure = [found for found in findings if found.check == UNSURE_CHECK]
        self._unsure_listed = any(check.id == UNSURE_CHECK for check in checks)
        self._unsure = {found.element for found in of_unsure if found.element}
        self._unsure_document = any(found.page is None for found in of_unsure)
        # The pages still to have their line, and what it says.
        self._unsure_pages = {
            found.page: (
                UNSURE_PARTS_SAID if found.rule == SEVERAL_UNSURE else UNSURE_PAGE_SAID
            ).format(found.page)
            for found in of_unsure
            if found.page and not found.element
        }
        self._after = after
        self._cells = 0
        self._beside: frozenset[str] = frozenset()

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
        # Of the whole document, so above it all and in the one box.
        if self._latin:
            yield Line(LATIN_LINE, "top")
        yield from self._said_under("", "top")
        if self._unsure_document:
            yield Line(UNSURE_DOCUMENT_SAID, "top")
        elements = tuple(elements)
        shown = shown_elements(elements)
        self._beside = _beside(shown)
        page = 0
        for place, element in enumerate(shown):
            if element.page > page:
                if page_breaks and page:
                    yield PageBreak()
                # A page before this one of which nothing is shown has its
                # line all the same.
                yield from self._unsure_before(element.page, elements)
                page = element.page
                if page_labels:
                    yield Line(f"Page {page}", "page")
                if said_of_page := self._unsure_pages.pop(page, None):
                    yield Line(said_of_page)
            if is_furniture_picture(element):
                yield _picture(element, shown, place, furniture=True)
                yield _furniture_line(element)
            elif is_note(element):
                yield from self._note(element)
            else:
                yield from self._element(element, shown, place)
            if not is_furniture_picture(element) and (line := _print_line(element)):
                yield Line(line)
            if element.id in self._short:
                yield Line(
                    f"The table above, on page {element.page}, may have lost a column."
                )
            if element.id in self._other_script and not is_note(element):
                what = "table" if element.type is ElementType.TABLE else "text"
                yield Line(
                    f"The {what} above, on page {element.page}, is in another script "
                    "and may be misread."
                )
            if element.id in self._unsure and not is_note(element):
                yield Line(UNSURE_PART_SAID)
            yield from self._said_under(element.id)
        yield from self._unsure_before(None, elements)

    def _unsure_before(
        self, page: int | None, elements: Sequence[Element]
    ) -> Iterator[Block]:
        """The lines of the pages before ``page``, or of all that are left, of
        which nothing was shown. Not of a page that was not asked for."""
        given = {element.page for element in elements}
        for number in sorted(self._unsure_pages):
            if page is not None and number >= page:
                break
            said_of_page = self._unsure_pages.pop(number)
            if not elements or number in given:
                yield Line(said_of_page)

    def _said_under(self, key: str, kind: str = "line") -> Iterator[Block]:
        for line in self._after.get(key, ()):
            yield Line(said(line), kind)

    def _element(
        self, element: Element, shown: Sequence[Element], place: int
    ) -> Iterator[Block]:
        figure = element.type is ElementType.FIGURE
        if figure:
            yield _picture(element, shown, place, furniture=False)
        if element.status is ElementStatus.FAILED:
            if figure:
                yield _picture_line(element, "could not be read")
            elif _print_line(element) is None:
                yield Line(_not_read(element))
            return
        read = list(self._read(element))
        if not figure:
            yield from read
        elif read:
            yield _picture_line(
                element, "was not read", ". The text that follows is its lettering"
            )
            yield from read
            yield Line(f"End of the {_kind(element)}'s lettering.")
        else:
            yield _picture_line(element, "was not read")

    def _note(self, note: Element) -> Iterator[Block]:
        kind = "Side text" if note.layout_label == "aside_text" else "Footnote"
        if note.status is ElementStatus.FAILED:
            # The line of print that was not read says it where there is one.
            if _print_line(note) is None:
                yield Line(f"[{kind}, page {note.page}: not read]")
            return
        state = ""
        if note.id in self._other_script:
            state = ": in another script, may be misread"
        elif note.id in self._unsure:
            state = ": may be read wrongly"
        marker = f"[{kind}, page {note.page}{state}]"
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
        # Before anything reads it: a table's reader and a strip would take some
        # of what is not seen for space.
        text = said(_lines(element.text or ""))
        if not text.strip():
            return
        if element.type is ElementType.CODE:
            yield Code(self._clean(text.removesuffix("\n")))
            return
        text = text.strip()
        match element.type, element.text_format:
            case (ElementType.FORMULA, _) | (_, TextFormat.LATEX):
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
                beside = element.id in self._beside
                yield _item(self._clean(text), beside=beside)
            case ElementType.CAPTION, _:
                yield Paragraph(self._clean(text), caption=True)
            case _:
                yield Paragraph(self._clean(text))

    def _clean(self, text: str) -> str:
        """Recognised ``text`` as the Markdown writer writes it: what is not seen
        shown, and nothing in it that would pass for one of the file's lines."""
        return defused(
            said(text),
            language_named=self._language_named,
            unsure_listed=self._unsure_listed,
        )[0]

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
        done = 0
        while (found := markdown_table_lines(lines, done)) is not None:
            start, end = found
            yield from self._paragraph("\n".join(lines[done:start]))
            yield from self._table("\n".join(lines[start:end]), TextFormat.MARKDOWN)
            done = end
        yield from self._paragraph("\n".join(lines[done:]))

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
                head = _head(table)
                yield Grid(
                    self._cleaned(table),
                    head,
                    _figures(table, head),
                    _reads_from_right(table),
                )
                return
        lines = read_lines(source, text_format)
        for piece in lines.before:
            yield from self._paragraph(piece)
        if not lines.rows:  # Nothing but a caption: not a table that is too large.
            if lines.caption:
                yield Paragraph(self._clean(lines.caption), caption=True)
            return
        yield Line(TOO_LARGE)
        yield Plain(self._clean("\n".join(filter(None, [lines.caption, *lines.rows]))))

    def _cleaned(self, table: Table) -> Table:
        def cell(one: Cell) -> Cell:
            # Two marks set one after the other would be read as one, so the
            # cell is written as its text, which keeps them apart.
            parts = () if _runs_together(one.parts) else one.parts
            parts = tuple(
                Part(self._clean(part.text), part.position, part.struck)
                for part in parts
            )
            return replace(one, text=self._clean(one.text), parts=parts)

        return replace(
            table,
            caption=self._clean(table.caption),
            cells=tuple(map(cell, table.cells)),
        )

    def _between(self, html: str) -> Iterator[Block]:
        if html.strip():
            # Text with no table around it is read as a cell of one.
            lines = read_lines(html, TextFormat.HTML)
            yield from self._paragraph("\n".join([*lines.before, *lines.rows]))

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
        # Lines yet that may be looked through for the end of a block of code.
        budget = _MOST_LOOKED_THROUGH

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
            fenced = "```" in line or "~~~" in line
            closing = None
            if fenced and budget > 0:
                closing = closed_at(lines, number, item)
                budget -= (closing or len(lines)) - number
            if closing is not None:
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
                words = _without_closing(heading[2])
                yield Heading(len(heading[1]), self._clean(_unmarked(words).strip()))
            elif (found := re.fullmatch(_LISTED, line)) and not _RULE.fullmatch(line):
                yield from paragraph()
                marker, text = found[2], _unmarked(found[3]).strip()
                number_of = int(marker[:-1]) if marker[:-1] else None
                beside = _marked_beside(lines, number, marker)
                if number_of is None and not _is_bullet(marker, text, beside=beside):
                    yield Paragraph(self._clean(_unmarked(stripped)))
                else:
                    level = min(len(found[1]) // 2, 3)
                    yield ListItem(self._clean(text), level, number_of)
            elif not stripped:
                yield from paragraph()
            else:
                run.append(stripped)
            number += 1
        yield from paragraph()


_LISTED = r"([ \t]*)([-+*]|[0-9]{1,9}[.)])[ \t]+(.*)"
# A line of nothing but these signs is printed, and marks no list.
_RULE = re.compile(r"[ \t]*[-*_][-*_ \t]*")
_MOST_LOOKED_THROUGH = 5_000_000

# What stands before the first digit of a figure: signs, brackets and currencies,
# as ``-``, ``(``, ``US$``, ``CHF`` or ``Rs.``. Each part begins as no other
# does and is taken once, so that no text takes long.
_FIGURE_AHEAD = re.compile(
    r"(?:[\W_]|(?:[A-Z]{2,4}|Rs|Re|Rp|Tk|Nu|kr|zł|Fr|Dh|[A-Z](?=[^\w\s]))(?![a-z]))*+"
    r"\d"
)
# The signs that are nothing but a bullet.
_BULLETS = "•◦▪‣●○∙"


def _is_bullet(marker: str, text: str, *, beside: bool) -> bool:
    """Whether ``marker`` before ``text`` is surely a bullet, and so may be left
    to stand for one. Before a figure it may be its sign. A star or a plus alone
    may mark a note or an addition, unless one stands ``beside`` it too."""
    if _FIGURE_AHEAD.match(text):
        return False
    return marker in _BULLETS or marker == "-" or beside


def _marked_beside(lines: Sequence[str], number: int, marker: str) -> bool:
    """Whether the line before or after ``number`` that is not blank starts with
    ``marker`` too."""
    for step in (-1, 1):
        at = number + step
        # One blank line may part two items.
        if 0 <= at < len(lines) and not lines[at].strip():
            at += step
        if 0 <= at < len(lines) and lines[at].lstrip().startswith(f"{marker} "):
            return True
    return False


_OWN_MARKER = re.compile(rf"([-+*{_BULLETS}]|[0-9]{{1,9}}[.)])[ \t]+(?=\S)")


def _beside(shown: Sequence[Element]) -> frozenset[str]:
    """The IDs of the list items next to one whose text starts with the same
    sign."""

    def sign(element: Element) -> str:
        if element.type is not ElementType.LIST_ITEM:
            return ""
        text = (element.text or "").lstrip()
        return text[:1] if text[1:2] in (" ", "\t") else ""

    found: set[str] = set()
    for one, other in pairwise(shown):
        if sign(one) and sign(one) == sign(other):
            found |= {one.id, other.id}
    return frozenset(found)


def _item(text: str, *, beside: bool) -> ListItem | Paragraph:
    """A list item, whose own marker a Markdown renderer takes for a list in
    the list; a paragraph where its first sign may not be a bullet."""
    found = _OWN_MARKER.match(text)
    if found is None:
        return ListItem(text)
    marker, rest = found[1], text[found.end() :]
    if marker[:-1]:
        return ListItem(rest, number=int(marker[:-1]))
    if _is_bullet(marker, rest, beside=beside):
        return ListItem(rest)
    return Paragraph(text)


def _without_closing(heading: str) -> str:
    """``heading`` without the ``#`` marks that may close its line."""
    words = heading.rstrip(" \t")
    bare = words.rstrip("#")
    if bare != words and (not bare or bare[-1] in " \t"):
        return bare.rstrip(" \t")
    return words


_MARKS = re.compile(r"\*+|_+")


def _unmarked(markdown: str) -> str:
    """Lines of a page's Markdown without the marks of strong emphasis and the
    backslashes that a renderer does not show; math is left as it is.

    Two stars or two underscores are a mark only where they can be one, so that a
    run of them, as of a hidden number or a line to write on, stays text."""
    if "$" in markdown or "\\(" in markdown or "\\[" in markdown:
        return markdown
    lines = "\n".join(map(_without_strong, markdown.split("\n")))
    return re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", lines)


def _without_strong(line: str) -> str:
    opened: dict[str, int] = {}  # Where the last mark of each kind opened.
    removed: list[int] = []
    for found in _MARKS.finditer(line):
        mark, start, end = found[0], found.start(), found.end()
        before = line[start - 1] if start else " "
        after = line[end] if end < len(line) else " "
        if len(mark) != 2 or before == "\\":
            continue
        # Underscores within a word are part of it.
        inside = mark == "__"
        closes = not before.isspace() and not (inside and after.isalnum())
        if closes and mark in opened and start > opened[mark] + 2:
            removed += (opened.pop(mark), start)
        elif not after.isspace() and not (inside and before.isalnum()):
            opened[mark] = start
    if not removed:
        return line
    kept: list[str] = []
    done = 0
    for at in sorted(removed):
        kept.append(line[done:at])
        done = at + 2
    kept.append(line[done:])
    return "".join(kept)


def _runs_together(parts: Sequence[Part]) -> bool:
    """Whether two marks of one height follow one another with digits."""
    return any(
        one.position is not None
        and one.position == other.position
        and one.text[-1:].isdigit()
        and other.text[:1].isdigit()
        for one, other in pairwise(parts)
    )


def _lines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


# Print that no region covers, by the message of its failed element (#241).
_PRINT = {
    LEFT_OUT: "Print here on page {} was not read.",
    TOO_LITTLE_READ: "Print here on page {} was not read.",
    LEFT_OUT_IN_SEVERAL: "Print in several places on page {} was not read.",
}


def _print_line(element: Element) -> str | None:
    """What is said of print that was not read, if ``element`` is the mark of
    that."""
    said_of = element.error and _PRINT.get(element.error.message)
    return said_of.format(element.page) if said_of else None


def _not_read(element: Element) -> str:
    """What is said of a part that failed, which the Markdown says in a comment
    only."""
    page = element.page
    if element.type is ElementType.TABLE:
        return f"This table on page {page} was not read."
    whole = element.bounding_box == (0.0, 0.0, 1.0, 1.0)
    if whole and element.type is ElementType.OTHER and element.layout_label is None:
        return f"Page {page} was not read."
    return f"This part of page {page} was not read."


def _kind(element: Element) -> str:
    """What a figure is called: ``picture``, ``chart`` or ``seal``."""
    kind = figure_kind(element).lower()
    return "picture" if kind == "figure" else kind


def _picture_line(element: Element, state: str, more: str = "") -> PictureLine:
    """That the figure ``element`` ``state``, and ``more`` after it."""
    kind, page = _kind(element), element.page
    return PictureLine(
        f"The {kind} above {state}{more}.",
        f"A {kind} on page {page} {state}{more}.",
    )


def _furniture_line(element: Element) -> PictureLine:
    more = ""
    if element.status is ElementStatus.FAILED:
        state = "could not be read"
    else:
        state = "was not read"
        if (element.text or "").strip():
            more = ". Its lettering is in the result, not here"
    kind, page = _kind(element), element.page
    return PictureLine(
        f"The {kind} above, in the header or footer of page {page}, {state}{more}.",
        f"A {kind} in the header or footer of page {page} {state}{more}.",
    )


def _picture(
    element: Element, shown: Sequence[Element], place: int, *, furniture: bool
) -> Picture:
    described = f"{figure_kind(element)} on page {element.page}"
    # The caption just after or before it, if it has one.
    for beside in (*shown[place + 1 : place + 2], *shown[max(place - 1, 0) : place]):
        if beside.page == element.page and beside.type is ElementType.CAPTION:
            if caption := one_line(_lines(beside.text or "")):
                described += f": {said(caption)}"
            break
    x0, _, x1, _ = element.bounding_box
    return Picture(element.id, described, x1 - x0, furniture)


def is_figure(cell: Cell) -> bool:
    """Whether ``cell`` holds a figure, as the number of a cell of Excel is read:
    what is printed in its line, without a note's mark or a struck amount beside
    it. Digits of any script count."""
    plain = "".join(
        part.text for part in cell.parts if part.position is None and not part.struck
    ).strip()
    text = (plain or cell.text).strip()
    if len(text) > _LONGEST_FIGURE:
        return False
    text = "".join(
        str(unicodedata.decimal(one)) if one.isdecimal() else one for one in text
    )
    return read_number(_CREDIT.sub("", text)) is not None


def _figures(table: Table, head: int) -> frozenset[tuple[int, int]]:
    """The cells of ``table`` that stand to the right. A cell of its body says
    for itself: a figure does, and a word does not, so that the words that close
    a column, as ``Total``, move none of its figures. A heading does where more
    than half of the filled cells below it are figures. A cell of several columns
    goes with its last."""
    counted: dict[int, list[bool]] = {}
    right: set[tuple[int, int]] = set()
    headings: list[Cell] = []
    for cell in table.cells:
        if cell.row < head:
            headings.append(cell)
            continue
        figure = is_figure(cell)
        if figure:
            right.add((cell.row, cell.column))
        if cell.text and not cell.header:
            column = cell.column + cell.column_span - 1
            counted.setdefault(column, []).append(figure)
    columns = {
        column for column, found in counted.items() if 2 * sum(found) > len(found)
    }
    right |= {
        (cell.row, cell.column)
        for cell in headings
        if cell.column + cell.column_span - 1 in columns
    }
    return frozenset(right)


def _reads_from_right(table: Table) -> bool:
    """Whether more cells of ``table`` with words are read from the right than
    from the left. A cell of figures alone says nothing."""
    directions = [
        direction
        for cell in table.cells
        if (direction := _direction(cell.text)) is not None
    ]
    return 2 * sum(directions) > len(directions)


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
