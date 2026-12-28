"""What a person puts into a table that was read, a text in a place or a row, and
the table written again as HTML (issue #276). Tables of every shape are made and
compared with a model of them that shares no code with what is tested."""

import random
from dataclasses import dataclass, field

import pytest

from avikala.pipeline.table_changes import to_html, with_cells, with_rows
from avikala.pipeline.table_grid import Table, read_table
from avikala.result import TextFormat
from export_support import html

_WORDS = [
    "Item",
    "Paper bags",
    "=1+1",
    "+cmd|' /C calc'!A0",
    "-ab",
    "@SUM(A1)",
    "a<b>c",
    'quote " and & sign',
    "[1](x)",
    "```",
    "~~~",
    "বাংলা",
    "שלום",
    "$x$",
    "a\\b",
    "",
]


@dataclass
class Made:
    """A table as the model has it: each cell by where it starts, from 0."""

    columns: int
    head: int
    rows: list[dict[int, tuple[int, int, str]]] = field(
        default_factory=list[dict[int, tuple[int, int, str]]]
    )

    def covering(self, row: int, column: int) -> tuple[int, int] | None:
        for down, cells in enumerate(self.rows):
            for across, (row_span, column_span, _) in cells.items():
                if (
                    down <= row < down + row_span
                    and across <= column < across + column_span
                ):
                    return down, across
        return None

    def source(self, caption: str = "") -> str:
        written = [
            [
                f"[{row_span}x{column_span}]{text}"
                if (row_span, column_span) != (1, 1)
                else text
                for _, (row_span, column_span, text) in sorted(cells.items())
            ]
            for cells in self.rows
        ]
        return html(*written, head=self.head, caption=caption)


def made(chance: random.Random, *, short: bool = True) -> Made:
    """A table whose cells leave no gap but at the end of a row."""
    rows, columns = chance.randint(1, 7), chance.randint(1, 5)
    table = Made(columns, chance.randint(0, min(2, rows - 1)))
    table.rows = [{} for _ in range(rows)]
    taken: set[tuple[int, int]] = set()
    for row in range(rows):
        column = 0
        while column < columns:
            if (row, column) in taken:
                column += 1
                continue
            if short and row and column and chance.random() < 0.06:
                break  # A short row.
            high = chance.choice((1, 1, 1, 2, 3))
            high = min(high, rows - row, table.head - row if row < table.head else high)
            wide = chance.choice((1, 1, 1, 2))
            free = 1
            while (
                free < wide
                and column + free < columns
                and (row, column + free) not in taken
            ):
                free += 1
            table.rows[row][column] = (high, free, chance.choice(_WORDS))
            taken.update(
                (row + down, column + across)
                for down in range(high)
                for across in range(free)
            )
            column += free
    return table


def grid(table: Table) -> dict[tuple[int, int], tuple[int, int, str]]:
    return {
        (cell.row, cell.column): (cell.row_span, cell.column_span, cell.text)
        for cell in table.cells
    }


def of(model: Made) -> dict[tuple[int, int], tuple[int, int, str]]:
    return {
        (row, column): cell
        for row, cells in enumerate(model.rows)
        for column, cell in cells.items()
    }


def read(source: str) -> Table:
    found = read_table(source, TextFormat.HTML)
    assert found is not None
    return found


@pytest.mark.parametrize("seed", range(300))
def test_a_table_written_as_html_reads_as_it_was(seed: int) -> None:
    chance = random.Random(seed)  # noqa: S311 - made tables, not a secret
    table = read(made(chance).source(caption=chance.choice(["", "A <cap> & one"])))

    again = read(to_html(table))

    assert grid(again) == grid(table)
    assert (again.row_count, again.header_rows, again.caption) == (
        table.row_count,
        table.header_rows,
        table.caption,
    )


@pytest.mark.parametrize(
    "cell",
    [
        "10<sup>6</sup>",
        "H<sub>2</sub>O",
        "<s>850.00</s> 900.00",
        "1,200$^{a}$",
        "12<br>500",
        "<s>x<sup>2</sup></s>",
        "1,200<sup>2</sup>",
    ],
)
def test_marks_and_broken_lines_of_a_cell_are_written_back(cell: str) -> None:
    table = read(f"<table><tr><td>{cell}</td><td>y</td></tr></table>")

    again = read(to_html(table))

    assert [(c.text, c.figure) for c in again.cells] == [
        (c.text, c.figure) for c in table.cells
    ]


def test_no_line_of_the_html_can_open_a_code_block() -> None:
    table = with_cells(read(html(["a"])), {(0, 0): "x\n```\n~~~"})

    written = to_html(table)

    assert "\n" not in written
    assert read(written).cells[0].text == "x\n```\n~~~"


@pytest.mark.parametrize("seed", range(300))
def test_cells_are_changed_and_rows_added_as_the_model_has_them(seed: int) -> None:
    chance = random.Random(seed)  # noqa: S311 - made tables, not a secret
    model = made(chance)
    table = read(model.source())
    # Changes of cells, and of places of short rows, which have none.
    changes: dict[tuple[int, int], str] = {}
    for _ in range(chance.randint(0, 4)):
        row = chance.randrange(len(model.rows))
        column = chance.randrange(table.column_count)
        at = model.covering(row, column)
        place = at or (row, column)
        changes[place] = chance.choice(_WORDS)
    for (row, column), text in changes.items():
        spans = model.rows[row].get(column, (1, 1, ""))[:2]
        model.rows[row][column] = (*spans, text)
    added: list[tuple[int, list[str]]] = []
    for _ in range(chance.randint(0, 3)):
        before = chance.randint(table.header_rows, len(model.rows))
        texts = [chance.choice(_WORDS) for _ in range(table.column_count)]
        for row, cells in enumerate(model.rows):
            for column, (row_span, column_span, _) in cells.items():
                if row < before < row + row_span:
                    texts[column : column + column_span] = [""] * column_span
        added.append((before, texts))

    changed = with_cells(table, changes)
    made_, names = with_rows(changed, added)

    through = sorted(added, key=lambda one: one[0])
    order: list[int | None] = []
    at = 0
    for number in range(len(model.rows) + 1):
        while at < len(through) and through[at][0] == number:
            order.append(None)
            at += 1
        if number < len(model.rows):
            order.append(number)
    assert list(names) == order
    assert made_.row_count == len(order)
    assert made_.column_count == table.column_count
    where = {old: new for new, old in enumerate(order) if old is not None}
    held: dict[tuple[int, int], tuple[int, int, str]] = {}
    for (row, column), (row_span, column_span, text) in of(model).items():
        high = where[row + row_span - 1] - where[row] + 1
        held[where[row], column] = (high, column_span, text)
    inserted = iter(through)
    for number, old in enumerate(order):
        if old is not None:
            continue
        before, texts = next(inserted)
        covered = {
            across
            for (row, column), (row_span, column_span, _) in of(model).items()
            if row < before < row + row_span
            for across in range(column, column + column_span)
        }
        for column, text in enumerate(texts):
            if column not in covered:
                held[number, column] = (1, 1, text)
    assert grid(made_) == held
    # And the whole of it reads back from HTML, but for a place left empty in a
    # short row, which is then an empty cell.
    again = read(to_html(made_))
    assert {key: value for key, value in grid(again).items() if value[2]} == {
        key: value for key, value in held.items() if value[2]
    }
    assert again.row_count == made_.row_count


def test_a_change_to_a_place_inside_a_merged_cell_is_refused() -> None:
    table = read(html(["[1x2]a"], ["b", "c"]))

    with pytest.raises(ValueError, match="merged"):
        with_cells(table, {(0, 1): "x"})


@pytest.mark.parametrize(
    ("before", "texts"),
    [(0, ["a", "b"]), (3, ["a", "b"]), (1, ["a"])],
    ids=["among the headings", "past the end", "of another width"],
)
def test_a_row_that_does_not_fit_is_refused(before: int, texts: list[str]) -> None:
    table = read(html(["h", "h"], ["b", "c"], head=1))

    with pytest.raises(ValueError, match="row"):
        with_rows(table, [(before, texts)])
