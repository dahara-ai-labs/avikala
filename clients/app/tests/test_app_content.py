"""What was read on a page, as blocks (C310): text as data, never as markup."""

import gc
import json
from pathlib import Path
from typing import Any

import pytest

from slm_ocr.result import Result
from slm_ocr_app.content import by_page, page_of, runs, uncollected
from slm_ocr_app.shapes import MathRun, Page, TextBlock, TextRun

GOLDEN = Path(__file__).resolve().parents[3] / "core" / "tests" / "golden"
SAMPLES = Path(__file__).resolve().parents[1] / "samples"

_NO_GRID = "This table cannot be read as a grid, so it is shown as it was read."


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
                    "why": _NO_GRID,
                }
            ],
        ),
        (
            "table",
            [
                {
                    "kind": "table",
                    "table": {
                        "rows": 1,
                        "columns": 1,
                        "header_rows": 1,
                        "cells": [_cell(1, 1, "a", header=True)],
                    },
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


def _golden(name: str) -> Result:
    return Result.model_validate_json((GOLDEN / name / "expected.json").read_bytes())


def _blocks(result: Result, number: int = 1) -> list[list[dict[str, Any]]]:
    """The blocks of each element of a page, as the browser is sent them."""
    page = _page(result, number).model_dump(mode="json", exclude_none=True)
    return [element["blocks"] for element in page["elements"]]


def _table(text: str, text_format: str = "html") -> list[dict[str, Any]]:
    """The blocks of a table element holding ``text``."""
    (element,) = _shown(_element(0, type="table", text=text, text_format=text_format))
    return element["blocks"]


def _cell(row: int, column: int, text: str, **more: Any) -> dict[str, Any]:
    return {"row": row, "column": column, "text": text, **more}


def test_an_html_table_is_a_grid_with_its_spans_and_header_cells() -> None:
    (_, [block]) = _blocks(_golden("table-html"))

    head = [
        _cell(1, column, text, header=True)
        for column, text in enumerate(("Step", "Pages", "Seconds", "Share"), start=1)
    ]
    assert block == {
        "kind": "table",
        "table": {
            "rows": 4,
            "columns": 4,
            "header_rows": 1,
            "cells": [
                *head,
                _cell(2, 1, "Rasterise"),
                _cell(2, 2, "128", row_span=3),
                _cell(2, 3, "3.1"),
                _cell(2, 4, "4 %"),
                _cell(3, 1, "Layout"),
                _cell(3, 3, "41.7"),
                _cell(3, 4, "49 %"),
                _cell(4, 1, "Recognition"),
                _cell(4, 3, "40.2"),
                _cell(4, 4, "47 %"),
            ],
        },
    }


def test_a_markdown_table_is_a_grid_with_its_first_row_as_headers() -> None:
    result = _golden("table-markdown")
    (table,) = [one for one in _blocks(result) if one[0]["kind"] == "table"]
    (block,) = table

    assert block["table"]["header_rows"] == 1
    rows = [
        [cell["text"] for cell in block["table"]["cells"] if cell["row"] == number]
        for number in range(1, block["table"]["rows"] + 1)
    ]
    source = next(one for one in result.elements if one.type == "table").text
    assert source
    assert rows == [
        [field.strip() for field in line.strip().strip("|").split("|")]
        for number, line in enumerate(source.strip().split("\n"))
        if number != 1
    ]
    assert all(cell["header"] for cell in block["table"]["cells"] if cell["row"] == 1)


def test_a_caption_and_a_cell_over_two_columns_are_kept() -> None:
    (block,) = _table(
        "<table><caption>March</caption>"
        '<tr><th colspan="2">Total</th><th>9</th></tr></table>'
    )

    assert block["table"]["caption"] == "March"
    assert block["table"]["cells"] == [
        _cell(1, 1, "Total", header=True, column_span=2),
        _cell(1, 3, "9", header=True),
    ]
    assert block["table"]["columns"] == 3


def test_text_after_a_table_is_kept_after_it() -> None:
    blocks = _table("<table><tr><td>1</td></tr></table> Carried over.")

    assert [block["kind"] for block in blocks] == ["table", "text"]
    assert blocks[1]["runs"] == [{"text": "Carried over."}]


def test_text_around_a_markdown_table_is_kept() -> None:
    blocks = _table(
        "In pounds:\nas billed\n| a |\n|---|\n| 1 |\n\nAfter it.", "markdown"
    )

    # The table is the element's first block, where a check and a correction look
    # for it: what stands ahead of it is its caption, as in an HTML table.
    assert [block["kind"] for block in blocks] == ["table", "text"]
    assert blocks[0]["table"]["caption"] == "In pounds: as billed"
    assert blocks[1]["runs"] == [{"text": "After it."}]


def test_a_heading_ahead_of_a_table_is_not_made_its_caption() -> None:
    text = "# Prices\n| a |\n|---|\n| 1 |"

    (block,) = _table(text, "markdown")

    assert block["kind"] == "source"
    assert block["text"] == text


def test_a_text_whose_math_is_not_written_with_dollars_keeps_its_source() -> None:
    (heading, text, plain) = _whole("## Of \\(x\\)\n\nSo \\[y\\] is.\n\nThen $z$.")

    assert heading["source"] == "Of \\(x\\)"
    assert text["source"] == "So \\[y\\] is."
    assert "source" not in plain
    (element,) = _shown(_element(0, text="Some \\(x\\)."))
    assert element["blocks"][0]["source"] == "Some \\(x\\)."


@pytest.mark.parametrize(
    "text",
    [
        "<table><tr><td>a</td></tr>stray<tr><td>b</td></tr></table>",
        "<table><tr><td><script>alert(1)</script>a</td></tr></table>",
        "<table><tr><td><img src=x onerror=alert(1)></td></tr></table>",
        '<table><tr><td><a href="javascript:alert(1)">a</a></td></tr></table>',
        '<table><tr><td onclick="alert(1)">a</td></tr></table>',
        "<table><tr><td>a<!-- hidden --></td></tr></table>",
        "<table><tr><td>a<!DOCTYPE x></td></tr></table>",
        "<table><tr><td>a<?run alert(1)?></td></tr></table>",
        "<table><tr><td>a<![CDATA[b]]></td></tr></table>",
    ],
)
def test_a_table_holding_more_than_a_table_is_shown_as_read(text: str) -> None:
    (block,) = _table(text)

    assert block == {
        "kind": "source",
        "text": text,
        "why": "This table holds more than its cells, so it is shown as it was read.",
    }


def test_the_markup_of_a_cell_s_text_does_not_stop_a_grid() -> None:
    (block,) = _table(
        '<table border="1"><tr><td align="right"><b>a</b><br>b<sup>1</sup></td>'
        "<td>x &lt; y &amp; z</td></tr></table>"
    )

    assert [cell["text"] for cell in block["table"]["cells"]] == ["a b1", "x < y & z"]


def test_a_table_too_large_for_a_grid_is_shown_as_read() -> None:
    text = "<table><tr>" + "<td>x</td>" * 30_000 + "</tr></table>"

    (block,) = _table(text)

    assert block["kind"] == "source"
    assert block["text"] == text
    assert block["why"] == (
        "This table is too large to be drawn as a grid, so it is shown as it was read."
    )


def test_a_table_of_no_known_type_is_a_grid_too() -> None:
    (element,) = _shown(
        _element(
            0,
            type="other",
            text="<table><tr><td>1</td></tr></table>",
            text_format="html",
        )
    )

    assert [block["kind"] for block in element["blocks"]] == ["table"]


def _whole(text: str) -> list[dict[str, Any]]:
    """The blocks of a page read whole, holding ``text``."""
    (element,) = _shown(
        _element(
            0,
            type="other",
            text=text,
            text_format="markdown",
            bounding_box=[0, 0, 1, 1],
        )
    )
    assert element["whole_page"]
    return element["blocks"]


def _words(text: str, **more: Any) -> dict[str, Any]:
    return {"kind": "text", **more, "runs": [{"text": text}]}


def test_a_page_read_whole_is_split_into_blocks_with_no_place() -> None:
    result = _golden("single-stage")

    page = _page(result, 1).model_dump(mode="json", exclude_none=True)

    (element,) = page["elements"]
    assert element["whole_page"]
    assert element["type"] == "other"
    assert element["box"] == [0, 0, 1, 1]
    assert element["blocks"] == [
        _words("Delivery note", heading=1),
        {
            "kind": "table",
            "table": {
                "rows": 2,
                "columns": 2,
                "header_rows": 1,
                "cells": [
                    _cell(1, 1, "Item", header=True),
                    _cell(1, 2, "Count", header=True),
                    _cell(2, 1, "Crates"),
                    _cell(2, 2, "3"),
                ],
            },
        },
        {"kind": "code", "text": "ref = A7"},
    ]
    assert _blocks(result, 2) == [
        [
            _words("Terms", heading=2),
            _words(
                "- Received in good order.\n"
                "- See [the terms](https://example.com/terms)."
            ),
        ]
    ]


def _written(blocks: list[dict[str, Any]]) -> str:
    """Blocks put together again as the Markdown of a page: a heading's marks
    from its level, math between dollars, code in its fences and a table as
    the HTML of its cells."""
    parts: list[str] = []
    for block in blocks:
        match block["kind"]:
            case "text":
                marks = "#" * block["heading"] + " " if "heading" in block else ""
                joined = "".join(
                    run["text"] if "text" in run else f"${run['math']}$"
                    for run in block["runs"]
                )
                parts.append(marks + block.get("source", joined))
            case "code":
                text = block["text"]
                fenced = text.startswith(("```", "~~~"))
                parts.append(text if fenced else f"```\n{text}\n```")
            case "formula":
                parts.append(f"$${block['latex']}$$")
            case "table":
                parts.append(_written_table(block["table"]))
            case _:
                parts.append(block["text"])
    return "\n\n".join(parts)


def _written_table(table: dict[str, Any]) -> str:
    rows: list[str] = []
    for number in range(1, table["rows"] + 1):
        cells = ""
        for cell in table["cells"]:
            if cell["row"] != number:
                continue
            tag = "th" if cell.get("header") else "td"
            wide = cell.get("column_span")
            span = f' colspan="{wide}"' if wide else ""
            cells += f"<{tag}{span}>{cell['text']}</{tag}>"
        rows.append(f"<tr>{cells}</tr>")
    return "\n".join(["<table>", *rows, "</table>"])


def _lines(text: str) -> list[str]:
    """``text`` but for blank lines and the spaces at the ends of lines."""
    return [line.rstrip() for line in text.split("\n") if line.strip()]


def test_the_blocks_of_the_single_stage_golden_give_its_text_again() -> None:
    result = _golden("single-stage")

    for number, element in enumerate(result.elements, start=1):
        assert element.text
        (blocks,) = _blocks(result, number)
        assert _lines(_written(blocks)) == _lines(element.text)


def test_the_blocks_of_the_sample_read_whole_give_its_text_again() -> None:
    sample = SAMPLES / "report-whole" / "pages" / "1.json"
    (element,) = json.loads(sample.read_text(encoding="utf-8"))["elements"]
    text = _written(element["blocks"])

    blocks = _whole(text)

    # The split finds the parts that the recording has, and keeps each line.
    assert blocks == element["blocks"]
    assert _lines(_written(blocks)) == _lines(text)


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        ("#1 in sales\n   # indented", ["text"]),
        ("One\ntwo\n\nThree", ["text", "text"]),
        ("Text\n$$\nx = 1\n$$\nmore", ["text", "formula", "text"]),
        ("\\[ x \\]", ["formula"]),
        ("$$a$$ and $$b$$", ["text"]),
        ("$$x\n\ny$$", ["text", "text"]),
        ("```python\nif a:\n\n    b()\n```", ["code"]),
        ("```\nnever closed\n\nprose", ["text", "text"]),
        ("~~~\n# not a heading\n~~~", ["code"]),
        (
            "Before\n<table><tr><td>1</td></tr></table>\nAfter",
            ["text", "table", "text"],
        ),
        ("<table><tr><td>1</td></tr></table> then words", ["table", "text"]),
        ("<table>\n<tr><td>never closed", ["text"]),
        ("<table><tr><td><img src=x></td></tr></table>", ["source"]),
        ("a | b\n--|--\n1 | 2\nafter", ["table", "text"]),
    ],
)
def test_a_page_read_whole_is_cut_where_its_parts_are(
    text: str, kinds: list[str]
) -> None:
    assert [block["kind"] for block in _whole(text)] == kinds


def test_code_keeps_what_its_fences_say_and_its_blank_lines() -> None:
    (block,) = _whole("```python\nif a:\n\n    b()\n```")

    assert block["text"] == "```python\nif a:\n\n    b()\n```"


def test_a_formula_of_a_page_read_whole_keeps_its_lines() -> None:
    (block,) = _whole("$$\nx = 1\n$$")

    assert block == {"kind": "formula", "latex": "\nx = 1\n"}


def test_every_golden_result_has_its_pages() -> None:
    for path in sorted(GOLDEN.glob("*/expected.json")):
        result = Result.model_validate_json(path.read_bytes())
        for number in range(1, len(result.pages) + 1):
            Page.model_validate(_page(result, number).model_dump())


def test_the_collector_is_on_again_only_when_the_last_one_making_objects_is_done() -> (
    None
):
    """Two requests can be answered at once, and end in either order."""
    first, second = uncollected(), uncollected()
    assert gc.isenabled()

    first.__enter__()
    second.__enter__()
    first.__exit__(None, None, None)
    assert not gc.isenabled()
    second.__exit__(None, None, None)

    assert gc.isenabled()
