"""Reads an .xlsx file back with the standard library alone, so that what a test
asserts does not come from the code that wrote the file.

It reads what the export writes: shared strings, numbers, styles, merged
ranges, comments, internal links, column widths, row heights and frozen rows.
"""

import io
import re
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_DOC_RELS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PACKAGE_RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}"

# The number formats that a file does not have to spell out.
_BUILT_IN = {
    0: "General",
    1: "0",
    2: "0.00",
    3: "#,##0",
    4: "#,##0.00",
    9: "0%",
    10: "0.00%",
}


@dataclass(frozen=True)
class Cell:
    value: str | float | None
    number_format: str = "General"
    bold: bool = False
    fill: str = ""
    quote_prefix: bool = False
    wrapped: bool = False


@dataclass
class Sheet:
    cells: dict[str, Cell] = field(default_factory=dict[str, Cell])
    merged: set[str] = field(default_factory=set[str])
    comments: dict[str, str] = field(default_factory=dict[str, str])
    links: dict[str, str] = field(default_factory=dict[str, str])
    widths: dict[int, float] = field(default_factory=dict[int, float])
    """By column, from 0."""
    heights: dict[int, float] = field(default_factory=dict[int, float])
    """By row, from 1, where a height is set."""
    frozen: str = ""
    """The first cell below the frozen rows."""

    def from_row(self, first: int) -> "Sheet":
        """The part of the sheet from row ``first``, counted from 1, as if it
        began there."""

        def moved(ref: str) -> str:
            found = re.fullmatch(r"([A-Z]+)([0-9]+)", ref)
            assert found, ref
            return f"{found[1]}{int(found[2]) - first + 1}"

        def kept(ref: str) -> bool:
            return _place(ref.partition(":")[0])[0] >= first - 1

        return Sheet(
            {moved(ref): cell for ref, cell in self.cells.items() if kept(ref)},
            {
                ":".join(map(moved, span.split(":")))
                for span in self.merged
                if kept(span)
            },
            {moved(ref): text for ref, text in self.comments.items() if kept(ref)},
            {moved(ref): to for ref, to in self.links.items() if kept(ref)},
            self.widths,
            {row - first + 1: h for row, h in self.heights.items() if row >= first},
            self.frozen,
        )

    def value(self, ref: str) -> str | float | None:
        cell = self.cells.get(ref)
        return None if cell is None else cell.value

    def rows(self) -> list[list[str | float | None]]:
        """The values, from A1 to the last row and column that hold a cell."""
        places = {_place(ref): cell.value for ref, cell in self.cells.items()}
        if not places:
            return []
        height = max(row for row, _ in places) + 1
        width = max(column for _, column in places) + 1
        return [
            [places.get((row, column)) for column in range(width)]
            for row in range(height)
        ]


def _place(ref: str) -> tuple[int, int]:
    found = re.fullmatch(r"([A-Z]+)([0-9]+)", ref)
    assert found, ref
    column = 0
    for letter in found[1]:
        column = column * 26 + ord(letter) - ord("A") + 1
    return int(found[2]) - 1, column - 1


def _unescaped(text: str) -> str:
    """``text`` as a spreadsheet shows it: ``_xHHHH_`` is one character."""
    return re.sub(r"_x([0-9A-F]{4})_", lambda found: chr(int(found[1], 16)), text)


def _parsed(archive: zipfile.ZipFile, name: str) -> ElementTree.Element:
    return ElementTree.fromstring(archive.read(name))  # noqa: S314  our own file


def _text_of(element: ElementTree.Element) -> str:
    return _unescaped("".join(part.text or "" for part in element.iter(f"{_MAIN}t")))


def _styles(archive: zipfile.ZipFile) -> list[Cell]:
    root = _parsed(archive, "xl/styles.xml")
    formats = dict(_BUILT_IN)
    for number_format in root.iter(f"{_MAIN}numFmt"):
        formats[int(number_format.attrib["numFmtId"])] = number_format.attrib[
            "formatCode"
        ]
    fonts = root.find(f"{_MAIN}fonts")
    fills = root.find(f"{_MAIN}fills")
    xfs = root.find(f"{_MAIN}cellXfs")
    assert fonts is not None
    assert fills is not None
    assert xfs is not None
    styles: list[Cell] = []
    for xf in xfs:
        font = fonts[int(xf.attrib.get("fontId", "0"))]
        colour = fills[int(xf.attrib.get("fillId", "0"))].find(
            f"{_MAIN}patternFill/{_MAIN}fgColor"
        )
        styles.append(
            Cell(
                None,
                number_format=formats[int(xf.attrib.get("numFmtId", "0"))],
                bold=font.find(f"{_MAIN}b") is not None,
                fill="" if colour is None else colour.attrib.get("rgb", ""),
                quote_prefix=xf.attrib.get("quotePrefix") in ("1", "true"),
                wrapped=(alignment := xf.find(f"{_MAIN}alignment")) is not None
                and alignment.attrib.get("wrapText") == "1",
            )
        )
    return styles


def _relations(archive: zipfile.ZipFile, name: str) -> dict[str, str]:
    if name not in archive.namelist():
        return {}
    return {
        relation.attrib["Id"]: relation.attrib["Target"]
        for relation in _parsed(archive, name).iter(f"{_PACKAGE_RELS}Relationship")
    }


def external_targets(written: bytes) -> list[str]:
    """What the file points to outside itself."""
    with zipfile.ZipFile(io.BytesIO(written)) as archive:
        return [
            relation.attrib["Target"]
            for name in archive.namelist()
            if name.endswith(".rels")
            for relation in _parsed(archive, name).iter(f"{_PACKAGE_RELS}Relationship")
            if relation.attrib.get("TargetMode") == "External"
        ]


def formulas(written: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(written)) as archive:
        return [
            formula.text or ""
            for name in archive.namelist()
            if name.startswith("xl/worksheets/sheet")
            for formula in _parsed(archive, name).iter(f"{_MAIN}f")
        ]


def read_xlsx(written: bytes) -> dict[str, Sheet]:
    """The sheets of ``written`` by their names, in their order. Every part of
    the file is parsed as XML, so that one that is not well formed fails."""
    with zipfile.ZipFile(io.BytesIO(written)) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith((".xml", ".rels", ".vml")):
                _parsed(archive, name)
        strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = [
                _text_of(item)
                for item in _parsed(archive, "xl/sharedStrings.xml").iter(f"{_MAIN}si")
            ]
        styles = _styles(archive)
        targets = _relations(archive, "xl/_rels/workbook.xml.rels")
        sheets: dict[str, Sheet] = {}
        for entry in _parsed(archive, "xl/workbook.xml").iter(f"{_MAIN}sheet"):
            part = targets[entry.attrib[f"{_DOC_RELS}id"]]
            sheets[entry.attrib["name"]] = _sheet(archive, part, strings, styles)
        return sheets


def _sheet(
    archive: zipfile.ZipFile, part: str, strings: list[str], styles: list[Cell]
) -> Sheet:
    root = _parsed(archive, f"xl/{part}")
    sheet = Sheet()
    for cell in root.iter(f"{_MAIN}c"):
        style = styles[int(cell.attrib.get("s", "0"))]
        held = cell.find(f"{_MAIN}v")
        value: str | float | None = None
        if held is not None:
            assert held.text is not None
            if cell.attrib.get("t") == "s":
                value = strings[int(held.text)]
            else:
                assert cell.attrib.get("t") is None, "a number or a shared string"
                value = float(held.text)
        sheet.cells[cell.attrib["r"]] = Cell(
            value,
            style.number_format,
            style.bold,
            style.fill,
            style.quote_prefix,
            style.wrapped,
        )
    for column in root.iter(f"{_MAIN}col"):
        for index in range(int(column.attrib["min"]), int(column.attrib["max"]) + 1):
            sheet.widths[index - 1] = float(column.attrib["width"])
    for row in root.iter(f"{_MAIN}row"):
        if "ht" in row.attrib:
            sheet.heights[int(row.attrib["r"])] = float(row.attrib["ht"])
    for pane in root.iter(f"{_MAIN}pane"):
        sheet.frozen = pane.attrib.get("topLeftCell", "")
    sheet.merged = {m.attrib["ref"] for m in root.iter(f"{_MAIN}mergeCell")}
    sheet.links = {
        link.attrib["ref"]: link.attrib["location"]
        for link in root.iter(f"{_MAIN}hyperlink")
    }
    name = part.rpartition("/")[2]
    for target in _relations(archive, f"xl/worksheets/_rels/{name}.rels").values():
        if "comments" in target:
            comments = _parsed(archive, f"xl/{target.removeprefix('../')}")
            for comment in comments.iter(f"{_MAIN}comment"):
                sheet.comments[comment.attrib["ref"]] = _text_of(comment)
    return sheet
