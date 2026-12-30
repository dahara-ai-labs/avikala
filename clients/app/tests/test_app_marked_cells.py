"""Raised, lowered and struck-out text in a cell, as the browser is sent it: in
core's ``Cell.parts``, beside the plain text that is typed and compared."""

import random
from typing import Any

import pytest

from avikala.pipeline.table_grid import read_table
from avikala.pipeline.table_marks import Part, written
from avikala.result import Element, TextFormat
from avikala_app import content, corrections
from avikala_app.shapes import Cell, Correction, TableBlock
from avikala_app.sources import AsRead
from findings_support import change

_WORDS = ["10", "850.00", "1,200", "H", "O", "x", "Total", "a b", "*", " ", " 5"]


def _marked(seed: int) -> str:
    """A cell's HTML: words, some of them raised, lowered or struck out."""
    random_ = random.Random(seed)  # noqa: S311, the same cells each run
    made: list[str] = []
    for _ in range(random_.randint(1, 4)):
        word = random_.choice(_WORDS)
        tag = random_.choice(("", "", "sup", "sub", "s", "del"))
        made.append(f"<{tag}>{word}</{tag}>" if tag else word)
    return "".join(made)


def _cells(html: str) -> list[Cell]:
    (block, _) = content._table(html, TextFormat.HTML)[0]  # pyright: ignore[reportPrivateUsage]
    assert isinstance(block, TableBlock)
    return block.table.cells


def _parts(cell: Cell) -> tuple[Part, ...]:
    return tuple(
        Part(part.text, part.position, part.struck or False)
        for part in cell.parts or ()
    )


@pytest.mark.parametrize("seed", range(200))
def test_a_cell_s_parts_are_core_s_and_say_what_its_text_says(seed: int) -> None:
    html = f"<table><tr><td>{_marked(seed)}</td><td>1</td></tr></table>"
    read = read_table(html, TextFormat.HTML)
    assert read is not None

    cells = _cells(html)

    for cell, core in zip(cells, read.cells, strict=True):
        assert _parts(cell) == core.parts
        if cell.parts is not None:
            assert written(_parts(cell)) == cell.text


@pytest.mark.parametrize(
    "written_as",
    ["1,200$^{2}$", r"\(x^2\) 1,200", "1,200\u00b2", "H<sub>2</sub>O"],
)
def test_marks_written_without_tags_are_drawn_too(written_as: str) -> None:
    (cell, _) = _cells(f"<table><tr><td>{written_as}</td><td>1</td></tr></table>")

    assert any(part.position for part in cell.parts or ())


def test_a_page_read_whole_has_the_parts_too() -> None:
    element = Element.model_validate(
        {
            "id": "p1-0",
            "type": "other",
            "page": 1,
            "bounding_box": [0, 0, 1, 1],
            "reading_order": 0,
            "status": "succeeded",
            "text": "| a |\n|---|\n| 10<sup>6</sup> |",
            "text_format": "markdown",
        },
        strict=False,
    )

    (block,) = content.page_of(1, [element]).elements[0].blocks

    assert isinstance(block, TableBlock)
    (_, cell) = block.table.cells
    assert [(p.text, p.position) for p in cell.parts or ()] == [
        ("10", None),
        ("6", "raised"),
    ]


def test_a_cell_that_was_changed_has_no_parts_of_what_was_read() -> None:
    """What a person typed is plain: the parts of the old text are not of it."""
    element = Element.model_validate(
        {
            "id": "t1",
            "type": "table",
            "page": 1,
            "bounding_box": [0.1, 0.1, 0.9, 0.5],
            "reading_order": 1,
            "status": "succeeded",
            "text": (
                "<table><tr><td>10<sup>6</sup></td><td><s>5</s> 6</td></tr></table>"
            ),
            "text_format": "html",
        },
        strict=False,
    )
    read = AsRead("d", "r", [content.page_of(1, [element])])
    entry = Correction.model_validate(change("t1", "10^6", "10^7", row=1, column=1))

    applied = corrections.apply(read, [entry])

    block = applied.pages[0].elements[0].blocks[0]
    assert isinstance(block, TableBlock)
    changed, kept = block.table.cells
    assert (changed.text, changed.parts) == ("10^7", None)
    assert kept.parts is not None


@pytest.mark.parametrize(
    "cell",
    [
        {"parts": []},
        {"parts": [{"text": ""}]},
        {"parts": [{"text": "a", "struck": False}]},
    ],
)
def test_a_cell_s_parts_leave_out_what_is_as_usual(cell: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="parts"):
        Cell.model_validate({"row": 1, "column": 1, "text": "a", **cell})
