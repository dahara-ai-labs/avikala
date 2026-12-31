"""A finding of the letters, of a part the reader was not sure of, of a page and of
the document, each open, answered and after a change, in every file: there once
and in its place, and nothing a person made in the version as read."""

from pathlib import Path
from typing import Any

import pytest

from avikala.pipeline.export_html import to_html
from avikala.result import Element, Finding
from findings_support import change, looked_at, put
from library_support import answered, page
from test_app_language import BENGALI, HINDI, app, give
from test_app_unsure import a_document, read, unsure
from test_app_word_and_web import _words  # pyright: ignore[reportPrivateUsage]
from xlsx_reader import read_xlsx

_LETTERS = (
    "This part is in Devanagari, though the document was said to be in Bengali: it "
    "may have been misread, compare it with the page."
)
_PART = "The reader was not sure of this part. Compare it with the page."
_PAGE = (
    "The reader was not sure of much of this page. Compare what was read with the page."
)
_DOCUMENT = (
    "The reader was not sure of much of this document. Compare what was read with "
    "the page."
)
_EACH = (_LETTERS, _PART, _PAGE, _DOCUMENT)
_TYPED = "What a person typed."
_TEXTS = (BENGALI, HINDI, f"{BENGALI} এক", f"{BENGALI} দুই")
_FILES = ("markdown", "docx", "html")


def _all_four() -> bytes:
    found = (
        unsure("p1-3"),
        unsure(),
        unsure(page_number=None) | {"reason": _DOCUMENT},
    )
    return a_document(_TEXTS, found)


def _said(one: Any, id_: str, *, as_read: bool = False) -> dict[str, list[str]]:
    """The lines of every file that says what was found."""
    version = "as_read=1" if as_read else ""
    made: dict[str, list[str]] = {}
    for kind in (*_FILES, "xlsx"):
        answer = one.call(f"/api/documents/{id_}/downloads/{kind}?{version}")
        assert answer.status == 200, answer.body
        if kind == "markdown":
            made[kind] = answer.body.decode().splitlines()
        elif kind == "xlsx":
            rows = read_xlsx(answer.body)["Findings"].rows()
            made[kind] = [" | ".join(str(cell) for cell in row if cell) for row in rows]
        else:
            made[kind] = _words(kind, answer.body).splitlines()
    if not as_read:  # What is printed is what is shown.
        paper = answered(one.call(f"/api/documents/{id_}/downloads?paper=1"))
        made["paper"] = [place["words"] for place in paper.get("places", [])]
    return made


def _ending(lines: list[str], end: str) -> list[str]:
    return [line for line in lines if line.endswith(end)]


def _entries(state: str, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if state == "answered":
        return [looked_at(mark["id"]) for mark in marks]
    if state == "changed":
        return [change("p1-2", HINDI, _TYPED), change("p1-3", _TEXTS[2], _TYPED)]
    return []


# How the list of a file begins the entry of a finding: of the letters, of the
# part, of the page and of the document.
_SAID = {
    "open": ("Doubtful",) * 4,
    "answered": ("Left as read by you",) * 4,
    "changed": ("Changed by you", "Changed by you", "Doubtful", "Doubtful"),
}


@pytest.mark.parametrize("state", _SAID)
def test_each_finding_is_said_once_and_in_its_place(tmp_path: Path, state: str) -> None:
    with app(tmp_path / "kept", how_sure=True) as one:
        id_ = give(one, _all_four(), "bn")
        read(one, id_)
        marks = page(one, id_, 1)["findings"]
        entries = _entries(state, marks)
        if entries:
            kept = answered(one.call(f"/api/documents/{id_}/corrections"))
            status, told = put(one, {**kept, "corrections": entries}, document=id_)
            assert status == 200, told
        said = _said(one, id_)
        before = _said(one, id_, as_read=True)

    for kind, lines in said.items():
        if kind == "xlsx":
            for reason in _EACH:
                # What was done with it stands after it, in the last column.
                assert len([line for line in lines if reason in line]) == 1, reason
            continue
        for reason, start in zip(_EACH, _SAID[state], strict=True):
            listed = [
                line
                for line in _ending(lines, f": {reason}")
                if line.removeprefix("> ").startswith(start)
            ]
            assert len(listed) == 1, (kind, reason, lines)
            assert len(_ending(lines, f": {reason}")) == 1, (kind, reason)
    # In the Markdown core's line stands once at each place, the answer under it.
    markdown = [line for line in said["markdown"] if line]
    at = [place for place, line in enumerate(markdown) if line.startswith("[")]
    assert len({markdown[place] for place in at}) == len(at) == 4, markdown
    for place in at:
        answered_there = markdown[place + 1] == "*Left as read by you.*"
        assert answered_there is (state == "answered"), markdown
    for kind in ("docx", "html"):
        lines = [line for line in said[kind] if line]
        assert not [line for line in lines if line.startswith(("[Page", "[Text of"))]
        assert _PAGE not in lines, lines
        assert _DOCUMENT not in lines, lines
    # As read, nothing a person typed, and no mark of what was changed.
    for kind, lines in before.items():
        text = "\n".join(lines)
        assert _TYPED not in text, kind
        assert "Changed by you" not in text, kind
        for reason in _EACH:
            assert any(reason in line for line in lines), (kind, reason)


def _export_knows_the_check() -> bool:
    element = Element.model_validate(
        {
            "id": "p1-1",
            "type": "paragraph",
            "page": 1,
            "layout_label": "text",
            "bounding_box": [0.1, 0.1, 0.9, 0.2],
            "reading_order": 0,
            "status": "succeeded",
            "text": "Words.",
        }
    )
    finding = Finding.model_validate(unsure("p1-1"))
    return to_html([element], findings=[finding]) != to_html([element])


_WAITS = pytest.mark.skipif(
    not _export_knows_the_check(),
    reason="waits for core: its Word and HTML export does not know the unsure check",
)


def _outside_the_list(tmp_path: Path, kind: str) -> list[str]:
    """The lines of the file below what it says of itself at its top."""
    with app(tmp_path / "kept", how_sure=True) as one:
        id_ = give(one, _all_four(), "bn")
        read(one, id_)
        lines = [line for line in _said(one, id_)[kind] if line]
    return lines[lines.index("Page 1") - 2 :]


@_WAITS
@pytest.mark.parametrize("kind", ["docx", "html"])
def test_word_and_the_web_page_say_it_under_an_unsure_part(
    tmp_path: Path, kind: str
) -> None:
    lines = _outside_the_list(tmp_path, kind)

    under = lines[lines.index(_TEXTS[2]) + 1]
    assert "read wrongly" in under or "not sure" in under, lines


@_WAITS
@pytest.mark.parametrize("kind", ["docx", "html"])
def test_word_and_the_web_page_say_once_that_a_page_is_unsure(
    tmp_path: Path, kind: str
) -> None:
    lines = _outside_the_list(tmp_path, kind)

    of_a_page = [
        line
        for line in lines
        if ("read wrongly" in line or "not sure" in line) and "age 1" in line
    ]
    assert len([line for line in of_a_page if "above" not in line]) == 1, lines


@_WAITS
@pytest.mark.parametrize("kind", ["docx", "html"])
def test_word_and_the_web_page_say_once_that_the_document_is_unsure(
    tmp_path: Path, kind: str
) -> None:
    lines = _outside_the_list(tmp_path, kind)

    of_the_document = [
        line
        for line in lines
        if ("read wrongly" in line or "not sure" in line) and "document" in line
    ]
    assert len(of_the_document) == 1, lines
