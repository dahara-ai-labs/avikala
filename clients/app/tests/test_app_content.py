"""What was read on a page, as blocks (C310): text as data, never as markup."""

from pathlib import Path
from typing import Any

import pytest

from slm_ocr.result import Result
from slm_ocr_app.content import by_page, page_of, runs
from slm_ocr_app.shapes import MathRun, Page, TextBlock, TextRun

GOLDEN = Path(__file__).resolve().parents[3] / "core" / "tests" / "golden"


def _element(number: int, **fields: Any) -> dict[str, Any]:
    return {
        "id": f"e{number}",
        "type": "paragraph",
        "page": 1,
        "bounding_box": [0.1, 0.1, 0.9, 0.2],
        "reading_order": number,
        "status": "succeeded",
        "text": "words",
        **fields,
    }


def _result(*elements: dict[str, Any]) -> Result:
    page = {"number": 1, "width": 595, "height": 842, "unit": "point"}
    return Result.model_validate(
        {
            "schema_version": "1.0.0",
            "pages": [page, {**page, "number": 2}],
            "markdown": "",
            "elements": list(elements),
        },
        strict=False,
    )


def _page(result: Result, number: int) -> Page:
    return page_of(number, by_page(result)[number - 1])


def _shown(*elements: dict[str, Any]) -> list[dict[str, Any]]:
    page = _page(_result(*elements), 1)
    return page.model_dump(mode="json", exclude_none=True)["elements"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("no math", ["no math"]),
        ("so $a < b$ here", ["so ", ("a < b",), " here"]),
        ("so $ a < b $ here", ["so ", (" a < b ",), " here"]),
        ("$5 and $10", ["$5 and $10"]),
        ("$ 5 and $ 10", ["$ 5 and $ 10"]),
        ("$ a < b$", ["$ a < b$"]),
        (r"\(x\) and \[y\]", [("x",), " and ", ("y",)]),
        ("then $$z$$", ["then ", ("z",)]),
        (r"\$x$ and \$y", [r"\$x$ and \$y"]),
        ("", []),
    ],
)
def test_math_is_found_by_the_pipeline_s_own_rule(
    text: str, expected: list[str | tuple[str]]
) -> None:
    assert runs(text) == [
        MathRun(math=part[0]) if isinstance(part, tuple) else TextRun(text=part)
        for part in expected
    ]


@pytest.mark.parametrize(
    ("text", "sent"),
    [
        ("a mix of $S$ over", False),
        ("a mix of 5 bars", False),
        ("a mix of \\(S\\) over", True),
        ("a mix of $ S $ over", False),
        ("a mix of $$S$$ over", True),
    ],
)
def test_text_comes_with_its_source_where_its_runs_are_not_it(
    text: str, sent: bool
) -> None:
    """So that it can be corrected in the form in which it was read."""
    page = _page(_result(_element(1, type="paragraph", text=text)), 1)
    [block] = page.elements[0].blocks
    assert isinstance(block, TextBlock)
    assert (block.source is not None) == sent
    assert block.written() == text


def test_an_element_is_shown_as_it_is_typed() -> None:
    shown = _shown(
        _element(0, type="title", text="A title", layout_label="doc_title"),
        _element(1, type="section_heading", text="A part"),
        _element(2, text="Some $x$."),
        _element(3, type="code", text="a = 1\nb = 2"),
        _element(4, type="formula", text="a^2", text_format="latex"),
        _element(5, type="table", text="<table></table>", text_format="html"),
        _element(6, type="table", text="|a|\n|-|", text_format="markdown"),
        _element(7, type="figure", text=""),
    )

    assert [(e["type"], e["blocks"]) for e in shown] == [
        ("title", [{"kind": "text", "runs": [{"text": "A title"}]}]),
        ("section_heading", [{"kind": "text", "runs": [{"text": "A part"}]}]),
        (
            "paragraph",
            [
                {
                    "kind": "text",
                    "runs": [{"text": "Some "}, {"math": "x"}, {"text": "."}],
                }
            ],
        ),
        ("code", [{"kind": "code", "text": "a = 1\nb = 2"}]),
        ("formula", [{"kind": "formula", "latex": "a^2"}]),
        (
            "table",
            [
                {
                    "kind": "source",
                    "text": "<table></table>",
                    "why": "This version shows a table as it was read.",
                }
            ],
        ),
        (
            "table",
            [
                {
                    "kind": "source",
                    "text": "|a|\n|-|",
                    "why": "This version shows a table as it was read.",
                }
            ],
        ),
        ("figure", []),
    ]
    assert shown[0]["label"] == "doc_title"
    assert shown[0]["box"] == [0.1, 0.1, 0.9, 0.2]
    assert "whole_page" not in shown[0]
    assert "label" not in shown[1]


def test_a_failed_element_says_why_and_holds_nothing() -> None:
    failed = _element(0, status="failed", error={"message": "cut off"})
    del failed["text"]

    (shown,) = _shown(failed)

    assert shown["status"] == "failed"
    assert shown["error"] == "cut off"
    assert shown["blocks"] == []


def test_elements_are_in_reading_order_and_on_their_page() -> None:
    page = _page(
        _result(_element(1), _element(0, page=2), _element(2, reading_order=3)), 1
    )

    assert [element.id for element in page.elements] == ["e1", "e2"]
    assert page.number == 1
    assert page.findings == []


def test_a_page_read_whole_is_one_block_with_no_place() -> None:
    result = Result.model_validate_json(
        (GOLDEN / "single-stage" / "expected.json").read_bytes()
    )

    page = _page(result, 2)

    (element,) = page.elements
    assert element.whole_page
    assert element.type == "other"
    assert element.box == [0, 0, 1, 1]
    (block,) = element.blocks
    assert block.model_dump() == {
        "kind": "source",
        "text": result.elements[1].text,
        "why": "The page was read in one go, and is shown as it was read.",
    }


def test_every_golden_result_has_its_pages() -> None:
    for path in sorted(GOLDEN.glob("*/expected.json")):
        result = Result.model_validate_json(path.read_bytes())
        for number in range(1, len(result.pages) + 1):
            Page.model_validate(_page(result, number).model_dump())
