"""A table that was read, with what a person puts into it, and written again as
HTML.

Rows and columns count from 0, as in ``table_grid``. What was not changed keeps
what the reading of it found, its raised, lowered and struck parts among them; a
text that is put in is that text alone.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from html import escape

from avikala.pipeline.table_grid import Cell, Table
from avikala.pipeline.table_marks import Part


def with_cells(table: Table, changes: Mapping[tuple[int, int], str]) -> Table:
    """``table`` with the texts of ``changes`` in the cells that start at these
    places, or in places of short rows, which have no cell. ``ValueError`` for a
    place past the table or inside a merged cell."""
    cells = {(cell.row, cell.column): cell for cell in table.cells}
    for (row, column), text in changes.items():
        if not (0 <= row < table.row_count and 0 <= column < table.column_count):
            raise ValueError("the table has no such place")
        held = table.at(row, column)
        if held is None:
            cells[row, column] = Cell(row, column, 1, 1, text, header=False)
        elif (held.row, held.column) != (row, column):
            raise ValueError("the place is part of a merged cell")
        else:
            cells[row, column] = replace(held, text=text, parts=())
    return replace(table, cells=tuple(cells[place] for place in sorted(cells)))


def with_rows(
    table: Table, added: Sequence[tuple[int, Sequence[str]]]
) -> tuple[Table, tuple[int | None, ...]]:
    """``table`` with rows added, and for each of its rows the number it had, or
    ``None`` for one that was added.

    Each is given as the row it stands before, ``row_count`` for after the last,
    with a text for each column; those before the same row keep the order given.
    A row is never added among the header rows. A merged cell that runs through
    where a row is added grows by it, and the row's texts under it are empty.
    ``ValueError`` for a row that does not fit."""
    before_of = [before for before, _ in added]
    for before, texts in added:
        if not 0 <= before <= table.row_count:
            raise ValueError("the table has no row to add it before")
        if before < table.header_rows:
            raise ValueError("a row is added below the header rows")
        if len(texts) != table.column_count:
            raise ValueError("an added row has a text for each column")
    # Stable, so that rows before the same one stay in the order given.
    order = sorted(range(len(added)), key=lambda number: before_of[number])
    names: list[int | None] = []
    at = 0
    for row in range(table.row_count + 1):
        while at < len(order) and before_of[order[at]] == row:
            names.append(None)
            at += 1
        if row < table.row_count:
            names.append(row)
    moved = {old: new for new, old in enumerate(names) if old is not None}

    cells: list[Cell] = [
        replace(
            cell,
            row=moved[cell.row],
            row_span=moved[cell.row + cell.row_span - 1] - moved[cell.row] + 1,
        )
        for cell in table.cells
    ]
    merged = [cell for cell in table.cells if cell.row_span > 1]
    new_rows = [number for number, old in enumerate(names) if old is None]
    for number, which in zip(new_rows, order, strict=True):
        before, texts = added[which]
        through = {
            column
            for cell in merged
            if cell.row < before < cell.row + cell.row_span
            for column in range(cell.column, cell.column + cell.column_span)
        }
        if any(texts[column] for column in through):
            raise ValueError("the row's cell under a merged cell is left empty")
        cells += (
            Cell(number, column, 1, 1, text, header=False)
            for column, text in enumerate(texts)
            if column not in through
        )
    cells.sort(key=lambda cell: (cell.row, cell.column))
    changed = replace(
        table,
        cells=tuple(cells),
        row_count=len(names),
        overhanging=tuple(moved[row] for row in table.overhanging),
        clipped=tuple(moved[row] for row in table.clipped),
    )
    return changed, tuple(names)


def _text(text: str) -> str:
    # A break is written as a reference, so that the table stands on one line
    # and no line of a text can open a code block in Markdown.
    return escape(text, quote=False).replace("\r", "&#13;").replace("\n", "&#10;")


def _part(part: Part) -> str:
    written = _text(part.text)
    if part.position is not None:
        tag = "sup" if part.position == "raised" else "sub"
        written = f"<{tag}>{written}</{tag}>"
    return f"<s>{written}</s>" if part.struck else written


def _cell(cell: Cell) -> str:
    tag = "th" if cell.header else "td"
    rows = f' rowspan="{cell.row_span}"' if cell.row_span > 1 else ""
    columns = f' colspan="{cell.column_span}"' if cell.column_span > 1 else ""
    inside = "".join(map(_part, cell.parts)) if cell.parts else _text(cell.text)
    return f"<{tag}{rows}{columns}>{inside}</{tag}>"


def to_html(table: Table) -> str:
    """``table`` as one line of HTML that ``read_table`` reads as it is, its
    caption with it. A place that a short row leaves empty before a cell is
    written as an empty cell.

    What is read back is what ``read_table`` reads of any cell: space at its
    ends is taken off, and a run of spaces, tabs or blank lines is one space,
    so a text put in with them comes back without."""
    starting: list[dict[int, Cell]] = [{} for _ in range(table.row_count)]
    for cell in table.cells:
        starting[cell.row][cell.column] = cell
    rows: list[str] = []
    for number, cells in enumerate(starting):
        written = [
            _cell(cells[column]) if column in cells else "<td></td>"
            for column in range(max(cells, default=-1) + 1)
            if column in cells or table.at(number, column) is None
        ]
        rows.append(f"<tr>{''.join(written)}</tr>")
    caption = f"<caption>{_text(table.caption)}</caption>" if table.caption else ""
    return f"<table>{caption}{''.join(rows)}</table>"
