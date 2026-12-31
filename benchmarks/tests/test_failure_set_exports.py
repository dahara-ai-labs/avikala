"""The words of the HTML file and of the Word file are the Markdown's, in its
order, over a right result of every case of the failure set (#386)."""

import pytest

from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html
from avikala.pipeline.markdown import to_markdown
from avikala_bench.failures.cases import CASES
from document_export_support import (
    docx_words,
    markdown_words,
    visible,
    without_what_is_said,
    words,
)
from failure_set_support import result


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_three_outputs_of_a_case_have_the_same_words(name: str) -> None:
    read = result(name)
    expected = markdown_words(to_markdown(read.elements))
    html = words(visible(to_html(read, page_labels=False).decode()))
    assert without_what_is_said(html) == expected
    word = docx_words(to_docx(read, page_labels=False))
    assert without_what_is_said(word) == expected
