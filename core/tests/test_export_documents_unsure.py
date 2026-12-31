"""HTML and Word files say what the reader was not sure of (#311, #386): of a part
under it, of a page at its head and of the document at its head, with no IDs,
where the Markdown says it."""

import pytest

from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html
from avikala.result import Result
from document_export_support import element, paragraphs, result_of, visible

PART = "The reader was not sure of this part. Compare it with the page."
PAGE = (
    "The reader was not sure of much of the text on page {}. Compare it with the page."
)
PARTS = "The reader was not sure of several parts of page {}. Compare it with the page."
DOCUMENT = (
    "The reader was not sure of much of this document. Compare it with the pages."
)
CHECKS: list[dict[str, object]] = [{"id": "unsure_reading", "state": "done"}]


def unsure(
    element_id: str | None = None, page: int | None = 1, rule: str = ""
) -> dict[str, object]:
    made: dict[str, object] = {
        "check": "unsure_reading",
        "rule": rule or ("unsure_part" if element_id else "mostly_unsure"),
        "kind": "doubtful",
        "reason": "r",
    }
    if page is not None:
        made["page"] = page
    if element_id:
        made["element"] = element_id
    return made


def both(result: Result) -> list[list[str]]:
    """The paragraphs of the HTML file and of the Word file."""
    html = to_html(result).decode()
    main = html[html.index("<main>") :].replace("</", "\n</")
    shown = [" ".join(visible(line).split()) for line in main.split("\n")]
    return [
        [line for line in shown if line],
        [text for _, text in paragraphs(to_docx(result)) if text],
    ]


def test_an_unsure_part_has_its_line_under_it() -> None:
    result = result_of(
        element("first", element_id="p1-1"),
        element("second", element_id="p1-2"),
        element("third", element_id="p1-3"),
        findings=[unsure("p1-2")],
        checks=CHECKS,
    )

    for lines in both(result):
        assert lines[lines.index("second") + 1] == PART
        assert lines.count(PART) == 1
        assert not any("p1-" in line for line in lines)


@pytest.mark.parametrize(
    ("rule", "said"), [("mostly_unsure", PAGE), ("several_unsure", PARTS)]
)
def test_a_page_has_its_line_at_its_head(rule: str, said: str) -> None:
    result = result_of(
        element("first", element_id="p1-1"),
        element("second", element_id="p2-1", page=2),
        pages=2,
        findings=[unsure(page=2, rule=rule)],
        checks=CHECKS,
    )

    for lines in both(result):
        at = lines.index(said.format(2))
        assert lines[at - 1 : at + 2] == ["Page 2", said.format(2), "second"]


def test_a_page_of_which_nothing_is_shown_has_its_line_all_the_same() -> None:
    result = result_of(
        element("first", element_id="p1-1"),
        element("7", "page_number", element_id="p2-1", page=2),
        element("third", element_id="p3-1", page=3),
        pages=3,
        findings=[unsure(page=2)],
        checks=CHECKS,
    )

    for lines in both(result):
        assert lines.index("first") < lines.index(PAGE.format(2))
        assert lines.index(PAGE.format(2)) < lines.index("third")


def test_the_last_page_with_nothing_shown_has_its_line_at_the_end() -> None:
    result = result_of(
        element("first", element_id="p1-1"),
        element("7", "page_number", element_id="p2-1", page=2),
        pages=2,
        findings=[unsure(page=2)],
        checks=CHECKS,
    )

    for lines in both(result):
        assert lines[-1] == PAGE.format(2)


def test_the_document_has_its_line_at_the_top() -> None:
    result = result_of(
        element("first", element_id="p1-1"),
        findings=[unsure(page=None)],
        checks=CHECKS,
    )

    for lines in both(result):
        assert lines[0] == DOCUMENT
        assert lines.count(DOCUMENT) == 1


def test_a_note_says_it_in_its_marker() -> None:
    result = result_of(
        element("body", element_id="p1-1"),
        element("A footnote", "footnote", element_id="p1-2"),
        findings=[unsure("p1-2")],
        checks=CHECKS,
    )

    for lines in both(result):
        said = "[Footnote, page 1: may be read wrongly] A footnote"
        assert said in " ".join(lines)
        assert PART not in lines


def test_the_lines_of_the_whole_document_stand_in_one_box() -> None:
    result = result_of(
        element("first", element_id="p1-1"),
        findings=[
            {
                "check": "language_script",
                "rule": "latin_only",
                "kind": "doubtful",
                "reason": "r",
            },
            unsure(page=None),
        ],
        checks=[*CHECKS, {"id": "language_script", "state": "done"}],
    )

    page = to_html(result, notes=["What the file says of itself."]).decode()

    assert page.count('<div class="top">') == 1
    box = page[page.index('<div class="top">') :]
    box = box[: box.index("</div>")]
    assert "Latin letters" in box
    assert "not sure of much of this document" in box
