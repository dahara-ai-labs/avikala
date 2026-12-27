"""The rows of one table of transactions: lines, balances carried into it, and
rows that state a figure and are no transaction."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from slm_ocr.pipeline.financial import words
from slm_ocr.pipeline.financial.money import (
    Amount,
    decimals_of,
    figure_of,
    is_ambiguous,
    read_amount,
)
from slm_ocr.pipeline.financial.statement_columns import Columns, Heading, is_day
from slm_ocr.pipeline.numbers import is_blank
from slm_ocr.pipeline.table_grid import Cell

_SIDES = {
    "CR": "CR",
    "C": "CR",
    "H": "CR",
    "BIJ": "CR",
    "DR": "DR",
    "D": "DR",
    "S": "DR",
    "AF": "DR",
}
_SIGNS = {"CR": 1, "DR": -1}
# Decimals that a rate is written with, and money is not.
_RATE_DECIMALS = 4
_MAX_LABEL = 200


class RowKind(StrEnum):
    LINE = "line"
    START = "start"
    """A balance that the lines after it go on from: opening or carried."""

    CLOSE = "close"
    """A closing balance."""

    TOTAL = "total"
    BALANCE = "balance"
    """A balance with no amount and no label that says what it is."""

    BREAK = "break"
    """Words after which the lines may be of something else."""


class Label(StrEnum):
    OPENING = "opening"
    CARRY = "carry"
    CLOSING = "closing"
    TOTAL_IN = "total_in"
    TOTAL_OUT = "total_out"


@dataclass(frozen=True)
class Balance:
    """A balance as written. With ``CR`` or ``DR`` it is ``signed``, above zero
    for money of the account's holder. Without, it is ``written``, and which
    side it is on is the statement's convention, found by the check."""

    signed: Decimal | None
    written: Decimal

    def held(self, view: int) -> Decimal:
        """What the account's holder has; below zero for what they owe."""
        return view * self.written if self.signed is None else self.signed

    def shown(self, held: Decimal, view: int) -> str:
        """``held`` written as this balance is."""
        if self.signed is None:
            return str(view * held or abs(held))
        return f"{abs(held)} {'DR' if held < 0 else 'CR'}"


@dataclass(frozen=True)
class Figure:
    """An amount of a row, in one column."""

    column: int
    value: Decimal
    """As written."""

    side: int = 0
    """1 if marked ``CR``, -1 if ``DR``."""


@dataclass(frozen=True)
class Row:
    kind: RowKind
    number: int
    """1 for the table's first row."""

    figures: tuple[Figure, ...] = ()
    """Its amounts that are not zero."""

    balance: Balance | None = None
    balance_unreadable: bool = False
    unreadable: bool = False
    """An amount of it could not be read."""

    doubtful: bool = False
    """It may be a row of totals and no transaction."""

    label: str = ""
    brought: bool = False
    """A balance brought or carried forward."""

    pending: bool = False
    correction: bool = False
    """It corrects or reverses another."""

    date: str = ""
    currency: str = ""
    """The one sign or code written with its figures."""


def balance_of(amount: Amount) -> Balance:
    signed = None
    if amount.mark:
        signed = abs(amount.value) if amount.mark == "CR" else -abs(amount.value)
    return Balance(signed, amount.value)


def finer(written: str, amount: Amount, usual: int, mark: str | None) -> bool:
    """Whether it is certainly written finer than the money beside it, as an
    amount with the mark of a footnote joined to it can be: ``1,200`` and a
    raised ``2`` come out as ``1,2002``. While no decimal mark is known, a figure
    that may have thousands parted is not."""
    sure = mark is not None or not is_ambiguous(written)
    return sure and decimals_of(amount) > max(usual, 2)


class Reader:
    """Reads the rows of a table whose columns are known."""

    def __init__(
        self, columns: Columns, rows: Sequence[list[Cell]], mark: str | None
    ) -> None:
        self.columns = columns
        self.mark = mark
        self.figures: list[str] = []
        """The amounts and balances as written."""

        self.wanted = {column for column, _ in columns.money} | {columns.balance}
        found: dict[int, list[int]] = {}
        for row in rows:
            for cell in row:
                if cell.column in self.wanted and (
                    amount := read_amount(figure_of(cell), mark)
                ):
                    found.setdefault(cell.column, []).append(decimals_of(amount))
        self.rates = {
            column
            for column, places in found.items()
            if 2 * sum(each >= _RATE_DECIMALS for each in places) > len(places)
        }
        counts = Counter(
            each
            for column, places in found.items()
            if column not in self.rates
            for each in places
        )
        self.usual = max(counts, key=lambda each: (counts[each], each), default=2)

    def read(self, row: list[Cell], *, headings_again: bool) -> Row | None:
        """What a row is; ``None`` for one that states nothing."""
        if headings_again:
            return Row(RowKind.BREAK, row[0].row + 1)
        columns = self.columns
        amounts: dict[int, Amount] = {}
        unreadable: set[int] = set()
        labels: list[str] = []
        date = ""
        for cell in row:
            if is_blank(cell.text):
                continue
            if cell.column == columns.date and is_day(cell.text):
                date = cell.text
            elif cell.column in (columns.mark, columns.balance_mark):
                continue
            elif cell.column in self.wanted:
                written = figure_of(cell)
                amount = read_amount(written, self.mark)
                rate = cell.column in self.rates
                if amount and (
                    rate or not finer(written, amount, self.usual, self.mark)
                ):
                    amounts[cell.column] = amount
                    self.figures.append(written)
                elif cell.column_span == 1 and any(map(str.isdigit, cell.text)):
                    unreadable.add(cell.column)
                else:
                    labels.append(cell.text)
            else:
                labels.append(cell.text)
        label = " ".join(labels)[:_MAX_LABEL]
        balance = None
        if columns.balance in amounts:
            written = amounts.pop(columns.balance)
            side = self._side(row, columns.balance_mark)
            balance = balance_of(written)
            if side:
                balance = balance_of(Amount(written.value, side))
        number = row[0].row + 1
        kind = label_of(label) if label else None
        if kind in (Label.OPENING, Label.CARRY, Label.CLOSING):
            if balance is None and len(amounts) == 1:
                # With no column of balances it stands among the amounts.
                [(_, amount)] = amounts.items()
                balance = balance_of(amount)
            return Row(
                RowKind.CLOSE if kind is Label.CLOSING else RowKind.START,
                number,
                balance=balance,
                label=label,
                brought=kind is Label.CARRY,
            )
        side = _SIGNS.get(self._side(row, columns.mark), 0)
        figures = tuple(
            Figure(column, amount.value, side or _SIGNS.get(amount.mark, 0))
            for column, amount in sorted(amounts.items())
            if amount.value
        )
        moving = unreadable - {columns.balance}
        if not figures and not moving:
            if balance is not None:
                return Row(RowKind.BALANCE, number, balance=balance, label=label)
            # Words across the columns, or that name an account or a currency.
            spanning = any(c.column_span > 1 and not is_blank(c.text) for c in row)
            if not date and label and (spanning or words.NEW_PART.search(label)):
                return Row(RowKind.BREAK, number)
            return None
        headings = dict(columns.money)
        sides = {headings.get(figure.column) for figure in figures}
        total = bool(words.NAMES_A_TOTAL.search(label)) or bool(
            words.TOTAL_ROW.fullmatch(words.normalised(label))
        )
        both = {Heading.OUT, Heading.IN} <= sides
        if not date and (total or both):
            return Row(RowKind.TOTAL, number, figures, balance=balance, label=label)
        pending = bool(words.PENDING.search(label))
        currencies = {amount.currency for amount in amounts.values()} - {""}
        return Row(
            RowKind.LINE,
            number,
            figures,
            balance=balance,
            balance_unreadable=columns.balance in unreadable,
            unreadable=bool(moving),
            # With neither a date nor a balance it may be a total.
            doubtful=total or both or pending or (not date and balance is None),
            label=f"{date} {label}".strip().lower(),
            pending=pending,
            correction=bool(words.CORRECTION.search(label)),
            date=date,
            currency=currencies.pop() if len(currencies) == 1 else "",
        )

    def _side(self, row: list[Cell], column: int | None) -> str:
        """``CR`` or ``DR`` as the cell of ``column`` says it, or empty."""
        written = next(
            (cell.text.strip(" .").upper() for cell in row if cell.column == column),
            "",
        )
        return _SIDES.get(written, "")


_LABELS = {
    Label.OPENING: words.OPENING,
    Label.CARRY: words.CARRY,
    Label.CLOSING: words.CLOSING,
    Label.TOTAL_IN: words.TOTAL_IN,
    Label.TOTAL_OUT: words.TOTAL_OUT,
}
_WHOLE_LABEL = {
    label: re.compile(rf"(?:your |the )?(?:{pattern}){words.FILLER.pattern}")
    for label, pattern in _LABELS.items()
}


def label_of(text: str) -> Label | None:
    """What a whole label or heading of a cell names."""
    name = words.normalised(text)
    return next(
        (label for label, pattern in _WHOLE_LABEL.items() if pattern.fullmatch(name)),
        None,
    )
