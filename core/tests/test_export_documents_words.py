"""The words of the HTML file and of the Word file are the Markdown's, in its
order, over every golden result (#386)."""

from pathlib import Path

import pytest

from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html
from avikala.pipeline.markdown import to_markdown
from avikala.result import Result
from document_export_support import (
    docx_words,
    markdown_words,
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
    expected = markdown_words(markdown)
    html = visible(to_html(result, page_labels=False).decode())
    assert without_what_is_said(words(html)) == expected
    word = docx_words(to_docx(result, page_labels=False))
    assert without_what_is_said(word) == expected
