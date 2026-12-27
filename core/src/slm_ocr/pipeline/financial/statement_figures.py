"""Figures that a document states outside the tables of transactions, under a
label: in its text, or in a box of its own. They are only ever compared."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from slm_ocr.pipeline.financial import words
from slm_ocr.pipeline.financial.content import Place
from slm_ocr.pipeline.financial.money import figure_of, read_amount
from slm_ocr.pipeline.financial.report import NoteKind
from slm_ocr.pipeline.financial.statement_rows import Label, finer, label_of
from slm_ocr.pipeline.numbers import is_blank
from slm_ocr.pipeline.table_grid import Cell, Table

_MAX_TEXT_LINE = 200
_KINDS = {
    Label.OPENING: NoteKind.OPENING_BALANCE,
    Label.CLOSING: NoteKind.CLOSING_BALANCE,
    Label.TOTAL_IN: NoteKind.TOTAL_IN,
    Label.TOTAL_OUT: NoteKind.TOTAL_OUT,
}
# In text, where a bare "balance" or "report" is a word like any other.
_TEXT_LABEL = re.compile(
    "|".join(
        rf"(?P<{name}>(?<![a-zà-ÿ])(?:{pattern})(?![a-zà-ÿ]))"
        for name, pattern in (
            ("vague", words.VAGUE),
            (Label.OPENING, words.OPENING),
            (Label.CLOSING, words.CLOSING),
            (Label.TOTAL_IN, words.TOTAL_IN),
            (Label.TOTAL_OUT, words.TOTAL_OUT),
        )
    )
)
_VAGUE = re.compile(words.VAGUE)
_CURRENCY = r"(?:[$€£₹]|EUR|GBP|USD|INR|CHF|Rs\.?)"
# An amount written with its cents, so that no account number or day is one.
_AMOUNT = re.compile(
    rf"""
    (?<![A-Za-z0-9.,])
    (?: [(+\-\u2212] \s? )? (?: {_CURRENCY} \s? )? (?: [+\-\u2212] \s? )?
    (?: [0-9]{{1,3}} (?: [.,'\u2019 \u00a0\u2009\u202f] [0-9]{{2,3}} )* | [0-9]+ )
    [.,] [0-9]{{2}} (?![0-9]|[.,][0-9])
    \)? (?: \s? (?:EUR|€|GBP|£|USD|INR|CHF) )? \)?
    (?: \s? \(? (?: CR | DR | Cr | Dr | OD | H | S ) (?![A-Za-z]) \)? )? -?
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class Stated:
    kind: NoteKind | None
    """``None`` where the words do not say which figure it is."""

    value: Decimal
    mark: str
    """``CR``, ``DR`` or empty."""

    label: str
    """As written."""

    place: Place
    row: int | None = None
    column: int | None = None
    heading: str = ""
    """The heading it stands under."""

    apart: bool = False
    """Its box is headed as something else."""


def of_something_else(text: str) -> bool:
    """Whether a heading says that what is under it is not the account's."""
    return bool(words.SOMETHING_ELSE.search(text[:_MAX_TEXT_LINE]))


def _stated(
    kind: NoteKind | None,
    written: str,
    label: str,
    place: Place,
    mark: str | None,
) -> Stated | None:
    amount = read_amount(written, mark)
    if amount is None or finer(written, amount, 2, mark):
        return None
    return Stated(kind, amount.value, amount.mark, label.strip(" :"), place)


def in_text(place: Place, text: str, mark: str | None) -> Iterator[Stated | None]:
    """The figure that each label in the lines of ``text`` states; ``None`` for a
    label with no figure that can be read."""
    lines = [line.strip() for line in text.split("\n")]
    for number, line in enumerate(lines):
        lower = line.lower()
        if len(line) > _MAX_TEXT_LINE or len(lower) != len(line):
            continue
        found = list(_TEXT_LABEL.finditer(lower))
        read_to = 0
        for at, label in enumerate(found):
            end = found[at + 1].start() if at + 1 < len(found) else len(line)
            written = _amount_after(lines, number, line[label.end() : end])
            # Words before a label make it part of a sentence.
            before = line[read_to : label.start()].rstrip()
            apart = before.endswith(("·", "•", "|", "\u2013", "\u2014"))
            read_to = label.end()
            if written is None or not (apart or _only_filler(before)):
                yield None
                continue
            read_to += written[1]
            name = str(label.lastgroup)
            kind = None if name == "vague" else _KINDS[Label(name)]
            said = line[label.start() : label.end()]
            yield _stated(kind, written[0], said, place, mark)


def _only_filler(text: str) -> bool:
    name = words.normalised(text)
    return not name or words.FILLER.fullmatch(" " + name) is not None


def _amount_after(lines: list[str], number: int, rest: str) -> tuple[str, int] | None:
    """The amount that ``rest`` of a line states for the label before it, or the
    line under it, and how much of ``rest`` it takes."""
    # Dates give way to spaces, so that no figure of one is an amount.
    searched = words.DATES.sub(lambda date: " " * len(date[0]), rest)
    amount = _AMOUNT.search(searched)
    if amount and _only_filler(rest[: amount.start()]):
        return amount[0], amount.end()
    below = lines[number + 1] if number + 1 < len(lines) else ""
    if _only_filler(rest) and _AMOUNT.fullmatch(below):
        return below, 0
    return None


def in_table(
    place: Place, table: Table, rows: list[list[Cell]], mark: str | None
) -> Iterator[Stated]:
    """The figures of a table of labels and their figures, side by side or one
    under the other."""
    head = [cell for cell in rows[0] if not is_blank(cell.text)] if rows else []
    title = head[0].text if len(head) == 1 else table.caption
    apart = of_something_else(title)
    for row in rows:
        for cell in row:
            name = words.normalised(cell.text)
            label = label_of(cell.text)
            vague = _VAGUE.fullmatch(name) is not None
            if not vague and label not in _KINDS:
                continue
            value = _beside(table, row, cell, mark)
            if value is None:
                continue
            kind = None if vague or label is None else _KINDS[label]
            found = _stated(kind, figure_of(value), cell.text, place, mark)
            if found:
                yield Stated(
                    found.kind,
                    found.value,
                    found.mark,
                    found.label,
                    place,
                    value.row + 1,
                    value.column + 1,
                    apart=apart,
                )


def _beside(
    table: Table, row: list[Cell], label: Cell, mark: str | None
) -> Cell | None:
    """The first figure to the right of a label, and else the one under it."""
    right = next(
        (
            other
            for other in row
            if other.column > label.column and read_amount(figure_of(other), mark)
        ),
        None,
    )
    if right and any(
        label.column < other.column < right.column and label_of(other.text)
        for other in row
    ):
        right = None
    below = table.at(label.row + label.row_span, label.column)
    return next(
        (c for c in (right, below) if c and read_amount(figure_of(c), mark)),
        None,
    )
