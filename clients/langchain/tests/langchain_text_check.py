"""The check of the pieces' text against a job's own result, as a server gives
it, for the tests against servers: the loader's, and the gateway's on kind. It
uses none of the loader's code, so that a loader that wrote another text, none,
or one twice does not pass.

It compares letters, their marks and digits. It does not see punctuation, signs
or the order of the blocks in a piece, and says nothing of the metadata, the
remarks or the lines that name what was not read: the tests that use it look at
those."""

import html
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.documents import Document

_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
# What the Markdown and the loader write of their own: a line that begins in
# brackets, and the comment that stands for a failed element.
_OWN = re.compile(r"^\[[^\]]*\]|<!--.*?-->", re.MULTILINE)


def _letters(text: str) -> str:
    """``text`` as its letters, their marks, such as the vowel signs of Hindi and
    Bengali, and its digits alone: what the Markdown writes round recognised
    text, and escapes in it, is none of them."""
    plain = html.unescape(_TAG.sub("", text))
    return "".join(c for c in plain if unicodedata.category(c)[0] in "LMN")


def _may_be_left_out(element: Mapping[str, Any]) -> bool:
    """Whether a page's piece may leave ``element`` out: a page number, the
    pictures of a header or footer, and a picture beside the text (C22)."""
    label = element.get("layout_label")
    return (
        element["type"] == "page_number"
        or label in ("header_image", "footer_image")
        or (label == "aside_text" and element["type"] == "figure")
    )


def assert_the_text_is_the_result_s(
    found: Sequence[Document], result: Mapping[str, Any], mode: str
) -> None:
    """The text of the pieces ``found`` against ``result``, a job's own JSON as a
    server gives it, with none of the loader's code.

    Every piece has a text, and holds nothing that neither the result's Markdown
    nor an element of its page has, and no letter more often than what it is the
    piece of. The text of each element is in the piece of
    that element, or of its page; the piece of a whole document holds what the
    result's Markdown holds of it. Nothing long is compared in an assert, which
    would take minutes to show how megabytes differ."""
    markdown = _letters(result["markdown"])
    elements: list[dict[str, Any]] = result["elements"]
    texts = {e["id"]: _letters(e.get("text") or "") for e in elements}

    for number, piece in enumerate(found):
        assert piece.page_content.strip(), f"piece {number} is empty"
        page = piece.metadata.get("page")  # A document's piece has none.
        near = [texts[e["id"]] for e in elements if page in (None, e["page"])]
        for block in re.split(r"\n\s*\n", piece.page_content):
            said = _letters(_OWN.sub("", block))
            known = said in markdown or any(said in text for text in near)
            assert known, f"piece {number}, of page {page}, holds other text"
        if mode == "document":
            whole = markdown
        elif mode == "page":
            whole = "".join(near)
        else:  # A piece for a page with no element has nothing of the result's.
            whole = texts.get(piece.metadata.get("element_id"), "")
        more = Counter(_letters(_OWN.sub("", piece.page_content))) - Counter(whole)
        assert not more, f"piece {number}, of page {page}, holds more than its own"

    for element in elements:
        wanted = texts[element["id"]]
        if mode == "element":
            [piece] = [
                p for p in found if p.metadata.get("element_id") == element["id"]
            ]
            assert piece.metadata["page"] == element["page"], element["id"]
            holding = [piece]
        elif (mode == "document" and wanted not in markdown) or (
            mode == "page" and _may_be_left_out(element)
        ):
            continue
        else:
            holding = [
                p for p in found if p.metadata.get("page") in (None, element["page"])
            ]
        held = wanted in _letters("\n\n".join(p.page_content for p in holding))
        assert held, f"the text of {element['id']} is not where it should be"
