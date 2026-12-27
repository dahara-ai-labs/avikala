"""The tables of a result as an Excel file (.xlsx).

``to_xlsx`` gives the bytes of a workbook: a sheet that lists the tables, one of
the findings, one of the corrections if any were given, one of what is left out,
a caller's further sheets, the text of each cell that was made a number, and a
sheet for each table that was read, in which A1 is row 1, column 1 of the table.

The text of a document is untrusted. It is written only as the text of a cell or
of a comment: never a formula or a link, and no sheet is named by it.

It needs XlsxWriter, the package's ``excel`` extra.
"""

import io
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import xlsxwriter
from xlsxwriter.format import Format
from xlsxwriter.worksheet import Worksheet

from slm_ocr.pipeline.export import (
    LEFT_OUT,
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
    prepare,
)
from slm_ocr.pipeline.numbers import Number
from slm_ocr.pipeline.table_grid import Cell, Table
from slm_ocr.pipeline.tables import Certainty, column_reading, heading_rows
from slm_ocr.result import Result

_MAX_CELL_CHARACTERS = 32_767  # In UTF-16 units, as Excel counts them.
_TOO_LONG = (
    "Left out: more than 32,767 characters, which a cell of Excel does not hold. "
    "The CSV files hold it whole."
)

# A workbook takes time and memory with its sheets and cells, and its time grows
# with the square of its sheets.
_MAX_TABLES = 2_000
_MAX_AREA = 250_000  # The rows times the columns of all tables.

# Reasons written in one comment; the findings sheet holds them all.
_MAX_REASONS = 3
_MAX_ROWS = 1_048_576
_MAX_COLUMNS = 16_384
_MAX_LINKS = 65_530  # To a sheet.

# A double holds 15 digits exactly: a longer number stays text.
_MAX_DIGITS = 15

# Excel holds some 200 custom number formats in a workbook.
_MAX_NUMBER_FORMATS = 190

# Widest a column of a table is made to fit, in pixels.
_MAX_COLUMN_WIDTH = 400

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
    corrections: Sequence[Correction] | None = None,
    *,
    apply_corrections: bool = True,
    extra_sheets: Sequence[ExtraSheet] = (),
) -> bytes:
    """The workbook of ``source``, a result or tables of a caller's own. See
    ``export.prepare`` for ``findings``, ``corrections`` and
    ``apply_corrections``.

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
    )[0]


def build_xlsx(
    source: Result | Sequence[SheetTable],
    findings: Sequence[ExportFinding] | None = None,
    corrections: Sequence[Correction] | None = None,
    *,
    apply_corrections: bool = True,
    extra_sheets: Sequence[ExtraSheet] = (),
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
    book.write(prepared, extra_sheets)
    return buffer.getvalue(), len(book.too_long)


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
        # Of the cells made numbers: the table, the cell's name, what was read
        # and what it was corrected to.
        self._as_read: list[tuple[NumberedTable, int, int, str, str]] = []
        # The table that the cell being written is of, if it is of one.
        self._about: NumberedTable | None = None
        # The texts too long for a cell: their table, sheet, row and column.
        self.too_long: list[tuple[NumberedTable | None, str, int, int]] = []
        self._gap = 0  # The line of the first sheet for what is left out.

    def write(self, prepared: Prepared, extra_sheets: Sequence[ExtraSheet]) -> None:
        index = self._book.add_worksheet(_INDEX)
        findings = self._book.add_worksheet(_FINDINGS)
        corrections = (
            None
            if prepared.corrections is None
            else self._book.add_worksheet(_CORRECTIONS)
        )
        left = self._book.add_worksheet(_LEFT)
        extras = [self._book.add_worksheet(sheet.name) for sheet in extra_sheets]
        as_read = self._book.add_worksheet(_AS_READ)
        marked: dict[int, list[Placed]] = {}
        for placed in prepared.findings:
            if placed.table is not None:
                marked.setdefault(placed.table.number, []).append(placed)
        for numbered in prepared.tables:
            if numbered.table is not None:
                sheet = self._book.add_worksheet(_name(numbered))
                self._table(sheet, numbered, marked.get(numbered.number, []))
        self._index(index, prepared, marked)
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
        text = isinstance(value, str) and value.startswith(_FORMULA_STARTS)
        return self._format(_Style(text=text))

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

    def _link(
        self,
        sheet: Worksheet,
        row: int,
        column: int,
        numbered: NumberedTable | None,
        cell: tuple[int, int] = (0, 0),
    ) -> None:
        """The table's name, linked to its sheet. Past the links that a sheet
        takes, the name alone."""
        if numbered is None:
            return
        name = _name(numbered)
        self._put(sheet, row, column, name)  # It refuses a row past the sheet's.
        count = self._links.get(sheet.name, 0)
        if numbered.table is not None and count < _MAX_LINKS:
            self._links[sheet.name] = count + 1
            target = f"internal:'{name}'!{_cell_name(*cell)}"
            sheet.write_url(row, column, target, string=name)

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
        numbers = self._numbers(table)
        comments: dict[tuple[int, int], list[str]] = {}
        more: Counter[tuple[int, int]] = Counter()
        for placed in findings:
            if placed.marks:
                words = f"{placed.finding.kind.words}: {placed.finding.reason}"
                for place in placed.cells:
                    reasons = comments.setdefault(place, [])
                    if len(reasons) < _MAX_REASONS:
                        reasons.append(words)
                    else:
                        more[place] += 1
        for cell in table.cells:
            place = (cell.row, cell.column)
            read = numbered.read.get(place)
            number = numbers.get(place)
            style = _Style(
                heading=cell.row < headings,
                marked=place in comments,
                corrected=read is not None,
                number_format=number[1] if number else "",
                text=not number and cell.text.startswith(_FORMULA_STARTS),
                wrapped=not number and "\n" in cell.text,
            )
            self._cell(sheet, cell, number[0] if number else cell.text, style)
            notes = comments.get(place, [])
            if more[place]:
                notes = [*notes, f"{more[place]} more: see the Findings sheet."]
            if read is not None:
                notes = [*notes, f"Corrected by a person. It was read as: {read}"]
            if notes:
                self._comment(sheet, place, notes, corrected=read is not None)
            if number:
                as_read, now = (cell.text, "") if read is None else (read, cell.text)
                self._as_read.append((numbered, *place, as_read, now))
        if 0 < headings < table.row_count:
            sheet.freeze_panes(headings, 0)
        sheet.autofit(_MAX_COLUMN_WIDTH)

    def _cell(
        self, sheet: Worksheet, cell: Cell, value: str | float, style: _Style
    ) -> None:
        format_ = self._format(style)
        if cell.row_span > 1 or cell.column_span > 1:
            # A table is within a sheet's rows and columns, and no two of its
            # cells cover one place.
            sheet.merge_range(
                cell.row,
                cell.column,
                cell.row + cell.row_span - 1,
                cell.column + cell.column_span - 1,
                "",
                format_,
            )
        self._put(sheet, cell.row, cell.column, value, format_)

    def _comment(
        self,
        sheet: Worksheet,
        place: tuple[int, int],
        notes: Sequence[str],
        *,
        corrected: bool,
    ) -> None:
        options = {"x_scale": 2.5, "y_scale": 1.5}
        if sheet.write_comment(*place, _clean("\n".join(notes)), options):
            sheets = (
                "Findings and Corrections sheets" if corrected else ("Findings sheet")
            )
            sheet.write_comment(
                *place, f"Too long for a comment: see the {sheets}.", options
            )

    def _numbers(self, table: Table) -> dict[tuple[int, int], tuple[float, str]]:
        """The cells that are written as numbers, with their value and format."""
        found: dict[tuple[int, int], tuple[float, str]] = {}
        texts = {(cell.row, cell.column): cell.text for cell in table.cells}
        for column in range(table.column_count):
            for cell in column_reading(table, column).cells:
                if cell.certainty is not Certainty.CERTAIN or cell.number is None:
                    continue
                shown = _shown(texts[cell.row, column], cell.number)
                if shown is None:
                    continue
                if shown[1] not in self._number_formats:
                    if len(self._number_formats) >= _MAX_NUMBER_FORMATS:
                        continue  # It stays text, exactly as read.
                    self._number_formats.add(shown[1])
                found[cell.row, column] = shown
        return found

    def _index(
        self,
        sheet: Worksheet,
        prepared: Prepared,
        marked: dict[int, list[Placed]],
    ) -> None:
        notes = [
            prepared.note(),
            "A cell's place in the document is its table's page and box, with the "
            "row and column: there is no box for a cell. Cell A1 of a table's "
            "sheet is row 1, column 1.",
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
        for row, note in enumerate(notes):
            self._put(sheet, row, 0, note)
        self._gap = len(notes)
        top = len(notes) + 1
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
            self._list(
                sheet,
                row,
                (
                    source.page,
                    source.element_id,
                    *source.bounding_box,
                    table.row_count if table else None,
                    table.column_count if table else None,
                    None,  # The status, once the caption is written.
                    _summary(marked.get(numbered.number, [])),
                    table.caption if table else None,
                ),
            )
            status = numbered.status
            if long := sum(entry[0] is numbered for entry in self.too_long):
                status += f"; {_texts_are(long)} too long for a cell: see Left out"
            self._put(sheet, row, _STATUS_COLUMN, status)

    def _findings(self, sheet: Worksheet, findings: Sequence[Placed]) -> None:
        self._rows(
            sheet,
            0,
            (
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
            ),
            (10, 6, 12, 14, 10, 20, 10, 100, 14, 14),
        )
        for row, placed in enumerate(findings, start=1):
            finding = placed.finding
            self._about = placed.table
            self._link(
                sheet, row, 0, placed.table, placed.cells[0] if placed.cells else (0, 0)
            )
            self._list(
                sheet,
                row,
                (
                    finding.page,
                    finding.element_id,
                    ", ".join(map(str, finding.rows)),
                    ", ".join(map(str, finding.columns)),
                    finding.kind.words,
                    finding.check,
                    finding.reason,
                    finding.found,
                    finding.expected,
                ),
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
            place = (0, 0)
            if numbered and numbered.table and correction.row and correction.column:
                cell = numbered.table.at(correction.row - 1, correction.column - 1)
                if cell is not None:
                    place = (cell.row, cell.column)
            self._link(sheet, row, 0, numbered, place)
            self._list(
                sheet,
                row,
                (
                    applied.page,
                    correction.element_id,
                    correction.row,
                    correction.column,
                    applied.read,
                    correction.read,
                    correction.now,
                    correction.at,
                    applied.outcome,
                ),
            )

    def _texts(self, sheet: Worksheet) -> None:
        self._rows(
            sheet,
            0,
            ("Table", "Cell", "Page", "Text as read", "Corrected to"),
            (10, 8, 6, 30, 30),
        )
        for row, (numbered, down, across, read, now) in enumerate(
            self._as_read, start=1
        ):
            self._about = numbered
            self._link(sheet, row, 0, numbered, (down, across))
            self._list(
                sheet,
                row,
                (_cell_name(down, across), numbered.source.page, read, now),
            )

    def _left_out(self, sheet: Worksheet, index: Worksheet, prepared: Prepared) -> None:
        """What of the tables' elements is in no table, and the texts that no
        cell holds; and how many, on the first sheet."""
        self._rows(
            sheet, 0, ("Table", "Page", "Element", "Why", "Text"), (10, 6, 12, 60, 100)
        )
        pieces = [
            (numbered, text)
            for numbered in prepared.tables
            if numbered.table is not None
            for text in numbered.table.left_out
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
        if pieces:
            count = "piece of text is" if len(pieces) == 1 else "pieces of text are"
            said.append(f"{len(pieces)} {count} not in the tables")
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


def _summary(findings: Sequence[Placed]) -> str:
    counts = [
        f"{count} {kind.words.lower()}"
        for kind in Kind
        if (count := sum(placed.finding.kind is kind for placed in findings))
    ]
    return ", ".join(counts) or "none"


# The first number of a text: digits, with the marks that may part them.
_DIGIT_RUN = re.compile(r"[0-9]+(?:[,.'\u2019 \u00a0\u2009\u202f][0-9]+)*")


def _shown(text: str, number: Number) -> tuple[float, str] | None:
    """The value of a certain number and the format that shows it most nearly as
    ``text`` has it, or ``None`` if it is to stay text.

    It stays text if it is marked ``CR`` or ``DR``, whose sign is not certain,
    has more digits than a double holds, or is a plus sign with digits in groups
    parted by spaces and nothing else, as a telephone number is. The format is
    made of the digits' shape and of the signs that ``read_number`` knows, and of
    nothing else of the document.
    """
    run = _DIGIT_RUN.search(text)
    if number.marker or run is None:
        return None
    digits = run[0]
    if sum(character.isdigit() for character in digits) > _MAX_DIGITS:
        return None
    places = number.places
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
