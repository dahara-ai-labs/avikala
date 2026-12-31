"""The words of the HTML file and of the Word file are the Markdown's, in its
order, over every golden result (#386)."""

from pathlib import Path

import pytest

from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html
from avikala.pipeline.markdown import to_markdown
from avikala.result import Result
from document_export_support import (
    as_files_say,
    docx_words,
    element,
    markdown_words,
    result_of,
    visible,
    without_what_is_said,
    words,
)

GOLDEN = Path(__file__).resolve().parent / "golden"


@pytest.mark.parametrize("name", sorted(path.name for path in GOLDEN.iterdir()))
def test_the_three_outputs_of_a_golden_result_have_the_same_words(name: str) -> None:
    result = Result.model_validate_json((GOLDEN / name / "expected.json").read_bytes())
    markdown = to_markdown(
        result.elements, findings=result.findings, checks=result.checks
    )
    html = visible(to_html(result, page_labels=False).decode())
    assert without_what_is_said(words(html)) == markdown_words(as_files_say(markdown))
    word = docx_words(to_docx(result, page_labels=False))
    in_word = markdown_words(as_files_say(markdown, sets_maths=False))
    assert without_what_is_said(word) == in_word


def _found(element_id: str | None, rule: str) -> dict[str, object]:
    made: dict[str, object] = {
        "check": "language_script",
        "rule": rule,
        "kind": "doubtful",
        "reason": "r",
    }
    if element_id is not None:
        made |= {"page": 1, "element": element_id}
    return made


def test_the_words_are_the_same_where_the_markdown_has_lines_of_its_own() -> None:
    table = "<table><tr><td>in a note</td></tr></table>"
    result = result_of(
        element("Some lettering", "figure", element_id="p1-1"),
        element(None, "figure", element_id="p1-2", label="seal"),
        element("", "page_header", element_id="p1-3", label="header_image"),
        element("Stamped", "page_footer", element_id="p1-4", label="footer_image"),
        element(None, "page_footer", element_id="p1-5", label="footer_image"),
        element("A doubted paragraph", element_id="p1-6"),
        element(table, "table", element_id="p1-7"),
        element(None, "footnote", element_id="p1-8"),
        element("x = y", "formula", element_id="p1-9", label="aside_text"),
        element("Side words", element_id="p1-10", label="aside_text"),
        element("A doubted note", "footnote", element_id="p1-11"),
        element("A running head", "page_header", element_id="p1-12"),
        element("7", "page_number", element_id="p1-13"),
        element("[Figure p9-9 on page 9: content not read]", element_id="p1-14"),
        element("a\n=\nb", "formula", element_id="p1-15"),
        element(
            "Page text\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n**bold** words",
            "other",
            element_id="p1-16",
            text_format="markdown",
        ),
        findings=[
            _found(None, "latin_only"),
            _found("p1-6", "other_script"),
            _found("p1-7", "other_script"),
            _found("p1-11", "other_script"),
        ],
        checks=[{"id": "language_script", "state": "done"}],
    )
    markdown = to_markdown(
        result.elements, findings=result.findings, checks=result.checks
    )
    html = visible(to_html(result, page_labels=False).decode())
    assert without_what_is_said(words(html)) == markdown_words(as_files_say(markdown))
    word = docx_words(to_docx(result, page_labels=False))
    in_word = markdown_words(as_files_say(markdown, sets_maths=False))
    assert without_what_is_said(word) == in_word


def test_the_words_are_the_same_where_the_reader_was_not_sure() -> None:
    def unsure(element_id: str | None, page: int | None) -> dict[str, object]:
        made: dict[str, object] = {
            "check": "unsure_reading",
            "rule": "unsure_part" if element_id else "mostly_unsure",
            "kind": "doubtful",
            "reason": "r",
        }
        if page is not None:
            made["page"] = page
        if element_id:
            made["element"] = element_id
        return made

    table = "<table><tr><td>cell</td></tr></table>"
    result = result_of(
        element("first", element_id="p1-1"),
        element(table, "table", element_id="p1-2"),
        element("A note", "footnote", element_id="p1-3"),
        element("[Page 1: much of its text may be read wrongly]", element_id="p1-4"),
        element("third", element_id="p2-1", page=2),
        pages=2,
        findings=[
            unsure(None, None),
            unsure("p1-2", 1),
            unsure("p1-3", 1),
            unsure(None, 2),
        ],
        checks=[{"id": "unsure_reading", "state": "done"}],
    )
    markdown = to_markdown(
        result.elements, findings=result.findings, checks=result.checks
    )
    html = visible(to_html(result, page_labels=False).decode())
    assert without_what_is_said(words(html)) == markdown_words(as_files_say(markdown))
    word = docx_words(to_docx(result, page_labels=False))
    in_word = markdown_words(as_files_say(markdown, sets_maths=False))
    assert without_what_is_said(word) == in_word
