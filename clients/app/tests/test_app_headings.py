"""A table's heading rows as the app shows them: readers mark none, so they are the
rows that core's ``heading_rows`` finds by the values below, and none where it
finds none."""

import random
from dataclasses import dataclass
from typing import Any

import pytest

from avikala.pipeline.table_grid import read_table
from avikala.pipeline.tables import heading_rows
from avikala.result import TextFormat
from avikala_app import content, corrections, findings
from avikala_app.shapes import RowAdded, Table, TableBlock
from avikala_app.sources import AsRead
from findings_support import added

_NAMES = ["Item", "Opening", "Additions", "Disposals", "Closing", "Budget"]


@dataclass(frozen=True)
class Made:
    """A table of a known shape."""

    html: str
    headings: int
    """The rows at its top that a reader sees as its head."""


def _row(cells: list[str]) -> str:
    return f"<tr>{''.join(f'<td>{cell}</td>' for cell in cells)}</tr>"


def _made(seed: int) -> Made:
    """A table with no ``th``: of names over amounts, with or without a title
    above and a row of units below them; or of words alone, or of amounts alone."""
    random_ = random.Random(seed)  # noqa: S311, the same tables each run
    columns, rows = random_.randint(3, 6), random_.randint(2, 7)
    kind = random_.choice(("headed", "headed", "words", "amounts"))

    def amount() -> str:
        return f"{random_.randint(1, 900_000):,}.{random_.randint(0, 99):02}"

    def word() -> str:
        return random_.choice(("pens", "paper", "ink", "glue", "tape", "clips"))

    if kind == "words":
        body = [[word() for _ in range(columns)] for _ in range(rows)]
        return Made(f"<table>{''.join(map(_row, body))}</table>", 0)
    body = [[word(), *(amount() for _ in range(columns - 1))] for _ in range(rows)]
    if kind == "amounts":
        return Made(f"<table>{''.join(map(_row, body))}</table>", 0)
    head = [_row(_NAMES[:columns])]
    if random_.random() < 0.4:
        head.insert(0, f'<tr><td colspan="{columns}">Fixed assets</td></tr>')
    if random_.random() < 0.4:
        head.append(_row(["", *["£000"] * (columns - 1)]))
    return Made(f"<table>{''.join([*head, *map(_row, body)])}</table>", len(head))


def _grid(text: str) -> Table:
    (block, table) = content._table(text, TextFormat.HTML)[0]  # pyright: ignore[reportPrivateUsage]
    assert isinstance(block, TableBlock)
    assert table is not None
    return block.table


@pytest.mark.parametrize("seed", range(120))
def test_the_heading_rows_are_those_a_reader_sees(seed: int) -> None:
    made = _made(seed)
    grid = _grid(made.html)

    assert grid.header_rows == made.headings
    assert [bool(cell.header) for cell in grid.cells] == [
        cell.row <= made.headings for cell in grid.cells
    ]
    read = read_table(made.html, TextFormat.HTML)
    assert read is not None
    assert grid.header_rows == heading_rows(read)


def test_the_header_cells_a_reader_marked_stand_as_they_are() -> None:
    grid = _grid(
        "<table><tr><th>Item</th><td>2025</td></tr>"
        "<tr><th>Pens</th><td>1.00</td></tr></table>"
    )

    # One row of the two is not all header cells, so none is a heading row; the
    # cells that the reader marked say so still.
    assert grid.header_rows == 0
    assert [(c.row, c.column, bool(c.header)) for c in grid.cells] == [
        (1, 1, True),
        (1, 2, False),
        (2, 1, True),
        (2, 2, False),
    ]


def _read(html: str) -> AsRead:
    element: dict[str, Any] = {
        "id": "t1",
        "type": "table",
        "page": 1,
        "bounding_box": [0.1, 0.1, 0.9, 0.5],
        "reading_order": 1,
        "status": "succeeded",
        "text": html,
        "text_format": "html",
    }
    from avikala.result import Element

    read = Element.model_validate(element, strict=False)
    return AsRead("d", "r", [content.page_of(1, [read])])


@pytest.mark.parametrize("seed", range(40))
def test_no_row_is_added_among_the_heading_rows(seed: int) -> None:
    made = _made(seed)
    read = _read(made.html)
    columns = _grid(made.html).columns

    def refused(before: int) -> bool:
        entry = RowAdded.model_validate(added("a1", "t1", before, *[""] * columns))
        try:
            corrections.check([entry], read, [])
        except corrections.RefusedError:
            return True
        return False

    assert all(refused(before) for before in range(1, made.headings + 1))
    assert not refused(made.headings + 1)


@pytest.mark.parametrize("rows", [3, 4, 7])
def test_a_sum_of_all_under_the_headings_is_of_the_figures_above(rows: int) -> None:
    """A check takes no amount from a heading, so it sums from the row below."""
    # None of them is the sum of others, as a subtotal would be.
    amounts = [1000 + 17 * at for at in range(1, rows + 1)]
    body = "".join(
        _row([f"Pens {at}", f"{amount}.00", f"{amount * 2}.00"])
        for at, amount in enumerate(amounts, 1)
    )
    total = sum(amounts)
    html = (
        f"<table>{_row(['Item', 'Budget', 'Actual'])}{body}"
        f"{_row(['Total', f'{total + 1}.00', f'{total * 2}.00'])}</table>"
    )
    read = _read(html)
    subject = findings.Subject(
        read.pages, [findings.Grid(1, "t1", 1, read_table(html, TextFormat.HTML))]
    )

    (wrong,) = findings.table_shapes_and_totals(subject).findings

    assert "but the figures above it add up to" in wrong.reason
