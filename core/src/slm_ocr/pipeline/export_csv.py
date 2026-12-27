"""The tables of a result as CSV files.

``to_csv`` gives the files by their names: ``tables.csv`` lists the tables,
``table-NNN.csv`` holds each table that was read, ``findings.csv`` the findings,
``corrections.csv`` the corrections if any were given, and ``guarded.csv`` the
cells that were given an apostrophe. They are UTF-8 with its byte order mark,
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
from collections.abc import Sequence

from slm_ocr.pipeline.export import (
    APPLIED,
    Correction,
    ExportFinding,
    ExtraSheet,
    Kind,
    NumberedTable,
    Prepared,
    SheetTable,
    prepare,
)
from slm_ocr.pipeline.table_grid import Table
from slm_ocr.result import Result

# What starts a formula, with the full-width forms that some locales take.
_TRIGGERS = "=+\\-@\uff1d\uff0b\uff0d\uff20"
_STARTS = re.compile(rf"[{_TRIGGERS}\t\r\n]")
# A number with a sign, or a dash for nothing: no formula can be made of these.
_HARMLESS = re.compile(r"-{1,2}|[+-]?[0-9]+(?:[.,][0-9]+)*%?")
# A spreadsheet set to another separator splits a cell at these, so what follows
# one is guarded too.
_AFTER_SEPARATOR = re.compile(rf'([;\t\r\n][ "]*)(?=[{_TRIGGERS}])')


def to_csv(
    source: Result | Sequence[SheetTable],
    findings: Sequence[ExportFinding] | None = None,
    corrections: Sequence[Correction] | None = None,
    *,
    extra_sheets: Sequence[ExtraSheet] = (),
) -> dict[str, bytes]:
    """The CSV files of ``source``, a result or tables of a caller's own, by
    their names. See ``export.prepare`` for ``findings`` and ``corrections``."""
    prepared = prepare(source, findings, corrections)
    contents: dict[str, list[list[str]]] = {"tables.csv": _index(prepared)}
    for numbered in prepared.tables:
        if numbered.table is not None:
            contents[_file(numbered)] = _grid(numbered.table)
    contents["findings.csv"] = _findings(prepared)
    if prepared.corrections is not None:
        contents["corrections.csv"] = _corrections(prepared)
    for number, sheet in enumerate(extra_sheets, start=1):
        # Of the caller's name, only letters and digits reach the file's name.
        words = re.sub("[^a-z0-9]+", "-", sheet.name.lower()).strip("-")
        name = "-".join(filter(None, ("extra", str(number), words[:40])))
        contents[f"{name}.csv"] = [list(row) for row in sheet.rows]

    guarded: list[list[str]] = []
    files: dict[str, bytes] = {}
    for name, rows in contents.items():
        for row, cells in enumerate(rows, start=1):
            for column, cell in enumerate(cells, start=1):
                safe = _guarded(cell)
                if safe != cell:
                    guarded.append([name, str(row), str(column)])
                    cells[column - 1] = safe
        files[name] = _written(rows)
    if guarded:
        files["guarded.csv"] = _written([["File", "Row", "Column"], *guarded])
    return files


def _guarded(text: str) -> str:
    text = _AFTER_SEPARATOR.sub(r"\1'", text)
    if _STARTS.match(text) and not _HARMLESS.fullmatch(text):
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
    for numbered in prepared.tables:
        table = numbered.table
        source = numbered.source
        kinds = [p.finding.kind for p in prepared.findings if p.table is numbered]
        corrected = sum(
            applied.outcome == APPLIED and applied.table is numbered
            for applied in prepared.corrections or ()
        )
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
                str(corrected),
                ", ".join(
                    f"{count} {kind.words.lower()}"
                    for kind in Kind
                    if (count := kinds.count(kind))
                )
                or "none",
                table.caption if table else "",
            ]
        )
    return rows


def _findings(prepared: Prepared) -> list[list[str]]:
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
        ]
    ]
    for placed in prepared.findings:
        finding = placed.finding
        rows.append(
            [
                str(placed.table.number) if placed.table else "",
                str(finding.page),
                finding.element_id,
                ", ".join(map(str, finding.rows)),
                ", ".join(map(str, finding.columns)),
                finding.kind.words,
                finding.check,
                finding.reason,
                finding.found,
                finding.expected,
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
            "Corrected to",
            "When",
            "In the tables",
        ]
    ]
    for applied in prepared.corrections or ():
        correction = applied.correction
        rows.append(
            [
                str(applied.table.number) if applied.table else "",
                str(applied.page or ""),
                correction.element_id,
                str(correction.row or ""),
                str(correction.column or ""),
                correction.read,
                correction.now,
                correction.at,
                applied.outcome,
            ]
        )
    return rows
