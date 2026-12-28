"""The document with its corrections in it, as downloads and the checks on
corrected figures are to take it: what was read is left as it is."""

import asyncio
import time
from typing import Any

from avikala_app.corrections import Corrected, apply
from avikala_app.shapes import CorrectionsFile, Page, TableBlock, TextBlock
from avikala_app.sources import AsRead
from avikala_app.sources.recording import SAMPLES, Recording
from findings_support import added, change, looked_at


def _read(*elements: dict[str, Any]) -> AsRead:
    """A document of one page, as read."""
    page = Page.model_validate(
        {"number": 1, "elements": list(elements), "findings": []}
    )
    return AsRead("sha256:d", "sha256:r", [page])


def _element(identifier: str, *blocks: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {
        "id": identifier,
        "type": "paragraph",
        "box": [0, 0, 1, 1],
        "status": "succeeded",
        "blocks": list(blocks),
        **fields,
    }


def _table(identifier: str, rows: list[list[str]], **merged: Any) -> dict[str, Any]:
    """A table of these rows under a row of headings. ``merged`` gives the spans
    of the cell at ``rXcY``."""
    cells = [
        {
            "row": row,
            "column": column,
            "text": text,
            **({"header": True} if row == 1 else {}),
            **merged.get(f"r{row}c{column}", {}),
        }
        for row, texts in enumerate(rows, 1)
        for column, text in enumerate(texts, 1)
        if text != "~"  # Covered by a merged cell, or missing from a short row.
    ]
    table = {"rows": len(rows), "columns": len(rows[0]), "header_rows": 1}
    return _element(
        identifier, {"kind": "table", "table": {**table, "cells": cells}}, type="table"
    )


def _entries(*entries: dict[str, Any]) -> list[Any]:
    file = {
        "schema_version": "1.0.0",
        "document": f"sha256:{'0' * 64}",
        "result": f"sha256:{'0' * 64}",
        "revision": 1,
        "corrections": list(entries),
    }
    return CorrectionsFile.model_validate(file).corrections


def _rows(corrected: Corrected, identifier: str) -> list[list[str]]:
    """The corrected table's texts, ``~`` where no cell starts."""
    for element in corrected.pages[0].elements:
        if element.id == identifier:
            (block,) = element.blocks
            assert isinstance(block, TableBlock)
            table = block.table
            rows = [["~"] * table.columns for _ in range(table.rows)]
            for cell in table.cells:
                rows[cell.row - 1][cell.column - 1] = cell.text
            return rows
    raise AssertionError(identifier)


_GOODS = [["Item", "Amount"], ["Pens", "12"], ["Paper", "24"], ["Total", "46"]]


def test_a_lost_first_row_is_added_to_a_table_without_headings() -> None:
    table = _table("g", _GOODS[1:])
    table["blocks"][0]["table"]["header_rows"] = 0
    read = _read(table)
    corrected = apply(read, _entries(added("a1", "g", 1, "Ink", "10")))

    assert not corrected.not_applied
    assert _rows(corrected, "g") == [["Ink", "10"], *_GOODS[1:]]


def test_texts_formulas_and_cells_are_what_was_put() -> None:
    read = _read(
        _element("t", {"kind": "text", "runs": [{"text": "Rent for Mrach"}]}),
        _element("f", {"kind": "formula", "latex": "a+b"}, type="formula"),
        _element("c", {"kind": "code", "text": "x = l"}, type="code"),
        _table("g", _GOODS),
    )
    before = read.pages[0].model_dump()

    made = apply(
        read,
        _entries(
            change("t", "Rent for Mrach", "Rent at $r$ for March"),
            change("f", "a+b", "a-b"),
            change("c", "x = l", "x = 1"),
            change("g", "24", "34", row=3, column=2),
        ),
    )

    text, formula, code, _ = [one.blocks for one in made.pages[0].elements]
    assert [run.model_dump() for run in text[0].runs] == [  # pyright: ignore[reportAttributeAccessIssue, reportUnknownVariableType, reportUnknownMemberType]
        {"text": "Rent at "},
        {"math": "r"},
        {"text": " for March"},
    ]
    assert formula[0].model_dump() == {"kind": "formula", "latex": "a-b"}
    assert code[0].model_dump() == {"kind": "code", "text": "x = 1"}
    assert _rows(made, "g")[2] == ["Paper", "34"]
    assert made.not_applied == []
    assert made.rows == {}
    # What was read is as it was.
    assert read.pages[0].model_dump() == before


def test_added_rows_stand_where_they_belong_and_read_rows_keep_their_numbers() -> None:
    read = _read(_table("g", _GOODS))

    made = apply(
        read,
        _entries(
            added("b", "g", 4, "Ink", "10"),
            added("a", "g", 3, "Glue", "1"),
            added("c", "g", 3, "Tape", "2"),
            added("z", "g", 5, "Carried", "9"),
            # Places name rows by the numbers they were read as.
            change("g", "24", "34", row=3, column=2),
        ),
    )

    assert _rows(made, "g") == [
        ["Item", "Amount"],
        ["Pens", "12"],
        ["Glue", "1"],
        ["Tape", "2"],
        ["Paper", "34"],
        ["Ink", "10"],
        ["Total", "46"],
        ["Carried", "9"],
    ]
    assert made.rows == {("g", 1): [1, 2, "a", "c", 3, "b", 4, "z"]}
    (block,) = made.pages[0].elements[0].blocks
    assert isinstance(block, TableBlock)
    assert (block.table.rows, block.table.header_rows) == (8, 1)


def test_a_row_added_inside_a_merged_cell_is_covered_by_it() -> None:
    rows = [["Day", "Item"], ["Monday", "Pens"], ["~", "Paper"], ["Friday", "Ink"]]
    read = _read(_table("g", rows, r2c1={"row_span": 2}))

    made = apply(read, _entries(added("a", "g", 3, "", "Glue")))

    assert _rows(made, "g") == [
        ["Day", "Item"],
        ["Monday", "Pens"],
        ["~", "Glue"],
        ["~", "Paper"],
        ["Friday", "Ink"],
    ]
    (block,) = made.pages[0].elements[0].blocks
    assert isinstance(block, TableBlock)
    (monday,) = [c for c in block.table.cells if c.text == "Monday"]
    assert (monday.row, monday.row_span) == (2, 3)


def test_a_text_for_a_cell_that_a_merged_one_covers_is_not_applied() -> None:
    rows = [["Day", "Item"], ["Monday", "Pens"], ["~", "Paper"]]
    read = _read(_table("g", rows, r2c1={"row_span": 2}))
    entry = added("a", "g", 3, "Tuesday", "Glue")

    made = apply(read, _entries(entry))

    assert [one.model_dump(exclude_none=True) for one in made.not_applied] == [entry]
    assert made.rows == {}
    assert made.pages == list(read.pages)


def test_a_place_of_a_short_row_is_filled() -> None:
    read = _read(_table("g", [["Item", "Amount"], ["Pens", "~"]]))

    made = apply(read, _entries(change("g", "", "12", row=2, column=2)))

    assert _rows(made, "g") == [["Item", "Amount"], ["Pens", "12"]]


def test_a_place_inside_a_merged_cell_is_no_place() -> None:
    read = _read(_table("g", [["a", "b"], ["both", "~"]], r2c1={"column_span": 2}))

    made = apply(read, _entries(change("g", "", "x", row=2, column=2)))

    assert len(made.not_applied) == 1


def test_a_corrected_text_holds_nothing_of_the_source_it_had() -> None:
    old, new = r"At \(r\) a month", r"At \(s\) a year"
    text = {"kind": "text", "heading": 2, "runs": [{"text": old}], "source": old}
    made = apply(_read(_element("t", text)), _entries(change("t", old, new)))

    [block] = made.pages[0].elements[0].blocks
    assert isinstance(block, TextBlock)
    assert (block.written(), block.heading) == (new, 2)
    assert old not in block.model_dump_json()


def test_a_part_that_was_not_read_holds_what_was_typed() -> None:
    failed: dict[str, Any] = {"status": "failed", "error": "no answer"}
    read = _read(
        _element("p", **failed),
        _element("f", type="formula", **failed),
        _element("c", type="code", **failed),
    )

    made = apply(
        read,
        _entries(change("p", "", "Typed"), change("f", "", "x^2"), looked_at("f")),
    )

    paragraph, formula, code = made.pages[0].elements
    assert (paragraph.status, paragraph.error) == ("succeeded", None)
    assert paragraph.blocks[0].model_dump(exclude_none=True) == {
        "kind": "text",
        "runs": [{"text": "Typed"}],
    }
    assert formula.blocks[0].model_dump() == {"kind": "formula", "latex": "x^2"}
    assert code.status == "failed"


def test_what_no_longer_fits_is_said_and_not_applied() -> None:
    read = _read(_table("g", _GOODS))
    entries = _entries(
        change("g", "25", "34", row=3, column=2),
        change("h", "a", "b"),
        added("a", "g", 9, "x", "y"),
    )

    made = apply(read, entries)

    assert made.not_applied == entries
    assert made.pages == list(read.pages)


def test_the_statement_with_its_corrections_is_ready_to_be_checked_again() -> None:
    read = asyncio.run(Recording(SAMPLES / "statement").as_read())
    assert read
    text = (SAMPLES / "statement" / "corrections.json").read_bytes()
    entries = CorrectionsFile.model_validate_json(text, strict=True).corrections

    made = apply(read, entries)

    assert made.not_applied == []
    names = made.rows[("p2-2", 1)]
    assert names[5:8] == [6, "a1", 7]
    (table,) = [
        block.table
        for element in made.pages[1].elements
        if element.id == "p2-2"
        for block in element.blocks
        if isinstance(block, TableBlock)
    ]
    assert table.rows == len(names) == 22
    added_row = [c.text for c in table.cells if c.row == 7]
    assert added_row == [
        "18 Mar",
        "Paper bags, Wick Packaging",
        "96.35",
        "",
        "5,528.88",
    ]


def test_very_many_added_rows_and_elements_are_applied_quickly() -> None:
    """Thousands of parts, and the most rows one file may add to a long table."""
    rows = [["Item", "Amount"], *([f"Row {at}", "1"] for at in range(1_999))]
    read = _read(
        *(
            _element(f"t{at}", {"kind": "text", "runs": [{"text": "x"}]})
            for at in range(20_000)
        ),
        _table("g", rows),
    )
    entries = _entries(
        *(change(f"t{at}", "x", "y") for at in range(10_000)),
        *(added(f"a{at}", "g", 2 + at % 1_999, "Ink", "1") for at in range(10_000)),
    )

    began = time.perf_counter()
    made = apply(read, entries)
    took = time.perf_counter() - began

    assert made.not_applied == []
    assert len(made.rows["g", 1]) == 12_000
    # Seconds where a step grows with rows times rows.
    assert took < 5
