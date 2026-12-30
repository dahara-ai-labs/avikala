"""The JSON Schema of ``corrections.json`` and its example, held to what the app
takes."""

import json
from importlib.resources import files
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from avikala_app.corrections import MAX_ENTRIES, MAX_TEXT, RefusedError, check
from avikala_app.shapes import CorrectionsFile, Page
from avikala_app.sources import AsRead
from avikala_app.sources.recording import SAMPLES


def _packaged(name: str) -> Any:
    return json.loads(files("avikala_app").joinpath(name).read_text("utf-8"))


SCHEMA = _packaged("corrections.schema.json")
EXAMPLE = _packaged("corrections.example.json")


def _wrong(file: Any) -> list[str]:
    """What the schema holds against ``file``."""
    validator: Any = Draft202012Validator(SCHEMA)
    return [error.message for error in validator.iter_errors(file)]


def test_the_schema_is_one() -> None:
    Draft202012Validator.check_schema(SCHEMA)


def test_the_example_and_the_sample_s_file_are_of_the_schema_and_the_app() -> None:
    sample = json.loads((SAMPLES / "statement" / "corrections.json").read_text("utf-8"))
    for file in (EXAMPLE, sample):
        assert _wrong(file) == []
        CorrectionsFile.model_validate_json(json.dumps(file), strict=True)
    # One entry of each sort.
    assert [
        next(name for name in ("place", "row_added", "finding") if name in entry)
        for entry in EXAMPLE["corrections"]
    ] == ["place", "place", "row_added", "finding"]


def test_the_schema_holds_the_app_s_bounds() -> None:
    corrections = SCHEMA["properties"]["corrections"]
    assert corrections["maxItems"] == MAX_ENTRIES
    assert SCHEMA["$defs"]["text"]["maxLength"] == MAX_TEXT


def _with(**fields: Any) -> dict[str, Any]:
    return {**EXAMPLE, **fields}


def _entry(at: int, **fields: Any) -> dict[str, Any]:
    entries = list(EXAMPLE["corrections"])
    entries[at] = {**entries[at], **fields}
    return _with(corrections=entries)


def _document_of_the_example() -> AsRead:
    """One that holds every place the example names, so that the example itself
    is taken, and a change to it is refused for what was changed."""
    cell = {"row": 4, "column": 3, "text": "964.50"}
    table = {"rows": 6, "columns": 3, "header_rows": 1, "cells": [cell]}
    box = [0.0, 0.0, 1.0, 0.5]
    page = Page.model_validate(
        {
            "number": 1,
            "elements": [
                {
                    "id": "p1-3",
                    "type": "table",
                    "box": box,
                    "status": "succeeded",
                    "blocks": [{"kind": "table", "table": table}],
                },
                {
                    "id": "p1-4",
                    "type": "paragraph",
                    "box": box,
                    "status": "failed",
                    "blocks": [],
                },
            ],
            "findings": [
                {
                    "id": EXAMPLE["corrections"][3]["finding"],
                    "check": "reading",
                    "kind": "failed",
                    "page": 1,
                    "reason": "This part could not be read.",
                }
            ],
        }
    )
    return AsRead(EXAMPLE["document"], EXAMPLE["result"], [page])


@pytest.mark.parametrize(
    "file",
    [
        _with(schema_version="2.0.0"),
        _with(document="statement.pdf"),
        _with(revision=0),
        _with(revision=None),
        _with(history=[]),
        _entry(0, read=None),
        _entry(0, place={"element": "p1-3", "block": 1, "row": 4}),
        _entry(0, place={"element": "p1-3", "block": 0}),
        _entry(2, row_added={"id": "a 1", "element": "p1-3", "block": 1, "before": 4}),
        _entry(2, now="12 March"),
        _entry(3, looked_at=False),
        _entry(3, now="x"),
    ],
    ids=[
        "another version",
        "no hash",
        "revision zero",
        "a null",
        "a history",
        "a null in an entry",
        "a row without its column",
        "block zero",
        "an ID of other letters",
        "a row that is a text",
        "not looked at",
        "two sorts in one",
    ],
)
def test_neither_the_schema_nor_the_app_takes_another_shape(
    file: dict[str, Any],
) -> None:
    assert _wrong(file)
    try:
        read = CorrectionsFile.model_validate_json(json.dumps(file), strict=True)
    except ValidationError:
        return
    # What the shapes alone allow, the check of an entry refuses. It is held to
    # the document the places are of, so that it is refused for what is wrong
    # with it and not for naming nothing.
    document = _document_of_the_example()
    check(CorrectionsFile.model_validate(EXAMPLE).corrections, document, [])
    with pytest.raises(RefusedError) as refused:
        check(read.corrections, document, [])
    said = [one.why for one in refused.value.refused or []]
    assert said == ["The added row is not named as the app names one."]
