"""The rows of a table of transactions.

A row is a **line** only if it is read in full: a balance, exactly one amount and
nothing in them that cannot be read. No word of a row is needed to say so.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from slm_ocr.pipeline.financial.money import (
    Amount,
    decimals_of,
    figure_of,
    read_amount,
)
from slm_ocr.pipeline.financial.statement_columns import Columns, is_day
from slm_ocr.pipeline.numbers import is_blank
from slm_ocr.pipeline.table_grid import Cell, Table

_SIGNS = {
    **dict.fromkeys(("CR", "C", "H", "BIJ"), 1),
    **dict.fromkeys(("DR", "D", "S", "AF"), -1),
}
# A column whose figures have mostly so many decimals is of rates, not of money.
_RATE_DECIMALS = 4
_MAX_LABEL = 200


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
    number: int
    """1 for the table's first row."""

    balance: Balance | None = None
    figures: tuple[Figure, ...] = ()
    """Its amounts that are not zero."""

    unread: bool = False
    """A figure of it could not be read."""

    dated: bool = False
    label: str = ""
    """Its words."""

    text: str = ""
    """All its cells, to tell a row printed twice."""

    @property
    def full(self) -> bool:
        return self.balance is not None and len(self.figures) == 1 and not self.unread

    @property
    def amounts(self) -> bool:
        """It has an amount, so that it may be a transaction."""
        return bool(self.figures) or self.unread


def _balance(amount: Amount, side: str = "") -> Balance:
    mark = side or amount.mark
    signed = None
    if mark:
        signed = abs(amount.value) if mark == "CR" else -abs(amount.value)
    return Balance(signed, amount.value)


def finer(written: str, amount: Amount, usual: int, mark: str | None) -> bool:
    """Whether it is certainly written finer than the money beside it, as an
    amount with the mark of a footnote joined to it can be: ``1,200`` and a
    raised ``2`` come out as ``1,2002``. While no decimal mark is known, a figure
    that may yet be one with its thousands parted is not."""
    if decimals_of(amount) <= max(usual, 2):
        return False
    other = None if mark else read_amount(written, ",")
    return other is None or decimals_of(other) > max(usual, 2)


class Reader:
    """Reads every row of a table, one ``Row`` each."""

    def __init__(
        self, table: Table, columns: Columns, rows: Sequence[Sequence[Cell]],
        mark: str | None,
    ) -> None:  # fmt: skip
        self.table = table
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

    def read(self, number: int, row: Sequence[Cell]) -> Row:
        columns = self.columns
        amounts: dict[int, Amount] = {}
        unread = False
        labels: list[str] = []
        for cell in row:
            dated_cell = cell.column == columns.date and is_day(cell.text)
            if dated_cell or is_blank(cell.text):
                continue
            if cell.column in (columns.mark, columns.balance_mark):
                continue
            if cell.column not in self.wanted:
                labels.append(cell.text)
                continue
            written = figure_of(cell)
            amount = read_amount(written, self.mark)
            if amount and (
                cell.column in self.rates
                or not finer(written, amount, self.usual, self.mark)
            ):
                amounts[cell.column] = amount
                self.figures.append(written)
            elif cell.column_span == 1 and any(map(str.isdigit, cell.text)):
                unread = True
            else:
                labels.append(cell.text)
        balance = None
        if columns.balance in amounts:
            side = self._side(number, columns.balance_mark)
            balance = _balance(amounts.pop(columns.balance), side)
        side = _SIGNS.get(self._side(number, columns.mark), 0)
        date = self.table.at(number - 1, columns.date)
        return Row(
            number,
            balance,
            tuple(
                Figure(column, amount.value, side or _SIGNS.get(amount.mark, 0))
                for column, amount in sorted(amounts.items())
                if amount.value
            ),
            unread,
            date is not None and is_day(date.text),
            " ".join(labels)[:_MAX_LABEL],
            " ".join(cell.text for cell in row)[:_MAX_LABEL],
        )

    def _side(self, number: int, column: int | None) -> str:
        """What a column of marks says on a row."""
        cell = None if column is None else self.table.at(number - 1, column)
        side = "" if cell is None else cell.text.strip(" .").upper()
        if column == self.columns.balance_mark and side:
            return "CR" if _SIGNS.get(side, 0) > 0 else "DR"
        return side
