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
        if tag in ("head", "style", "title"):
            self._hidden += 1
        if tag not in _WITHIN:
            self.pieces.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("head", "style", "title"):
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
    """``found`` without what is said of a part that failed, which a Markdown
    file says in a comment only."""
    text = f" {' '.join(found)} "
    for what in ("A part of", "A table on"):
        for page in range(1, 10):
            said = " ".join(words(f"{what} page {page} was not read."))
            text = text.replace(f" {said} ", " ")
    return text.split()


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
