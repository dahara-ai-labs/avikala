"""What a document holds of a statement: its tables of transactions, each by
itself, and the figures stated apart from them.

Nothing here says which account a figure is of. A table is read as it stands; a
figure outside is kept with the heading it stands under.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from slm_ocr.pipeline.financial import words
from slm_ocr.pipeline.financial.content import Content, Place, TableBlock
from slm_ocr.pipeline.financial.money import decimal_mark_in, is_ambiguous
from slm_ocr.pipeline.financial.statement_columns import (
    HEADING_SEARCH,
    Columns,
    NotAStatementTableError,
    columns_of,
    heading_roles,
    looks_like_transactions,
    rows_of,
)
from slm_ocr.pipeline.financial.statement_figures import (
    Stated,
    in_table,
    in_text,
    of_something_else,
)
from slm_ocr.pipeline.financial.statement_rows import Reader, Row, RowKind
from slm_ocr.pipeline.table_grid import Table

# What is read of one document, so that a hostile one takes a bounded time. No
# statement comes near.
MAX_ROWS = 20_000
_MAX_LABELS = 2_000
_MAX_TEXT_LINE = 200
# A line of so few characters over a box heads it, however it was taken.
_MAX_HEADING = 60


@dataclass(frozen=True)
class Sheet:
    """One table of transactions."""

    place: Place
    columns: Columns
    rows: tuple[Row, ...]
    heading: str
    """The heading it stands under."""

    number: str
    """The account number last written before it."""

    @property
    def running(self) -> bool:
        """Whether its lines carry balances."""
        return self.columns.balance is not None and any(
            row.kind is RowKind.LINE and row.balance for row in self.rows
        )


@dataclass
class Document:
    sheets: list[Sheet] = field(default_factory=list[Sheet])
    stated: list[Stated] = field(default_factory=list[Stated])
    numbers: set[str] = field(default_factory=set[str])
    """The account numbers it names."""

    title: str = ""
    """Its first heading."""

    not_read: list[str] = field(default_factory=list[str])
    left_out: list[int] = field(default_factory=list[int])
    """The pages of tables of pending transactions."""

    mark: str | None = None
    """The decimal mark of its amounts."""
    figures: list[str] = field(default_factory=list[str])
    """The amounts and balances of the tables, as written."""

    schedule: bool = False
    """A table of it is of interest and principal."""

    quantities: bool = False
    too_large: bool = False
    unproven_mark: bool = False
    """No amount shows whether a mark parts thousands or decimals, and for one
    of them it matters."""


class _Reading:
    def __init__(self, mark: str | None) -> None:
        self.mark = mark
        self.document = Document()
        self.columns: Columns | None = None
        self.heading = ""
        self.number = ""
        self.pending = False
        """The last heading was over transactions still to come."""

        self.rows = 0
        self.labels = 0

    def head(self, text: str) -> None:
        line = text[:_MAX_TEXT_LINE].strip()
        self.pending = bool(words.PENDING.search(line))
        if words.CONTINUED.search(line):
            return
        self.heading = line.casefold()
        self.document.title = self.document.title or self.heading

    def text(self, place: Place, text: str, *, heading: bool) -> None:
        short = len(text) <= _MAX_HEADING and "\n" not in text
        if heading or (
            short and not any(map(str.isdigit, text)) and of_something_else(text)
        ):
            self.head(text)
        # A block's own first lines can head the figures under them.
        under = self.heading
        for line in text.split("\n"):
            if len(line) > _MAX_TEXT_LINE:
                continue
            if found := words.ACCOUNT_NUMBER.search(line):
                self.number = re.sub(r"[ -]", "", found["number"]).upper()
                self.document.numbers.add(self.number)
            if of_something_else(line) and not any(map(str.isdigit, line)):
                under = line.casefold()
        for stated in in_text(place, text, self.mark):
            self.labels += 1
            if self.labels > _MAX_LABELS:
                self.document.too_large = True
                return
            if stated:
                self.keep(stated, under)

    def keep(self, stated: Stated, under: str) -> None:
        self.document.stated.append(replace(stated, heading=under))

    def table(self, place: Place, table: Table) -> None:
        rows = rows_of(table)
        # The heading is over the one table after it; the next may be booked.
        pending = self.pending
        self.pending = False
        if pending or words.PENDING.search(table.caption[:_MAX_TEXT_LINE]):
            self.document.left_out.append(place.page)
            return
        try:
            columns = columns_of(table, rows, self.columns, self.mark)
        except NotAStatementTableError as other:
            self.document.schedule |= other.schedule
            self.document.quantities |= other.quantities
            return
        if columns is None:
            if looks_like_transactions(rows, self.mark):
                self.document.not_read.append(place.element_id)
                return
            for stated in in_table(place, table, rows, self.mark):
                self.labels += 1
                if self.labels > _MAX_LABELS:
                    self.document.too_large = True
                    return
                self.keep(stated, self.heading)
            return
        self.columns = columns
        body = [row for row in rows[columns.header_rows :] if row]
        self.rows += len(body)
        if self.rows > MAX_ROWS:
            self.document.too_large = True
            return
        reader = Reader(columns, body, self.mark)
        read = tuple(
            found
            for row in body
            if (
                found := reader.read(
                    row,
                    headings_again=len(set(heading_roles(row, self.mark).values())) > 1,
                )
            )
        )
        self.document.figures += reader.figures
        self.document.sheets.append(
            Sheet(place, columns, read, self.heading, self.number)
        )


def _read(content: Sequence[Content], mark: str | None) -> Document:
    reading = _Reading(mark)
    reading.document.mark = mark
    for block in content:
        if reading.document.too_large:
            break
        if not isinstance(block, TableBlock):
            reading.text(block.place, block.text, heading=block.heading)
        elif block.table is None:
            reading.document.not_read.append(block.place.element_id)
        else:
            for row in rows_of(block.table)[:HEADING_SEARCH]:
                for cell in row:
                    if found := words.ACCOUNT_NUMBER.search(cell.text[:_MAX_TEXT_LINE]):
                        number = re.sub(r"[ -]", "", found["number"]).upper()
                        reading.number = number
                        reading.document.numbers.add(number)
            reading.table(block.place, block.table)
    return reading.document


def reading_of(content: Sequence[Content]) -> Document:
    """``content`` read with the decimal mark that its amounts show."""
    first = _read(content, None)
    if mark := decimal_mark_in(first.figures):
        return _read(content, mark)
    first.unproven_mark = any(map(is_ambiguous, first.figures))
    return first
