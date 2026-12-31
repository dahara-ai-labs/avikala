"""A document as a Word file, .docx (#386).

``to_docx`` gives real headings, lists and tables, merged cells and repeated
heading rows among them, pictures with their descriptions, and the lines for what
was not read or is in doubt. What it holds is ``document_export``'s, as of the
HTML file. Footnotes stand where the Markdown has them, after their page's text
with their markers: where on the page each was referred to is not known, so none
is made a footnote of Word's. Formulas are their LaTeX.

The file is written here, with the standard library, as few parts of Office Open
XML, so it needs no further package. Each run of text in a script that Word sets
with its own font, such as Devanagari, Bengali or Arabic, says so, with a font
that Windows has and the language of its script; a paragraph read from the right
says that.

The text of a document is untrusted: it is written only as the text of a run or
of a picture's description, escaped. The file holds no field, no macro and no
relation to anything outside it.
"""

import io
import re
import zipfile
import zlib
from collections.abc import Iterable, Mapping, Sequence
from html import escape
from itertools import groupby

from avikala.pipeline import document_export as content
from avikala.pipeline.export import ExportError
from avikala.pipeline.languages import language_of
from avikala.pipeline.scripts import LATIN, script_of
from avikala.pipeline.table_grid import Cell, Table
from avikala.result import Check, Element, Finding, Result

__all__ = ["refusal", "to_docx"]

refusal = content.refusal

MAX_TABLE_COLUMNS = 63
"""Word opens no table with more."""

TOO_WIDE = (
    f"This table has more than {MAX_TABLE_COLUMNS} columns, which a table of Word "
    "does not hold. Its text follows."
)

# The page: A4 with margins of 2 cm, in twentieths of a point.
_PAGE_WIDTH, _PAGE_HEIGHT, _MARGIN = 11906, 16838, 1134
_TEXT_WIDTH = _PAGE_WIDTH - 2 * _MARGIN
# Of a picture, in EMUs, of which a twentieth of a point has 635.
_MAX_PICTURE_WIDTH = _TEXT_WIDTH * 635
_MAX_PICTURE_HEIGHT = (_PAGE_HEIGHT - 2 * _MARGIN) * 635 * 9 // 10

# For each script that Word sets with its "complex script" font, a language of
# it and a font that has it. Word takes another where one is not there.
_INDIC = "Nirmala UI"
_COMPLEX = {
    "Arabic": ("ar-SA", "Arial"),
    "Hebrew": ("he-IL", "Arial"),
    "Syriac": ("syr-SY", "Segoe UI Historic"),
    "Thaana": ("dv-MV", "MV Boli"),
    "Devanagari": ("hi-IN", _INDIC),
    "Bengali": ("bn-IN", _INDIC),
    "Gurmukhi": ("pa-IN", _INDIC),
    "Gujarati": ("gu-IN", _INDIC),
    "Odia": ("or-IN", _INDIC),
    "Tamil": ("ta-IN", _INDIC),
    "Telugu": ("te-IN", _INDIC),
    "Kannada": ("kn-IN", _INDIC),
    "Malayalam": ("ml-IN", _INDIC),
    "Sinhala": ("si-LK", _INDIC),
    "Ol Chiki": ("sat-IN", _INDIC),
    "Meitei Mayek": ("mni-IN", _INDIC),
    "Thai": ("th-TH", "Leelawadee UI"),
    "Lao": ("lo-LA", "Leelawadee UI"),
    "Khmer": ("km-KH", "Leelawadee UI"),
    "Tibetan": ("bo-CN", "Microsoft Himalaya"),
    "Myanmar": ("my-MM", "Myanmar Text"),
}
_RIGHT_TO_LEFT = frozenset({"Arabic", "Hebrew", "Syriac", "Thaana"})

# From how many columns a table is set smaller, and with what style.
_WIDE, _WIDER = 8, 14
# Of a column, in characters, as its width is shared out.
_NARROWEST, _WIDEST = 3, 40

# On each table itself too: not every reader draws those of a table's style.
_BORDERS = (
    "<w:tblBorders>"
    + "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="999999"/>'
        for side in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    + "</w:tblBorders>"
)

_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
_DRAWING = "http://schemas.openxmlformats.org/drawingml/2006"
_PICTURE = f"{_DRAWING}/picture"

_DOCUMENT_START = (
    f'{_XML}<w:document xmlns:w="{_W}" xmlns:r="{_R}" '
    f'xmlns:wp="{_DRAWING}/wordprocessingDrawing" xmlns:a="{_DRAWING}/main" '
    f'xmlns:pic="{_PICTURE}"><w:body>'
)
_DOCUMENT_END = (
    f'<w:sectPr><w:pgSz w:w="{_PAGE_WIDTH}" w:h="{_PAGE_HEIGHT}"/>'
    f'<w:pgMar w:top="{_MARGIN}" w:right="{_MARGIN}" w:bottom="{_MARGIN}" '
    f'w:left="{_MARGIN}" w:header="567" w:footer="567" w:gutter="0"/>'
    "</w:sectPr></w:body></w:document>"
)


def to_docx(
    source: Result | Iterable[Element],
    *,
    findings: Iterable[Finding] | None = None,
    checks: Iterable[Check] | None = None,
    pictures: Mapping[str, bytes] | None = None,
    notes: Sequence[str] = (),
    after: Mapping[str, Sequence[str]] | None = None,
    title: str = "Document",
    language: str | None = None,
    max_bytes: int | None = None,
    page_breaks: bool = False,
    page_labels: bool = True,
) -> bytes:
    """The Word file of ``source``, a result or elements.

    The arguments are those of ``export_html.to_html``, and so are the errors.
    ``page_breaks`` starts each page of the document on a new page.
    """
    tag = content.language_tag(language)
    made = content.blocks(
        source,
        findings=findings,
        checks=checks,
        notes=notes,
        after=after,
        page_breaks=page_breaks,
        page_labels=page_labels,
    )
    package = _Package(content.MAX_BYTES if max_bytes is None else max_bytes)
    writer = _Writer(package, pictures, tag)
    package.text(_DOCUMENT_START)
    for block in made:
        writer.write(block)
    package.text(_DOCUMENT_END)
    return package.close(content.said(title), tag, writer.lists, writer.media)


class _Package:
    """The file as it is written, held to a number of bytes: the pictures go into
    it as they come, and the text of the document last."""

    def __init__(self, most: int) -> None:
        self._most = most
        self._held = io.BytesIO()
        self._zip = zipfile.ZipFile(self._held, "w")
        self._document = io.BytesIO()
        # To know how large the document will be, before it is in the zip.
        self._compressor = zlib.compressobj(wbits=-15)
        self._compressed = 0

    def text(self, xml: str) -> None:
        """The next piece of the document."""
        data = xml.encode("utf-8")
        self._document.write(data)
        self._compressed += len(self._compressor.compress(data))
        self._check(self._held.tell() + self._compressed)

    def picture(self, name: str, data: bytes) -> None:
        self._check(self._held.tell() + self._compressed + len(data))
        # Stored as it is: a PNG or JPEG is compressed already.
        self._add(f"word/media/{name}", data, zipfile.ZIP_STORED)

    def _add(self, name: str, data: bytes, method: int) -> None:
        # With no time of its own, so that the same gives the same.
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = method
        info.external_attr = 0o644 << 16
        self._zip.writestr(info, data)

    def _check(self, size: int) -> None:
        if size > self._most:
            raise ExportError(
                f"the file would be over {self._most:,} bytes, the most it may have"
            )

    def close(
        self,
        title: str,
        language: str | None,
        lists: Sequence[tuple[int, int]],
        media: Sequence[str],
    ) -> bytes:
        for name, content_ in (
            ("word/document.xml", self._document.getvalue()),
            ("word/styles.xml", _styles(language).encode()),
            ("word/numbering.xml", _numbering(lists).encode()),
            ("word/settings.xml", _SETTINGS.encode()),
            ("word/_rels/document.xml.rels", _relations(media).encode()),
            ("docProps/core.xml", _properties(title, language).encode("utf-8")),
            ("_rels/.rels", _ROOT_RELATIONS.encode()),
            ("[Content_Types].xml", _types(media).encode()),
        ):
            self._add(name, content_, zipfile.ZIP_DEFLATED)
        self._zip.close()
        made = self._held.getvalue()
        self._check(len(made))
        return made


class _Writer:
    """Blocks as the XML of a document's body."""

    def __init__(
        self,
        package: _Package,
        pictures: Mapping[str, bytes] | None,
        language: str | None,
    ) -> None:
        self._package = package
        self._pictures = pictures
        self.media: list[str] = []
        """The names of the pictures in ``word/media``."""
        self.lists: list[tuple[int, int]] = []
        """The level and first number of each numbered list, from list 2 on."""
        self._next: tuple[int, int] | None = None  # The level and number to come.
        # The language of each script that the document's language is written in.
        self._languages: dict[str, str] = {}
        if language is not None:
            try:
                named = language_of(language.partition("-")[0].lower())
            except ValueError:
                pass
            else:
                tag = language if "-" in language else f"{language}-IN"
                self._languages = {
                    script: tag for script in named.scripts if script != LATIN
                }

    def write(self, block: content.Block) -> None:
        out = self._package.text
        if not isinstance(block, content.ListItem):
            self._next = None
        match block:
            case content.Heading():
                out(self._paragraph(block.text, f"Heading{block.level}"))
            case content.Paragraph():
                out(self._paragraph(block.text, "Caption" if block.caption else ""))
            case content.Note():
                runs = self._runs(f"{block.marker} ") + self._runs(block.text)
                direction = content.is_right_to_left(block.text)
                out(_wrapped(runs, "Note", right_to_left=direction))
            case content.Line():
                style = {"top": "Top", "page": "PageLabel"}.get(block.kind, "Line")
                out(self._paragraph(block.text, style))
            case content.ListItem():
                out(self._list_item(block))
            case content.Code() | content.Plain():
                out(_wrapped(self._runs(block.text), "Code", right_to_left=False))
            case content.Formula():
                out(_wrapped(self._runs(block.text), "Formula", right_to_left=False))
            case content.Grid():
                self._table(block.table, block.head)
            case content.Picture():
                self._picture(block)
            case content.PageBreak():
                out('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    def _paragraph(self, text: str, style: str = "", numbering: str = "") -> str:
        return _wrapped(
            self._runs(text),
            style,
            right_to_left=content.is_right_to_left(text),
            numbering=numbering,
        )

    def _list_item(self, item: content.ListItem) -> str:
        number = 1  # The list of bullets.
        if item.number is None:
            self._next = None
        else:
            if self._next != (item.level, item.number):
                self.lists.append((item.level, item.number))
            self._next = (item.level, item.number + 1)
            number = len(self.lists) + 1
        numbering = f'<w:ilvl w:val="{item.level}"/><w:numId w:val="{number}"/>'
        return self._paragraph(item.text, "ListParagraph", numbering)

    def _runs(
        self, text: str, *, bold: bool = False, vertical: str = "", strike: bool = False
    ) -> str:
        """``text`` as runs, one for each stretch of one script. What is of no
        script, such as spaces and digits, goes with what is before it."""
        scripts = _scripts_of(text)
        made: list[str] = []
        for script, found in groupby(
            zip(scripts, text, strict=True), key=lambda pair: pair[0]
        ):
            piece = "".join(character for _, character in found)
            complex_script = _COMPLEX.get(script or "")
            properties = ""
            if complex_script:
                properties += f'<w:rFonts w:cs="{complex_script[1]}"/>'
            if bold:
                properties += "<w:b/><w:bCs/>"
            if strike:
                properties += "<w:strike/>"
            if vertical:
                properties += f'<w:vertAlign w:val="{vertical}"/>'
            if complex_script:
                if script in _RIGHT_TO_LEFT:
                    properties += "<w:rtl/>"
                tag = self._languages.get(script or "", complex_script[0])
                properties += f'<w:cs/><w:lang w:bidi="{tag}"/>'
            if properties:
                properties = f"<w:rPr>{properties}</w:rPr>"
            made.append(f"<w:r>{properties}{_text(piece)}</w:r>")
        return "".join(made)

    def _table(self, table: Table, head: int) -> None:
        columns = table.column_count
        if columns > MAX_TABLE_COLUMNS:
            self._too_wide(table)
            return
        out = self._package.text
        widths = _column_widths(table)
        style = "Cell"
        if columns >= _WIDE:
            style = "CellSmallest" if columns >= _WIDER else "CellSmall"
        if table.caption:
            out(self._paragraph(table.caption, "Caption"))
        out(
            '<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/>'
            f'<w:tblW w:w="5000" w:type="pct"/>{_BORDERS}</w:tblPr><w:tblGrid>'
            + "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
            + "</w:tblGrid>"
        )
        for number in range(table.row_count):
            repeated = "<w:tblHeader/>" if number < head else ""
            row = [f"<w:tr><w:trPr><w:cantSplit/>{repeated}</w:trPr>"]
            column = 0
            while column < columns:
                cell = table.at(number, column)
                if cell is None:
                    row.append(_cell("<w:p/>", widths[column], 1, ""))
                    column += 1
                    continue
                if (cell.row, cell.column) == (number, column):
                    merge = "restart" if cell.row_span > 1 else ""
                    header = cell.header or number < head
                    inner = self._cell_text(cell, style, header=header)
                else:  # Under a cell that runs down from above.
                    merge, inner = "continue", "<w:p/>"
                width = sum(widths[column : column + cell.column_span])
                row.append(_cell(inner, width, cell.column_span, merge))
                column = cell.column + cell.column_span
            row.append("</w:tr>")
            out("".join(row))
        # Or two tables one after another would be one.
        out("</w:tbl><w:p/>")

    def _cell_text(self, cell: Cell, style: str, *, header: bool) -> str:
        if not cell.parts:
            runs = self._runs(cell.text, bold=header)
        else:
            vertical = {"raised": "superscript", "lowered": "subscript"}
            runs = "".join(
                self._runs(
                    part.text,
                    bold=header,
                    vertical=vertical.get(part.position or "", ""),
                    strike=part.struck,
                )
                for part in cell.parts
            )
        return _wrapped(runs, style, right_to_left=content.is_right_to_left(cell.text))

    def _too_wide(self, table: Table) -> None:
        rows = [
            "\t".join(cell.text for cell in table.cells if cell.row == number)
            for number in range(table.row_count)
        ]
        text = "\n".join(filter(None, [table.caption, *rows]))
        self._package.text(self._paragraph(TOO_WIDE, "Line"))
        self._package.text(_wrapped(self._runs(text), "Code", right_to_left=False))

    def _picture(self, block: content.Picture) -> None:
        data = None if self._pictures is None else self._pictures.get(block.element_id)
        if data is None:
            return
        kind, pixels_wide, pixels_high = content.picture_size(data)
        number = len(self.media) + 1
        name = f"image{number}.{kind}"
        self._package.picture(name, data)
        self.media.append(name)
        width = max(1, round(_MAX_PICTURE_WIDTH * min(block.width, 1.0)))
        height = max(1, round(width * pixels_high / pixels_wide))
        if height > _MAX_PICTURE_HEIGHT:
            width = max(1, round(width * _MAX_PICTURE_HEIGHT / height))
            height = _MAX_PICTURE_HEIGHT
        named = f'id="{number}" name="Picture {number}"'
        self._package.text(
            '<w:p><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{width}" cy="{height}"/>'
            f'<wp:docPr {named} descr="{_escaped(block.description)}"/>'
            f'<a:graphic><a:graphicData uri="{_PICTURE}"><pic:pic>'
            f"<pic:nvPicPr><pic:cNvPr {named}/><pic:cNvPicPr/></pic:nvPicPr>"
            f'<pic:blipFill><a:blip r:embed="rIdPicture{number}"/>'
            "<a:stretch><a:fillRect/></a:stretch></pic:blipFill>"
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            f'<a:ext cx="{width}" cy="{height}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
        )


def _column_widths(table: Table) -> list[int]:
    """The width of the text shared out among the columns by the longest line
    of each, so that a column of long figures is not as narrow as one of marks."""
    longest = [_NARROWEST] * table.column_count
    for cell in table.cells:
        if cell.column_span == 1:
            length = max(map(len, cell.text.split("\n")))
            longest[cell.column] = max(longest[cell.column], min(length, _WIDEST))
    return [_TEXT_WIDTH * length // sum(longest) for length in longest]


def _scripts_of(text: str) -> list[str | None]:
    """The script of each character of ``text``: one of no script takes that of
    what is before it, and at the start that of what comes first."""
    if text.isascii():
        return [None] * len(text)
    found = [script_of(character) for character in text]
    before = next((script for script in found if script is not None), None)
    for at, script in enumerate(found):
        if script is None:
            found[at] = before
        else:
            before = script
    return found


def _wrapped(runs: str, style: str, *, right_to_left: bool, numbering: str = "") -> str:
    """A paragraph of ``runs``."""
    properties = f'<w:pStyle w:val="{style}"/>' if style else ""
    if numbering:
        properties += f"<w:numPr>{numbering}</w:numPr>"
    if right_to_left:
        properties += "<w:bidi/>"
    if properties:
        properties = f"<w:pPr>{properties}</w:pPr>"
    return f"<w:p>{properties}{runs}</w:p>"


def _cell(inner: str, width: int, span: int, merge: str) -> str:
    properties = f'<w:tcW w:w="{width}" w:type="dxa"/>'
    if span > 1:
        properties += f'<w:gridSpan w:val="{span}"/>'
    if merge == "restart":
        properties += '<w:vMerge w:val="restart"/>'
    elif merge:
        properties += "<w:vMerge/>"
    return f"<w:tc><w:tcPr>{properties}</w:tcPr>{inner}</w:tc>"


# What XML 1.0 cannot hold. The text comes without it, as `said` leaves none.
_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def _escaped(text: str) -> str:
    return escape(_NOT_XML.sub("\ufffd", text))


def _text(text: str) -> str:
    """The content of a run: its text, with its tabs and line breaks."""
    made: list[str] = []
    for piece in re.split("([\t\n])", text):
        if piece == "\t":
            made.append("<w:tab/>")
        elif piece == "\n":
            made.append("<w:br/>")
        elif piece:
            made.append(f'<w:t xml:space="preserve">{_escaped(piece)}</w:t>')
    return "".join(made)


def _style(name: str, label: str, *, paragraph: str = "", run: str = "") -> str:
    return (
        f'<w:style w:type="paragraph" w:styleId="{name}"><w:name w:val="{label}"/>'
        '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
        f"<w:pPr>{paragraph}</w:pPr><w:rPr>{run}</w:rPr></w:style>"
    )


def _size(points: float) -> str:
    half = round(points * 2)
    return f'<w:sz w:val="{half}"/><w:szCs w:val="{half}"/>'


_QUIET = '<w:color w:val="5F5F66"/>'
_MONOSPACED = '<w:rFonts w:ascii="Courier New" w:hAnsi="Courier New"/>'


def _styles(language: str | None) -> str:
    lang = "" if language is None else f'<w:lang w:val="{language}"/>'
    headings = "".join(
        _style(
            f"Heading{level}",
            f"heading {level}",
            paragraph=(
                '<w:keepNext/><w:spacing w:before="240" w:after="120"/>'
                f'<w:outlineLvl w:val="{level - 1}"/>'
            ),
            run=f"<w:b/><w:bCs/>{_size(size)}",
        )
        for level, size in enumerate((18, 14, 12, 11, 11, 11), start=1)
    )
    page_label = (
        '<w:keepNext/><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" '
        'w:color="BBBBBB"/></w:pBdr><w:spacing w:before="240"/>'
    )
    cell = '<w:spacing w:after="0" w:line="240" w:lineRule="auto"/>'
    return (
        f'{_XML}<w:styles xmlns:w="{_W}"><w:docDefaults><w:rPrDefault><w:rPr>'
        '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="SimSun" '
        f'w:cs="{_INDIC}"/>{_size(11)}{lang}</w:rPr></w:rPrDefault>'
        '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="264" '
        'w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:qFormat/></w:style>'
        + headings
        + _style("Caption", "caption", run=f"<w:i/><w:iCs/>{_QUIET}{_size(10)}")
        + _style(
            "ListParagraph", "List Paragraph", paragraph='<w:spacing w:after="60"/>'
        )
        + _style("Note", "footnote text", run=_size(9))
        + _style("Line", "Avikala line", run=f"{_QUIET}{_size(9)}")
        + _style(
            "Top",
            "Avikala note",
            paragraph='<w:spacing w:after="40"/>',
            run=f"{_QUIET}{_size(9)}",
        )
        + _style(
            "PageLabel",
            "Avikala page",
            paragraph=page_label,
            run=f"{_QUIET}{_size(9)}",
        )
        + _style("Code", "Code", run=f"{_MONOSPACED}{_size(9.5)}")
        + _style("Formula", "Formula", run=f"{_MONOSPACED}{_size(10)}")
        + _style("Cell", "Table text", paragraph=cell, run=_size(10))
        + _style("CellSmall", "Table text small", paragraph=cell, run=_size(8))
        + _style("CellSmallest", "Table text smallest", paragraph=cell, run=_size(6.5))
        + '<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/>'
        f"<w:tblPr>{_BORDERS}"
        '<w:tblCellMar><w:left w:w="80" w:type="dxa"/>'
        '<w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
        "</w:styles>"
    )


def _numbering(lists: Sequence[tuple[int, int]]) -> str:
    """The list of bullets, 1, and a numbered list for each of ``lists``."""

    def levels(kind: str, text: str) -> str:
        return "".join(
            f'<w:lvl w:ilvl="{level}"><w:start w:val="1"/>'
            f'<w:numFmt w:val="{kind}"/>'
            f'<w:lvlText w:val="{text.replace("#", str(level + 1))}"/>'
            '<w:lvlJc w:val="left"/>'
            f'<w:pPr><w:ind w:left="{720 * (level + 1)}" w:hanging="360"/></w:pPr>'
            "</w:lvl>"
            for level in range(4)
        )

    numbered = "".join(
        f'<w:num w:numId="{number}"><w:abstractNumId w:val="1"/>'
        f'<w:lvlOverride w:ilvl="{level}"><w:startOverride w:val="{start}"/>'
        "</w:lvlOverride></w:num>"
        for number, (level, start) in enumerate(lists, start=2)
    )
    return (
        f'{_XML}<w:numbering xmlns:w="{_W}">'
        f'<w:abstractNum w:abstractNumId="0">{levels("bullet", "•")}</w:abstractNum>'
        f'<w:abstractNum w:abstractNumId="1">{levels("decimal", "%#.")}'
        "</w:abstractNum>"
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        f"{numbered}</w:numbering>"
    )


_SETTINGS = (
    f'{_XML}<w:settings xmlns:w="{_W}"><w:defaultTabStop w:val="720"/>'
    '<w:characterSpacingControl w:val="doNotCompress"/>'
    '<w:compat><w:compatSetting w:name="compatibilityMode" '
    'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>'
    "</w:settings>"
)

_ROOT_RELATIONS = (
    f'{_XML}<Relationships xmlns="{_PACKAGE}/relationships">'
    f'<Relationship Id="rId1" Type="{_R}/officeDocument" Target="word/document.xml"/>'
    f'<Relationship Id="rId2" Type="{_PACKAGE}/relationships/metadata/core-properties"'
    ' Target="docProps/core.xml"/></Relationships>'
)


def _relations(media: Sequence[str]) -> str:
    parts = "".join(
        f'<Relationship Id="rId{number}" Type="{_R}/{kind}" Target="{kind}.xml"/>'
        for number, kind in enumerate(("styles", "numbering", "settings"), start=1)
    )
    pictures = "".join(
        f'<Relationship Id="rIdPicture{number}" Type="{_R}/image" '
        f'Target="media/{name}"/>'
        for number, name in enumerate(media, start=1)
    )
    return (
        f'{_XML}<Relationships xmlns="{_PACKAGE}/relationships">{parts}{pictures}'
        "</Relationships>"
    )


def _types(media: Sequence[str]) -> str:
    word = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    defaults = "".join(
        f'<Default Extension="{kind}" ContentType="image/{kind}"/>'
        for kind in sorted({name.rpartition(".")[2] for name in media})
    )
    parts = "".join(
        f'<Override PartName="/word/{name}.xml" ContentType="{word}.{kind}+xml"/>'
        for name, kind in (
            ("document", "document.main"),
            ("styles", "styles"),
            ("numbering", "numbering"),
            ("settings", "settings"),
        )
    )
    return (
        f'{_XML}<Types xmlns="{_PACKAGE}/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f"{defaults}{parts}"
        '<Override PartName="/docProps/core.xml" ContentType="application/'
        'vnd.openxmlformats-package.core-properties+xml"/></Types>'
    )


def _properties(title: str, language: str | None) -> str:
    spoken = "" if language is None else f"<dc:language>{language}</dc:language>"
    return (
        f'{_XML}<cp:coreProperties xmlns:cp="{_PACKAGE}/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{_escaped(title)}</dc:title>{spoken}</cp:coreProperties>"
    )
