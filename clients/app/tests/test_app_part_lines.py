"""A line under a part, of the check of the letters or of an unsure reading, is
said of what was read: once the person changed the part, or answered that it is
right as read, each file says what the screen says then. Taken back, it is there
again; "as read" keeps it."""

from pathlib import Path
from typing import Any

import pytest

from findings_support import change, looked_at, put
from library_support import answered, page
from test_app_downloads import download
from test_app_language import BENGALI, ENGLISH, HINDI, app, choose
from test_app_unsure import a_document, a_read, unsure
from test_app_word_and_web import words_of

# The lines of the two checks, as core's writers say them: each a line by itself,
# and no list of the marks says one alone.
_LINES = {
    "markdown": (
        "[Print p1-3 on page 1: in another script, may be misread]",
        "[Print p1-2 on page 1: may be read wrongly]",
    ),
    "docx": (
        "The text above, on page 1, is in another script and may be misread.",
        "The reader was not sure of this part. Compare it with the page.",
    ),
    "html": (
        "The text above, on page 1, is in another script and may be misread.",
        "The reader was not sure of this part. Compare it with the page.",
    ),
}
# Of the page, and of the document.
_OF_ALL = {
    1: (
        "[Page 1: much of its text may be read wrongly]",
        "The reader was not sure of much of the text on page 1. Compare it with the "
        "page.",
    ),
    None: (
        "[Text of the whole document: much of it may be read wrongly]",
        "The reader was not sure of much of this document. Compare it with the pages.",
    ),
}
_NOW = "আমি বাংলায় লিখলাম"


def _text(kind: str, data: bytes) -> str:
    return data.decode() if kind == "markdown" else words_of(kind, data)


def _files(one: Any, id_: str, rest: str = "") -> dict[str, list[str]]:
    """The lines of each file."""
    made: dict[str, list[str]] = {}
    for kind in _LINES:
        answer = download(one, id_, kind, rest)
        assert answer.status == 200, answer.body
        made[kind] = _text(kind, answer.body).splitlines()
    return made


def _save(one: Any, id_: str, *entries: dict[str, Any]) -> None:
    kept = answered(one.call(f"/api/documents/{id_}/corrections"))
    status, said = put(one, {**kept, "corrections": list(entries)}, document=id_)
    assert status == 200, said


def _beside(lines: list[str], line: str) -> str:
    """What stands under a line, but for what is empty."""
    return next(one for one in lines[lines.index(line) + 1 :] if one.strip())


def _noted(said: str) -> bool:
    return said.strip("*") == "Left as read by you."


@pytest.mark.parametrize("by", ["rewritten", "right-as-read"])
def test_each_file_says_of_a_part_what_became_of_its_line(
    tmp_path: Path, by: str
) -> None:
    content = a_document((BENGALI, BENGALI, HINDI), (unsure("p1-2"),))
    with app(tmp_path / "kept") as one:
        id_ = a_read(one, content)
        assert choose(one, id_, language="bn") == 204
        marks = {mark["element"]: mark for mark in page(one, id_, 1)["findings"]}
        assert {mark["check"] for mark in marks.values()} == {
            "unsure_reading",
            "language_script",
        }
        before = _files(one, id_)
        if by == "rewritten":
            entries = [
                change("p1-2", BENGALI, _NOW),
                change("p1-3", HINDI, _NOW),
            ]
        else:
            entries = [looked_at(marks[part]["id"]) for part in ("p1-2", "p1-3")]
        _save(one, id_, *entries)
        after = _files(one, id_)
        # There is a version as read only where something was changed.
        as_read = _files(one, id_, "?as_read=1") if by == "rewritten" else before
        _save(one, id_)
        undone = _files(one, id_)

    for kind, lines in _LINES.items():
        for line in lines:
            assert line in before[kind], (kind, line)
            assert line in as_read[kind], (kind, line)
            assert line in undone[kind], (kind, line)
            if by == "rewritten":
                assert line not in after[kind], (kind, line)
            else:
                # Both are true, and whoever gets the file learns both.
                assert line in after[kind], (kind, line)
                assert _noted(_beside(after[kind], line)), (kind, after[kind])
        said = "Changed by you" if by == "rewritten" else "Left as read by you"
        assert any(said in line for line in after[kind])
        assert not any("still marked" in line for line in after[kind])


@pytest.mark.parametrize("of", [1, None], ids=["page", "document"])
def test_a_line_of_a_page_or_of_the_document_stays_only_beside_its_answer(
    tmp_path: Path, of: int | None
) -> None:
    content = a_document((ENGLISH,), (unsure(page_number=of),))
    in_markdown, in_documents = _OF_ALL[of]
    with app(tmp_path / "kept") as one:
        id_ = a_read(one, content)
        [mark] = page(one, id_, 1)["findings"]
        before = _files(one, id_)
        _save(one, id_, looked_at(mark["id"]))
        after = _files(one, id_)

    for kind in _LINES:
        line = in_markdown if kind == "markdown" else in_documents
        assert line in before[kind], (kind, before[kind])
        if kind == "markdown":
            assert _noted(_beside(after[kind], line)), after[kind]
        else:
            # The list of what was answered says it, and no line stands by itself.
            assert line not in after[kind], kind
            assert not any(_noted(one) for one in after[kind]), (kind, after[kind])
        assert any("Left as read by you" in one for one in after[kind]), kind
