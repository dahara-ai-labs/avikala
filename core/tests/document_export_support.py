"""Results with made elements, and the words of each way a document is written."""

import io
import json
import re
import zipfile
from collections.abc import Iterable
from html.parser import HTMLParser
from xml.etree import ElementTree

from markdown_it import MarkdownIt
from PIL import Image

from avikala.pipeline.document_formulas import (
    Latex,
    Math,
    Simple,
    inline,
    parse,
    simple,
)
from avikala.result import Result

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
BOX = (0.1, 0.2, 0.6, 0.4)


def element(
    text: str | None,
    kind: str = "paragraph",
    *,
    element_id: str = "p1-1",
    page: int = 1,
    text_format: str | None = None,
    label: str | None = None,
) -> dict[str, object]:
    """An element; one with no ``text`` has failed."""
    if text_format is None and text is not None:
        text_format = {"table": "html", "formula": "latex"}.get(kind)
    made: dict[str, object] = {
        "id": element_id,
        "type": kind,
        "page": page,
        "bounding_box": list(BOX),
        "status": "failed" if text is None else "succeeded",
    }
    if text is None:
        made["error"] = {"message": "not read"}
    else:
        made["text"] = text
    if text_format is not None:
        made["text_format"] = text_format
    if label is not None:
        made["layout_label"] = label
    return made


def result_of(
    *elements: dict[str, object],
    pages: int = 1,
    findings: Iterable[dict[str, object]] = (),
    checks: Iterable[dict[str, object]] = (),
) -> Result:
    """A result of those elements, read in the order given."""
    for order, one in enumerate(elements):
        one["reading_order"] = order
    return Result.model_validate_json(
        json.dumps(
            {
                "schema_version": "1.1.0",
                "pages": [
                    {"number": n, "width": 595.0, "height": 842.0, "unit": "point"}
                    for n in range(1, pages + 1)
                ],
                "markdown": "",
                "elements": list(elements),
                "findings": list(findings),
                "checks": list(checks),
            }
        )
    )


def png(width: int = 40, height: int = 20, colour: str = "red") -> bytes:
    made = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(made, format="PNG")
    return made.getvalue()


# Tags whose text is not counted: a formula set in MathML is compared by
# nothing but the tests of formulas.
_UNSEEN = ("head", "style", "title", "math")

# Tags that stand within a word.
_WITHIN = frozenset({"sup", "sub", "s", "span", "strong", "em", "code"})


class _Text(HTMLParser):
    """The text that a person sees of HTML: not what is in the head, and not
    comments or attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pieces: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _UNSEEN:
            self._hidden += 1
        if tag not in _WITHIN:
            self.pieces.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _UNSEEN:
            self._hidden -= 1
        if tag not in _WITHIN:
            self.pieces.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.pieces.append(data)


def visible(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    return "".join(parser.pieces)


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text)


def markdown_words(markdown: str) -> list[str]:
    """The words of ``markdown`` as a renderer shows them."""
    renderer = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    return words(visible(renderer.render(markdown)))


def without_what_is_said(found: list[str]) -> list[str]:
    """``found`` without what a file says and a Markdown file does not: of a
    part that failed, which it says in a comment only, and of formulas."""
    text = f" {' '.join(found)} "
    lines = [
        f"{what} page {page} was not read."
        for what in ("This part of", "This table on")
        for page in range(1, 10)
    ]
    for line in (
        *lines,
        "Formulas set in a fixed-width face are LaTeX, as they were read.",
    ):
        text = text.replace(f" {' '.join(words(line))} ", " ")
    return text.split()


_FIGURE_LINE = re.compile(
    r"^\[(Figure|Chart|Seal) p\d+-\d+ on page (\d+): ([^\]]+)\]$", re.M
)
_OTHER_LINE = re.compile(r"^\[(Print|Table) p\d+-\d+ on page (\d+): ([^\]]+)\]$", re.M)
_MARKER = re.compile(r"^\[(Footnote|Side text) p\d+-\d+ on page (\d+)([^\]]*)\]", re.M)

_OF_A_FIGURE = {
    "content not read": "was not read.",
    "content not read, the text that follows is its lettering": (
        "was not read. The text that follows is its lettering."
    ),
    "content not read, reading it failed": "could not be read.",
    "content not read, in the header or footer": "was not read.",
    "content not read, in the header or footer, its lettering is in the result, "
    "not here": "was not read. Its lettering is in the result, not here.",
    "content not read, in the header or footer, reading it failed": (
        "could not be read."
    ),
}


def as_files_say(markdown: str, *, sets_maths: bool = True) -> str:
    """``markdown`` with its lines and formulas as an HTML file has them, or
    without ``sets_maths`` a Word file, with no picture: a line names a page and
    no ID."""

    def figure(found: re.Match[str]) -> str:
        kind = {"Figure": "picture"}.get(found[1], found[1].lower())
        page, state = found[2], found[3]
        if state == "end of its lettering":
            return f"End of the {kind}'s lettering."
        where = "in the header or footer of" if "header" in state else "on"
        return f"A {kind} {where} page {page} {_OF_A_FIGURE[state]}"

    def other(found: re.Match[str]) -> str:
        page, state = found[2], found[3]
        if state == "may have lost a column":
            return f"The table above, on page {page}, may have lost a column."
        if state.startswith("in another script"):
            what = "table" if found[1] == "Table" else "text"
            return (
                f"The {what} above, on page {page}, is in another script and may be "
                "misread."
            )
        if state == "may be read wrongly":
            return "The reader was not sure of this part. Compare it with the page."
        if state == "not read, in several places":
            return f"Print in several places on page {page} was not read."
        return f"Print here on page {page} was not read."

    markdown = markdown.replace(
        "[Text of the whole document: much of it may be read wrongly]",
        "The reader was not sure of much of this document. Compare it with the pages.",
    )
    markdown = re.sub(
        r"^\[Page (\d+): much of its text may be read wrongly\]$",
        r"The reader was not sure of much of the text on page \1. Compare it with "
        "the page.",
        markdown,
        flags=re.M,
    )
    markdown = re.sub(
        r"^\[Page (\d+): several of its parts may be read wrongly\]$",
        r"The reader was not sure of several parts of page \1. Compare it with "
        "the page.",
        markdown,
        flags=re.M,
    )
    markdown = _FIGURE_LINE.sub(figure, markdown)
    markdown = _OTHER_LINE.sub(other, markdown)
    markdown = _MARKER.sub(lambda f: f"[{f[1]}, page {f[2]}{f[3]}]", markdown)

    def displayed(found: re.Match[str]) -> str:
        node = parse(found[1].strip())
        if node is None:
            return found[1]
        if sets_maths:
            return ""  # MathML, which is not counted.
        pieces = simple(node)
        written = found[1] if pieces is None else "".join(text for text, _ in pieces)
        # Now outside its dollars, where a bracket could open a link.
        return written if pieces is None else written.replace("[", "&#91;")

    markdown = re.sub(r"\$\$(.+?)\$\$", displayed, markdown, flags=re.S)
    made: list[str] = []
    for segment in inline(markdown):
        match segment:
            case Simple(pieces):
                made.append("".join(piece for piece, _ in pieces))
            case Latex(latex):
                made.append(latex)
            case Math(_, latex):
                made.append("" if sets_maths else latex)
            case _:
                made.append(getattr(segment, "text", ""))
    return "".join(made)


def parts(document: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(document)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def body(document: bytes) -> ElementTree.Element:
    xml = parts(document)["word/document.xml"]
    found = ElementTree.fromstring(xml).find(f"{W}body")  # noqa: S314 - ours
    assert found is not None
    return found


def paragraphs(document: bytes) -> list[tuple[str, str]]:
    """The style and the text of each paragraph of a Word document, those of
    tables among them."""
    made: list[tuple[str, str]] = []
    for paragraph in body(document).iter(f"{W}p"):
        style = paragraph.find(f"{W}pPr/{W}pStyle")
        text = "".join(
            (node.text or "") if node.tag == f"{W}t" else " "
            for run in paragraph.iter(f"{W}r")
            for node in run
            if node.tag in (f"{W}t", f"{W}tab")
            or (node.tag == f"{W}br" and not node.attrib)
        )
        made.append(("" if style is None else style.attrib[f"{W}val"], text))
    return made


def docx_words(document: bytes) -> list[str]:
    return words("\n".join(text for _, text in paragraphs(document)))
