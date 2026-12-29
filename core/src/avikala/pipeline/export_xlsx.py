"""The tables of a result as an Excel file (.xlsx).

``to_xlsx`` gives the bytes of a workbook: a sheet that lists the tables, a sheet
for each table that was read, then the findings, the corrections if any were
given, what is left out, a caller's further sheets, and the text of each cell
that was made a number. A table's sheet says which table it is, and the table
starts in its row 6.

The text of a document is untrusted. It is written only as the text of a cell or
of a comment: never a formula or a link, and no sheet is named by it.

It needs XlsxWriter, the package's ``excel`` extra.
"""

import io
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import xlsxwriter
from xlsxwriter.format import Format
from xlsxwriter.worksheet import Worksheet

from avikala.pipeline.export import (
    LEFT_OUT,
    WHOLE_DOCUMENT,
    AddedRow,
    Correction,
    ExportError,
    ExportFinding,
    ExtraSheet,
    Kind,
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
from avikala.pipeline.numbers import Ambiguous, Number, has_footnote, read_number
from avikala.pipeline.table_grid import Cell, Table
from avikala.pipeline.tables import Certainty, column_reading, heading_rows
from avikala.result import Result

_MAX_CELL_CHARACTERS = 32_767  # In UTF-16 units, as Excel counts them.
_TOO_LONG = (
    "Left out: more than 32,767 characters, which a cell of Excel does not hold. "
    "The CSV files hold it whole."
)
_MARKED = "Kept as text: whether CR or DR counts up or down is not certain."

# A workbook takes time and memory with its sheets and cells, and its time grows
# with the square of its sheets.
_MAX_TABLES = 2_000
_MAX_AREA = 250_000  # The rows times the columns of all tables.
_MAX_LEFT_LINES = 20_000  # Of text outside the tables, over all elements.

# Reasons written in one comment; the findings sheet holds them all.
_MAX_REASONS = 3
_MAX_ROWS = 1_048_576
_MAX_COLUMNS = 16_384
_MAX_LINKS = 65_530  # To a sheet.

# A double holds 15 digits exactly: a longer number stays text.
_MAX_DIGITS = 15
# A whole number of this many digits or more, with nothing grouping them, is an
# account's, a phone's or a reference's number as often as an amount.
_LONG_WHOLE = 9

# Excel holds some 200 custom number formats in a workbook.
_MAX_NUMBER_FORMATS = 190

# The widths of a table's columns, in characters, and the heights of rows, in
# points.
_MIN_WIDTH, _MAX_WIDTH = 10, 60
_LINE_HEIGHT, _MAX_ROW_HEIGHT = 15, 409

# The row of its sheet, from 0, in which a table starts.
_TABLE_TOP = 5
# Of the frozen rows, with the lines above the table, in points: about a third
# of a usual screen. More would leave the rows below no room to be scrolled.
_MAX_FROZEN_HEIGHT = 200
_MAX_CAPTION = 200  # Of the caption at the top of a table's sheet.
_MAX_TOP_FINDINGS = 10  # Findings named at the top of the first sheet.

# A cell that starts with one of these, written again by a person who edits it,
# could be taken for a formula; Excel's mark for text keeps it text.
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n")

_INDEX = "Tables"
_FINDINGS = "Findings"
_CORRECTIONS = "Corrections"
_AS_READ = "As read"
_LEFT = "Left out"
_STATUS_COLUMN = 9  # Of the first sheet.


def to_xlsx(
    source: Result | Sequence[SheetTable],
    findings: Sequence[ExportFinding] | None = None,
    corrections: Sequence[Correction | AddedRow] | None = None,
    *,
    apply_corrections: bool = True,
    extra_sheets: Sequence[ExtraSheet] = (),
    notes: Sequence[str] = (),
) -> bytes:
    """The workbook of ``source``, a result or tables of a caller's own. See
    ``export.prepare`` for ``findings``, ``corrections`` and
    ``apply_corrections``. ``notes`` are what the caller says of the whole file,
    at the top of its first sheet.

    A text too long for a cell is left out and listed. Raises ``ExportError``
    for more tables or cells than one workbook takes, and for what is past
    another limit of Excel.
    """
    return build_xlsx(
        source,
        findings,
        corrections,
        apply_corrections=apply_corrections,
        extra_sheets=extra_sheets,
        notes=notes,
    )[0]


def build_xlsx(
    source: Result | Sequence[SheetTable],
    findings: Sequence[ExportFinding] | None = None,
    corrections: Sequence[Correction | AddedRow] | None = None,
    *,
    apply_corrections: bool = True,
    extra_sheets: Sequence[ExtraSheet] = (),
    notes: Sequence[str] = (),
) -> tuple[bytes, int]:
    """``to_xlsx``, with the number of texts too long for a cell."""
    prepared = prepare(
        source,
        findings,
        corrections,
        apply_corrections=apply_corrections,
        refuse=_refuse,
    )
    _check_sheets(extra_sheets)
    buffer = io.BytesIO()
    book = _Book(buffer)
    book.write(prepared, extra_sheets, notes)
    return buffer.getvalue(), len(book.too_long)


def refusal(tables: Sequence[SheetTable]) -> str:
    """Why ``tables`` are more than one workbook takes; nothing where they are
    not."""
    try:
        _refuse(tables)
    except ExportError as error:
        return str(error)
    return ""


def _refuse(tables: Sequence[SheetTable]) -> None:
    """Before any work: more than a workbook takes."""
    for count, limit, what in (
        (len(tables), _MAX_TABLES, "tables"),
        (area(tables), _MAX_AREA, "cells in its tables"),
    ):
        if count > limit:
            raise ExportError(
                f"the result has more than {limit:,} {what}, which is more than "
                "one Excel file takes; CSV takes more"
            )
    if left_lines(tables) > _MAX_LEFT_LINES:
        raise ExportError(
            f"the tables' elements leave out more than {_MAX_LEFT_LINES:,} lines "
            "of text, which is more than one Excel file takes"
        )


def _check_sheets(sheets: Sequence[ExtraSheet]) -> None:
    """A further sheet has a name that Excel takes and none of ours has, and no
    more rows and columns than a sheet holds."""
    ours = (_INDEX, _FINDINGS, _CORRECTIONS, _LEFT, _AS_READ)
    taken = {name.lower() for name in ours}
    for sheet in sheets:
        name = sheet.name
        if (
            not 0 < len(name.encode("utf-16-le", "surrogatepass")) <= 62
            or re.search(r"[\[\]:*?/\\\x00-\x1f\ud800-\udfff]", name)
            or name.startswith("'")
            or name.endswith("'")
            or name.lower() == "history"
            or re.fullmatch(r"table [0-9]+", name, re.IGNORECASE)
            or name.lower() in taken
        ):
            raise ExportError(
                f"a further sheet cannot be named {name!r}: a sheet's name has 1 "
                "to 31 characters, none of []:*?/\\, and is no other sheet's"
            )
        taken.add(name.lower())
        if len(sheet.rows) > _MAX_ROWS or any(
            len(row) > _MAX_COLUMNS for row in sheet.rows
        ):
            raise ExportError(f"the sheet {name!r} holds more than a sheet holds")


def _clean(text: str) -> str:
    """``text`` without halves of a character, which no file can hold. The other
    characters that XML forbids, XlsxWriter writes as ``_xHHHH_``."""
    return re.sub(r"[\ud800-\udfff]", "\ufffd", text)


@dataclass(frozen=True)
class _Style:
    heading: bool = False
    marked: bool = False
    corrected: bool = False
    number_format: str = ""
    text: bool = False  # Excel's mark for text.
    wrapped: bool = False


class _Book:
    def __init__(self, buffer: io.BytesIO) -> None:
        self._book = xlsxwriter.Workbook(
            buffer,
            {
                "in_memory": True,  # No temporary file holds a document's text.
                "strings_to_formulas": False,
                "strings_to_numbers": False,
                "strings_to_urls": False,
            },
        )
        self._formats: dict[_Style, Format] = {}
        self._number_formats: set[str] = set()
        self._links: dict[str, int] = {}
        # Of the cells made numbers, and of those marked CR or DR: the table,
        # the cell's place, what was read, what it was corrected to and a note.
        self._as_read: list[tuple[NumberedTable, int, int, str, str, str]] = []
        # The table that the cell being written is of, if it is of one.
        self._about: NumberedTable | None = None
        # The texts too long for a cell: their table, sheet, row and column.
        self.too_long: list[tuple[NumberedTable | None, str, int, int]] = []
        self._gap = 0  # The line of the first sheet for what is left out.

    def write(
        self,
        prepared: Prepared,
        extra_sheets: Sequence[ExtraSheet],
        notes: Sequence[str],
    ) -> None:
        marked: dict[int, list[Placed]] = {}
        for placed in prepared.findings:
            if placed.table is not None:
                marked.setdefault(placed.table.number, []).append(placed)
        # In the order of the workbook: the tables right after their list.
        index = self._book.add_worksheet(_INDEX)
        tables = [
            (self._book.add_worksheet(_name(numbered)), numbered)
            for numbered in prepared.tables
            if numbered.table is not None
        ]
        findings = self._book.add_worksheet(_FINDINGS)
        corrections = (
            None
            if prepared.corrections is None
            else self._book.add_worksheet(_CORRECTIONS)
        )
        left = self._book.add_worksheet(_LEFT)
        extras = [self._book.add_worksheet(sheet.name) for sheet in extra_sheets]
        as_read = self._book.add_worksheet(_AS_READ)
        for sheet, numbered in tables:
            self._table(sheet, numbered, marked.get(numbered.number, []))
        self._index(index, prepared, marked, notes)
        self._findings(findings, prepared.findings)
        if corrections is not None:
            self._corrections(corrections, prepared)
        for sheet, extra in zip(extras, extra_sheets, strict=True):
            self._about = None
            for row, values in enumerate(extra.rows):
                for column, value in enumerate(values):
                    self._put(sheet, row, column, value, self._plain(value))
        self._texts(as_read)
        self._left_out(left, index, prepared)
        self._book.close()

    def _format(self, style: _Style) -> Format | None:
        if style == _Style():
            return None
        if (made := self._formats.get(style)) is None:
            made = self._book.add_format({"valign": "top"})
            if style.heading:
                made.set_bold()
                made.set_bg_color("#D9D9D9")
                made.set_border(1)
            if style.corrected:
                made.set_italic()
                made.set_bg_color("#DDEBF7")
            if style.marked:
                made.set_bg_color("#FFE699")
                made.set_border(2)
                made.set_border_color("#C00000")
            if style.number_format:
                made.set_num_format(style.number_format)
            if style.text:
                made.set_quote_prefix()
            if style.wrapped:
                made.set_text_wrap()
            self._formats[style] = made
        return made

    def _plain(self, value: object) -> Format | None:
        """The format of a cell of a list sheet."""
        if not isinstance(value, str):
            return None
        return self._format(
            _Style(
                text=value.startswith(_FORMULA_STARTS),
                wrapped="\n" in value or len(value) > 100,
            )
        )

    def _put(
        self,
        sheet: Worksheet,
        row: int,
        column: int,
        value: str | float | None,
        format_: Format | None = None,
    ) -> None:
        if value is None or value == "":
            status = (
                0 if format_ is None else sheet.write_blank(row, column, "", format_)
            )
        elif isinstance(value, str):
            text = _clean(value)
            # No character is more than two units.
            if len(text) * 2 > _MAX_CELL_CHARACTERS and (
                len(text.encode("utf-16-le")) // 2 > _MAX_CELL_CHARACTERS
            ):
                self.too_long.append((self._about, sheet.name, row, column))
                text = _TOO_LONG
            status = sheet.write_string(row, column, text, format_)
        else:
            status = sheet.write_number(row, column, value, format_)
        if status:
            raise ExportError(
                f"{sheet.name}, row {row + 1}, column {column + 1}: past the rows "
                "or columns that a sheet of Excel holds"
            )

    def _jump(
        self,
        sheet: Worksheet,
        row: int,
        column: int,
        words: str,
        to: str,
        cell: str = "A1",
    ) -> None:
        """``words``, linked to a cell of the sheet ``to``. Past the links that a
        sheet takes, the words alone."""
        self._put(sheet, row, column, words)  # It refuses a row past the sheet's.
        count = self._links.get(sheet.name, 0)
        if count < _MAX_LINKS:
            self._links[sheet.name] = count + 1
            sheet.write_url(row, column, f"internal:'{to}'!{cell}", string=words)

    def _link(
        self,
        sheet: Worksheet,
        row: int,
        column: int,
        numbered: NumberedTable | None,
        cell: tuple[int, int] | None = None,
    ) -> None:
        """The table's name, linked to its sheet, or to a cell of the table."""
        if numbered is None:
            return
        name = _name(numbered)
        if numbered.table is None:
            self._put(sheet, row, column, name)
            return
        self._jump(sheet, row, column, name, name, _at(cell) if cell else "A1")

    def _rows(
        self,
        sheet: Worksheet,
        top: int,
        headings: Sequence[str],
        widths: Sequence[int],
    ) -> None:
        """The row that heads a list, in row ``top``."""
        heading = self._format(_Style(heading=True))
        for column, (text, width) in enumerate(zip(headings, widths, strict=True)):
            self._put(sheet, top, column, text, heading)
            sheet.set_column(column, column, width)
        sheet.freeze_panes(top + 1, 0)

    def _list(
        self,
        sheet: Worksheet,
        row: int,
        values: Iterable[str | float | None],
        first: int = 1,
    ) -> None:
        for column, value in enumerate(values, start=first):
            self._put(sheet, row, column, value, self._plain(value))

    def _table(
        self, sheet: Worksheet, numbered: NumberedTable, findings: Sequence[Placed]
    ) -> None:
        table = numbered.table
        assert table is not None  # noqa: S101  only a read table has a sheet
        self._about = numbered
        headings = heading_rows(table)
        numbers, signed = self._numbers(table)
        comments: dict[tuple[int, int], list[str]] = {}
        more: Counter[tuple[int, int]] = Counter()
        for placed in findings:
            if placed.marks and placed.cells:
                anchor = _anchor(placed)
                kind = placed.finding.kind.words
                for place in placed.cells:
                    words = (
                        f"{kind}: {placed.finding.reason}"
                        if place == anchor
                        else f"Part of the finding at {_at(anchor)}: {kind.lower()}."
                    )
                    reasons = comments.setdefault(place, [])
                    if len(reasons) < _MAX_REASONS:
                        reasons.append(words)
                    else:
                        more[place] += 1
        widths = _widths(table)
        for column, width in enumerate(widths):
            sheet.set_column(column, column, width)
        lines = [1] * table.row_count
        said_added: set[int] = set()
        for cell in table.cells:
            place = (cell.row, cell.column)
            read = numbered.read.get(place)
            added = cell.row in numbered.added
            number = numbers.get(place)
            wide = sum(widths[cell.column : cell.column + cell.column_span])
            wrapped = not number and ("\n" in cell.text or len(cell.text) > wide - 1)
            if wrapped:
                needed = math.ceil(_lines(cell.text, wide) / cell.row_span)
                for row in range(cell.row, cell.row + cell.row_span):
                    lines[row] = max(lines[row], needed)
            style = _Style(
                heading=cell.row < headings,
                marked=place in comments,
                corrected=read is not None or added,
                number_format=number[1] if number else "",
                text=not number and cell.text.startswith(_FORMULA_STARTS),
                wrapped=wrapped,
            )
            self._cell(sheet, cell, number[0] if number else cell.text, style)
            notes = comments.get(place, [])
            if more[place]:
                notes = [*notes, f"{more[place]} more: see the Findings sheet."]
            if read == "":
                notes = [*notes, "Typed by a person, where nothing was read."]
            elif read is not None:
                notes = [*notes, f"Corrected by a person. It was read as: {read}"]
            elif added and cell.row not in said_added:
                said_added.add(cell.row)
                notes = [*notes, "Added by a person."]
            if notes:
                self._comment(sheet, place, notes, corrected=read is not None or added)
            if number or place in signed:
                as_read, now = (cell.text, "") if read is None else (read, cell.text)
                note = _MARKED if place in signed else ""
                if added:
                    as_read, now = "", cell.text
                    note = " ".join(filter(None, ("Added by a person.", note)))
                self._as_read.append((numbered, *place, as_read, now, note))
        # A merged cell's rows have no height of their own, so it is set here.
        for row, needed in enumerate(lines):
            if needed > 1:
                height = min(needed * _LINE_HEIGHT, _MAX_ROW_HEIGHT)
                sheet.set_row(_TABLE_TOP + row, height)
        if frozen := _frozen_rows(table, headings, lines):
            sheet.freeze_panes(_TABLE_TOP + frozen, 0)
        self._heading_lines(sheet, numbered, table, findings)

    def _heading_lines(
        self,
        sheet: Worksheet,
        numbered: NumberedTable,
        table: Table,
        findings: Sequence[Placed],
    ) -> None:
        """Above a table: the way back, which table it is, and how it stands."""
        self._about = numbered
        self._jump(sheet, 0, 0, "Back to the list of tables", _INDEX)
        status = numbered.status
        if long := sum(entry[0] is numbered for entry in self.too_long):
            status += f"; {_texts_are(long)} too long for a cell: see Left out"
        caption = table.caption
        if len(caption) > _MAX_CAPTION:
            caption = f"{caption[:_MAX_CAPTION]}\u2026"
        if not caption:
            first = ", ".join(c.text for c in table.cells if c.row == 0 and c.text)
            first = " ".join(first.split())
            if len(first) > 80:
                first = f"{first[:80]}\u2026"
            caption = f"Begins: {first}" if first else ""
        for row, words in enumerate(
            (
                f"{_name(numbered)}, page {numbered.source.page}",
                caption,
                f"Status: {status}. Findings: {summary(findings)}.",
            ),
            start=1,
        ):
            self._put(sheet, row, 0, words, self._plain_line(words))

    def _plain_line(self, words: str) -> Format | None:
        """A line above a table, which runs on over the empty cells beside it."""
        return self._format(_Style(text=words.startswith(_FORMULA_STARTS)))

    def _cell(
        self, sheet: Worksheet, cell: Cell, value: str | float, style: _Style
    ) -> None:
        format_ = self._format(style)
        top = _TABLE_TOP + cell.row
        if cell.row_span > 1 or cell.column_span > 1:
            # A table is within a sheet's rows and columns, and no two of its
            # cells cover one place.
            sheet.merge_range(
                top,
                cell.column,
                top + cell.row_span - 1,
                cell.column + cell.column_span - 1,
                "",
                format_,
            )
        self._put(sheet, top, cell.column, value, format_)

    def _comment(
        self,
        sheet: Worksheet,
        place: tuple[int, int],
        notes: Sequence[str],
        *,
        corrected: bool,
    ) -> None:
        options = {"x_scale": 2.5, "y_scale": 1.5}
        row, column = _TABLE_TOP + place[0], place[1]
        if sheet.write_comment(row, column, _clean("\n".join(notes)), options):
            sheets = (
                "Findings and Corrections sheets" if corrected else ("Findings sheet")
            )
            sheet.write_comment(
                row, column, f"Too long for a comment: see the {sheets}.", options
            )

    def _numbers(
        self, table: Table
    ) -> tuple[dict[tuple[int, int], tuple[float, str]], set[tuple[int, int]]]:
        """The cells that are written as numbers, with their value and format,
        and the cells of amounts marked ``CR`` or ``DR``."""
        found: dict[tuple[int, int], tuple[float, str]] = {}
        signed: set[tuple[int, int]] = set()
        texts = {(cell.row, cell.column): cell.text for cell in table.cells}
        figures = {(c.row, c.column): c.figure or "" for c in table.cells}
        # A marked cell is written as its text, which says the mark: as a number
        # it would be the figure without it.
        marked = {(cell.row, cell.column) for cell in table.cells if cell.parts}
        for column in range(table.column_count):
            cells = column_reading(table, column).cells
            comma = any(_comma_decimal(figures[cell.row, column]) for cell in cells)
            for cell in cells:
                read = read_number(figures[cell.row, column])
                if isinstance(read, Ambiguous):
                    read = read.grouped
                if read is not None and read.marker:
                    signed.add((cell.row, column))
                if cell.certainty is not Certainty.CERTAIN or cell.number is None:
                    continue
                if (cell.row, column) in marked:
                    continue
                shown = _shown(texts[cell.row, column], cell.number, comma)
                if shown is None:
                    continue
                if shown[1] not in self._number_formats:
                    if len(self._number_formats) >= _MAX_NUMBER_FORMATS:
                        continue  # It stays text, exactly as read.
                    self._number_formats.add(shown[1])
                found[cell.row, column] = shown
        return found, signed

    def _index(
        self,
        sheet: Worksheet,
        prepared: Prepared,
        marked: dict[int, list[Placed]],
        said: Sequence[str],
    ) -> None:
        self._about = None
        for row, words in enumerate(said):
            self._put(sheet, row, 0, words, self._plain_line(words))
        top_lines = self._top_findings(sheet, prepared.findings, len(said))
        notes = [
            prepared.note(),
            "A cell's place in the document is its table's page and box, with the "
            "row and column: there is no box for a cell. A table starts in row 6 "
            "of its sheet: A6 is its row 1, column 1.",
            "No finding does not mean that a table is right. A sum that does not "
            "add up can be the document's own mistake.",
        ]
        if failed := prepared.other_failed:
            parts = "part" if failed == 1 else "parts"
            notes.append(
                f"{failed} other {parts} of the document could not be read and may "
                "have held a table."
            )
        if not prepared.tables:
            notes.append("No table was found.")
        self._about = None
        for row, note in enumerate(notes, start=top_lines):
            self._put(sheet, row, 0, note)
        self._gap = top_lines + len(notes)
        top = self._gap + 1
        self._rows(
            sheet,
            top,
            (
                "Table",
                "Page",
                "Element",
                "Box left",
                "Box top",
                "Box right",
                "Box bottom",
                "Rows",
                "Columns",
                "Status",
                "Findings",
                "Caption",
            ),
            (10, 6, 12, 9, 9, 9, 9, 6, 8, 40, 30, 40),
        )
        for row, numbered in enumerate(prepared.tables, start=top + 1):
            table = numbered.table
            source = numbered.source
            self._about = numbered
            self._link(sheet, row, 0, numbered)
            share = self._format(_Style(number_format="0.0%"))
            for column, part in enumerate(source.bounding_box, start=3):
                self._put(sheet, row, column, part, share)
            self._list(
                sheet,
                row,
                (
                    source.page,
                    source.element_id,
                    *(None,) * 4,  # The box, written above.
                    table.row_count if table else None,
                    table.column_count if table else None,
                    None,  # The status, once the caption is written.
                    summary(marked.get(numbered.number, [])),
                    table.caption if table else None,
                ),
            )
            status = numbered.status
            if long := sum(entry[0] is numbered for entry in self.too_long):
                status += f"; {_texts_are(long)} too long for a cell: see Left out"
            self._put(sheet, row, _STATUS_COLUMN, status)

    def _top_findings(
        self, sheet: Worksheet, findings: Sequence[Placed], row: int
    ) -> int:
        """At the top of the first sheet, from ``row``, what there is to look at,
        with links: the row after the last written."""
        self._about = None
        marked = [placed for placed in findings if placed.marks]
        unmarked = [
            placed
            for placed in findings
            if not placed.marks and not placed.finding.settled
        ]
        # What the table checks could not judge is a total; what another check
        # could not is a place.
        totals = sum(placed.finding.check == "table" for placed in unmarked)
        if marked:
            count = "finding" if len(marked) == 1 else "findings"
            self._put(sheet, row, 0, f"{len(marked)} {count} to look at:")
            row += 1
            for placed in marked[:_MAX_TOP_FINDINGS]:
                kind = placed.finding.kind.words.lower()
                if placed.table is not None and placed.cells:
                    name = _name(placed.table)
                    words = f"{name}, {_places(placed.cells)}: {kind}"
                    self._jump(sheet, row, 0, words, name, _at(_anchor(placed)))
                else:
                    page = placed.finding.page
                    where = "The whole document" if page is None else f"Page {page}"
                    words = f"{where}: {kind}"
                    self._jump(sheet, row, 0, words, _FINDINGS)
                row += 1
            if (rest := len(marked) - _MAX_TOP_FINDINGS) > 0:
                words = f"and {rest} more on the Findings sheet"
                self._jump(sheet, row, 0, words, _FINDINGS)
                row += 1
        if words := settled_line(findings):
            self._jump(sheet, row, 0, words, _FINDINGS)
            row += 1
        for number, one in ((totals, "total"), (len(unmarked) - totals, "place")):
            if number:
                what = one if number == 1 else f"{one}s"
                words = f"{number} {what} could not be judged: see the Findings sheet."
                self._jump(sheet, row, 0, words, _FINDINGS)
                row += 1
        return row

    def _findings(self, sheet: Worksheet, findings: Sequence[Placed]) -> None:
        stands = any(status_of(placed.finding) for placed in findings)
        self._rows(
            sheet,
            0,
            (
                "Table",
                "Cell",
                "Page",
                "Element",
                "Rows",
                "Columns",
                "Kind",
                "Check",
                "Reason",
                "Found",
                "Expected",
                *(("Now",) if stands else ()),
            ),
            (10, 20, 6, 12, 14, 10, 20, 10, 100, 14, 14, *((40,) if stands else ())),
        )
        for row, placed in enumerate(findings, start=1):
            finding = placed.finding
            self._about = placed.table
            anchor = _anchor(placed) if placed.cells else None
            self._link(sheet, row, 0, placed.table, anchor)
            if placed.table is not None and anchor is not None:
                name = _name(placed.table)
                words = f"{name}, {_places(placed.cells)}"
                self._jump(sheet, row, 1, words, name, _at(anchor))
            self._list(
                sheet,
                row,
                (
                    WHOLE_DOCUMENT if finding.page is None else finding.page,
                    finding.element_id,
                    ", ".join(map(str, finding.rows)),
                    ", ".join(map(str, finding.columns)),
                    finding.kind.words,
                    finding.check,
                    finding.reason,
                    finding.found,
                    finding.expected,
                    *((status_of(finding),) if stands else ()),
                ),
                first=2,
            )

    def _corrections(self, sheet: Worksheet, prepared: Prepared) -> None:
        self._rows(
            sheet,
            0,
            (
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
            ),
            (10, 6, 12, 6, 8, 30, 30, 30, 22, 50),
        )
        for row, applied in enumerate(prepared.corrections or (), start=1):
            correction = applied.correction
            numbered = applied.table
            self._about = numbered
            if isinstance(correction, AddedRow):
                column, said, now = None, "", " | ".join(correction.texts)
                at = 0 if applied.applied else None
            else:
                column, said, now = correction.column, correction.read, correction.now
                at = None if column is None else column - 1
            place = None
            if numbered and numbered.table and applied.row and at is not None:
                cell = numbered.table.at(applied.row - 1, at)
                if isinstance(correction, AddedRow):
                    place = (applied.row - 1, 0)
                elif cell is not None:
                    place = (cell.row, cell.column)
            self._link(sheet, row, 0, numbered, place)
            self._list(
                sheet,
                row,
                (
                    applied.page,
                    correction.element_id,
                    applied.row,
                    column,
                    applied.read,
                    said,
                    now,
                    correction.at,
                    applied.outcome,
                ),
            )

    def _texts(self, sheet: Worksheet) -> None:
        self._rows(
            sheet,
            0,
            ("Table", "Cell", "Page", "Text as read", "Corrected to", "Note"),
            (10, 8, 6, 30, 30, 70),
        )
        for row, (numbered, down, across, read, now, note) in enumerate(
            self._as_read, start=1
        ):
            self._about = numbered
            self._link(sheet, row, 0, numbered, (down, across))
            self._list(
                sheet,
                row,
                (_at((down, across)), numbered.source.page, read, now, note),
            )

    def _left_out(self, sheet: Worksheet, index: Worksheet, prepared: Prepared) -> None:
        """What of the tables' elements is in no table, and the texts that no
        cell holds; and how many, on the first sheet."""
        self._rows(
            sheet, 0, ("Table", "Page", "Element", "Why", "Text"), (10, 6, 12, 60, 100)
        )
        runs = [
            (numbered, run)
            for numbered in prepared.tables
            if numbered.table is not None
            for run in numbered.table.left_out
        ]
        pieces = [
            (numbered, piece) for numbered, run in runs for piece in _fitting(run)
        ]
        for row, (numbered, text) in enumerate(pieces, start=1):
            self._left_row(sheet, row, numbered, LEFT_OUT, text)
        # A piece can itself be too long, and is then among these.
        for row, (about, name, down, across) in enumerate(
            list(self.too_long), start=len(pieces) + 1
        ):
            why = (
                f"more than the {_MAX_CELL_CHARACTERS:,} characters of a cell: "
                f"{name}, cell {_cell_name(down, across)}"
            )
            self._left_row(sheet, row, about, why, None)
        said: list[str] = []
        if runs:
            count = "piece of text is" if len(runs) == 1 else "pieces of text are"
            said.append(f"{len(runs)} {count} not in the tables")
        if long := len(self.too_long):
            said.append(f"{_texts_are(long)} too long for a cell of Excel")
        if said:
            self._about = None
            self._put(index, self._gap, 0, f"{'; '.join(said)}: see Left out.")

    def _left_row(
        self,
        sheet: Worksheet,
        row: int,
        numbered: NumberedTable | None,
        why: str,
        text: str | None,
    ) -> None:
        self._about = numbered
        self._link(sheet, row, 0, numbered)
        source = numbered.source if numbered else None
        self._list(
            sheet,
            row,
            (
                source.page if source else None,
                source.element_id if source else None,
                why,
                text,
            ),
        )


def _texts_are(number: int) -> str:
    return "1 text is" if number == 1 else f"{number} texts are"


def _name(numbered: NumberedTable) -> str:
    return f"Table {numbered.number}"


def _cell_name(row: int, column: int) -> str:
    letters = ""
    number = column + 1
    while number:
        number, letter = divmod(number - 1, 26)
        letters = chr(ord("A") + letter) + letters
    return f"{letters}{row + 1}"


def _at(cell: tuple[int, int]) -> str:
    """The name, on its table's sheet, of a cell of a table."""
    return _cell_name(_TABLE_TOP + cell[0], cell[1])


def _anchor(placed: Placed) -> tuple[int, int]:
    """The cell of a finding that holds its reason: the last for a sum, which
    states it, and else the first."""
    if placed.finding.kind is Kind.DOES_NOT_ADD_UP:
        return placed.cells[-1]
    return placed.cells[0]


def _places(cells: Sequence[tuple[int, int]]) -> str:
    """The names of ``cells``, as a range if they are one."""
    if len(cells) == 1:
        return _at(cells[0])
    rows = {row for row, _ in cells}
    columns = {column for _, column in cells}
    first, last = min(cells), max(cells)
    if len(cells) == len(rows) * len(columns) and all(
        max(marks) - min(marks) + 1 == len(marks) for marks in (rows, columns)
    ):
        return f"{_at(first)}:{_at(last)}"
    named = ", ".join(map(_at, cells[:5]))
    return f"{named} and {len(cells) - 5} more" if len(cells) > 5 else named


def _widths(table: Table) -> list[int]:
    """A width for each column that its cells of one column fit, within
    bounds."""
    widths = [_MIN_WIDTH] * table.column_count
    for cell in table.cells:
        if cell.column_span == 1:
            longest = max(map(len, cell.text.split("\n")))
            widths[cell.column] = min(max(widths[cell.column], longest + 2), _MAX_WIDTH)
    return widths


def _frozen_rows(table: Table, headings: int, lines: Sequence[int]) -> int:
    """How many rows of ``table`` stay in view: those of its heading, with the
    whole of a merged cell, or as many of them as leave the rows below room.
    ``lines`` is how many lines each row of the table takes."""
    extent = max(
        (c.row + c.row_span for c in table.cells if c.row < headings), default=0
    )
    room = _MAX_FROZEN_HEIGHT - _TABLE_TOP * _LINE_HEIGHT
    # A row is at least a line high, so no more than these can fit.
    for rows in range(min(extent, table.row_count - 1, room // _LINE_HEIGHT), 0, -1):
        height = sum(
            min(needed * _LINE_HEIGHT, _MAX_ROW_HEIGHT) for needed in lines[:rows]
        )
        cuts = any(c.row < rows < c.row + c.row_span for c in table.cells)
        if height <= room and not cuts:
            return rows
    return 0


def _lines(text: str, width: int) -> int:
    """The lines that ``text`` takes where ``width`` characters fit on one."""
    return sum(
        max(1, math.ceil(len(line) / max(width - 2, 1))) for line in text.split("\n")
    )


def _fitting(run: str) -> list[str]:
    """``run`` in pieces of whole lines, each of which a cell holds. A line that
    no cell holds is a piece of its own."""
    pieces: list[list[str]] = [[]]
    size = 0
    for line in run.split("\n"):
        units = len(_clean(line).encode("utf-16-le")) // 2 + 1
        if pieces[-1] and size + units > _MAX_CELL_CHARACTERS:
            pieces.append([])
            size = 0
        pieces[-1].append(line)
        size += units
    return ["\n".join(piece) for piece in pieces]


# The first number of a text: digits, with the marks that may part them.
_DIGIT_RUN = re.compile(r"[0-9]+(?:[,.'\u2019 \u00a0\u2009\u202f][0-9]+)*")


def _comma_decimal(text: str) -> bool:
    """Whether ``text`` is a number whose comma can only be its decimal mark, as
    ``12,50`` and ``1.265,30`` are: it shows that points part thousands."""
    number = read_number(text)
    run = _DIGIT_RUN.search(text)
    if not isinstance(number, Number) or not number.places or run is None:
        return False
    return run[0].rfind(",") > run[0].rfind(".")


def _shown(text: str, number: Number, comma_decimal: bool) -> tuple[float, str] | None:
    """The value of a certain number and the format that shows it most nearly as
    ``text`` has it, or ``None`` if it is to stay text.

    It stays text if it is marked ``CR`` or ``DR``, whose sign is not certain,
    ends in a footnote's mark, which a number would not show, has more digits
    than a double holds, has two or more points while nothing shows that points
    part thousands, as an address or a date does (``comma_decimal`` says that a
    number of its column has a comma for its decimal mark), is a whole number of
    nine digits or more with nothing grouping them, as an account's or a phone's
    is, or is a plus sign with digits in groups parted by spaces and nothing
    else, as a telephone number is. The format is made of the digits' shape and
    of the signs that ``read_number`` knows, and of nothing else of the document.
    """
    run = _DIGIT_RUN.search(text)
    if number.marker or has_footnote(text) or run is None:
        return None
    digits = run[0]
    if sum(character.isdigit() for character in digits) > _MAX_DIGITS:
        return None
    places = number.places
    long_whole = not places and digits.isdigit() and len(digits) >= _LONG_WHOLE
    if long_whole or (digits.count(".") >= 2 and not comma_decimal):
        return None
    whole = digits
    if places:
        whole = digits[: -places - 1] if len(digits) > places else ""
    body = "#,##0" if whole and not whole.isdigit() else "0"
    if places:
        body += "." + "0" * places
    before, after = text[: run.start()], text[run.end() :]
    spaced_digits = any(character.isspace() for character in digits)
    if "+" in before and spaced_digits and not (places or number.currency):
        return None
    value = number.value
    if number.percent:
        value /= 100
        body += " %" if after[:1].isspace() else "%"
    if currency := number.currency:
        at = text.find(currency)
        if at < run.start():
            spaced = text[at + len(currency) :][:1].isspace()
            body = f'"{currency}"{" " if spaced else ""}{body}'
        else:
            spaced = text[:at][-1:].isspace()
            body = f'{body}"{" " if spaced else ""}{currency}"'
    if "(" in before and ")" in after:
        body = f"{body};({body})"
    elif value < 0 and any(sign in after for sign in "-\u2212\u2013"):
        body = f"{body};{body}-"
    elif "+" in before:
        body = f"+{body};-{body};{body}"
    return float(value), body
