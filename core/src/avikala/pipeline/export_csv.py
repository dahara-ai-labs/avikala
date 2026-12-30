"""The tables of a result as CSV files.

``to_csv`` gives the files by their names: ``tables.csv`` lists the tables,
``table-NNN.csv`` holds each table that was read, ``findings.csv`` the findings,
``left_out.csv`` the text of a table's element that is not in its table,
``corrections.csv`` the corrections if any were given, ``notes.csv`` what a
caller says of them all, and ``guarded.csv`` the cells that were given an
apostrophe. They are UTF-8 with its byte order mark,
separated by commas, and every field is quoted. A cell holds the text as read, or
as corrected: CSV has no types, so nothing is made a number. A merged cell's text
is in its first place.

A spreadsheet runs a cell of a CSV file that starts like a formula. Such a cell
gets an apostrophe in front, which a spreadsheet shows, and its place is listed
in ``guarded.csv``. A number with a sign and a lone dash are left as they are.
"""

import csv
import io
import re
from collections import Counter
from collections.abc import Sequence

from avikala.pipeline.export import (
    LEFT_OUT,
    WHOLE_DOCUMENT,
    AddedRow,
    Correction,
    ExportError,
    ExportFinding,
    ExtraSheet,
    NumberedTable,
    Placed,
    Prepared,
    SheetTable,
    area,
    left_lines,
    prepare,
    settled_line,
    status_of,
    summary,
)
from avikala.pipeline.table_grid import Table
from avikala.result import Result

# The rows times the columns of all tables that are written: past it, the files
# and the memory they take are no longer of a size to open.
_MAX_AREA = 2_000_000
_MAX_LEFT_LINES = 200_000  # Of text outside the tables, over all elements.

# What starts a formula, with the full-width forms that some locales take.
_TRIGGERS = "=+\\-@\uff1d\uff0b\uff0d\uff20"
# Spaces, and characters that show as nothing, which a spreadsheet might pass
# over before it looks at what a cell starts with.
_UNSEEN = (
    r"\s\x00-\x1f\x7f-\x9f\u00ad\u034f\u061c\u180e\u200b-\u200f\u2028-\u202e"
    r"\u2060-\u2064\u2066-\u206f\ufe00-\ufe0f\ufeff\ufff9-\ufffb"
    r"\U000e0000-\U000e007f"
)
_STARTS = re.compile(rf"[\t\r\n]|[{_UNSEEN}]*[{_TRIGGERS}]")
_LEADING = re.compile(rf"\A[{_UNSEEN}]+")
# A number with a sign, or a dash for nothing: no formula can be made of these.
_HARMLESS = re.compile(r"-{1,2}|[+-]?[0-9]+(?:[.,][0-9]+)*%?")
# A spreadsheet set to another separator splits a cell at these, so what follows
# one is guarded too.
_AFTER_SEPARATOR = re.compile(rf'([;\t\r\n])(?=[{_UNSEEN}"]*[{_TRIGGERS}])')


def to_csv(
    source: Result | Sequence[SheetTable],
    findings: Sequence[ExportFinding] | None = None,
    corrections: Sequence[Correction | AddedRow] | None = None,
    *,
    apply_corrections: bool = True,
    extra_sheets: Sequence[ExtraSheet] = (),
    notes: Sequence[str] = (),
) -> dict[str, bytes]:
    """The CSV files of ``source``, a result or tables of a caller's own, by
    their names. See ``export.prepare`` for ``findings``, ``corrections`` and
    ``apply_corrections``. ``notes`` are what the caller says of the whole, in a
    file of their own.

    Raises ``ExportError`` for tables of more cells than are written."""
    prepared = prepare(
        source,
        findings,
        corrections,
        apply_corrections=apply_corrections,
        refuse=_refuse,
    )
    guarded: list[list[str]] = []
    files: dict[str, bytes] = {}

    def add(name: str, rows: list[list[str]]) -> None:
        for row, cells in enumerate(rows, start=1):
            for column, cell in enumerate(cells, start=1):
                safe = _guarded(cell)
                if safe != cell:
                    guarded.append([name, str(row), str(column)])
                    cells[column - 1] = safe
        files[name] = _written(rows)

    if settled := settled_line(prepared.findings):
        notes = [*notes, settled]
    if notes:
        add("notes.csv", [["Note"], *([note] for note in notes)])
    add("tables.csv", _index(prepared))
    # One table at a time, so that no two grids are held at once.
    for numbered in prepared.tables:
        if numbered.table is not None:
            add(_file(numbered), _grid(numbered.table))
    add("findings.csv", _findings(prepared))
    if len(left_out := _left_out(prepared)) > 1:
        add("left_out.csv", left_out)
    if prepared.corrections is not None:
        add("corrections.csv", _corrections(prepared))
    for number, sheet in enumerate(extra_sheets, start=1):
        # Of the caller's name, only letters and digits reach the file's name.
        words = re.sub("[^a-z0-9]+", "-", sheet.name.lower()).strip("-")
        name = "-".join(filter(None, ("extra", str(number), words[:40])))
        add(f"{name}.csv", [list(row) for row in sheet.rows])
    if guarded:
        files["guarded.csv"] = _written([["File", "Row", "Column"], *guarded])
    return files


def refusal(tables: Sequence[SheetTable]) -> str:
    """Why ``tables`` are more than the CSV files take; nothing where they are
    not."""
    try:
        _refuse(tables)
    except ExportError as error:
        return str(error)
    return ""


def _refuse(tables: Sequence[SheetTable]) -> None:
    if area(tables) > _MAX_AREA:
        raise ExportError(
            f"the tables have more than {_MAX_AREA:,} cells, which is more than is "
            "written"
        )
    if left_lines(tables) > _MAX_LEFT_LINES:
        raise ExportError(
            f"the tables' elements leave out more than {_MAX_LEFT_LINES:,} lines "
            "of text, which is more than is written"
        )


def _guarded(text: str) -> str:
    text = _AFTER_SEPARATOR.sub(r"\1'", text)
    if _STARTS.match(text) and not _HARMLESS.fullmatch(_LEADING.sub("", text)):
        return f"'{text}"
    return text


def _written(rows: Sequence[Sequence[str]]) -> bytes:
    buffer = io.StringIO()
    csv.writer(buffer, quoting=csv.QUOTE_ALL).writerows(rows)
    # Halves of a character cannot be written in any encoding.
    text = re.sub(r"[\ud800-\udfff]", "\ufffd", buffer.getvalue())
    return text.encode("utf-8-sig")


def _file(numbered: NumberedTable) -> str:
    return f"table-{numbered.number:03}.csv"


def _grid(table: Table) -> list[list[str]]:
    grid = [[""] * table.column_count for _ in range(table.row_count)]
    for cell in table.cells:
        grid[cell.row][cell.column] = cell.text
    return grid


def _index(prepared: Prepared) -> list[list[str]]:
    rows = [
        [
            "Table",
            "File",
            "Page",
            "Element",
            "Box left",
            "Box top",
            "Box right",
            "Box bottom",
            "Rows",
            "Columns",
            "Status",
            "Corrections",
            "Findings",
            "Caption",
        ]
    ]
    findings: dict[int, list[Placed]] = {}
    for placed in prepared.findings:
        if placed.table is not None:
            findings.setdefault(placed.table.number, []).append(placed)
    corrected = Counter(
        applied.table.number
        for applied in prepared.corrections or ()
        if applied.table is not None and applied.applied
    )
    for numbered in prepared.tables:
        table = numbered.table
        source = numbered.source
        rows.append(
            [
                str(numbered.number),
                _file(numbered) if table else "",
                str(source.page),
                source.element_id,
                *map(str, source.bounding_box),
                str(table.row_count) if table else "",
                str(table.column_count) if table else "",
                numbered.status,
                str(corrected[numbered.number]),
                summary(findings.get(numbered.number, [])),
                table.caption if table else "",
            ]
        )
    return rows


def _left_out(prepared: Prepared) -> list[list[str]]:
    rows = [["Table", "Page", "Element", "Why", "Text"]]
    rows += (
        [
            str(numbered.number),
            str(numbered.source.page),
            numbered.source.element_id,
            LEFT_OUT,
            text,
        ]
        for numbered in prepared.tables
        if numbered.table is not None
        for text in numbered.table.left_out
    )
    return rows


def _findings(prepared: Prepared) -> list[list[str]]:
    stands = any(status_of(placed.finding) for placed in prepared.findings)
    rows = [
        [
            "Table",
            "Page",
            "Element",
            "Rows",
            "Columns",
            "Kind",
            "Check",
            "Reason",
            "Found",
            "Expected",
            *(["Now"] if stands else []),
        ]
    ]
    for placed in prepared.findings:
        finding = placed.finding
        rows.append(
            [
                str(placed.table.number) if placed.table else "",
                WHOLE_DOCUMENT if finding.page is None else str(finding.page),
                finding.element_id,
                ", ".join(map(str, finding.rows)),
                ", ".join(map(str, finding.columns)),
                finding.kind.words,
                finding.check,
                finding.reason,
                finding.found,
                finding.expected,
                *([status_of(finding)] if stands else []),
            ]
        )
    return rows


def _corrections(prepared: Prepared) -> list[list[str]]:
    rows = [
        [
            "Table",
            "Page",
            "Element",
            "Row",
            "Column",
            "Read",
            "Said to be read",
            "Corrected to",
            "When",
            "In the tables",
        ]
    ]
    for applied in prepared.corrections or ():
        correction = applied.correction
        if isinstance(correction, AddedRow):
            column, said, now = "", "", " | ".join(correction.texts)
        else:
            column = str(correction.column or "")
            said, now = correction.read, correction.now
        rows.append(
            [
                str(applied.table.number) if applied.table else "",
                str(applied.page or ""),
                correction.element_id,
                str(applied.row or ""),
                column,
                applied.read,
                said,
                now,
                correction.at,
                applied.outcome,
            ]
        )
    return rows
