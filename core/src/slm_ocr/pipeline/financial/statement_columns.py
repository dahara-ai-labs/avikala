"""Which columns of a table are a statement's.

The date, the balance and a column that says which side an amount is on are
found by their headings or by what they hold. Every other column with figures of
money in it is one that may move the balance. A heading suggests how, and the
running balances prove it (``statement_check``), in whatever words the table is
headed.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import IntEnum

from slm_ocr.pipeline.financial import words
from slm_ocr.pipeline.financial.money import figure_of, read_amount
from slm_ocr.pipeline.numbers import is_blank
from slm_ocr.pipeline.table_grid import Cell, Table

HEADING_SEARCH = 6


class Heading(IntEnum):
    """What a heading says of a column of money."""

    OUT = -1
    UNKNOWN = 0
    IN = 1
    AMOUNT = 2
    """Both ways, as the sign or mark of each figure says."""


@dataclass(frozen=True)
class Columns:
    header_rows: int
    count: int
    date: int
    balance: int | None
    money: tuple[tuple[int, Heading], ...]
    """Each column of figures that may move the balance."""

    mark: int | None = None
    balance_mark: int | None = None


class NotAStatementTableError(Exception):
    def __init__(self, *, schedule: bool = False, quantities: bool = False) -> None:
        super().__init__()
        self.schedule = schedule
        self.quantities = quantities


_ROLES = {"out": Heading.OUT, "in": Heading.IN, "amount": Heading.AMOUNT}
_SIDE = re.compile(r"(?:S|H|D|C|CR|DR|AF|BIJ)\.?", re.IGNORECASE)


def _role(heading: str) -> str | None:
    """What a column headed ``heading`` holds; ``reference`` for one that numbers
    or names."""
    name = words.normalised(heading)
    if words.BALANCE_MARK_COLUMN.search(name):
        return "balance_mark"
    if words.MARK_COLUMN.search(name):
        return "mark"
    if words.NOT_THE_BALANCE.search(name):
        return None
    if words.BALANCE_COLUMN.search(name):
        return "balance"
    if words.TWO_SIDES.search(name):
        return "amount"
    amount = words.AMOUNT_COLUMN.search(name)
    if words.REFERENCE_COLUMN.search(name) and not amount:
        return "reference"
    if words.DATE_COLUMN.search(name):
        return "date"
    for role, pattern in (("out", words.OUT_COLUMN), ("in", words.IN_COLUMN)):
        if pattern.search(name):
            return role
    return "amount" if amount else None


def rows_of(table: Table) -> list[list[Cell]]:
    rows: list[list[Cell]] = [[] for _ in range(table.row_count)]
    for cell in table.cells:
        rows[cell.row].append(cell)
    return rows


def is_date(text: str) -> bool:
    found = words.DATES.match(text.strip())
    return found is not None and found.end() >= len(text.strip().rstrip("."))


# A day and a month with no year, which only a column of dates makes one.
_DAY_AND_MONTH = re.compile(r"[0-3]?[0-9][./-][0-3]?[0-9]\.?")


def is_day(text: str) -> bool:
    return is_date(text) or _DAY_AND_MONTH.fullmatch(text.strip()) is not None


def is_money(text: str, mark: str | None) -> bool:
    """Whether ``text`` is a figure of money: written with its cents, or with its
    thousands parted, or in a document that writes no cents any amount."""
    if is_date(text) or (amount := read_amount(text, mark)) is None:
        return False
    cents = amount.value.as_tuple().exponent == -2
    grouped = re.search(r"[0-9][.,'\u00a0\u2009\u202f ][0-9]{3}(?![0-9])", text)
    return mark is None or cents or grouped is not None


def heading_roles(row: Sequence[Cell], mark: str | None) -> dict[int, str]:
    """The roles that the cells of a row name, if it is a row of headings."""
    # One cell across the columns names a section, not what they hold.
    section = len(row) == 1 and row[0].column_span > 1
    if section or any(read_amount(figure_of(cell), mark) for cell in row):
        return {}
    return {
        column: role
        for cell in row
        if (role := _role(cell.text))
        for column in range(cell.column, cell.column + cell.column_span)
    }


def _headings(rows: list[list[Cell]], mark: str | None) -> tuple[dict[int, str], int]:
    """The role of each column that a heading names, and the rows of headings."""
    roles: dict[int, str] = {}
    header_rows = 0
    for number, row in enumerate(rows[:HEADING_SEARCH]):
        found = heading_roles(row, mark)
        named = {role for role in found.values() if role != "reference"}
        # One column of money under a heading is enough where the dates show
        # themselves.
        alone = number == 0 and bool(named & {*_ROLES, "balance"})
        if len(named) >= 2 or alone or (roles and found):
            roles |= found
            header_rows = number + 1
        elif roles:
            break
    return roles, header_rows


def columns_of(
    table: Table,
    rows: list[list[Cell]],
    before: Columns | None,
    mark: str | None,
) -> Columns | None:
    """The columns of a table of transactions; ``None`` if it is not one."""
    roles, header_rows = _headings(rows, mark)
    if not roles and before is not None and before.count == table.column_count:
        return _continued(before, rows, mark)
    headings = " ".join(cell.text.lower() for row in rows[:header_rows] for cell in row)
    if "interest" in headings and ("principal" in headings or "capital" in headings):
        raise NotAStatementTableError(schedule=True)
    if words.NOT_A_STATEMENT.search(headings):
        raise NotAStatementTableError(quantities=True)

    def of(role: str) -> list[int]:
        return sorted(column for column, held in roles.items() if held == role)

    body = rows[header_rows:]
    filled, money, side = _contents(table.column_count, body, mark)
    date = of("date")[0] if of("date") else _date_column(table.column_count, body)
    if date is None:
        return None
    marks = of("mark") or [
        column
        for column in range(table.column_count)
        if filled[column] >= 2 and side[column] == filled[column]
    ]
    balance_marks = of("balance_mark")
    taken = {date, *of("date"), *of("reference"), *marks, *balance_marks}
    columns = [
        column
        for column in range(table.column_count)
        if column not in taken
        and (roles.get(column) in _ROLES or money[column])
        and not _is_column_of_days(body, column)
    ]
    balance = of("balance")[-1] if of("balance") else None
    headed = {roles.get(column) for column in columns} & {*_ROLES}
    if balance is None and len(columns) >= 2 and not headed:
        # Headed in words that are not known: the last column of figures, if it
        # goes down the table as a balance does.
        dated = sum(any(cell.column == date for cell in row) for row in body)
        if 2 * money[columns[-1]] > dated:
            balance = columns[-1]
    columns = [column for column in columns if column != balance]
    named = bool(of("balance") or headed)
    if balance is not None and not columns:
        # A list of balances, as of each day's end, with no transaction of its
        # own.
        raise NotAStatementTableError
    if not columns or not (named or balance is not None):
        return None
    return Columns(
        header_rows=header_rows,
        count=table.column_count,
        date=date,
        balance=balance,
        money=tuple(
            (column, _ROLES.get(roles.get(column, ""), Heading.UNKNOWN))
            for column in columns
        ),
        mark=marks[0] if marks else None,
        balance_mark=balance_marks[0] if balance_marks else None,
    )


def _continued(before: Columns, rows: list[list[Cell]], mark: str | None) -> Columns:
    """The columns of the table before, for one that goes on with it: and any
    that has its first figures here."""
    known = {before.date, before.balance, before.mark, before.balance_mark}
    known.update(column for column, _ in before.money)
    _, money, _ = _contents(before.count, rows, mark)
    added = (
        (column, Heading.UNKNOWN)
        for column in range(before.count)
        if column not in known
        and money[column]
        and not _is_column_of_days(rows, column)
    )
    return replace(before, header_rows=0, money=tuple(sorted((*before.money, *added))))


def _contents(
    width: int, rows: list[list[Cell]], mark: str | None
) -> tuple[list[int], list[int], list[int]]:
    """For each column, its cells that are filled, that hold money and that say
    a side."""
    filled, money, side = [0] * width, [0] * width, [0] * width
    for row in rows:
        for cell in row:
            if is_blank(cell.text):
                continue
            filled[cell.column] += 1
            money[cell.column] += is_money(figure_of(cell), mark)
            side[cell.column] += _SIDE.fullmatch(cell.text.strip()) is not None
    return filled, money, side


def _date_column(width: int, body: list[list[Cell]]) -> int | None:
    """The first column most of whose cells are dates."""
    dates, filled = [0] * width, [0] * width
    for row in body:
        for cell in row:
            if not is_blank(cell.text):
                filled[cell.column] += 1
                dates[cell.column] += is_date(cell.text)
    return next(
        (
            column
            for column, count in enumerate(dates)
            if count and 2 * count >= filled[column]
        ),
        None,
    )


def _is_column_of_days(body: list[list[Cell]], column: int) -> bool:
    """Whether every cell of a column is a day and a month, as a value date is
    written: no amount of money starts with a zero."""
    texts = [
        cell.text.strip()
        for row in body
        for cell in row
        if cell.column == column and not is_blank(cell.text)
    ]
    return (
        bool(texts)
        and all(_DAY_AND_MONTH.fullmatch(text) for text in texts)
        and any(text.startswith("0") and text[1:2].isdigit() for text in texts)
    )


def looks_like_transactions(rows: list[list[Cell]], mark: str | None) -> bool:
    dated = sum(
        any(is_date(cell.text) for cell in row)
        and any(
            not is_date(cell.text) and read_amount(figure_of(cell), mark) is not None
            for cell in row
        )
        for row in rows
    )
    return dated >= 2
