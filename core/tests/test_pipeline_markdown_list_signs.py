"""A sign at the start of a list item is shown, not taken for Markdown's (#390)."""

import json
import time
from html.parser import HTMLParser

import pytest
from markdown_it import MarkdownIt

from avikala.pipeline.markdown import to_markdown
from avikala.result import Result


def markdown(text: str, kind: str = "list_item") -> str:
    element = {
        "id": "p1-1",
        "type": kind,
        "page": 1,
        "bounding_box": [0, 0, 1, 1],
        "reading_order": 0,
        "status": "succeeded",
        "text": text,
    }
    result = Result.model_validate_json(
        json.dumps(
            {
                "schema_version": "1.1.0",
                "pages": [{"number": 1, "width": 9, "height": 9, "unit": "pixel"}],
                "markdown": "",
                "elements": [element],
            }
        )
    )
    return to_markdown(result.elements)


class _Shown(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def shown(written: str) -> _Shown:
    page = _Shown()
    page.feed(MarkdownIt("commonmark").render(written))
    page.close()
    return page


@pytest.mark.parametrize(
    "text",
    [
        "- 5,000",
        "+ 12 %",
        "* Excluding tax",
        "1. First",
        "1999. A year",
        "3) Third",
        "# 5 boxes",
        "###### six",
        "> 40 years",
        "-",
        "7.",
        "- - 5",
        "- 1. # 2",
        "* * *",
        "---",
        "___",
        "total\n- 5,000",
        "total\n  + 12 %\n\t- 7",
        "total\n---",
        "a\n\n- 5\n\n  2) b",
    ],
)
def test_what_was_read_is_what_is_shown(text: str) -> None:
    page = shown(markdown(text))

    assert page.tags.count("ul") == 1
    assert page.tags.count("li") == 1
    assert not {"ol", "h1", "h2", "h6", "hr", "blockquote", "pre"} & set(page.tags)
    assert "".join(page.text).split() == text.split()


@pytest.mark.parametrize(
    "text",
    [
        "apples",
        "-5,000",
        "+12%",
        "**Note** this",
        "*emphasis*",
        "#4 of 5",
        "1.5 kg",
        "2026 - 27",
        "a - b\nc + d",
        r"\- 5",
        "a\n\n      - kept as code",
    ],
)
def test_an_item_with_no_such_sign_is_written_as_before(text: str) -> None:
    assert markdown(text) == "- " + text.replace("\n", "\n  ") + "\n"


def test_a_paragraph_is_written_as_before() -> None:
    assert markdown("- 5,000", "paragraph") == "- 5,000\n"


def test_a_long_item_takes_no_time() -> None:
    started = time.perf_counter()
    for text in ("- " * 40_000 + "x", "*" * 80_000 + "x", "a\n" + " " * 80_000 + "-"):
        markdown(text)

    assert time.perf_counter() - started < 10
