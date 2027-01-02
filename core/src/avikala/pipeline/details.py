"""Details: what a document states, taken out of a finished result with its place.

``find_details`` is the library function. ``summarise_dates`` gives the flat
facts of its dates for the whole document or any of its elements, and
``count_contents``, which needs no search, what is on a page or in a part: so
that whoever files or filters by them counts them alike. All are pure: they need
no engine and no file, and they give the same for the same result.

A detail says what the document says, not that it is true. Each has one of three
marks:

- ``proved``: it carries its own proof, a shape and a check digit that fits;
- ``as_read``: it can mean only one thing, but nobody has proved its digits;
- ``unsure``: it can mean two things, or does not fit its check, or cannot be
  turned into a value. Each reading is given and none is picked.

Values known to be personal (``PERSONAL_KINDS``: a labelled birth date, Aadhaar,
PAN, card and e-mail) are left out unless their kind is named, and how many were
is said, by place. An Aadhaar number and a card number are only ever given by
their last four digits. A date can be somebody's birth date where nothing near it
says so; it is then a date like any other. ``looked_for`` says of each kind whether
all of the result could be looked at, so that "none found" does not look like
"nobody looked".

What a result holds is a stranger's data: each text is cut to a length, holds no
control or direction character, and is never opened, followed or logged. Nothing
here raises for what a document holds.
"""

import logging
import re
import weakref
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import cached_property
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from avikala.pipeline import details_dates as dates
from avikala.pipeline import details_words as words
from avikala.pipeline.code_language import language_of
from avikala.pipeline.details_numbers import (
    ANY_LABEL,
    Numbered,
    find_addresses,
    find_numbers,
    over_a_line_end,
)
from avikala.pipeline.details_text import (
    MAX_LINE_CHARACTERS,
    code_lines,
    fold,
    lines_of,
    searchable,
)
from avikala.pipeline.figure_lines import (
    COLUMN_CHECK,
    LANGUAGE_CHECK,
    UNSURE_CHECK,
)
from avikala.pipeline.page_area import covered_share
from avikala.pipeline.scripts import letters_by_script
from avikala.pipeline.table_grid import Cell, Table
from avikala.pipeline.tables import ElementTable, tables_in
from avikala.result import (
    CheckState,
    Element,
    ElementStatus,
    ElementType,
    Finding,
    Result,
    TextFormat,
)

_log = logging.getLogger(__name__)

MAX_TEXT = 1_000
"""Of a detail's text, value and label."""

_MAX_HEADING = 160
"""A line or cell no longer than this, with words and no number that could be a
value, can head the next."""

_AROUND = 60
"""How far before a date its label is looked for."""

_AROUND_A_BIRTH = 160
"""And the words that say it is a birth date: a sentence can be long."""

_HEADER_ROWS = 4
"""Of a table's heading, so that a table that is all headings costs no more for
each row."""

PERSONAL_KINDS = ("birth_date", "aadhaar", "pan", "card", "email")

# Looked for in the words of the document, in the order in which they are said.
_TEXT_KINDS = (
    "date",
    "gstin",
    "iban",
    "isbn",
    "issn",
    "aadhaar",
    "card",
    "pan",
    "email",
    "web_address",
    "script",
)

# The labels of pictures that are not of the type `figure`.
_PICTURE_LABELS = frozenset({"header_image", "footer_image"})

# The checks whose finding says that something of a part may not have been read.
_DOUBTING = frozenset({COLUMN_CHECK, LANGUAGE_CHECK, UNSURE_CHECK})

_HEADED = frozenset({ElementType.TITLE, ElementType.SECTION_HEADING})

_HEADINGS = frozenset(
    {ElementType.TITLE, ElementType.SECTION_HEADING, ElementType.LIST_ITEM}
)

DateOrder = Literal["dmy", "mdy"]


class Mark(StrEnum):
    PROVED = "proved"
    AS_READ = "as_read"
    UNSURE = "unsure"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True)


def _none(value: object) -> bool:
    return value is None


def _empty(value: object) -> bool:
    return value == ()


class Detail(_Model):
    """One thing the document states. A field that does not apply is absent."""

    kind: str
    """An open word: ``date``, ``birth_date``, ``gstin``, ``script``, …"""

    mark: Mark
    text: str | None = Field(default=None, exclude_if=_none)
    """As printed, but for spaces and dashes; absent for what is counted."""

    value: str | int | None = Field(default=None, exclude_if=_none)
    """Absent where the detail can mean two things or none."""

    readings: tuple[str, ...] = Field(default=(), exclude_if=_empty)
    """Everything an unsure date can mean."""

    label: str | None = Field(default=None, exclude_if=_none)
    why: str | None = Field(default=None, exclude_if=_none)
    personal: bool = False

    page: int | None = Field(default=None, exclude_if=_none)
    """Absent for what is of the whole document, as ``element`` is."""

    element: str | None = Field(default=None, exclude_if=_none)
    table: int | None = Field(default=None, exclude_if=_none)
    row: int | None = Field(default=None, exclude_if=_none)
    """Of a cell of a table's grid, counted from 1, as ``column`` is."""

    column: int | None = Field(default=None, exclude_if=_none)


class LookedFor(_Model):
    kind: str
    state: CheckState
    why: str | None = Field(default=None, exclude_if=_none)


class LeftOut(_Model):
    """Values of one kind, known to be personal, that one element holds and that
    are not given."""

    kind: str
    page: int
    element: str
    count: int
    rows: tuple[int, ...] = Field(default=(), exclude_if=_empty)
    """In a table, the rows the values stand in, what is outside the rows with
    row 1."""


class TableRow(_Model):
    element: str
    row: int


class Details(_Model):
    """The details of a result, what was looked for, and what was left out."""

    details: tuple[Detail, ...]
    looked_for: tuple[LookedFor, ...]
    left_out: tuple[LeftOut, ...]

    unsearched: tuple[str, ...] = Field(default=(), exclude_if=_empty)
    """The elements that were too long to be searched in full."""

    passed_over: tuple[str, ...] = Field(default=(), exclude_if=_empty)
    """The elements with something that may be a date and was not taken for
    one."""

    passed_over_rows: tuple[TableRow, ...] = Field(default=(), exclude_if=_empty)
    """The rows of those of them that are tables where it stands."""

    @cached_property
    def by_element(self) -> dict[str, tuple[Detail, ...]]:
        found: defaultdict[str, list[Detail]] = defaultdict(list)
        for detail in self.details:
            if detail.element is not None:
                found[detail.element].append(detail)
        return {element: tuple(held) for element, held in found.items()}

    @cached_property
    def not_searched(self) -> frozenset[str]:
        return frozenset(self.unsearched)

    @cached_property
    def rows_passed_over(self) -> dict[str, frozenset[int]]:
        """Of each element of ``passed_over``, its rows that are known."""
        rows: defaultdict[str, set[int]] = defaultdict(set)
        for one in self.passed_over_rows:
            rows[one.element].add(one.row)
        return {one: frozenset(rows.get(one, ())) for one in self.passed_over}

    @cached_property
    def by_row(self) -> dict[str, dict[int, tuple[Detail, ...]]]:
        """``by_element``, by the row of each, what is in none with row 1."""
        found: dict[str, dict[int, tuple[Detail, ...]]] = {}
        for element, details in self.by_element.items():
            rows: defaultdict[int, list[Detail]] = defaultdict(list)
            for detail in details:
                rows[detail.row or 1].append(detail)
            found[element] = {row: tuple(held) for row, held in rows.items()}
        return found

    @cached_property
    def born_rows(self) -> dict[str, frozenset[int]]:
        """Of each element, the rows where a birth date was left out."""
        found: defaultdict[str, set[int]] = defaultdict(set)
        for left in self.left_out:
            if left.kind == "birth_date":
                found[left.element].update(left.rows or (1,))
        return {element: frozenset(rows) for element, rows in found.items()}

    @cached_property
    def left_by_element(self) -> dict[str, tuple[LeftOut, ...]]:
        found: defaultdict[str, list[LeftOut]] = defaultdict(list)
        for left in self.left_out:
            found[left.element].append(left)
        return {element: tuple(held) for element, held in found.items()}


class DateSummary(_Model):
    """The flat facts of the dates of the whole document or of some of its
    elements."""

    dates: int
    """The different dates that stand in the range: those with a reading and a
    settled year, labelled birth dates apart. Any of them can be somebody's birth
    date where nothing near it says so. 0 exactly where ``date_first`` and
    ``date_last`` are ``None``."""

    dates_unsure: int
    """How many of them can be read two ways."""

    date_first: int | None
    """The earliest reading of any of them, as ``20260312``; ``None`` with no
    date, as ``date_last`` is."""

    date_last: int | None

    dates_open: int
    """1 where the dates between ``date_first`` and ``date_last`` may not be all:
    a part failed, is doubted or came without text; something written as a date
    could not be turned into one; a short year was left open or a labelled birth
    date left out; or something that may be a date was not taken for one. Else 0.
    Pictures and charts that were not read do not count."""


class Contents(_Model):
    """What is on a page or in some parts, counted from a result."""

    words: int | None = Field(default=None, exclude_if=_none)
    """Runs between spaces that hold a letter or a digit; absent where most
    letters are of a script that writes no spaces."""

    characters: int
    """Of the text as read, markup, line breaks and unseen characters apart."""

    tables: int
    """Parts that are a table or hold one."""

    pictures: int
    """Figures and pictures in a header or footer, charts apart."""

    charts: int
    """Figures that the layout calls a chart."""

    headings: int
    """Titles and section headings."""

    formulas: int
    """Formulas that stand alone, not those inside a sentence."""

    code_blocks: int
    """Parts that are code, and fenced blocks of code in a part read as
    Markdown."""

    code_language: str | None = Field(default=None, exclude_if=_none)
    """The language of its code, where exactly one is certain."""

    code_languages: str | None = Field(default=None, exclude_if=_none)
    """Every language that is certain, with commas, in the alphabet's order."""

    pictures_not_read: int
    """Pictures and charts that came with no text."""

    page_empty_percent: int | None = Field(default=None, exclude_if=_none)
    """The share of the page, or the mean over the pages, that no element's box
    covers, margins and space among it: 0 only where nothing is left, 100 only
    where nothing covers. Of some elements, that of their whole pages."""

    page_pictures_percent: int | None = Field(default=None, exclude_if=_none)
    """The same, of what the boxes of pictures and charts cover."""

    script: str | None = Field(default=None, exclude_if=_none)
    """The script of 8 letters in 10; absent under 20 letters or with none that
    holds so many."""

    scripts: str | None = Field(default=None, exclude_if=_none)
    """Every script, most letters first, with commas; absent under 20
    letters."""


# What is read of one element.


@dataclass(frozen=True)
class _Line:
    text: str
    element: Element
    table: int | None = None
    row: int | None = None
    column: int | None = None
    above: tuple[str, ...] = ()
    """The texts that head it: the line before, or the cells that label it."""
    born: str | None = None
    """The label of a birth that rules its row or column, or its block."""


def _is_picture(element: Element) -> bool:
    return element.type is ElementType.FIGURE or element.layout_label in _PICTURE_LABELS


def _is_chart(element: Element) -> bool:
    return element.type is ElementType.FIGURE and element.layout_label == "chart"


def _came_without_text(element: Element) -> bool:
    """Whether ``element`` succeeded and has no text."""
    return (
        element.status is ElementStatus.SUCCEEDED and not (element.text or "").strip()
    )


def _lacks_text(element: Element) -> bool:
    """Whether words may stand where ``element`` has none: it came without text
    and is no picture, a chart among these."""
    return _came_without_text(element) and not _is_picture(element)


# A label is a few words of its own, not a word inside a sentence.
_LABEL_WORDS = 8
_BORN_ALONE = re.compile(
    r"\W*(?:(?:date|year) )?born(?: on)?\W*(?:\([^()]*\)\W*)?", re.IGNORECASE
)
_SENTENCE_END = (".", "\u0964", "?", "!")


def _birth_label(text: str) -> re.Match[str] | None:
    """The label of a birth that ``text``, a heading or a cell, is."""
    if (found := _BIRTH.search(text)) is None:
        return None
    words_held = len(text.split())
    if words_held > _LABEL_WORDS:
        return None
    if words_held > 3 and text.rstrip().endswith(_SENTENCE_END):
        return None
    # "born" alone is a label; "born by the tenant" is a sentence.
    if found[0].lower() == "born" and not _BORN_ALONE.fullmatch(text):
        return None
    return found


def _cell_text(cell: Cell) -> str:
    """A cell's text without what is struck out, and with a raised number apart
    from the figure beside it."""
    if not cell.parts:
        return cell.text
    pieces: list[str] = []
    for part in cell.parts:
        if part.struck:
            continue
        raised = part.position == "raised" and not part.text.isalpha()
        pieces.append(f" {part.text}" if raised else part.text)
    return "".join(pieces)


# The number of a form's field or of a list, as in ``3. Date of Birth``.
_NUMBERING = re.compile(r"\W{0,3}\d{1,2}(?:\.\d{1,2}){0,3}[.)]?\s+")
# What a value has and a label does not: three digits, or two parted as a date.
_VALUE_DIGITS = re.compile(r"\d{3}|\d[./\-]\d")


def _is_heading(text: str) -> bool:
    if len(text) > _MAX_HEADING or not any(c.isalpha() for c in text):
        return False
    numbered = _NUMBERING.match(text)
    return _VALUE_DIGITS.search(text, numbered.end() if numbered else 0) is None


def _heads(table: Table, cell: Cell, texts: dict[tuple[int, int], str]) -> list[str]:
    """What labels ``cell``: the nearest cell to its left that holds words, the
    heading of its column and the cell above it."""
    found: list[str] = []
    for column in range(cell.column - 1, max(-1, cell.column - 4), -1):
        left = table.at(cell.row, column)
        if left is None:
            continue
        text = texts[left.row, left.column]
        if text and _is_heading(text):
            found.append(text)
            break
    if cell.row:
        heads = range(min(max(table.header_rows, 1), _HEADER_ROWS))
        above = {(c.row, c.column) for r in heads if (c := table.at(r, cell.column))}
        if (over := table.at(cell.row - 1, cell.column)) is not None:
            above.add((over.row, over.column))
        found.extend(
            texts[place]
            for place in sorted(above)
            if place[0] < cell.row and texts[place] and _is_heading(texts[place])
        )
    return found


# A heading that gives a column or a row to another kind of date, and so ends
# what a label of a birth says of it. A bare "date" does not: it may be the other
# half of a heading over two rows.
_RELABELS = re.compile(
    "|".join(
        (
            *(re.escape(fold(label)) for label in words.NAMED_DATE_LABELS),
            r"\bdate of (?!birth)\w+",
            r"\b(?:join|joining|appointment|retirement|registration|expiry|issue)"
            r" date\b",
        )
    ),
    re.IGNORECASE,
)


@dataclass
class _Ruling:
    """What the headings passed in a row or a column say of what follows."""

    recent: tuple[str, ...] = ()
    born: str | None = None
    dated: bool = False
    """Whether a heading has said what kind of date is here."""
    number: str | None = None
    """The heading of a number of a kind that is looked for."""

    rows: tuple[range, ...] = ()
    """Of the last headings."""

    def heading(self, text: str, rows: range) -> tuple[range, ...]:
        """Take a heading in; where it and those before are one label of a birth
        together, the rows they stand in."""
        # A heading can run over two or three cells: "Date of" and "Birth".
        joined = " ".join((*self.recent, text))
        before, above = self.recent, self.rows
        self.recent = (*self.recent, text)[-2:]
        self.rows = (*self.rows, rows)[-2:]
        seen = len(joined) - len(text)
        born = _birth_label(text)
        split = False
        if born is not None:
            split = bool(before) and _is_half(before[-1], text)
        elif before and _DATE_ALONE.fullmatch(text) and _birth_label(before[-1]):
            born, split = _birth_label(before[-1]), True
        elif before and (born := _birth_label(joined)) is not None:
            split = born.end() > seen
            born = born if split else None
        if born is not None:
            self.born, self.dated = born[0], True
        elif _RELABELS.search(text):
            self.born, self.dated = None, True
        if ANY_LABEL.search(text):
            self.number = text
        elif (number := ANY_LABEL.search(joined)) and number.end() > seen:
            self.number = joined
        return (above[-1], rows) if split else ()


_DATE_ALONE = re.compile(r"\W*(?:date|तारीख|तिथि|तारिख|তারিখ)\W*", re.IGNORECASE)


def _is_half(first: str, then: str) -> bool:
    """Whether one of two headings is the word "date" of the other's label."""
    return bool(_DATE_ALONE.fullmatch(first) or _DATE_ALONE.fullmatch(then))


def _pass_on(
    cell: Cell,
    text: str,
    rows: defaultdict[int, _Ruling],
    columns: defaultdict[int, _Ruling],
) -> list[tuple[str, range]]:
    """Give what ``cell`` heads to its rows and columns, if it is a heading; the
    rows that a label over more than one of them rules, with that label."""
    if not text or not _is_heading(text):
        return []
    held = range(cell.row, cell.row + cell.row_span)
    for row in held:
        rows[row].heading(text, held)
    split: list[tuple[str, range]] = []
    for column in range(cell.column, cell.column + cell.column_span):
        ruling = columns[column]
        for part in ruling.heading(text, held):
            split.append((ruling.born or text, part))
    return split


def _rulings(
    table: Table, texts: dict[tuple[int, int], str]
) -> tuple[defaultdict[int, _Ruling], defaultdict[int, _Ruling]]:
    """What the headings of each whole row and column say."""
    rows: defaultdict[int, _Ruling] = defaultdict(_Ruling)
    columns: defaultdict[int, _Ruling] = defaultdict(_Ruling)
    split: list[tuple[str, range]] = []
    for cell in table.cells:
        split += _pass_on(cell, texts[cell.row, cell.column], rows, columns)
    # "Date of" above "Birth" labels what stands beside either of them.
    for label, part in split:
        for row in part:
            rows[row].born = label
    return rows, columns


@dataclass(frozen=True)
class _Carried:
    """What the columns of a table hand on to one that goes on without
    headings."""

    width: int
    born: dict[int, str]
    number: dict[int, str]


# What a heading of a column holds that gives it something of its own.
_OWN_HEADING = re.compile(
    "|".join(re.escape(fold(label)) for label in words.DATE_LABELS), re.IGNORECASE
)


def _carry_into(
    table: Table,
    texts: dict[tuple[int, int], str],
    carried: _Carried | None,
    columns: defaultdict[int, _Ruling],
) -> None:
    if carried is None or table.column_count != carried.width:
        return
    for column in {*carried.born, *carried.number}:
        first = table.at(0, column)
        text = "" if first is None else texts[first.row, first.column]
        if _OWN_HEADING.search(text) or _RELABELS.search(text):
            continue
        columns[column].born = carried.born.get(column)
        columns[column].number = carried.number.get(column)


def _joined(lines: Sequence[str]) -> list[str]:
    """``lines``, those that a date in words runs over made one."""
    joined: list[str] = []
    for line in lines:
        if (
            joined
            and len(joined[-1]) + len(line) < MAX_LINE_CHARACTERS
            and dates.runs_on(searchable(joined[-1][-32:]), searchable(line[:32]))
        ):
            joined[-1] = f"{joined[-1]} {line}"
        else:
            joined.append(line)
    return joined


def _lines_of_table(
    element: Element, table: Table, carried: _Carried | None = None
) -> tuple[list[_Line], bool, _Carried | None]:
    whole = True
    texts: dict[tuple[int, int], str] = {}
    lines_in: dict[tuple[int, int], list[str]] = {}
    for cell in table.cells:
        lines, cut = lines_of(_cell_text(cell), markup=False)
        whole = whole and not cut
        texts[cell.row, cell.column] = " ".join(lines)
        lines_in[cell.row, cell.column] = _joined(lines)
    found: list[_Line] = []
    # A label rules its row and its column as far as the table goes: the cells
    # come row by row, and each passes on what it heads.
    rows: defaultdict[int, _Ruling] = defaultdict(_Ruling)
    columns: defaultdict[int, _Ruling] = defaultdict(_Ruling)
    # A label can also stand after its value, or under it: what heads a row or
    # a column anywhere holds where nothing before the value says otherwise.
    late_rows, late_columns = _rulings(table, texts)
    _carry_into(table, texts, carried, columns)
    for cell in table.cells:
        place = cell.row, cell.column
        over, beside = columns[cell.column], rows[cell.row]
        if lines_in[place]:
            late = late_rows[cell.row], late_columns[cell.column]
            born = beside.born or over.born
            if born is None and not (beside.dated or over.dated):
                born = late[0].born or late[1].born
            heads = _heads(table, cell, texts)
            heads += [
                number
                for before, after in zip((beside, over), late, strict=True)
                if (number := before.number or after.number)
            ]
            found.extend(
                _Line(
                    line,
                    element,
                    1,
                    cell.row + 1,
                    cell.column + 1,
                    tuple(dict.fromkeys(heads)),
                    born,
                )
                for line in lines_in[place]
            )
        _pass_on(cell, texts[place], rows, columns)
    born_in: dict[int, str] = {}
    number_in: dict[int, str] = {}
    for column in range(table.column_count):
        over, late = columns[column], late_columns[column]
        if label := over.born or (None if over.dated else late.born):
            born_in[column] = label
        if label := over.number or late.number:
            number_in[column] = label
    for text in (table.caption, *table.left_out):
        lines, cut = lines_of(text, markup=True)
        whole = whole and not cut
        found.extend(_Line(line, element) for line in lines)
    hands_on = None
    if born_in or number_in:
        hands_on = _Carried(table.column_count, born_in, number_in)
    return found, whole, hands_on


_MARKED_UP = frozenset({TextFormat.HTML, TextFormat.MARKDOWN})


def _lines(
    held: ElementTable | None, element: Element, carried: _Carried | None = None
) -> tuple[list[_Line], bool, _Carried | None]:
    """The lines of ``element``, whether that is all of it, and what it hands on
    to a table after it."""
    if held is not None and held.table is not None:
        return _lines_of_table(element, held.table, carried)
    if element.type is ElementType.CODE:
        lines, cut = code_lines(element.text or "")
        return [_Line(line, element) for line in lines], not cut, None
    markup = element.type is ElementType.TABLE or element.text_format in _MARKED_UP
    lines, cut = lines_of(element.text or "", markup=markup)
    found = [_Line(line, element) for line in _joined(lines)]
    return (_ruled(found) if markup else found), not cut, None


# What may stand between a table and its going on: the furniture of a page, and
# a short note with no figures.
_FURNITURE = frozenset(
    {ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER, ElementType.PAGE_NUMBER}
)


def _keeps_carried(element: Element) -> bool:
    text = element.text or ""
    return element.type in _FURNITURE or (
        len(text) <= 60 and _VALUE_DIGITS.search(text) is None
    )


def _ruled(lines: list[_Line]) -> list[_Line]:
    """In a table that was not read as one, the rows that follow a heading of a
    birth belong to it: which column it heads is not known."""
    born: str | None = None
    for at, line in enumerate(lines):
        if "|" not in line.text:
            born = None
        elif born is not None:
            lines[at] = replace(line, born=born)
        else:
            cells = (_birth_label(cell.strip()) for cell in line.text.split("|"))
            born = next((label[0] for label in cells if label is not None), None)
    return lines


@dataclass(frozen=True)
class _Read:
    lines: list[_Line]
    unsearched: list[str]
    tables: int
    """The elements that are tables or hold one."""


Rows = Mapping[str, Collection[int]]
"""For a table's element id, the numbers of its rows that count, from 1, as an
entry's ``row``. An element that is not named counts whole. What a table holds
outside its rows, such as its caption, counts with row 1, and a cell over
several rows with the first, so that the rows of a table add up to it."""


_Place = tuple[str, int | None]
"""An element and, in a table, the row."""


def _chosen(chosen: Rows, element_id: str, row: int | None) -> bool:
    return element_id not in chosen or (row or 1) in chosen[element_id]


def _check_rows(tables: Mapping[str, ElementTable], ids: set[str], rows: Rows) -> None:
    for element_id in rows.keys() & ids:
        held = tables.get(element_id)
        if held is None or held.table is None:
            raise ValueError("rows are of a table that was read")
        if not all(1 <= row <= held.table.row_count for row in rows[element_id]):
            raise ValueError("a table has no such row")


def _read(
    elements: Sequence[Element],
    rows: Rows | None = None,
    counted: "_Index | None" = None,
) -> _Read:
    """The lines of the elements that were read, in reading order, of the rows
    that are chosen."""
    ordered = sorted(elements, key=lambda element: element.reading_order)
    if counted is None:
        tables = {held.element.id: held for held in tables_in(ordered)}
    else:  # Counts are asked for piece by piece: each table is read once.
        tables = {
            element.id: held
            for element in ordered
            if (held := counted.table(element)) is not None
        }
    rows = rows or {}
    _check_rows(tables, {element.id for element in ordered}, rows)
    found: list[_Line] = []
    unsearched: list[str] = []
    before: tuple[int, str] | None = None
    carried: _Carried | None = None
    for element in ordered:
        if element.status is ElementStatus.FAILED:
            before = None
            continue
        try:
            if counted is not None:
                lines, whole = counted.lines(element, rows.get(element.id))
            else:
                lines, whole, hands_on = _lines(
                    tables.get(element.id), element, carried
                )
                if element.id in tables:
                    carried = hands_on
                elif not _keeps_carried(element):
                    carried = None
        except Exception as error:
            # The type alone: a message could quote the document.
            _log.warning("an element could not be read: %s", type(error).__name__)
            unsearched.append(element.id)
            continue
        if not whole:
            unsearched.append(element.id)
        if element.id in rows and counted is None:
            lines = [line for line in lines if _chosen(rows, element.id, line.row)]
        for line in lines:
            if line.row is not None:
                found.append(line)
                before = None
                continue
            if before is not None and before[0] == element.page:
                line = replace(line, above=(before[1],))
            found.append(line)
            if any(map(str.isalnum, line.text)):  # Not a colon on its own.
                heads = _is_heading(line.text)
                before = (element.page, line.text) if heads else None
    return _Read(found, unsearched, len(tables))


# The dates.


_BIRTH = re.compile(fold(words.BIRTH_LABEL), re.IGNORECASE)
_DATE_LABEL = re.compile(
    r"(?<![A-Za-z])(?:"
    + "|".join(
        re.escape(fold(label))
        for label in sorted(words.DATE_LABELS, key=len, reverse=True)
    )
    # India writes the visarga of Devanagari and Bengali as a colon.
    + r")(?=\s{0,3}[:\-.\u0903\u0983]{0,3}\s{0,3}\Z)",
    re.IGNORECASE,
)
_NAMED_LABELS = frozenset(fold(label) for label in words.NAMED_DATE_LABELS)
# Where what is said after a date ends.
_END_OF_SENTENCE = re.compile(r"[.;|\u0964]\s|\s{3}")


@dataclass
class _Date:
    found: dates.Found
    line: _Line
    plain: str
    birth: bool = False
    label: str | None = None
    value: str | None = None
    readings: tuple[str, ...] = ()
    why: str | None = None
    open_year: bool = False

    @property
    def meanings(self) -> tuple[str, ...]:
        return self.readings if self.value is None else (self.value,)

    @property
    def text(self) -> str:
        return self.line.text[self.found.start : self.found.end]


def _label_of(one: _Date, previous_end: int, next_start: int | None) -> None:
    """Note the label before a date, and whether the words around it say that it
    is of a birth."""
    line, found = one.line, one.found
    start = max(previous_end, found.start - _AROUND)
    far = max(previous_end, found.start - _AROUND_A_BIRTH)
    birth = _BIRTH.search(line.text, far, found.start)
    if birth is None and next_start is None:
        # As in ``12 March 1990 (born)``, to the end of the sentence.
        after = line.text[found.end : found.end + 60]
        birth = _BIRTH.search(_END_OF_SENTENCE.split(after, maxsplit=1)[0])
    if birth is None and previous_end == 0:
        birth = next((m for h in line.above if (m := _birth_label(h))), None)
    label = _DATE_LABEL.search(line.text, start, found.start)
    born = birth[0] if birth is not None else line.born
    # ``Date of Birth: -   Date of issue: …``: the nearer label says what it is.
    if born is not None and not (
        label is not None
        and label[0].lower() in _NAMED_LABELS
        and (
            birth is None
            or birth.string is not line.text
            or birth.end() <= label.start()
        )
    ):
        one.birth = True
        one.label = born
        return
    if label is None and previous_end == 0:
        label = next((m for h in line.above if (m := _DATE_LABEL.search(h))), None)
    one.label = label[0] if label is not None else None


@dataclass(frozen=True)
class _Order:
    """Which of day and month comes first, and what says so."""

    order: str
    shown: _Date | None = None
    """The date that shows it; ``None`` where the person said it."""


# What stands between the dates that one label is over: a list's or a span's signs
# and words, no end of a sentence.
_SIGNS = "[\\s,;:/&()|\u2014-]{0,8}"
_JOINERS = fold("and|or|to|corrected\\s{1,3}to|और|एवं|व|से|अथवा|या|ও|এবং|থেকে|অথবা|বা")
_SAME_RUN = re.compile(
    f"{_SIGNS}(?:(?:{_JOINERS})"
    f"(?![A-Za-z\u0900-\u0963\u0980-\u09ff])[\\s,:]{{0,4}})?{_SIGNS}",
    re.IGNORECASE,
)
_SENTENCE_ENDS = (".", "\u0964", "?", "!")

_BIRTH_REACH = 3
"""How many lines or cells further a birth label with no date beside it goes."""


def _share_birth(held: Sequence[_Date]) -> None:
    """Let what says that one date of a line is of a birth say it of the dates
    that stand with it, on either side."""
    for first, second in (*pairwise(held), *pairwise(reversed(held))):
        if not first.birth or second.birth:
            continue
        left, right = sorted((first.found, second.found), key=lambda one: one.start)
        if right.start <= left.end or _SAME_RUN.fullmatch(
            second.plain, left.end, right.start
        ):
            second.birth, second.label = True, first.label


def _field_label(text: str) -> str | None:
    """The birth label of ``text`` where it can stand for a form's field and not
    in a sentence."""
    text = text.rstrip()
    if len(text) > _MAX_HEADING or (label := _BIRTH.search(text)) is None:
        return None
    if text.endswith(_SENTENCE_ENDS) and label.end() < len(text) - 2:
        return None
    if label[0].lower() == "born" and len(text[label.end() :].split()) > 2:
        return None
    return label[0]


def _opens_list(text: str) -> str | None:
    """The birth label of ``text`` where it stands over a list, as ``Dates of
    birth`` or ``Date of birth:``."""
    text = text.strip()
    if len(text) > 60 or (label := _birth_label(text)) is None:
        return None
    return label[0] if len(text[label.end() :].split()) <= 3 else None


def _ends_list(line: _Line, ones: Sequence[_Date], bare: int) -> bool:
    """Whether a list under a label has ended before ``line``: at a heading, at
    a date or a field of its own, at a paragraph that is no item, or after two
    lines with no date, ``bare`` being those just before."""
    if line.row is not None:
        return False
    if line.element.type in _HEADED or _RELABELS.search(line.text):
        return True
    if any(one.label is not None and not one.birth for one in ones):
        return True
    if line.element.type is ElementType.LIST_ITEM:
        return False
    if not ones and (bare >= 1 or line.text.rstrip().endswith(":")):
        return True
    return len(line.text) > 80 or len(line.text.split()) > 8


def _goes_on_from(previous: _Line, one: _Date) -> bool:
    """Whether ``one``, the first date of its line, stands with the last of the
    line before: a bare date in the same text or cell, or one after ``or``."""
    lead = one.plain[: one.found.start]
    if _SAME_RUN.fullmatch(lead) is None:
        return False
    same = previous.element.id == one.line.element.id and (
        previous.row,
        previous.column,
    ) == (one.line.row, one.line.column)
    return same or bool(lead.strip())


def _reach_birth(lines: Sequence[_Line], held: dict[int, list[_Date]]) -> None:
    """Carry a birth label on to what follows it: to a second date on the next
    line, and, where it has no date beside it, to the next date without a label
    of its own. Where it is in doubt, a date is taken for one of a birth."""
    last: tuple[int, _Date] | None = None
    reach, label = -1, ""
    listed: str | None = None
    bare = 0  # Lines of the list, just passed, with no date.
    for index, line in enumerate(lines):
        ones = held.get(index, [])
        if listed is not None:
            if _ends_list(line, ones, bare):
                listed = None
            else:
                bare = 0 if ones else bare + 1
                for one in ones:
                    if not one.birth:
                        one.birth, one.label = True, listed
        if not ones and line.row is None and (opened := _opens_list(line.text)):
            listed, bare = opened, 0
        before = last[1] if last and last[0] == index - 1 else None
        if (
            before is not None
            and before.birth
            and ones
            and not ones[0].birth
            and _goes_on_from(lines[index - 1], ones[0])
        ):
            ones[0].birth, ones[0].label = True, before.label
        if index <= reach:
            for one in ones:
                if one.birth:  # The label has its date.
                    reach = -1
                    break
                if one.label is None:
                    one.birth, one.label, reach = True, label, -1
                    break
        _share_birth(ones)
        if ones:
            last = index, ones[-1]
        if not any(one.birth for one in ones) and (said := _field_label(line.text)):
            reach, label = index + _BIRTH_REACH, said


def _shows(found: dates.Found) -> str | None:
    """The order of day and month that ``found`` can only be read in."""
    if not found.sign or len(found.pairs) != 1:
        return None
    order, month, day = found.pairs[0]
    if found.year is not None:
        return order if dates.day_of(found.year, month, day) is not None else None
    short = found.short
    return order if short and dates.may_be_a_date(found.pairs, short) else None


def _shown_orders(
    found: Sequence[_Date], passed: Iterable[dates.Found]
) -> dict[str, _Order]:
    """For each separator, the order that a date written with it shows with a year
    of four digits. None where the document shows both orders, in any year."""
    every = (*(one.found for one in found), *passed)
    if len({order for one in every if (order := _shows(one))}) != 1:
        return {}
    return {
        one.found.sign: _Order(order, one)
        for one in reversed(found)
        if one.found.year is not None and (order := _shows(one.found))
    }


def _resolve(one: _Date, order: _Order | None, years: Collection[int]) -> None:
    """Set what ``one`` can mean, given the order of day and month if something
    says it, and the four-digit years of the document."""
    found = one.found
    if found.why is not None:
        one.why = found.why
        return
    meant = [found.year] if found.year is not None else []
    if found.short is not None:
        meant = [1900 + found.short, 2000 + found.short]
        written = [year for year in meant if year in years]
        if len(written) == 1:
            meant = written
    pairs = found.pairs
    if order is not None and any(pair[0] == order.order for pair in pairs):
        pairs = tuple(pair for pair in pairs if pair[0] == order.order)
    readings = sorted(
        {
            iso
            for year in meant
            for _, month, day in pairs
            if (iso := dates.day_of(year, month, day)) is not None
        }
    )
    one.open_year = len({reading[:4] for reading in readings}) > 1
    whys: list[str] = []
    if len(found.pairs) > 1 and len({reading[4:] for reading in readings}) > 1:
        whys.append("day and month can be read either way")
    if one.open_year:
        whys.append("the century of the year is not written")
    if not readings:
        whys.append(dates.NO_SUCH_DAY)
    if len(readings) == 1:
        one.value = readings[0]
    else:
        one.readings = tuple(readings)
    one.why = "; ".join(whys) or found.note


def _order_said(one: _Date, order: _Order) -> str:
    """Why the order of an ambiguous date is taken as it is."""
    shown = order.shown
    if shown is None:
        first = "day" if order.order == "dmy" else "month"
        return f"the {first} is first, as you said"
    page = shown.line.element.page
    # A birth date is not quoted.
    quoted = "another date" if shown.birth else shown.text
    return f"order shown by {quoted} on page {page}"


def _dates(
    found: list[_Date],
    date_order: DateOrder | None,
    passed: Iterable[dates.Found],
) -> list[_Date]:
    """Settle the dates of the whole document. ``passed`` is what was not taken
    for a date, which can still show an order. Dates that are taken for a code
    are taken out of ``found``; of them, the ones the calendar allows are
    returned."""
    shown = _shown_orders(found, passed)
    years = {one.found.year for one in found if one.found.year and one.found.pairs}
    # ``12-05-19`` with nothing that says it is a date, and no year of the
    # document to say so either, is taken for a code.
    codes = [
        one
        for one in found
        if one.found.weak
        and one.label is None
        and not any((c + (one.found.short or 0)) in years for c in (1900, 2000))
    ]
    dropped = set(map(id, codes))
    found[:] = [one for one in found if id(one) not in dropped]
    said = _Order(date_order) if date_order else None
    orders: list[_Order | None] = []
    for one in found:
        order = None
        if one.found.sign and len(one.found.pairs) > 1:
            order = said or shown.get(one.found.sign)
        orders.append(order)
        _resolve(one, order, years)
    # A date that may be a birth date of another place is one too.
    born = {meant for one in found if one.birth for meant in one.meanings}
    for one in found:
        if not born.isdisjoint(one.meanings):
            one.birth = True
    for one, order in zip(found, orders, strict=True):
        first, *others = [*one.found.pairs, None]
        ambiguous = first is not None and any(
            other is not None and other[1:] != first[1:] for other in others
        )
        if order is not None and ambiguous and one.value is not None:
            one.why = _order_said(one, order)
    return [
        one
        for one in codes
        if dates.may_be_a_date(one.found.pairs, one.found.short or 0)
    ]


# Script.

_LEAST_LETTERS = 20


def _script(letters: Counter[str]) -> tuple[str | None, str | None]:
    """The main script of ``letters`` and every script of them."""
    total = letters.total()
    if total < _LEAST_LETTERS:
        return None, None
    ordered = sorted(letters.items(), key=lambda held: (-held[1], held[0]))
    main, most = ordered[0]
    every = ", ".join(name for name, _ in ordered)
    return (main if 5 * most >= 4 * total else None), every


def _letters(lines: Iterable[_Line]) -> Counter[str]:
    return letters_by_script("\n".join(line.text for line in lines))


# The details.


def find_details(
    result: Result,
    *,
    personal: Collection[str] = (),
    date_order: DateOrder | None = None,
) -> Details:
    """What the document of ``result`` states. A date can be somebody's birth date
    where nothing near it says so.

    ``personal`` names the kinds of value known to be personal to give, each of
    ``PERSONAL_KINDS``. ``date_order`` says how to read a date of numbers that
    can be read both ways, ``dmy`` for the day first; without it, only another
    date of the document does, and else both readings are given.
    """
    if unknown := set(personal) - set(PERSONAL_KINDS):
        raise ValueError(
            f"a personal kind is one of {', '.join(PERSONAL_KINDS)}: "
            f"{len(unknown)} of those named are not"
        )
    if date_order not in (None, "dmy", "mdy"):
        raise ValueError("a date order is dmy or mdy")
    read = _read(result.elements)
    plains = [searchable(line.text) for line in read.lines]
    searched = [
        index for index, plain in enumerate(plains) if _WORTH.search(plain) is not None
    ]
    siblings = {prefix for i in searched for prefix in dates.siblings_of(plains[i])}
    mentioned = _mentioned(read.lines)
    found: list[tuple[int, int, _Date | Numbered]] = []
    passed: list[_Place] = []
    unread: list[dates.Found] = []
    for index in searched:
        line, plain = read.lines[index], plains[index]
        try:
            found.extend(
                (index, start, one)
                for start, one in _found_in(
                    line, plain, siblings, mentioned, passed, unread, "pan" in personal
                )
            )
        except Exception as error:
            _log.warning("a line could not be searched: %s", type(error).__name__)
            read.unsearched.append(line.element.id)
    passed.extend(_broken(read.lines, plains))
    found, two_lines = _over_line_ends(read.lines, plains, mentioned, found)
    held = [one for _, _, one in found if isinstance(one, _Date)]
    by_line: defaultdict[int, list[_Date]] = defaultdict(list)
    for index, _, one in found:
        if isinstance(one, _Date):
            by_line[index].append(one)
    for ones in by_line.values():
        ones.sort(key=lambda one: one.found.start)
    _reach_birth(read.lines, by_line)
    passed.extend(_foreign(read.lines, plains, by_line))
    passed.extend(
        (one.line.element.id, one.line.row) for one in _dates(held, date_order, unread)
    )
    settled = set(map(id, held))
    found = [
        item
        for item in found
        if not isinstance(item[2], _Date) or id(item[2]) in settled
    ]
    details: list[Detail] = []
    left: Counter[tuple[str, int, str]] = Counter()
    left_rows: defaultdict[tuple[str, int, str], set[int | None]] = defaultdict(set)
    for index, _, one in sorted(found, key=lambda held: held[:2]):
        line = two_lines.get(id(one), read.lines[index])
        detail = _date_detail(one) if isinstance(one, _Date) else _detail(one, line)
        place = line.element.page, line.element.id
        if detail.personal and _asked_as(detail.kind) not in personal:
            left[_asked_as(detail.kind), *place] += 1
            left_rows[_asked_as(detail.kind), *place].add(line.row)
            continue
        if isinstance(one, Numbered) and one.holds_pan:
            left["pan", *place] += 1
            left_rows["pan", *place].add(line.row)
        if detail.kind == "email_link":
            detail = detail.model_copy(update={"kind": "web_address"})
        details.append(detail)
    details.extend(_scripts(read.lines))
    return Details(
        details=tuple(details),
        looked_for=_looked_for(result, read.unsearched, bool(passed)),
        left_out=tuple(
            LeftOut(
                kind=kind,
                page=page,
                element=element,
                count=count,
                rows=_rows_of(left_rows[kind, page, element]),
            )
            for (kind, page, element), count in left.items()
        ),
        unsearched=tuple(dict.fromkeys(read.unsearched)),
        passed_over=tuple(dict.fromkeys(element for element, _ in passed)),
        passed_over_rows=_passed_over_rows(passed),
    )


def _rows_of(rows: Collection[int | None]) -> tuple[int, ...]:
    """The rows of places in one element: none outside a table, and what is
    outside the rows of one with row 1."""
    return tuple(sorted({row or 1 for row in rows})) if any(rows) else ()


def _passed_over_rows(passed: Iterable[_Place]) -> tuple[TableRow, ...]:
    held: defaultdict[str, set[int | None]] = defaultdict(set)
    for element, row in passed:
        held[element].add(row)
    return tuple(
        TableRow(element=element, row=row)
        for element, rows in held.items()
        for row in _rows_of(rows)
    )


# What a line must hold to be searched.
_WORTH = re.compile(r"[0-9@]|://|(?i:www\.)")

_MENTIONS = {
    "aadhaar": re.compile(fold(words.AADHAAR_MENTIONS), re.IGNORECASE),
    "card": re.compile(fold(words.CARD_MENTIONS), re.IGNORECASE),
    "pan": re.compile(fold(words.PAN_MENTIONS), re.IGNORECASE),
}


def _mentioned(lines: Sequence[_Line]) -> frozenset[str]:
    """The kinds that the document speaks of somewhere."""
    return frozenset(
        kind
        for kind, pattern in _MENTIONS.items()
        if any(pattern.search(line.text) for line in lines)
    )


def _goes_on(first: _Line, then: _Line, written: str) -> bool:
    """Whether ``then`` can go on from ``first``, which is ``written``: it is of
    the same element, and in a table of the same row, unless ``first`` breaks off
    at a stroke."""
    return first.element.id == then.element.id and (
        first.row == then.row or written.endswith("/")
    )


def _broken(lines: Sequence[_Line], plains: Sequence[str]) -> Iterator[_Place]:
    """Where a date stands across two or three lines or cells of an element."""
    for at in range(len(lines) - 1):
        line = lines[at]
        if not _goes_on(line, lines[at + 1], plains[at]):
            continue
        pieces = [plains[at], plains[at + 1]]
        three = at + 2 < len(lines) and _goes_on(
            lines[at + 1], lines[at + 2], plains[at + 1]
        )
        two = dates.broken(pieces)
        if two or (three and dates.broken([*pieces, plains[at + 2]])):
            for held in lines[at : at + (2 if two else 3)]:
                yield held.element.id, held.row


# The scripts in whose languages a month's name is read, or could be.
_SCRIPTS_READ = frozenset({"Latin", "Devanagari", "Bengali"})
_A_YEAR = re.compile(
    r"(?<![0-9.,/\-])(?:1[89][0-9]{2}|20[0-9]{2}|2100)(?![0-9]|[.,/\-][0-9])"
)


def _foreign(
    lines: Sequence[_Line],
    plains: Sequence[str],
    dated: dict[int, list[_Date]],
) -> Iterator[_Place]:
    """Where, in an element mostly in a script whose month names are not read, a
    year stands that is of no date that was found."""
    # An element of ASCII alone is in Latin letters.
    others = {line.element.id for line in lines if not line.text.isascii()}
    held: defaultdict[str, list[_Line]] = defaultdict(list)
    loose: set[_Place] = set()
    for index, (line, plain) in enumerate(zip(lines, plains, strict=True)):
        element = line.element.id
        if element not in others:
            continue
        held[element].append(line)
        ones = dated.get(index, [])  # In the order of the line.
        for year in _A_YEAR.finditer(plain):
            at = bisect_right(ones, year.start(), key=lambda one: one.found.start)
            if not at or ones[at - 1].found.end <= year.start():
                loose.add((element, line.row))
                break
    for element, row in sorted(loose, key=lambda of: (of[0], of[1] or 0)):
        letters = _letters(held[element])
        script, most = max(letters.items(), key=lambda of: of[1], default=("", 0))
        if 2 * most > letters.total() and script not in _SCRIPTS_READ:
            yield element, row


def _over_line_ends(
    lines: Sequence[_Line],
    plains: Sequence[str],
    mentioned: frozenset[str],
    found: Sequence[tuple[int, int, "_Date | Numbered"]],
) -> tuple[list[tuple[int, int, "_Date | Numbered"]], dict[int, _Line]]:
    """``found``, with the numbers that a line end broke in place of their pieces,
    and the two lines that each of those stands in, by the number's identity."""
    by_line: defaultdict[int, list[Numbered]] = defaultdict(list)
    for index, _, one in found:
        if isinstance(one, Numbered):
            by_line[index].append(one)
    pieces: set[int] = set()
    broken: list[tuple[int, int, _Date | Numbered]] = []
    held: dict[int, _Line] = {}
    for at in range(len(lines) - 1):
        line, then = lines[at], lines[at + 1]
        place = line.element.id, line.row, line.column
        if (then.element.id, then.row, then.column) != place:
            continue
        joined, numbers = over_a_line_end(
            plains[at], plains[at + 1], above=line.above, mentioned=mentioned
        )
        for number in numbers:
            # Where the other line starts in the two as one.
            second = len(joined) - len(plains[at + 1])
            under = [
                *(one for one in by_line[at] if one.end > number.start),
                *(one for one in by_line[at + 1] if one.start + second < number.end),
            ]
            # Two whole numbers on two lines stay two.
            if any(one.mark != Mark.UNSURE for one in under):
                continue
            pieces.update(map(id, under))
            broken.append((at, number.start, number))
            glue = " " * (second - len(line.text))
            held[id(number)] = replace(line, text=f"{line.text}{glue}{then.text}")
    kept = [item for item in found if id(item[2]) not in pieces]
    return [*kept, *broken], held


def _found_in(
    line: _Line,
    plain: str,
    siblings: set[str],
    mentioned: frozenset[str],
    passed: list[_Place],
    unread: list[dates.Found],
    pan_asked: bool,
) -> Iterator[tuple[int, "_Date | Numbered"]]:
    """What stands in one line, each with where it starts. Where something may be
    a date and is not taken for one, the place is added to ``passed`` and the
    thing to ``unread``."""
    addresses = find_addresses(plain, pan_asked=pan_asked)
    for address in addresses:
        yield address.start, address
        # What an address holds is no date and no number of its own.
        gap = " " * (address.end - address.start)
        plain = plain[: address.start] + gap + plain[address.end :]
    for number in find_numbers(plain, above=line.above, mentioned=mentioned):
        yield number.start, number
    heading = line.row is None and line.element.type in _HEADINGS
    held = dates.find_dates(
        plain,
        heading=heading,
        siblings=siblings,
        above=[searchable(head) for head in line.above],
    )
    if not_taken := [one for one in held if one.passed]:
        passed.append((line.element.id, line.row))
        unread.extend(not_taken)
        held = [one for one in held if not one.passed]
    previous_end = 0
    ones: list[_Date] = []
    for place, found in enumerate(held):
        one = _Date(found, line, plain)
        following = held[place + 1].start if place + 1 < len(held) else None
        _label_of(one, min(previous_end, found.start), following)
        previous_end = found.end
        ones.append(one)
    _share_birth(ones)
    for one in ones:
        yield one.found.start, one


def _asked_as(kind: str) -> str:
    """The name by which a personal kind is asked for."""
    return "email" if kind == "email_link" else kind


def _cut(text: str | None) -> str | None:
    return None if text is None else text[:MAX_TEXT]


def _date_detail(one: _Date) -> Detail:
    line = one.line
    return Detail(
        kind="birth_date" if one.birth else "date",
        mark=Mark.AS_READ if one.value is not None else Mark.UNSURE,
        text=_cut(one.text),
        value=one.value,
        readings=one.readings,
        label=_cut(one.label),
        why=one.why,
        personal=one.birth,
        page=line.element.page,
        element=line.element.id,
        table=line.table,
        row=line.row,
        column=line.column,
    )


def _detail(one: Numbered, line: _Line) -> Detail:
    return Detail(
        kind=one.kind,
        mark=Mark(one.mark),
        text=_cut(one.masked or line.text[one.start : one.end]),
        value=_cut(one.value),
        label=_cut(one.label),
        why=one.why,
        personal=_asked_as(one.kind) in PERSONAL_KINDS,
        page=line.element.page,
        element=line.element.id,
        table=line.table,
        row=line.row,
        column=line.column,
    )


def _scripts(lines: Sequence[_Line]) -> Iterator[Detail]:
    """The script of the document and of each part."""
    total: Counter[str] = Counter()
    by_element: defaultdict[str, list[_Line]] = defaultdict(list)
    for line in lines:
        by_element[line.element.id].append(line)
    parts: list[Detail] = []
    for held in by_element.values():
        letters = _letters(held)
        total += letters
        main, every = _script(letters)
        if every is not None:
            element = held[0].element
            parts.append(
                Detail(
                    kind="script",
                    mark=Mark.AS_READ,
                    value=main or every,
                    page=element.page,
                    element=element.id,
                )
            )
    main, every = _script(total)
    if every is not None:
        yield Detail(kind="script", mark=Mark.AS_READ, value=main or every)
    yield from parts


def _many(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


_PASSED_OVER = "something that may be a date was not taken for one"


def _looked_for(
    result: Result, unsearched: Sequence[str], passed_over: bool
) -> tuple[LookedFor, ...]:
    failed = sum(e.status is ElementStatus.FAILED for e in result.elements)
    blank = [e for e in result.elements if _came_without_text(e)]
    charts = sum(map(_is_chart, blank))
    pictures = sum(map(_is_picture, blank)) - charts
    empty = len(blank) - charts - pictures
    doubted = sum(finding.check in _DOUBTING for finding in result.findings)
    reasons: list[str] = []
    if failed:
        reasons.append(f"{_many(failed, 'part was', 'parts were')} not read")
    if empty:
        reasons.append(f"{_many(empty, 'part was', 'parts were')} read as empty")
    if charts:
        reasons.append(f"{_many(charts, 'chart was', 'charts were')} not read")
    if pictures:
        reasons.append(f"{_many(pictures, 'picture was', 'pictures were')} not read")
    if doubted:
        places = _many(doubted, "place", "places")
        reasons.append(f"a check doubts the reading of {places}")
    if unsearched:
        count = len(set(unsearched))
        many = _many(count, "part was", "parts were")
        reasons.append(f"{many} not searched in full")
    found: list[LookedFor] = []
    for kind in _TEXT_KINDS:
        held = list(reasons)
        if kind == "date" and passed_over:
            held.append(_PASSED_OVER)
        state = CheckState.INCOMPLETE if held else CheckState.DONE
        found.append(LookedFor(kind=kind, state=state, why="; ".join(held) or None))
    return tuple(found)


# The flat facts.


def _number(iso: str) -> int:
    return int(iso.replace("-", ""))


def summarise_dates(
    result: Result,
    found: Details,
    elements: Iterable[Element] | None = None,
    *,
    rows: Rows | None = None,
) -> DateSummary:
    """The flat facts of the dates of ``elements`` of ``result``, such as those
    of one page or one element alone; of the whole document where ``elements`` is
    ``None``. ``found`` is ``find_details(result)``.

    A labelled birth date that was asked for is in ``found`` and still not among
    the dates here, so that the two answers never differ in that. ``rows``
    takes of a table only those of its rows.
    """
    held = result.elements if elements is None else tuple(elements)
    ids = {element.id for element in held}
    index = _index(result)
    rows = {one: set(chosen) for one, chosen in (rows or {}).items()}
    if rows:
        tables = {
            element.id: table
            for element in held
            if element.id in rows and (table := index.table(element)) is not None
        }
        _check_rows(tables, ids, rows)
    # Of the whole document every page counts, one with no element too.
    pages = None if elements is None else {element.page for element in held}
    seen: dict[tuple[str, ...], bool] = {}
    open_dates = any(
        element.status is ElementStatus.FAILED or _lacks_text(element)
        for element in held
    )
    open_dates = open_dates or not found.not_searched.isdisjoint(ids)
    for marked in (found.rows_passed_over, found.born_rows):
        open_dates = open_dates or any(
            element not in rows
            or any(row in (marked[element] or {1}) for row in rows[element])
            for element in ids
            if element in marked
        )
    # A finding of no row is of the whole table, such as a lost column.
    open_dates = open_dates or any(
        finding.rows is None or any(_chosen(rows, element, r) for r in finding.rows)
        for element in ids
        for finding in index.doubts.get(element, ())
    )
    if pages is None:
        open_dates = open_dates or bool(index.doubted) or index.doubted_whole
    else:
        open_dates = open_dates or index.doubted_whole
        open_dates = open_dates or not index.doubted.isdisjoint(pages)
    for element_id in ids:
        if element_id in rows:
            by_row = found.by_row.get(element_id, {})
            stated = [d for row in rows[element_id] for d in by_row.get(row, ())]
        else:
            stated = found.by_element.get(element_id, ())
        for detail in stated:
            if detail.kind == "birth_date":
                open_dates = True
            if detail.kind != "date":
                continue
            readings = detail.readings
            if isinstance(detail.value, str):
                readings = (detail.value,)
            # Of a century that nothing settles, a date is in no range: from 1926
            # to 2026 would meet every time that is asked for.
            if len({reading[:4] for reading in readings}) != 1:
                open_dates = True
            else:
                seen[readings] = len(readings) > 1
    every = [_number(reading) for readings in seen for reading in readings]
    return DateSummary(
        dates=len(seen),
        dates_unsure=sum(seen.values()),
        date_first=min(every, default=None),
        date_last=max(every, default=None),
        dates_open=int(open_dates),
    )


# What is on a page.


# Scripts whose words no space parts.
_UNSPACED = frozenset(
    {"Chinese characters", "Japanese kana", "Thai", "Lao", "Khmer", "Myanmar"}
)
# The line that opens or closes a block of code in Markdown.
_FENCE = re.compile(r"(?m)^ {0,3}(?P<fence>`{3,}|~{3,})")


# What Markdown writes around words, outside its fences.
_IMAGE = re.compile(r"!\[[^\]\n]{0,500}\]\([^)\n]{0,2000}\)")
_LINK = re.compile(r"\[([^\]\n]{0,500})\]\([^)\n]{0,2000}\)")
_HEADING_MARK = re.compile(r"(?m)^ {0,3}#{1,6}(?=\s|$)")
_DISPLAYED = re.compile(r"\$\$(.{1,2000}?)\$\$", re.DOTALL)
_EMPHASIS = re.compile(r"\*\*|__|`")


@dataclass
class _Page:
    """A part read as Markdown: what its marks say, and its words without them."""

    headings: int = 0
    pictures: int = 0
    formulas: int = 0
    lines: list[str] = field(default_factory=list[str])


_SEPARATOR = re.compile(r"\|?\s*:?-{3,}:?(?:\s*\|\s*:?-{3,}:?)+\s*\|?")


def _without_pipes(line: str) -> str:
    """A row of a table without the signs that part its cells."""
    if _SEPARATOR.fullmatch(line):
        return ""
    if not (line.startswith("|") or line.endswith("|")):
        return line
    return " ".join(cell.strip() for cell in line.split("|") if cell.strip())


def _shown_lines(text: str) -> list[str]:
    """The words of a piece of marked-up text, a line for each of its lines."""
    lines, _ = lines_of(text, markup=True)
    return [shown for line in lines if (shown := _without_pipes(line))]


def _read_marks(text: str) -> _Page:
    page = _Page()
    at = 0
    for fence in (*_fences(text), (len(text), len(text), len(text))):
        start, inside, end = fence
        outside = text[at:start]
        page.headings += len(_HEADING_MARK.findall(outside))
        page.pictures += len(_IMAGE.findall(outside))
        page.formulas += len(_DISPLAYED.findall(outside))
        outside = _LINK.sub(r"\1", _IMAGE.sub("", _HEADING_MARK.sub("", outside)))
        outside = _EMPHASIS.sub("", _DISPLAYED.sub(r"\1", outside))
        page.lines += _shown_lines(outside)
        page.lines += code_lines(text[inside:end])[0]  # Code as it stands.
        at = end if end == len(text) else text.find("\n", end) + 1 or len(text)
    return page


def _words(lines: Sequence[_Line], letters: Counter[str]) -> int | None:
    unspaced = sum(number for script, number in letters.items() if script in _UNSPACED)
    if 2 * unspaced > letters.total():
        return None
    return sum(
        any(map(str.isalnum, word)) for line in lines for word in line.text.split()
    )


def _fences(text: str) -> list[tuple[int, int, int]]:
    """Where each block of code that a fence opens starts, where its code does
    and where it ends; one that is never closed ends with the text."""
    found: list[tuple[int, int, int]] = []
    open_with, start, inside = "", 0, 0
    for one in _FENCE.finditer(text):
        fence = one["fence"]
        if not open_with:
            open_with, start = fence, one.start()
            inside = text.find("\n", one.end()) + 1 or len(text)
        elif fence.startswith(open_with):
            found.append((start, inside, one.start()))
            open_with = ""
    if open_with:
        found.append((start, inside, len(text)))
    return found


def _fenced_blocks(text: str) -> list[str]:
    """What stands in each block of code that ``text`` opens with a fence. The
    name after a fence is not read: it is the reader's guess, not the
    document's."""
    return [text[inside:end] for _, inside, end in _fences(text)]


def _code_blocks(element: Element) -> list[str]:
    """The code of each block of it that ``element`` holds."""
    if element.type is ElementType.CODE:
        return [element.text or ""]
    if element.text_format is TextFormat.MARKDOWN:
        return _fenced_blocks(element.text or "")
    return []


def _percent(share: float) -> int:
    """A share as a whole number of a hundred: none and all only where it is."""
    if share <= 1e-9:
        return 0
    if share >= 1 - 1e-9:
        return 100
    return min(max(round(100 * share), 1), 99)


_ElementLines = tuple[list[_Line], dict[int, list[_Line]], bool]
"""The lines of an element, those of each row, and whether that is all."""


@dataclass
class _Index:
    """What is asked of a result for every piece of it, gathered once."""

    result: weakref.ref[Result]
    elements: dict[int, list[Element]]
    """By page."""
    pages: frozenset[int]
    shares: dict[int, tuple[float, float]]
    """By page: what no box covers and what pictures' boxes cover."""

    doubts: dict[str, list[Finding]]
    """By element, what checks doubt of it."""
    doubted: frozenset[int]
    """The pages that a check doubts as a whole."""
    doubted_whole: bool
    """Whether a check doubts the whole document."""

    own: frozenset[int]
    """The ``id`` of each element of the result: only these are kept, so that
    copies that a caller makes do not pile up."""

    read_tables: dict[int, tuple[Element, ElementTable | None]] = field(
        default_factory=dict[int, "tuple[Element, ElementTable | None]"]
    )
    read_lines: dict[int, tuple[Element, "_ElementLines"]] = field(
        default_factory=dict[int, "tuple[Element, _ElementLines]"]
    )

    def table(self, element: Element) -> ElementTable | None:
        """``tables_in`` of ``element`` alone, read once."""
        held = self.read_tables.get(id(element))
        if held is None or held[0] is not element:
            held = element, next(iter(tables_in([element])), None)
            if id(element) in self.own:
                self.read_tables[id(element)] = held
        return held[1]

    def lines(
        self, element: Element, chosen: Collection[int] | None
    ) -> tuple[list[_Line], bool]:
        """The lines of ``element`` that count, of the rows chosen, read once."""
        held = self.read_lines.get(id(element))
        if held is None or held[0] is not element:
            held = element, self._read_once(element)
            if id(element) in self.own:
                self.read_lines[id(element)] = held
        every, rows, whole = held[1]
        if chosen is None:
            return every, whole
        return [
            line for row in sorted(set(chosen)) for line in rows.get(row, ())
        ], whole

    def _read_once(self, element: Element) -> "_ElementLines":
        table = self.table(element)
        lines, whole, _ = _lines(table, element)
        if element.text_format in _MARKED_UP and (table is None or table.table is None):
            if element.text_format is TextFormat.MARKDOWN:
                shown = _read_marks(element.text or "").lines
            else:
                shown = _shown_lines(element.text or "")
            lines = [_Line(line, element) for line in shown]
        rows: defaultdict[int, list[_Line]] = defaultdict(list)
        for line in lines:
            rows[line.row or 1].append(line)
        return lines, dict(rows), whole


_INDEXES: dict[int, _Index] = {}


def _index(result: Result) -> _Index:
    key = id(result)
    held = _INDEXES.get(key)
    if held is None or held.result() is not result:
        elements: defaultdict[int, list[Element]] = defaultdict(list)
        for element in result.elements:
            elements[element.page].append(element)
        doubting = [one for one in result.findings if one.check in _DOUBTING]
        doubts: defaultdict[str, list[Finding]] = defaultdict(list)
        for one in doubting:
            if one.element is not None:
                doubts[one.element].append(one)
        held = _Index(
            weakref.ref(result, lambda _: _INDEXES.pop(key, None)),
            dict(elements),
            frozenset(one.number for one in result.pages),
            {},
            dict(doubts),
            frozenset(
                one.page
                for one in doubting
                if one.element is None and one.page is not None
            ),
            any(one.element is None and one.page is None for one in doubting),
            frozenset(map(id, result.elements)),
        )
        _INDEXES[key] = held
    return held


def _shares_of(index: _Index, page: int) -> tuple[float, float]:
    if (found := index.shares.get(page)) is None:
        boxes = [(e.bounding_box, _is_picture(e)) for e in index.elements.get(page, ())]
        found = index.shares[page] = (
            1 - covered_share(box for box, _ in boxes),
            covered_share(box for box, picture in boxes if picture),
        )
    return found


def _page_shares(result: Result, pages: Collection[int]) -> tuple[int | None, ...]:
    """What no box covers and what the boxes of pictures cover, of each of
    ``pages``, as the mean over them."""
    if not pages:
        return None, None
    index = _index(result)
    shares = [_shares_of(index, page) for page in pages]
    return (
        _percent(sum(empty for empty, _ in shares) / len(shares)),
        _percent(sum(pictures for _, pictures in shares) / len(shares)),
    )


def count_contents(
    result: Result,
    elements: Iterable[Element] | None = None,
    *,
    page: int | None = None,
    rows: Rows | None = None,
) -> Contents:
    """What is on the ``page`` of that number, in ``elements`` of ``result``, or,
    with neither, in the whole document. ``rows`` takes of a table only those
    of its rows. The shares of a page are those of the whole pages that the
    elements are on. It searches nothing."""
    if elements is not None and page is not None:
        raise ValueError("give the elements or a page, not both")
    if page is not None:
        index = _index(result)
        held = tuple(index.elements.get(page, ()))
        pages = {page} & index.pages
    elif elements is not None:
        held = tuple(elements)
        pages = {element.page for element in held}
    else:
        held = result.elements
        pages = set(_index(result).pages)
    marked = {
        element.id: _read_marks(element.text or "")
        for element in held
        if element.text_format is TextFormat.MARKDOWN
        and element.status is not ElementStatus.FAILED
    }
    read = _read(held, rows, _index(result))
    letters = _letters(read.lines)
    main, scripts = _script(letters)
    charts = sum(map(_is_chart, held))
    pictured = sum(page.pictures for page in marked.values())
    code = [block for element in held for block in _code_blocks(element)]
    told = sorted({name for block in code if (name := language_of(block))})
    empty, covered = _page_shares(result, pages)
    return Contents(
        words=_words(read.lines, letters),
        characters=sum(len(line.text) for line in read.lines),
        tables=read.tables,
        pictures=sum(map(_is_picture, held)) - charts + pictured,
        charts=charts,
        headings=sum(element.type in _HEADED for element in held)
        + sum(page.headings for page in marked.values()),
        formulas=sum(
            element.type is ElementType.FORMULA
            or element.text_format is TextFormat.LATEX
            for element in held
        )
        + sum(page.formulas for page in marked.values()),
        code_blocks=len(code),
        code_language=told[0] if len(told) == 1 else None,
        code_languages=", ".join(told) or None,
        pictures_not_read=sum(
            _is_picture(element) and not (element.text or "").strip()
            for element in held
        )
        + pictured,
        page_empty_percent=empty,
        page_pictures_percent=covered,
        script=main,
        scripts=scripts,
    )
