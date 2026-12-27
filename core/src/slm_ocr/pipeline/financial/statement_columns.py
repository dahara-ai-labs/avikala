"""Which columns of a table are a statement's: by their headings, and in a table
with none, by what they hold."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from slm_ocr.pipeline.financial import words
from slm_ocr.pipeline.financial.money import read_amount
from slm_ocr.pipeline.numbers import is_blank
from slm_ocr.pipeline.table_grid import Cell, Table

HEADING_SEARCH = 6


_MONEY_ROLES = frozenset({"amount", "out", "in", "balance"})


@dataclass(frozen=True)
class Columns:
    header_rows: int
    count: int
    date: int | None
    balance: int | None
    out: tuple[int, ...]
    into: tuple[int, ...]
    amount: int | None
    mark: int | None
    balance_mark: int | None = None
    unnamed: tuple[int, int] | None = None
    """Money out and in of a table with no headings, as they most often are."""

    @property
    def amounts(self) -> tuple[int, ...]:
        single = () if self.amount is None else (self.amount,)
        return tuple(sorted({*self.out, *self.into, *single, *(self.unnamed or ())}))

    @property
    def money(self) -> frozenset[int]:
        balance = () if self.balance is None else (self.balance,)
        marks = (self.mark, self.balance_mark)
        mark = (column for column in marks if column is not None)
        return frozenset({*self.amounts, *balance, *mark})


class NotAStatementTableError(Exception):
    def __init__(self, *, schedule: bool) -> None:
        super().__init__()
        self.schedule = schedule


def _role(heading: str) -> str | None:
    """What a column headed ``heading`` holds."""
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
        return None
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


# A day and a month with no year, which only a column headed as dates makes one.
_DAY_AND_MONTH = re.compile(r"[0-3]?[0-9][./-][0-3]?[0-9]\.?")


def is_day(text: str) -> bool:
    return is_date(text) or _DAY_AND_MONTH.fullmatch(text.strip()) is not None


def heading_roles(row: Sequence[Cell], mark: str | None) -> dict[int, str]:
    """The roles that the cells of a row name, if it is a row of headings."""
    # One cell across the columns names a section, not what they hold.
    section = len(row) == 1 and row[0].column_span > 1
    if section or any(read_amount(cell.text, mark) for cell in row):
        return {}
    return {
        column: role
        for cell in row
        if (role := _role(cell.text))
        for column in range(cell.column, cell.column + cell.column_span)
    }


def columns_of(
    table: Table,
    rows: list[list[Cell]],
    before: Columns | None,
    mark: str | None,
) -> Columns | None:
    """The columns of a table of transactions; ``None`` if it is not one."""
    roles: dict[int, str] = {}
    header_rows = 0
    for number, row in enumerate(rows[:HEADING_SEARCH]):
        found = heading_roles(row, mark)
        # One column of money under a heading is enough where the dates show
        # themselves.
        alone = number == 0 and bool(_MONEY_ROLES & set(found.values()))
        if len(set(found.values())) >= 2 or alone or (roles and found):
            roles |= found
            header_rows = number + 1
        elif roles:
            break
    if not roles:
        if before is not None and before.count == table.column_count:
            return replace(before, header_rows=0)
        return _from_content(table, rows, mark)
    headings = " ".join(cell.text.lower() for row in rows[:header_rows] for cell in row)
    if "interest" in headings and ("principal" in headings or "capital" in headings):
        raise NotAStatementTableError(schedule=True)
    if words.NOT_A_STATEMENT.search(headings):
        raise NotAStatementTableError(schedule=False)

    def of(role: str) -> tuple[int, ...]:
        return tuple(sorted(column for column, held in roles.items() if held == role))

    out, into = of("out"), of("in")
    # Of two columns of amounts, the account's own is the one filled in on every
    # line; another holds what some lines were before conversion.
    amounts = () if out and into else of("amount")
    amounts = tuple(
        sorted(amounts, key=lambda column: _filled(rows[header_rows:], column))
    )
    balances, marks = of("balance"), of("mark")
    date = of("date")[0] if of("date") else _date_column(table, rows[header_rows:])
    if date is None or not (out or into or amounts):
        return None
    return Columns(
        header_rows=header_rows,
        count=table.column_count,
        date=date,
        balance=balances[-1] if balances else None,
        out=out,
        into=into,
        amount=amounts[-1] if amounts else None,
        mark=marks[0] if marks else None,
        balance_mark=of("balance_mark")[0] if of("balance_mark") else None,
    )


def _filled(rows: list[list[Cell]], column: int) -> int:
    return sum(
        cell.column == column and not is_blank(cell.text)
        for row in rows
        for cell in row
    )


def _date_column(table: Table, body: list[list[Cell]]) -> int | None:
    """The first column most of whose cells are dates."""
    dates = [0] * table.column_count
    filled = [0] * table.column_count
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


def _from_content(
    table: Table, rows: list[list[Cell]], mark: str | None
) -> Columns | None:
    """The columns of a table with no headings: a date, one or two of amounts and
    a balance, which is taken to be the last."""
    date = _date_column(table, rows)
    if date is None or len(rows) < 3:
        return None
    amounts = [0] * table.column_count
    filled = [0] * table.column_count
    for row in rows:
        for cell in row:
            if cell.column != date and not is_blank(cell.text):
                filled[cell.column] += 1
                amounts[cell.column] += read_amount(cell.text, mark) is not None
    numeric = [
        column
        for column, count in enumerate(amounts)
        if count and 2 * count > filled[column]
    ]
    if len(numeric) not in (2, 3):
        return None
    *moving, balance = numeric
    return Columns(
        header_rows=0,
        count=table.column_count,
        date=date,
        balance=balance,
        out=(),
        into=(),
        amount=moving[0] if len(moving) == 1 else None,
        mark=None,
        unnamed=(moving[0], moving[1]) if len(moving) == 2 else None,
    )


def looks_like_transactions(rows: list[list[Cell]], mark: str | None) -> bool:
    dated = sum(
        any(is_date(cell.text) for cell in row)
        and any(
            not is_date(cell.text) and read_amount(cell.text, mark) is not None
            for cell in row
        )
        for row in rows
    )
    return dated >= 2
