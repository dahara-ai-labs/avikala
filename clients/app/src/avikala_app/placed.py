"""Where a finding is, in words that a person who holds only the file knows: its
page, what it is there, and in a table the row by its own first words, as the
page's panel says it. The identifiers of elements are for the Markdown and the
lists of an Excel file, which programs read."""

from collections.abc import Sequence

from avikala.pipeline.numbers import is_blank, read_number
from avikala.pipeline.table_grid import Table
from avikala.result import Element, ElementStatus, ElementType
from avikala_app.content import drawn
from avikala_app.shapes import Finding

_NAMES = {
    ElementType.TITLE: "title",
    ElementType.SECTION_HEADING: "heading",
    ElementType.PARAGRAPH: "paragraph",
    ElementType.LIST_ITEM: "list item",
    ElementType.TABLE: "table",
    ElementType.FORMULA: "formula",
    ElementType.FIGURE: "picture",
    ElementType.CAPTION: "caption",
    ElementType.PAGE_HEADER: "page header",
    ElementType.PAGE_FOOTER: "page footer",
    ElementType.PAGE_NUMBER: "page number",
    ElementType.FOOTNOTE: "footnote",
    ElementType.CODE: "code",
    ElementType.OTHER: "part",
}
# What is not told apart by the words it begins with.
_UNQUOTED = frozenset({ElementType.TABLE, ElementType.FORMULA, ElementType.FIGURE})
# So much of a cell or of a beginning names a place.
_SHORT = 40
_ORDINALS = (
    *("first", "second", "third", "fourth", "fifth"),
    *("sixth", "seventh", "eighth", "ninth", "tenth"),
)


def _ordinal(number: int) -> str:
    """``number``, from 1, as a word, or with its ending past the tenth."""
    if number <= len(_ORDINALS):
        return _ORDINALS[number - 1]
    ending = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    if number % 100 in (11, 12, 13):
        ending = "th"
    return f"{number}{ending}"


def _short(text: str) -> str:
    plain = " ".join(text.split())
    return plain if len(plain) <= _SHORT else f"{plain[:_SHORT].rstrip()}…"


class Places:
    """The places of one document's ``elements``, as they are written."""

    def __init__(self, elements: Sequence[Element]) -> None:
        self._elements = {one.id: one for one in elements}
        self._pages: dict[int, list[Element]] = {}
        for one in elements:
            self._pages.setdefault(one.page, []).append(one)
        self._grids: dict[str, dict[int, Table]] = {}
        self._words: dict[tuple[str, int], dict[int, str]] = {}

    def of(self, finding: Finding) -> str:
        """The place of one finding, as it is named before what it says."""
        if finding.whole_document:
            return "the whole document"
        said = [f"page {finding.page}"]
        element = self._elements.get(finding.element or "")
        if element is None:
            return said[0]
        block = finding.block or 0
        table = self._tables(element).get(block)
        if table is None and element.status is ElementStatus.FAILED:
            said.append(self._unread(element))
        elif table is None:
            said.append(_NAMES[element.type])
            text = (element.text or "").lstrip("#>*-_ \n")
            if element.type not in _UNQUOTED and text.strip():
                said[-1] += f" beginning “{_short(text)}”"
        else:
            said.append(self._which(element, block))
            said += self._within(element.id, block, table, finding)
        if finding.rows_added:
            said.append("an added row")
        return ", ".join(said)

    def _unread(self, element: Element) -> str:
        """What a part that was not read is, and which one where the page has
        several of its kind: it has no words to be told by."""
        name = _NAMES[element.type]
        alike = [
            one.id
            for one in self._pages[element.page]
            if one.status is ElementStatus.FAILED and one.type is element.type
        ]
        if len(alike) < 2:
            return name
        return f"the {_ordinal(alike.index(element.id) + 1)} {name} not read"

    def _tables(self, element: Element) -> dict[int, Table]:
        """The tables that the element is drawn with, by their blocks."""
        if element.id not in self._grids:
            self._grids[element.id] = {
                number: table
                for number, (_, table) in enumerate(drawn(element), 1)
                if table is not None
            }
        return self._grids[element.id]

    def _which(self, element: Element, block: int) -> str:
        """``table``, or which one of its page where the page has several."""
        tables = [
            (one.id, number)
            for one in self._pages[element.page]
            for number in self._tables(one)
        ]
        if len(tables) < 2:
            return "table"
        return f"table {tables.index((element.id, block)) + 1}"

    def _within(
        self, element: str, block: int, table: Table, finding: Finding
    ) -> list[str]:
        """The row by its own words, and the column by its heading."""
        rows = finding.rows or []
        columns = finding.columns or []
        heading = _heading(table, columns[0]) if columns else ""
        column = f"the column “{_short(heading)}”" if heading else ""
        if not rows or rows[0] > table.row_count:
            if not columns:
                return []
            return [column or f"column {columns[0]}"]
        words = self._rows(element, block, table)
        own = words.get(rows[0], "")
        shared = own and list(words.values()).count(own) > 1
        name = f"{own}, row {rows[0]}" if shared else own or f"row {rows[0]}"
        if more := len(rows) - 1:
            name += f" and {more} more {'row' if more == 1 else 'rows'}"
        under = [f"under “{_short(heading)}”"] if heading and len(columns) == 1 else []
        return [name, *under]

    def _rows(self, element: str, block: int, table: Table) -> dict[int, str]:
        """The first two of each row's cells that are words, by its number."""
        if (element, block) not in self._words:
            found: dict[int, list[str]] = {}
            for cell in sorted(table.cells, key=lambda one: (one.row, one.column)):
                if is_blank(cell.text) or read_number(cell.text) is not None:
                    continue
                words = found.setdefault(cell.row + 1, [])
                if len(words) < 2:
                    words.append(_short(cell.text))
            self._words[element, block] = {
                row: ", ".join(words) for row, words in found.items()
            }
        return self._words[element, block]


def _heading(table: Table, column: int) -> str:
    """What stands over ``column``, counted from 1, in the rows of headings, but
    for a title that stands across the whole table."""
    if column > table.column_count:
        return ""
    over = (table.at(row, column - 1) for row in range(table.header_rows))
    return " ".join(
        dict.fromkeys(
            cell.text
            for cell in over
            if cell is not None and cell.column_span < max(2, table.column_count)
        )
    ).strip()
