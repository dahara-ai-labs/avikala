"""The JSON Schema of ``corrections.json`` and its example, held to what the app
takes."""

import json
from importlib.resources import files
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from slm_ocr_app.corrections import MAX_ENTRIES, MAX_TEXT, RefusedError, check
from slm_ocr_app.shapes import CorrectionsFile
from slm_ocr_app.sources import AsRead
from slm_ocr_app.sources.recording import SAMPLES


def _packaged(name: str) -> Any:
    return json.loads(files("slm_ocr_app").joinpath(name).read_text("utf-8"))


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
    # What the shapes alone allow, the check of an entry refuses.
    with pytest.raises(RefusedError):
        check(read.corrections, AsRead(read.document, read.result, []), [])
