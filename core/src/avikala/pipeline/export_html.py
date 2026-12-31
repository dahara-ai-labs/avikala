"""A document as one HTML file that needs no connection (#386).

``to_html`` gives headings, lists, tables with their merged cells, header cells
and captions, pictures inside the file, and the lines for what was not read or
is in doubt, with a style for a light and a dark screen and one for print. What
it holds is ``document_export``'s, as of the Word file.

The text of a document is untrusted, and every text is escaped. The file has no
script and no link, and its content security policy lets it load nothing.
Formulas are shown as their LaTeX.
"""

import base64
import io
import re
from collections.abc import Iterable, Mapping, Sequence
from html import escape

from avikala.pipeline import document_export as content
from avikala.pipeline.document_formulas import (
    Latex,
    Math,
    Simple,
    inline,
    mathml,
    parse,
)
from avikala.pipeline.export import ExportError
from avikala.pipeline.table_grid import Cell
from avikala.result import Check, Element, Finding, Result

__all__ = ["refusal", "to_html"]

refusal = content.refusal

_STYLE = """
:root { color-scheme: light dark; --ink: #1b1b1f; --quiet: #63636b;
  --paper: #fff; --rule: #d4d4da; --shade: #f4f4f6; --edge: rgba(0,0,0,.2); }
@media (prefers-color-scheme: dark) { :root { --ink: #e7e6e3; --quiet: #a09e99;
  --paper: #161618; --rule: #3d3d42; --shade: #222226;
  --edge: rgba(255,255,255,.22); } }
body { margin: 0; background: var(--paper); color: var(--ink);
  font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 54rem; margin: 0 auto; padding: 2rem 1.25rem; }
h1, h2, h3, h4, h5, h6 { line-height: 1.3; margin: 1.6em 0 .6em; }
p, ul, ol { margin: 0 0 .9em; }
/* Or Safari sets an item that is read from the right at the left. */
li { text-align: start; }
/* On both sides: the bullet of an item read from the right stands at its right. */
ul, ol { padding: 0 2.5em; }
li.l1 { margin-inline-start: 1.5em; }
li.l2 { margin-inline-start: 3em; }
li.l3 { margin-inline-start: 4.5em; }
pre { background: var(--shade); padding: .7em .9em; border-radius: 4px;
  white-space: pre-wrap; overflow-wrap: break-word; tab-size: 4; }
/* A table scrolls in a frame of its own. A shade at an edge of it says that there
   is more there: the covers that move with the table hide the shade at its ends. */
.scroll { overflow-x: auto; margin: 0 0 1.2em; background:
    linear-gradient(to right, var(--paper) 40%, transparent) left / 2.5em 100%
      no-repeat local,
    linear-gradient(to left, var(--paper) 40%, transparent) right / 2.5em 100%
      no-repeat local,
    radial-gradient(farthest-side at 0 50%, var(--edge), transparent) left /
      1em 100% no-repeat scroll,
    radial-gradient(farthest-side at 100% 50%, var(--edge), transparent) right /
      1em 100% no-repeat scroll; }
table { border-collapse: collapse; }
table.wide { font-size: .8em; }
table.wider { font-size: .65em; }
th, td { border: 1px solid var(--rule); padding: .25em .5em; text-align: start;
  vertical-align: top; }
th { background: var(--shade); }
th.figure, td.figure { text-align: right; }
table[dir="rtl"] th, table[dir="rtl"] td { text-align: right; }
@media screen {
  /* No word or figure is broken: the table is wider instead, and scrolls. */
  .figure, .short { white-space: nowrap; }
  .words { min-width: 11ch; }
  .long { min-width: 22ch; }
}
.nobreak { white-space: nowrap; }
math { font-size: 1.05em; }
.formula { overflow-x: auto; margin: 0 0 .9em; }
caption { caption-side: top; text-align: start; font-weight: 600;
  padding-bottom: .4em; }
p.caption { color: var(--quiet); }
p.note { font-size: .9em; }
p.line, p.page, span.mark { color: var(--quiet); font-size: .85em; }
p.page { margin-top: 1.8em; border-bottom: 1px solid var(--rule); }
.top { border-inline-start: 3px solid var(--rule); padding-inline-start: .9em;
  margin-bottom: 1.8em; color: var(--quiet); font-size: .9em; }
.top p { margin: 0 0 .25em; }
figure { margin: 1em 0 .4em; }
img { display: block; max-width: 100%; height: auto; }
hr.page-break { border: 0; border-top: 1px dashed var(--rule); margin: 2em 0; }
@media print {
  :root { --ink: #000; --quiet: #44444a; --paper: #fff; --rule: #999;
    --shade: #f1f1f1; --edge: transparent; }
  body { font-size: 10.5pt; }
  main { max-width: none; padding: 0; }
  .scroll { overflow: visible; }
  thead { display: table-header-group; }
  tr, figure, img { break-inside: avoid; }
  img { max-height: 90vh; object-fit: contain; object-position: left; }
  h1, h2, h3, h4, h5, h6, caption, p.page { break-after: avoid; }
  th, td { padding: .15em .3em; }
  hr.page-break { break-before: page; border: 0; margin: 0; }
}
"""

# Nothing but the style in the file and the pictures in it.
_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"

# The least a picture is drawn at where the screen has room, in CSS pixels.
_LEAST_PICTURE = 240

# From how many columns a table is set smaller.
_WIDE, _WIDER = 8, 14


def to_html(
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
    """The HTML file of ``source``, a result or elements, in UTF-8.

    ``findings`` and ``checks`` are a result's own where none are given, and
    say of which parts the file says that they are in doubt. ``pictures`` holds
    a PNG or JPEG by the ID of its element, and is asked for each figure once, as
    it is written. ``notes`` are what the caller says at the top, and ``after``
    what it says under an element, by its ID, or under the line about the whole
    document, by ``""``; both are plain text. ``language`` is a tag such as
    ``hi``. ``page_breaks`` starts each page of the document on a new printed
    page, and ``page_labels`` names each where it begins.

    Raises ``ExportError`` for more than a file takes, or once the file is past
    ``max_bytes``, and ``ValueError`` for a picture or a language that cannot be
    taken.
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
        sets_maths=True,
    )
    out = _Output(content.MAX_BYTES if max_bytes is None else max_bytes)
    out.write(
        "<!DOCTYPE html>\n"
        + ("<html>" if tag is None else f'<html lang="{tag}">')
        + '\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{_POLICY}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(content.said(title))}</title>\n"
        f"<style>{_STYLE}</style>\n</head>\n<body>\n<main>\n"
    )
    open_list = ""  # "ul" or "ol", while one is being written.
    pictured = False  # Whether the picture of the line to come is in the file.
    top = False  # Whether the box of the lines at the top is open.
    for block in made:
        kind_of_list = _list_of(block) if isinstance(block, content.ListItem) else ""
        if open_list and kind_of_list != open_list:
            out.write(f"</{open_list}>\n")
            open_list = ""
        is_top = isinstance(block, content.Line) and block.kind == "top"
        if is_top != top:
            out.write('<div class="top">\n' if is_top else "</div>\n")
            top = is_top
        match block:
            case content.ListItem():
                if not open_list:
                    open_list = kind_of_list
                    out.write(f"<{open_list}>\n")
                out.write(_item(block))
            case content.Picture():
                pictured = _write_picture(out, block, pictures)
            case content.PictureLine():
                line = block.above if pictured else block.here
                out.write(f'<p class="line">{escape(line)}</p>\n')
            case content.Grid():
                _write_table(out, block)
            case content.Heading():
                level = block.level
                out.write(f'<h{level} dir="auto">{_words(block.text)}</h{level}>\n')
            case content.Paragraph():
                named = ' class="caption"' if block.caption else ""
                out.write(f'<p{named} dir="auto">{_words(block.text)}</p>\n')
            case content.Note():
                # Of the note's words: its marker is English.
                direction = "rtl" if content.is_right_to_left(block.text) else "ltr"
                out.write(
                    f'<p class="note" dir="{direction}"><span class="mark">'
                    f"{escape(block.marker)}</span> {_words(block.text)}</p>\n"
                )
            case content.Line():
                named = "page" if block.kind == "page" else "line"
                out.write(f'<p class="{named}" dir="auto">{_text(block.text)}</p>\n')
            case content.Code():
                out.write(_preformatted(block.text, ""))
            case content.Formula():
                node = parse(block.text)
                if node is None:
                    out.write(_preformatted(block.text, ' class="latex"'))
                else:
                    shown = mathml(node, block=True)
                    out.write(f'<div class="formula">{shown}</div>\n')
            case content.Plain():
                out.write(_preformatted(block.text, ' class="plain"'))
            case content.PageBreak():
                out.write('<hr class="page-break">\n')
    if open_list:
        out.write(f"</{open_list}>\n")
    if top:
        out.write("</div>\n")
    out.write("</main>\n</body>\n</html>\n")
    return out.value()


class _Output:
    """The file as it is written, held to a number of bytes."""

    def __init__(self, most: int) -> None:
        self._made = io.BytesIO()
        self._most = most

    def write(self, text: str) -> None:
        data = text.encode("utf-8")
        self.fits(len(data))
        self._made.write(data)

    def fits(self, more: int) -> None:
        """Raise ``ExportError`` unless ``more`` bytes can be written."""
        if self._made.tell() + more > self._most:
            raise ExportError(
                f"the file would be over {self._most:,} bytes, the most it may have"
            )

    def value(self) -> bytes:
        return self._made.getvalue()


def _text(text: str) -> str:
    return escape(text).replace("\n", "<br>")


def _words(text: str, *, held: bool = False) -> str:
    """``text`` of the document as HTML, its formulas set. ``held`` keeps a
    code such as ``A-101`` from being broken at its hyphen."""
    made: list[str] = []
    for segment in inline(text):
        match segment:
            case Simple(pieces):
                set_ = "".join(
                    _text(piece)
                    if position is None
                    else _positioned(_text(piece), position)
                    for piece, position in pieces
                )
                made.append(f'<span class="nobreak" dir="ltr">{set_}</span>')
            case Math(node):
                made.append(mathml(node, block=False))
            case Latex(latex):
                made.append(f'<code class="latex" dir="ltr">{escape(latex)}</code>')
            case _:
                made.append(_held(segment.text) if held else _text(segment.text))
    return "".join(made)


# A short stretch with no space that a browser would break after its hyphen or
# stroke, such as ``A-101`` or ``09-00-41``.
_BREAKABLE = re.compile(r"(?<!\S)(?=\S{0,30}(?!\S))(?=\S*[-/\u2013])\S+")


def _held(text: str) -> str:
    made: list[str] = []
    done = 0
    for found in _BREAKABLE.finditer(text):
        made.append(_text(text[done : found.start()]))
        made.append(f'<span class="nobreak">{escape(found[0])}</span>')
        done = found.end()
    made.append(_text(text[done:]))
    return "".join(made)


def _positioned(text: str, position: str) -> str:
    mark = "sup" if position == "raised" else "sub"
    return f"<{mark}>{text}</{mark}>"


def _preformatted(text: str, named: str) -> str:
    return f'<pre{named} dir="ltr"><code>{escape(text)}</code></pre>\n'


def _list_of(item: content.ListItem) -> str:
    return "ul" if item.number is None else "ol"


def _item(item: content.ListItem) -> str:
    level = f' class="l{item.level}"' if item.level else ""
    value = "" if item.number is None else f' value="{item.number}"'
    return f'<li{level}{value} dir="auto">{_text(item.text)}</li>\n'


def _write_picture(
    out: _Output, block: content.Picture, pictures: Mapping[str, bytes] | None
) -> bool:
    data = None if pictures is None else pictures.get(block.element_id)
    if data is None:
        return False
    out.fits(len(data) * 4 // 3)  # Before it is encoded.
    kind, pixels, _ = content.picture_size(data)
    share = max(1, round(block.width * 100))
    # On a narrow screen it is not left tiny, nor drawn far past its own size.
    least = f"min({_LEAST_PICTURE}px,100%,{pixels * 3 // 2}px)"
    out.write(
        f'<figure><img alt="{escape(block.description)}" '
        f'style="width:{share}%;min-width:{least}" '
        f'src="data:image/{kind};base64,'
    )
    out.write(base64.b64encode(data).decode("ascii"))
    out.write('"></figure>\n')
    return True


def _write_table(out: _Output, block: content.Grid) -> None:
    table, head = block.table, block.head
    columns = table.column_count
    named = ""
    if columns >= _WIDE:
        named = ' class="wider"' if columns >= _WIDER else ' class="wide"'
    direction = ' dir="rtl"' if block.right_to_left else ""
    out.write(f'<div class="scroll"{direction}><table{named}{direction}>\n')
    if table.caption:
        out.write(f'<caption dir="auto">{_words(table.caption)}</caption>\n')
    for number in range(table.row_count):
        if number == 0 and head:
            out.write("<thead>\n")
        if number == head:
            out.write("<tbody>\n")
        row = ["<tr>"]
        column = 0
        while column < columns:
            cell = table.at(number, column)
            if cell is None:
                row.append("<td></td>")
                column += 1
                continue
            if (cell.row, cell.column) == (number, column):
                header = cell.header or number < head
                figure = (cell.row, cell.column) in block.figures
                row.append(_cell(cell, header=header, figure=figure))
            column = cell.column + cell.column_span
        row.append("</tr>\n")
        out.write("".join(row))
        if number + 1 == head:
            out.write("</thead>\n")
    if head < table.row_count:
        out.write("</tbody>\n")
    out.write("</table></div>\n")


# Of a cell's text, in characters: up to the first it stays on one line, and past
# the second its column is wider than others.
_SHORT, _LONG = 16, 60


def _cell(cell: Cell, *, header: bool, figure: bool) -> str:
    tag = "th" if header else "td"
    spans = f' rowspan="{cell.row_span}"' if cell.row_span > 1 else ""
    if cell.column_span > 1:
        spans += f' colspan="{cell.column_span}"'
    look = ["figure"] if figure else []
    if len(cell.text) > _LONG:
        look.append("long")
    elif len(cell.text) > _SHORT:
        look.append("words")
    elif cell.text and not figure:
        look.append("short")
    named = f' class="{" ".join(look)}"' if look else ""
    if not cell.parts:
        inner = _words(cell.text, held=len(cell.text) > _SHORT)
    else:
        pieces: list[str] = []
        for part in cell.parts:
            piece = _text(part.text)
            if part.position is not None:
                piece = _positioned(piece, part.position)
            pieces.append(f"<s>{piece}</s>" if part.struck else piece)
        inner = "".join(pieces)
    # A cell of figures and signs alone is read from the left, whatever its
    # table is.
    direction = "auto" if content.has_direction(cell.text) else "ltr"
    return f'<{tag}{spans}{named} dir="{direction}">{inner}</{tag}>'
