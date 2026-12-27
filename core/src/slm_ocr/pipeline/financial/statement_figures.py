"""Opening and closing balances that a document states under a label, in its text,
in a box of its own or in a row of a table. They are only ever compared."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from slm_ocr.pipeline.financial import words
from slm_ocr.pipeline.financial.content import Place
from slm_ocr.pipeline.financial.money import figure_of, read_amount
from slm_ocr.pipeline.financial.report import NoteKind
from slm_ocr.pipeline.financial.statement_rows import finer
from slm_ocr.pipeline.table_grid import Cell, Table

_MAX_TEXT_LINE = 200
_PATTERNS = (
    (NoteKind.OPENING_BALANCE, words.OPENING),
    (NoteKind.CLOSING_BALANCE, words.CLOSING),
)
# In text a label stands alone: a bare word such as "balance" is no label.
_TEXT_LABEL = re.compile(
    "|".join(
        rf"(?P<{kind}>(?<![a-zà-ÿ])(?:{pattern})(?![a-zà-ÿ]))"
        for kind, pattern in _PATTERNS
    )
)
_LABELS = tuple((kind, re.compile(pattern)) for kind, pattern in _PATTERNS)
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
    kind: NoteKind
    value: Decimal
    mark: str
    """``CR``, ``DR`` or empty."""

    label: str
    """As written."""

    place: Place
    row: int | None = None
    column: int | None = None


def label_of(text: str) -> NoteKind | None:
    """Which balance ``text``, as a whole, names."""
    name = words.normalised(text)
    if not name:
        return None
    return next((kind for kind, said in _LABELS if said.fullmatch(name)), None)


def stated(
    kind: NoteKind,
    written: str,
    label: str,
    place: Place,
    mark: str | None,
) -> Stated | None:
    amount = read_amount(written, mark)
    if amount is None or finer(written, amount, 2, mark):
        return None
    return Stated(kind, amount.value, amount.mark, label.strip(" :"), place)


def _only_filler(text: str) -> bool:
    name = words.normalised(text)
    return not name or words.FILLER.fullmatch(" " + name) is not None


def in_text(place: Place, text: str, mark: str | None) -> Iterator[Stated | None]:
    """The figure after each label in the lines of ``text``, or on the line under
    it; ``None`` for a label with none."""
    lines = [line.strip() for line in text.split("\n")]
    for number, line in enumerate(lines):
        lower = line.lower()
        if len(line) > _MAX_TEXT_LINE or len(lower) != len(line):
            continue
        for label in _TEXT_LABEL.finditer(lower):
            rest = line[label.end() :]
            # Dates give way to spaces, so that no figure of one is an amount.
            searched = words.DATES.sub(lambda date: " " * len(date[0]), rest)
            amount = _AMOUNT.search(searched)
            if amount and _only_filler(rest[: amount.start()]):
                written = amount[0]
            else:
                below = lines[number + 1] if number + 1 < len(lines) else ""
                alone = _only_filler(rest) and _AMOUNT.fullmatch(below)
                written = below if alone else ""
            kind = NoteKind(str(label.lastgroup))
            said = line[label.start() : label.end()]
            yield stated(kind, written, said, place, mark)


def in_table(
    place: Place, table: Table, rows: list[list[Cell]], mark: str | None
) -> Iterator[Stated]:
    """The figures of a table of labels and their figures, side by side or one
    under the other."""
    for row in rows:
        for cell in row:
            if (kind := label_of(cell.text)) is None:
                continue
            right = next((c for c in row if c.column > cell.column), None)
            below = table.at(cell.row + cell.row_span, cell.column)
            for value in (right, below):
                if value is None:
                    continue
                if found := stated(kind, figure_of(value), cell.text, place, mark):
                    yield Stated(
                        kind,
                        found.value,
                        found.mark,
                        found.label,
                        place,
                        value.row + 1,
                        value.column + 1,
                    )
                    break
