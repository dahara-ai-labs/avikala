"""What a document holds of a statement: its tables of transactions, each by
itself, and the balances stated apart from them."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from slm_ocr.pipeline.financial.content import Content, Place, TableBlock
from slm_ocr.pipeline.financial.money import decimal_mark_in, is_ambiguous
from slm_ocr.pipeline.financial.statement_columns import (
    Columns,
    columns_of,
    looks_like_transactions,
    rows_of,
)
from slm_ocr.pipeline.financial.statement_figures import Stated, in_table, in_text
from slm_ocr.pipeline.financial.statement_rows import Reader, Row
from slm_ocr.pipeline.table_grid import Table

# What is read of one document, so that a hostile one takes a bounded time. No
# statement comes near.
MAX_ROWS = 20_000
_MAX_STATED = 2_000


@dataclass(frozen=True)
class Sheet:
    """One table of transactions."""

    place: Place
    columns: Columns
    rows: tuple[Row, ...]


@dataclass
class Document:
    sheets: list[Sheet] = field(default_factory=list[Sheet])
    stated: list[Stated] = field(default_factory=list[Stated])
    not_read: list[str] = field(default_factory=list[str])
    no_balance: list[int] = field(default_factory=list[int])
    """The pages of tables of dates and amounts with no balance."""

    mark: str | None = None
    """The decimal mark of its amounts."""

    figures: list[str] = field(default_factory=list[str])
    """The amounts and balances of the tables, as written."""

    rows: int = 0
    labels: int = 0
    """Labels of a balance met in text."""

    unproven_mark: bool = False
    """No amount shows whether a mark parts thousands or decimals, and for one
    of them it matters."""

    @property
    def too_large(self) -> bool:
        return self.rows > MAX_ROWS or max(self.labels, len(self.stated)) > _MAX_STATED


def _table(
    document: Document, place: Place, table: Table, before: Columns | None
) -> Columns | None:
    rows = rows_of(table)
    columns = columns_of(table, rows, before, document.mark)
    if columns is None:
        if looks_like_transactions(rows, document.mark):
            document.no_balance.append(place.page)
        else:
            document.stated += in_table(place, table, rows, document.mark)
        return before
    document.rows += table.row_count
    if not document.too_large:
        body = rows[columns.header_rows :]
        reader = Reader(table, columns, body, document.mark)
        read = tuple(
            reader.read(number, row)
            for number, row in enumerate(body, columns.header_rows + 1)
        )
        document.figures += reader.figures
        document.sheets.append(Sheet(place, columns, read))
    return columns


def _read(content: Sequence[Content], mark: str | None) -> Document:
    document = Document(mark=mark)
    columns: Columns | None = None
    for block in content:
        if document.too_large:
            break
        if not isinstance(block, TableBlock):
            for found in in_text(block.place, block.text, mark):
                document.labels += 1
                if document.too_large:
                    break
                if found:
                    document.stated.append(found)
        elif block.table is None:
            document.not_read.append(block.place.element_id)
        else:
            columns = _table(document, block.place, block.table, columns)
    return document


def reading_of(content: Sequence[Content]) -> Document:
    """``content`` read with the decimal mark that its amounts show."""
    first = _read(content, None)
    if mark := decimal_mark_in(first.figures):
        return _read(content, mark)
    first.unproven_mark = any(map(is_ambiguous, first.figures))
    return first
