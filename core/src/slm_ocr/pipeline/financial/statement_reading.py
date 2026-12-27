"""The parts of a statement, read from its tables and text: each account's
transaction lines and balances in the order they are written, and what is stated
apart from them.

Nothing is judged here. An amount that cannot be read is kept as such, and a
table of transactions that cannot be read leaves a gap, across which no balance
is compared.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum

from slm_ocr.pipeline.financial import words
from slm_ocr.pipeline.financial.content import Content, Place, TableBlock
from slm_ocr.pipeline.financial.money import (
    Amount,
    decimal_mark_in,
    is_ambiguous,
    read_amount,
)
from slm_ocr.pipeline.financial.statement_columns import (
    HEADING_SEARCH,
    Columns,
    Heading,
    NotAStatementTableError,
    columns_of,
    heading_roles,
    is_day,
    looks_like_transactions,
    rows_of,
)
from slm_ocr.pipeline.financial.statement_dates import day_of
from slm_ocr.pipeline.numbers import is_blank
from slm_ocr.pipeline.table_grid import Cell, Table

MAX_LINES = 20_000
"""Transaction lines and balances of a document; a longer one is not judged."""

# Lines of text that are longer are prose, not a label and its figure.
_MAX_TEXT_LINE = 200
# Accounts in a document, and figures stated apart from the lines of one.
_MAX_STATED = 100
# Figures of rows of totals in an account.
_MAX_TOTALS = 500
# Labels in the text of a document; a longer search would take seconds.
_MAX_LABELS = 2_000


# What a column that says which side an amount is on may hold.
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


class Kind(StrEnum):
    LINE = "line"
    """A transaction."""

    BALANCE = "balance"
    """A balance with no movement of its own."""

    GAP = "gap"
    """Where transactions may be that were not read."""

    BOUNDARY = "boundary"
    """A heading between two tables: what follows may be of another account."""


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
    """An amount of a line, in one column."""

    column: int
    value: Decimal
    """As written."""

    side: int = 0
    """1 if marked ``CR``, -1 if ``DR``: what it then adds is not a matter of the
    column or of the statement's convention."""


@dataclass(frozen=True)
class Entry:
    """A row of a table of transactions, or a balance stated in the text."""

    kind: Kind
    place: Place | None = None
    table: int | None = None
    """Which table, counted through the document."""

    row: int | None = None
    """1 for the table's first row; ``None`` in text."""

    figures: tuple[Figure, ...] = ()
    """Its amounts that are not zero."""

    unreadable: bool = False
    """An amount of it could not be read."""

    doubtful: bool = False
    """It may be a row of totals and no transaction."""

    balance: Balance | None = None
    balance_unreadable: bool = False
    balance_column: int | None = None
    label: str = ""
    """The words of the row, and its date."""

    date: str = ""
    carried: bool = False
    """A balance brought or carried forward."""

    closing: bool = False
    on_date: bool = False
    """A balance on a date, by its words neither brought nor carried."""


class Stated(StrEnum):
    OPENING = "opening"
    CLOSING = "closing"


@dataclass(frozen=True)
class StatedBalance:
    """An opening or closing balance stated apart from the lines."""

    which: Stated
    balance: Balance
    place: Place
    row: int | None = None
    column: int | None = None
    tied: bool = True
    """It can be of no account or thing but the one it is given to."""

    vague: bool = False
    """Its words do not say for certain that it opens or closes the account, as
    a balance on a date does not."""


@dataclass(frozen=True)
class StatedTotal:
    money_in: bool | None
    """``None`` for a figure of a row of totals, whose column says which way."""

    value: Decimal
    place: Place
    table: int | None = None
    row: int | None = None
    column: int | None = None
    """The column of the lines' table that it is the total of, from 0; ``None``
    for one stated apart, which its words place."""

    stated_column: int | None = None
    """Where it is written, from 1."""

    tied: bool = True


@dataclass
class Account:
    number: str | None = None
    entries: list[Entry] = field(default_factory=list[Entry])
    stated: list[StatedBalance] = field(default_factory=list[StatedBalance])
    totals: list[StatedTotal] = field(default_factory=list[StatedTotal])
    charges: list[Decimal] = field(default_factory=list[Decimal])
    ended: bool = False
    """A closing balance has followed its lines."""

    headings: dict[int, Heading] = field(default_factory=dict[int, Heading])
    """What the headings say of each column of figures."""

    currency: str = ""
    """The one sign or code of its figures, where they show one."""

    def balances(self, which: Stated) -> list[StatedBalance]:
        return [stated for stated in self.stated if stated.which is which]

    @property
    def lines(self) -> list[Entry]:
        return [entry for entry in self.entries if entry.kind is Kind.LINE]

    def first_opening(self) -> Balance | None:
        in_tables = (entry.balance for entry in self.entries if entry.balance)
        return next(
            (stated.balance for stated in self.balances(Stated.OPENING)),
            next(in_tables, None),
        )


@dataclass
class Reading:
    accounts: list[Account]
    not_read: list[str]
    card: bool = False
    """Its words say that it is of a card."""

    schedule: bool = False
    """A table of it is of interest and principal."""

    too_large: bool = False

    unproven_mark: bool = False
    """No amount shows whether a mark parts thousands or decimals, and for one
    of them it matters."""

    figures: list[str] = field(default_factory=list[str])
    """The amounts and balances as written."""


def _speaks_of_a_balance(label: str) -> bool:
    name = words.normalised(label)
    return bool(words.BALANCE_WORD.search(name)) and "transfer" not in name


def _balance_of(amount: Amount) -> Balance:
    signed = None
    if amount.mark:
        signed = abs(amount.value) if amount.mark == "CR" else -abs(amount.value)
    return Balance(signed, amount.value)


class _Label(StrEnum):
    OPENING = "opening"
    CARRY = "carry"
    CLOSING = "closing"
    TOTAL_IN = "total_in"
    TOTAL_OUT = "total_out"
    CHARGES = "charges"
    DATED = "dated"


_LABELS = {
    _Label.OPENING: words.OPENING,
    _Label.CARRY: words.CARRY,
    _Label.CLOSING: words.CLOSING,
    _Label.TOTAL_IN: words.TOTAL_IN,
    _Label.TOTAL_OUT: words.TOTAL_OUT,
    _Label.CHARGES: words.CHARGES,
    _Label.DATED: words.DATED,
}
_WHOLE_LABEL = {
    label: re.compile(rf"(?:your |the )?(?:{pattern}){words.FILLER.pattern}")
    for label, pattern in _LABELS.items()
}
# In text, where a bare "balance" or "report" is a word like any other.
_IN_TEXT = {
    **_LABELS,
    _Label.CARRY: r"(?:balance )?(?:brought|carried) forward",
}
_TEXT_LABEL = re.compile(
    "|".join(
        rf"(?P<{label}>(?<![a-zà-ÿ])(?:{pattern})(?![a-zà-ÿ]))"
        for label, pattern in _IN_TEXT.items()
    )
)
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


def _label_of(text: str) -> _Label | None:
    """What a whole label or heading of a cell names."""
    name = words.normalised(text)
    return next(
        (label for label, pattern in _WHOLE_LABEL.items() if pattern.fullmatch(name)),
        None,
    )


def _only_filler(text: str) -> bool:
    return words.FILLER.fullmatch(" " + words.normalised(text)) is not None or (
        not words.normalised(text)
    )


def _labelled_amounts(text: str) -> Iterator[tuple[_Label, tuple[str, str] | None]]:
    """Each label in the lines of ``text``, with the amount written for it and
    the words from the label up to it, if there is an amount."""
    lines = [line.strip() for line in text.split("\n")]
    for number, line in enumerate(lines):
        lower = line.lower()
        if len(line) > _MAX_TEXT_LINE or len(lower) != len(line):
            continue
        found = list(_TEXT_LABEL.finditer(lower))
        read_to = 0
        for at, label in enumerate(found):
            end = found[at + 1].start() if at + 1 < len(found) else len(line)
            amount = _amount_after(lines, number, line[label.end() : end])
            name = _Label(str(label.lastgroup))
            # Words before a label make it part of a sentence.
            before = line[read_to : label.start()].rstrip()
            apart = before.endswith(("·", "•", "|", "\u2013", "\u2014"))
            if amount is None or not (apart or _only_filler(before)):
                read_to = label.end()
                yield name, None
                continue
            written, after = amount
            read_to = label.end() + after
            yield name, (written, line[label.start() : read_to])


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


@dataclass(frozen=True)
class _Dated:
    """A balance stated for a date."""

    date: tuple[int, int, int]
    balance: Balance
    place: Place
    account: Account
    tied: bool

    def stated(self, which: Stated, *, vague: bool) -> StatedBalance:
        return StatedBalance(
            which, self.balance, self.place, tied=self.tied, vague=vague
        )


def _kind_of_heading(text: str) -> str:
    """``own`` for a heading of the statement's own, ``other`` for one of
    something beside it, and ``unknown`` for any other."""
    line = text[:_MAX_TEXT_LINE]
    named = bool(words.NAMES_AN_ACCOUNT.search(line))
    if words.OTHER_HEADING.search(line) and not named:
        return "other"
    return "own" if named or words.OWN_HEADING.search(line) else "unknown"


def _side_of_lines(date: tuple[int, int, int], account: Account) -> Stated | None:
    """Whether a balance on ``date`` is before all the lines or after them all."""
    days = [day for line in account.lines if (day := day_of(line.date))]
    if not days:
        return None
    # By month and day alone, as most lines write no year; the date has to be in
    # the month next to the lines, so that a year's end does not turn them round.
    first, last = min(day[1:] for day in days), max(day[1:] for day in days)
    on = date[1:]
    if on < first and first[0] - on[0] <= 1:
        return Stated.OPENING
    if on > last and on[0] - last[0] <= 1:
        return Stated.CLOSING
    return None


class _Reader:
    def __init__(self, mark: str | None) -> None:
        self.mark = mark
        self.account = Account()
        self.reading = Reading(accounts=[self.account], not_read=[])
        self.columns: Columns | None = None
        self.tables = 0
        self.entries = 0
        self.labels = 0
        self.dated: list[_Dated] = []
        self.headings: set[str] = set()
        self.boundary = False
        self.headed = False
        """A heading has been read; the first is the document's title."""

        self.apart = False
        """The last heading was of something else, or of no known thing."""

        self.box_apart = False
        """The table being read is headed as something else."""

        self.pending = False
        """The last heading was over transactions still to come."""

        # Of each column, what its lines add up to and how many there are, since
        # the table's start or its last total.
        self.sums: dict[int, tuple[Decimal, int]] = {}

    def number(self, number: str) -> None:
        """Turn to the account of ``number``."""
        number = re.sub(r"[ -]", "", number).upper()
        if self.reading.too_large:
            return
        if self.account.number in (None, number):
            self.account.number = number
            return
        for account in self.reading.accounts:
            if account.number == number:
                self.account = account
                return
        self.new_account(number)

    def new_account(self, number: str | None) -> None:
        # A new account within a table keeps that table's columns.
        self.account = Account(number, headings=dict(self.account.headings))
        self.reading.accounts.append(self.account)
        self.reading.too_large |= len(self.reading.accounts) > _MAX_STATED
        self.columns = None

    def opening(self, balance: Balance) -> None:
        """An opening balance: after a closing one, of another account."""
        if self.account.ended and self.account.first_opening() != balance:
            self.new_account(None)

    def add(self, entry: Entry) -> None:
        self.entries += 1
        if self.entries > MAX_LINES:
            self.reading.too_large = True
        else:
            if entry.closing and self.account.lines:
                self.account.ended = True
            self.account.entries.append(entry)

    def note(self, text: str) -> None:
        if words.CARD.search(text):
            self.reading.card = True

    def heading(self, text: str) -> None:
        """A heading: it may start a part of the document that is of something
        else, or name another account."""
        line = text[:_MAX_TEXT_LINE]
        self.pending = bool(words.PENDING.search(line))
        if self.pending or words.CONTINUED.search(line):
            return
        name = words.normalised(line)
        # One met before is a page's repeated one.
        if not name or name in self.headings or len(self.headings) >= _MAX_STATED:
            return
        self.headings.add(name)
        self.boundary = True
        kind = _kind_of_heading(line)
        self.apart = kind == "other" or (kind == "unknown" and self.headed)
        self.headed = True

    def text(self, place: Place, text: str, *, heading: bool) -> None:
        self.note(text)
        # A line of a few words over a box heads it, however it was taken.
        short = len(text) <= 60 and "\n" not in text and not any(map(str.isdigit, text))
        if heading or (short and _kind_of_heading(text) == "other"):
            self.heading(text)
        for line in text.split("\n"):
            if len(line) <= _MAX_TEXT_LINE and (
                found := words.ACCOUNT_NUMBER.search(line)
            ):
                self.number(found["number"])
        for label, written in _labelled_amounts(text):
            self.labels += 1
            if self.labels > _MAX_LABELS:
                self.reading.too_large = True
                return
            if written is None:
                continue
            if label is _Label.DATED:
                self.on_date(written[1], written[0], place)
            else:
                self.stated(label, written[0], place, under=written[1])

    def stated(
        self,
        label: _Label,
        written: str,
        place: Place,
        row: int | None = None,
        column: int | None = None,
        *,
        under: str = "",
    ) -> None:
        """A figure that the text or a summary states under a label."""
        amount = read_amount(written, self.mark)
        stated = (self.account.stated, self.account.totals, self.account.charges)
        self.reading.too_large |= max(map(len, stated)) >= _MAX_STATED
        if amount is None or self.reading.too_large:
            return
        self.reading.figures.append(written)
        balance = _balance_of(amount)
        tied = not (self.apart or self.box_apart)
        vague = bool(words.VAGUE_BALANCE.search(words.normalised(under)))
        if label is _Label.OPENING:
            if tied:
                self.opening(balance)
            self.account.stated.append(
                StatedBalance(Stated.OPENING, balance, place, row, column, tied, vague)
            )
        elif label is _Label.CLOSING:
            if self.account.lines:
                self.account.ended = True
            self.account.stated.append(
                StatedBalance(Stated.CLOSING, balance, place, row, column, tied, vague)
            )
        elif label is _Label.CARRY:
            self.add(
                Entry(
                    Kind.BALANCE,
                    place,
                    row=row,
                    balance=balance,
                    carried=True,
                )
            )
        elif label is _Label.CHARGES:
            self.account.charges.append(abs(amount.value))
        else:
            self.account.totals.append(
                StatedTotal(
                    label is _Label.TOTAL_IN,
                    abs(amount.value),
                    place,
                    row=row,
                    stated_column=column,
                    tied=tied,
                )
            )

    def on_date(self, text: str, written: str, place: Place) -> None:
        """A balance stated for the date in ``text``."""
        found = words.DATES.search(text[:_MAX_TEXT_LINE])
        date = day_of(found[0]) if found else None
        amount = read_amount(written, self.mark)
        if date and amount and len(self.dated) < _MAX_STATED:
            self.reading.figures.append(written)
            tied = not (self.apart or self.box_apart)
            self.dated.append(
                _Dated(date, _balance_of(amount), place, self.account, tied)
            )

    def place_dated(self) -> None:
        """Of the balances an account states for two dates or more, the earliest
        opens it and the latest closes it. One date alone says which it is only
        if every line is after it, or every line before it."""
        for account in self.reading.accounts:
            found = [each for each in self.dated if each.account is account]
            if not found:
                continue
            if len({each.date for each in found}) < 2:
                if which := _side_of_lines(found[0].date, account):
                    # One date alone does not say what the balance is.
                    account.stated.append(found[0].stated(which, vague=True))
                continue
            for which, each in (
                (Stated.OPENING, min(found, key=lambda each: each.date)),
                (Stated.CLOSING, max(found, key=lambda each: each.date)),
            ):
                account.stated.append(each.stated(which, vague=False))

    def summary(self, place: Place, table: Table, rows: list[list[Cell]]) -> None:
        """A table of labels and their figures, side by side or one under the
        other."""
        head = [cell for cell in rows[0] if not is_blank(cell.text)] if rows else []
        title = head[0].text if len(head) == 1 else table.caption
        self.box_apart = _kind_of_heading(title) == "other"
        for row in rows:
            for cell in row:
                label = _label_of(cell.text)
                dated = label in (_Label.DATED, _Label.CARRY) and words.DATES.search(
                    cell.text[:_MAX_TEXT_LINE]
                )
                if label is None or (label is _Label.CARRY and not dated):
                    continue
                # The first figure to its right, and else the one under it.
                beside = (
                    other
                    for other in row
                    if other.column > cell.column and read_amount(other.text, self.mark)
                )
                below = table.at(cell.row + cell.row_span, cell.column)
                right = next(beside, None)
                if right and any(
                    cell.column < other.column < right.column and _label_of(other.text)
                    for other in row
                ):
                    right = None
                for value in (right, below):
                    if value and read_amount(value.text, self.mark):
                        if dated or label is _Label.DATED:
                            self.on_date(cell.text, value.text, place)
                        else:
                            self.stated(
                                label,
                                value.text,
                                place,
                                value.row + 1,
                                value.column + 1,
                                under=cell.text,
                            )
                        break
        self.box_apart = False

    def table(self, place: Place, table: Table) -> None:
        rows = rows_of(table)
        self.note(table.caption)
        for row in rows[:HEADING_SEARCH]:
            for cell in row:
                self.note(cell.text)
        self.tables += 1
        if self.pending or words.PENDING.search(table.caption[:_MAX_TEXT_LINE]):
            return
        try:
            columns = columns_of(table, rows, self.columns, self.mark)
        except NotAStatementTableError as other:
            self.reading.schedule |= other.schedule
            return
        if columns is None:
            if looks_like_transactions(rows, self.mark):
                self.reading.not_read.append(place.element_id)
                self.add(Entry(Kind.GAP, place))
            else:
                self.summary(place, table, rows)
            return
        self._belongs(columns, rows)
        self.columns = columns
        self.account.headings.update(columns.money)
        self.sums = {}
        for row in rows[columns.header_rows :]:
            # Headings repeated part-way down, as over a page break.
            if row and len(set(heading_roles(row, self.mark).values())) < 2:
                self._row(place, columns, row, edge=row in (rows[-1], rows[0]))

    def _belongs(self, columns: Columns, rows: list[list[Cell]]) -> None:
        """Turn to another account for a table in another currency, and note a
        heading since the account's last lines."""
        wanted = {column for column, _ in columns.money} | {columns.balance}
        currencies = {
            amount.currency
            for row in rows
            for cell in row
            if cell.column in wanted
            and (amount := read_amount(cell.text, self.mark))
            and amount.currency
        }
        if len(currencies) == 1:
            [currency] = currencies
            if self.account.currency not in ("", currency) and self.account.lines:
                self.new_account(None)
            self.account.currency = currency
        if self.boundary and self.account.lines:
            self.add(Entry(Kind.BOUNDARY))
        self.boundary = False

    def _row(
        self, place: Place, columns: Columns, row: list[Cell], *, edge: bool
    ) -> None:
        amounts: dict[int, Amount] = {}
        unreadable: set[int] = set()
        labels: list[str] = []
        date = ""
        wanted = {column for column, _ in columns.money} | {columns.balance}
        for cell in row:
            if is_blank(cell.text):
                continue
            if cell.column == columns.date and is_day(cell.text):
                date = cell.text
            elif cell.column in (columns.mark, columns.balance_mark):
                continue
            elif cell.column in wanted:
                if amount := read_amount(cell.text, self.mark):
                    amounts[cell.column] = amount
                    self.reading.figures.append(cell.text)
                elif cell.column_span == 1 and any(map(str.isdigit, cell.text)):
                    unreadable.add(cell.column)
                else:
                    labels.append(cell.text)
            else:
                labels.append(cell.text)
        label = " ".join(labels)
        balance = None
        if columns.balance is not None:
            balance = amounts.pop(columns.balance, None)
        balance_unreadable = columns.balance in unreadable
        number = row[0].row + 1
        if not amounts and balance is None and not unreadable:
            # A heading stands alone in its row, unlike more of a description.
            if not date and sum(not is_blank(cell.text) for cell in row) == 1:
                self._heading(label)
            return
        if balance is not None and columns.balance_mark is not None:
            side = _side_in(row, columns.balance_mark)
            balance = replace(balance, mark=side or balance.mark)
        found = Entry(
            Kind.BALANCE,
            place,
            table=self.tables,
            row=number,
            balance=None if balance is None else _balance_of(balance),
            balance_unreadable=balance_unreadable,
            balance_column=None if columns.balance is None else columns.balance + 1,
            label=f"{date} {label}".strip().lower(),
            date=date,
        )
        kind = _label_of(label) if label else None
        # At the head or foot of a table, a row with no date that speaks of a
        # balance is one that is carried, whatever its other words.
        if kind is None and edge and not date and _speaks_of_a_balance(label):
            kind = _Label.CARRY
        on_date = bool(_WHOLE_LABEL[_Label.DATED].fullmatch(words.normalised(label)))
        if on_date:
            kind = _Label.CARRY
        if kind is not None and kind in (_Label.OPENING, _Label.CARRY, _Label.CLOSING):
            self._balance_row(found, kind, amounts, on_date=on_date)
            return
        headings = dict(columns.money)
        sides = {
            headings.get(column) for column, amount in amounts.items() if amount.value
        }
        total = bool(words.NAMES_A_TOTAL.search(label[:_MAX_TEXT_LINE])) or bool(
            words.TOTAL_ROW.fullmatch(words.normalised(label))
        )
        both = {Heading.OUT, Heading.IN} <= sides
        if not date and (total or both):
            self._totals(found, headings, amounts)
            if found.balance is not None:
                self.add(replace(found, closing=True))
            return
        side = _side_in(row, columns.mark)
        figures = tuple(
            Figure(column, amount.value, _SIGNS.get(side or amount.mark, 0))
            for column, amount in sorted(amounts.items())
            if amount.value
        )
        moving = set(headings) & unreadable
        if not figures and not moving:
            if found.balance is not None or balance_unreadable:
                self.add(found)
            return
        doubtful = (
            total
            or both
            # Figures with no date and no words are no transaction of their own.
            or not (date or label)
            or self._sums_the_rows_above(figures)
        )
        self.add(
            replace(
                found,
                kind=Kind.LINE,
                figures=figures,
                unreadable=bool(moving),
                doubtful=doubtful,
            )
        )

    def _sums_the_rows_above(self, figures: tuple[Figure, ...]) -> bool:
        """Whether a figure is the sum of those above it, as a total is; and if
        it is not, count it with them."""
        for figure in figures:
            added, count = self.sums.get(figure.column, (Decimal(0), 0))
            if count >= 2 and added == figure.value:
                return True
        for figure in figures:
            added, count = self.sums.get(figure.column, (Decimal(0), 0))
            self.sums[figure.column] = (added + figure.value, count + 1)
        return False

    def _balance_row(
        self,
        found: Entry,
        kind: _Label,
        amounts: dict[int, Amount],
        *,
        on_date: bool,
    ) -> None:
        """A row that its label says states a balance."""
        if found.balance is None and not found.balance_unreadable:
            # With no column of balances it stands among the amounts.
            if len(amounts) != 1:
                return
            [(column, amount)] = amounts.items()
            found = replace(
                found, balance=_balance_of(amount), balance_column=column + 1
            )
        if on_date and self._starts_anew(found.balance):
            columns = self.columns
            self.new_account(None)
            self.columns = columns
        if kind is _Label.OPENING and found.balance is not None:
            self.opening(found.balance)
        self.add(
            replace(
                found,
                carried=kind is _Label.CARRY,
                closing=kind is _Label.CLOSING,
                on_date=on_date,
            )
        )

    def _starts_anew(self, balance: Balance | None) -> bool:
        """No page takes up another balance on a date than the one the page
        before it ended with: such a one is of another account."""
        last = next(
            (
                entry
                for entry in reversed(self.account.entries[-2:])
                if entry.kind is not Kind.BOUNDARY
            ),
            None,
        )
        return (
            last is not None
            and last.on_date
            and bool(self.account.lines)
            and last.table != self.tables
            and last.balance != balance
        )

    def _totals(
        self, row: Entry, headings: dict[int, Heading], amounts: dict[int, Amount]
    ) -> None:
        """What a row of totals states under the columns of money."""
        self.sums = {}
        for column, amount in sorted(amounts.items()):
            if headings.get(column) is Heading.AMOUNT or not amount.value:
                continue
            assert row.place is not None  # noqa: S101
            if len(self.account.totals) >= _MAX_TOTALS:
                self.reading.too_large = True
                return
            self.account.totals.append(
                StatedTotal(
                    None,
                    abs(amount.value),
                    row.place,
                    row.table,
                    row.row,
                    column,
                )
            )

    def _heading(self, label: str) -> None:
        """A row with no figure: a section's heading, or more of a description."""
        found = words.ACCOUNT_NUMBER.search(label[:_MAX_TEXT_LINE])
        # A card's number under a line says which card paid, not which account.
        if found and not found[0].lower().startswith("card"):
            self.number(found["number"])


def _side_in(row: list[Cell], column: int | None) -> str:
    """``CR`` or ``DR`` as the cell of ``column`` says it, or empty."""
    written = next(
        (cell.text.strip(" .").upper() for cell in row if cell.column == column), ""
    )
    return _SIDES.get(written, "")


def read_statement(content: Sequence[Content], mark: str | None) -> Reading:
    """What ``content`` holds of a statement, account by account, its amounts
    read with ``mark`` as the decimal mark."""
    reader = _Reader(mark)
    for block in content:
        if reader.reading.too_large:
            break
        if not isinstance(block, TableBlock):
            reader.text(block.place, block.text, heading=block.heading)
        elif block.table is None:
            reader.reading.not_read.append(block.place.element_id)
            reader.add(Entry(Kind.GAP, block.place))
        else:
            reader.table(block.place, block.table)
    reader.place_dated()
    for account in reader.reading.accounts:
        _set_aside(account, reader.reading.not_read)
    _tie(reader.reading.accounts)
    return reader.reading


def _tie(accounts: list[Account]) -> None:
    """With more than one account, a figure stated apart can be of any."""
    if sum(bool(account.lines) for account in accounts) <= 1:
        return
    for account in accounts:
        account.stated = [replace(each, tied=False) for each in account.stated]
        account.totals = [
            replace(each, tied=each.table is not None) for each in account.totals
        ]


def _set_aside(account: Account, not_read: list[str]) -> None:
    """Where an account has a column of balances, the lines of a table without
    one may be a listing of the same money, or lines whose balances were not
    read: nothing is compared across them."""
    if all(line.balance_column is None for line in account.lines):
        return
    kept: list[Entry] = []
    for entry in account.entries:
        if entry.kind is not Kind.LINE or entry.balance_column is not None:
            kept.append(entry)
            continue
        if not kept or kept[-1].kind is not Kind.GAP:
            kept.append(Entry(Kind.GAP, entry.place))
        if entry.place and entry.place.element_id not in not_read:
            not_read.append(entry.place.element_id)
    account.entries = kept


def reading_of(content: Sequence[Content]) -> Reading:
    """``content`` read with the decimal mark that its amounts show."""
    first = read_statement(content, None)
    if mark := decimal_mark_in(first.figures):
        return read_statement(content, mark)
    first.unproven_mark = any(map(is_ambiguous, first.figures))
    return first
