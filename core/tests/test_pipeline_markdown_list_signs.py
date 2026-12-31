"""A sign at the start of a list item, or of a line of a paragraph where it is
one, is shown and not taken for Markdown's (#390)."""

import json
import time
from html.parser import HTMLParser

import pytest
from markdown_it import MarkdownIt

from avikala.pipeline.markdown import to_markdown
from avikala.result import Result


def markdown(text: str, kind: str = "list_item", text_format: str | None = None) -> str:
    element = {
        "id": "p1-1",
        "type": kind,
        "page": 1,
        "bounding_box": [0, 0, 1, 1],
        "reading_order": 0,
        "status": "succeeded",
        "text": text,
    }
    if text_format is not None:
        element["text_format"] = text_format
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


@pytest.mark.parametrize(
    "text",
    [
        "- 5,000",
        "+ 12 %",
        "* 3 pages",
        "- (45.00)",
        "- US$ 5",
        "- CHF 500",
        "- Rs. 40",
        "- ₹ 5",
        "- INR",
        "- **5** more",
        "- - 5",
        "- ৫,০০০",  # noqa: RUF001 - Bengali digits, meant as written
        "> 40 years",
        ">40",
        "# 5 boxes",
        "Total\n- 5,000",
        "Total\n  + 12",
        "Total\n> 40",
    ],
)
@pytest.mark.parametrize("kind", ["paragraph", "caption", "page_header"])
def test_a_sign_of_a_paragraph_is_shown(kind: str, text: str) -> None:
    page = shown(markdown(text, kind))

    assert not {"ul", "ol", "li", "h1", "blockquote", "pre"} & set(page.tags)
    assert "".join(page.text).split() == text.replace("**", "").split()


@pytest.mark.parametrize(
    "text",
    [
        "- item",
        "+ one more",
        "* Excluding tax",
        "- apples\n- pears",
        "-5,000",
        "#5 of 9",
        "1999. A year",
        "- Rsvp",
        "- $x$ is positive",
        "a - 5\nb > 2",
        "so\n\n    - 5 kept as code",
        "$$\n- 5 + x\n> 2\n$$",
        "where \\(\n- 5\n\\) holds",
    ],
)
def test_other_lines_of_a_paragraph_are_written_as_before(text: str) -> None:
    assert markdown(text, "paragraph") == text + "\n"


def test_math_in_an_item_is_not_changed() -> None:
    text = "so\n$$\n- 5 + x\n$$"
    assert markdown(text) == "- " + text.replace("\n", "\n  ") + "\n"


def test_what_came_as_markdown_is_left_as_it_is() -> None:
    text = "- 5,000\n\n> 40\n\n# Title"
    element_text = markdown(text, "other", "markdown")

    assert element_text == text + "\n"


def test_a_long_item_takes_no_time() -> None:
    started = time.perf_counter()
    for text in (
        "- " * 40_000 + "x",
        "*" * 80_000 + "x",
        "a\n" + " " * 80_000 + "-",
        "- " + "Rs" * 40_000,
        "- " + "A" * 80_000,
        "> x\n" * 20_000 + "$$ " * 10_000,
    ):
        markdown(text)
        markdown(text, "paragraph")

    assert time.perf_counter() - started < 10
