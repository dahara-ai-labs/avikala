"""The result contract: ``contracts/result.v1.schema.json``, its examples and the
Python types in ``avikala.result``."""

import json
import re
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from pydantic import ValidationError

from avikala.result import (
    SCHEMA_VERSION,
    Check,
    CheckState,
    ElementStatus,
    ElementType,
    Finding,
    FindingKind,
    PageUnit,
    Result,
    TextFormat,
)

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
SCHEMA_PATH = CONTRACTS / "result.v1.schema.json"
VALID = sorted((CONTRACTS / "examples" / "valid").glob("*.json"))
INVALID = CONTRACTS / "examples" / "invalid"


class SchemaRule(NamedTuple):
    """The one rule an invalid example breaks, and where the schema says so."""

    rule: str
    path: str
    keyword: str  # "not" for a property the schema rules out altogether


# Invalid examples the schema rejects on its own.
BREAKS_THE_SCHEMA = {
    "unknown-element-type": SchemaRule(
        "element types are a closed list", "$.elements[0].type", "enum"
    ),
    "unknown-field": SchemaRule(
        "objects take no other fields", "$.elements[0]", "additionalProperties"
    ),
    "missing-schema-version": SchemaRule(
        "a result states its version", "$", "required"
    ),
    "other-major-version": SchemaRule(
        "this file holds version 1 only", "$.schema_version", "enum"
    ),
    "no-pages": SchemaRule("a document has at least one page", "$.pages", "minItems"),
    "unknown-page-unit": SchemaRule(
        "a page is measured in points or pixels", "$.pages[0].unit", "enum"
    ),
    "zero-page-width": SchemaRule(
        "a page has a positive size", "$.pages[0].width", "exclusiveMinimum"
    ),
    "bounding-box-outside-page": SchemaRule(
        "a bounding box is in fractions of the page",
        "$.elements[0].bounding_box[2]",
        "maximum",
    ),
    "bounding-box-with-three-numbers": SchemaRule(
        "a bounding box is four numbers", "$.elements[0].bounding_box", "minItems"
    ),
    "confidence-above-one": SchemaRule(
        "confidence is in [0, 1]", "$.elements[0].confidence", "maximum"
    ),
    "succeeded-element-without-text": SchemaRule(
        "a succeeded element has text", "$.elements[0]", "required"
    ),
    "succeeded-element-with-error": SchemaRule(
        "a succeeded element has no error", "$.elements[0].error", "not"
    ),
    "failed-element-with-text": SchemaRule(
        "a failed element has no text", "$.elements[0].text", "not"
    ),
    "failed-element-without-error": SchemaRule(
        "a failed element has an error", "$.elements[0]", "required"
    ),
    "table-without-text-format": SchemaRule(
        "a table says its text format", "$.elements[0]", "required"
    ),
    "formula-in-html": SchemaRule(
        "a formula is LaTeX", "$.elements[0].text_format", "const"
    ),
    "paragraph-with-text-format": SchemaRule(
        "only tables, formulas and other have a text format",
        "$.elements[0].text_format",
        "not",
    ),
    "finding-of-unknown-kind": SchemaRule(
        "a producer writes only the kinds of its version", "$.findings[0].kind", "enum"
    ),
    "finding-of-a-part-not-read": SchemaRule(
        "a part that was not read says so by its element alone",
        "$.findings[0].kind",
        "enum",
    ),
    "finding-rows-without-element": SchemaRule(
        "rows are of an element's table", "$.findings[0]", "dependentRequired"
    ),
    "finding-element-without-page": SchemaRule(
        "an element is on a page", "$.findings[0]", "dependentRequired"
    ),
    "finding-reason-too-long": SchemaRule(
        "a reason has at most 1000 characters", "$.findings[0].reason", "maxLength"
    ),
    "finding-rule-too-long": SchemaRule(
        "a rule's name has at most 40 characters", "$.findings[0].rule", "maxLength"
    ),
    "finding-check-not-a-word": SchemaRule(
        "a check's name is a word", "$.findings[0].check", "pattern"
    ),
    "finding-without-reason": SchemaRule(
        "a finding says why in words", "$.findings[0]", "required"
    ),
    "finding-row-zero": SchemaRule(
        "rows are counted from 1", "$.findings[0].rows[0]", "minimum"
    ),
    "check-could-not-run-without-why": SchemaRule(
        "a check that could not run says why", "$.checks[0]", "required"
    ),
    "check-incomplete-without-why": SchemaRule(
        "a check that did not reach its end says why", "$.checks[0]", "required"
    ),
    "check-done-with-why": SchemaRule(
        "a check that is done gives no why", "$.checks[0].why", "not"
    ),
}

# Invalid examples that satisfy the schema, because JSON Schema cannot express
# the rule, and that the semantic check of the Python types rejects. The value is
# the message of that rule.
BREAKS_A_SEMANTIC_RULE = {
    "duplicate-element-id": "element IDs must be unique: 'e1'",
    "duplicate-reading-order": "reading-order positions must be unique: 0",
    "duplicate-page-number": (
        "pages must be numbered 1 to n in order: found page 1 where page 2 belongs"
    ),
    "page-numbers-not-from-one": (
        "pages must be numbered 1 to n in order: found page 7 where page 1 belongs"
    ),
    "pages-out-of-order": (
        "pages must be numbered 1 to n in order: found page 2 where page 1 belongs"
    ),
    "element-on-missing-page": (
        "element 'e1' is on page 2, which is not in the document"
    ),
    "bounding-box-x0-not-below-x1": "element 'e1': a bounding box needs x0 < x1",
    "bounding-box-y0-not-below-y1": "element 'e1': a bounding box needs y0 < y1",
    "finding-on-missing-element": (
        "a finding names element 'p1-9', which is not on page 1"
    ),
    "finding-on-missing-page": ("a finding is on page 2, which is not in the document"),
    "check-named-twice": "a check is listed once: 'lost_column'",
    "finding-of-a-check-that-could-not-run": (
        "a check that could not run has no finding: 'lost_column'"
    ),
}


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_schema_is_a_valid_draft_2020_12_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(schema)


def schema_validator() -> Validator:
    return Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


@pytest.mark.parametrize("path", VALID, ids=lambda path: path.stem)
def test_a_valid_example_satisfies_the_schema(path: Path) -> None:
    schema_validator().validate(load(path))


def test_every_invalid_example_is_named_with_the_rule_it_breaks() -> None:
    on_disk = {path.stem for path in INVALID.glob("*.json")}

    assert on_disk == BREAKS_THE_SCHEMA.keys() | BREAKS_A_SEMANTIC_RULE.keys()


@pytest.mark.parametrize("name", BREAKS_THE_SCHEMA)
def test_the_schema_rejects_an_example_for_the_one_rule_it_breaks(name: str) -> None:
    expected = BREAKS_THE_SCHEMA[name]

    errors = list(schema_validator().iter_errors(load(INVALID / f"{name}.json")))

    found = [(error.json_path, error.validator) for error in errors]
    assert found == [(expected.path, expected.keyword)], expected.rule


@pytest.mark.parametrize("name", BREAKS_A_SEMANTIC_RULE)
def test_a_semantic_rule_is_beyond_the_schema(name: str) -> None:
    schema_validator().validate(load(INVALID / f"{name}.json"))


def parse(body: object) -> Result:
    return Result.model_validate(body)


@pytest.mark.parametrize("path", VALID, ids=lambda path: path.stem)
def test_a_valid_example_survives_a_round_trip_through_the_types(path: Path) -> None:
    original = load(path)

    result = Result.model_validate_json(path.read_text(encoding="utf-8"))
    dumped = json.loads(result.model_dump_json())

    schema_validator().validate(dumped)
    assert dumped == original
    assert result.model_dump(mode="json") == original
    assert parse(original) == result


def from_a_newer_minor_version() -> dict[str, Any]:
    """A result with an element type and fields that version 1.0.0 does not have."""
    return {
        "schema_version": "1.7.0",
        "pages": [{"number": 1, "width": 612, "height": 792, "unit": "point"}],
        "markdown": "",
        "language": "en",
        "elements": [
            {
                "id": "e1",
                "type": "chart",
                "page": 1,
                "bounding_box": [0.1, 0.1, 0.9, 0.5],
                "reading_order": 0,
                "status": "succeeded",
                "text": "a,b\n1,2",
                "text_format": "markdown",
                "series": 2,
            }
        ],
    }


def test_a_consumer_reads_an_unknown_type_as_other_and_ignores_unknown_fields() -> None:
    result = parse(from_a_newer_minor_version())

    assert result.elements[0].type is ElementType.OTHER
    assert result.elements[0].text == "a,b\n1,2"
    dumped = result.model_dump(mode="json")
    assert "language" not in dumped
    assert "series" not in dumped["elements"][0]


def test_the_schema_holds_a_producer_to_the_current_version() -> None:
    errors = schema_validator().iter_errors(from_a_newer_minor_version())

    assert {(error.json_path, error.validator) for error in errors} >= {
        ("$", "additionalProperties"),
        ("$.schema_version", "enum"),
        ("$.elements[0]", "additionalProperties"),
        ("$.elements[0].type", "enum"),
    }


@pytest.mark.parametrize("version", ["2.0.0", "0.9.0", "1.0", "1.01.0", "v1.0.0"])
def test_the_types_read_version_1_only(version: str) -> None:
    body = from_a_newer_minor_version() | {"schema_version": version}

    with pytest.raises(ValidationError, match="schema_version"):
        parse(body)


# Rules only the producer's schema holds: a consumer reads past them (C9).
CONSUMERS_READ = {
    "unknown-element-type",
    "unknown-field",
    "finding-of-unknown-kind",
    "finding-of-a-part-not-read",
}


@pytest.mark.parametrize("name", BREAKS_THE_SCHEMA)
def test_the_types_reject_what_the_schema_rejects_except_what_is_newer(
    name: str,
) -> None:
    body = load(INVALID / f"{name}.json")

    if name in CONSUMERS_READ:
        parse(body)
    else:
        with pytest.raises(ValidationError):
            parse(body)


@pytest.mark.parametrize("name", BREAKS_A_SEMANTIC_RULE)
def test_the_semantic_check_rejects_an_example_for_the_one_rule_it_breaks(
    name: str,
) -> None:
    with pytest.raises(ValidationError) as raised:
        parse(load(INVALID / f"{name}.json"))

    messages = [error["msg"] for error in raised.value.errors()]
    assert messages == [f"Value error, {BREAKS_A_SEMANTIC_RULE[name]}"]


def test_an_integer_written_as_a_float_is_read_as_the_schema_reads_it() -> None:
    body = from_a_newer_minor_version() | {
        "schema_version": "1.0.0",
        "pages": [{"number": 1.0, "width": 612, "height": 792, "unit": "point"}],
    }

    assert parse(body).pages[0].number == 1


@pytest.mark.parametrize(
    "number", ["1", True, 1.5], ids=["a string", "a boolean", "a fraction"]
)
def test_only_a_whole_number_is_a_page_number(number: object) -> None:
    body = from_a_newer_minor_version() | {
        "pages": [{"number": number, "width": 612, "height": 792, "unit": "point"}]
    }

    with pytest.raises(ValidationError, match="number"):
        parse(body)


def test_a_result_cannot_be_changed_after_the_semantic_check() -> None:
    result = parse(load(CONTRACTS / "examples" / "valid" / "two-stage-pdf.json"))

    for items in (result.pages, result.elements):
        assert not hasattr(items, "append")
        assert not hasattr(items, "clear")
    with pytest.raises(ValidationError, match="frozen"):
        result.pages = ()


def one_of_each() -> dict[str, Any]:
    """A valid result: a succeeded paragraph, a succeeded table and a failed table."""
    paragraph: dict[str, Any] = {
        "id": "e1",
        "type": "paragraph",
        "layout_label": "text",
        "page": 1,
        "bounding_box": [0.1, 0.1, 0.9, 0.2],
        "reading_order": 0,
        "status": "succeeded",
        "text": "Totals follow.",
        "confidence": 0.9,
    }
    table: dict[str, Any] = {
        "id": "e2",
        "type": "table",
        "page": 1,
        "bounding_box": [0.1, 0.3, 0.9, 0.5],
        "reading_order": 1,
        "status": "succeeded",
        "text": "<table></table>",
        "text_format": "html",
    }
    failed: dict[str, Any] = {
        "id": "e3",
        "type": "table",
        "page": 1,
        "bounding_box": [0.1, 0.6, 0.9, 0.8],
        "reading_order": 2,
        "status": "failed",
        "error": {"message": "the engine did not answer"},
    }
    return {
        "schema_version": "1.0.0",
        "pages": [{"number": 1, "width": 612, "height": 792, "unit": "point"}],
        "markdown": "Totals follow.",
        "elements": [paragraph, table, failed],
    }


REMOVED = object()


class Edit(NamedTuple):
    """One change to the valid body: set the value at a path, or remove it."""

    at: tuple[str | int, ...]
    value: object = REMOVED


def edited(edit: Edit) -> dict[str, Any]:
    body = one_of_each()
    node: Any = body
    for key in edit.at[:-1]:
        node = node[key]
    if edit.value is REMOVED:
        del node[edit.at[-1]]
    else:
        node[edit.at[-1]] = edit.value
    return body


PAGE = ("pages", 0)
PARAGRAPH = ("elements", 0)
TABLE = ("elements", 1)
FAILED = ("elements", 2)
BOX = (*PARAGRAPH, "bounding_box")

# Each edit breaks one rule that the schema and the types must both hold.
BOTH_REJECT = {
    "a result states its version": Edit(("schema_version",)),
    "a result has pages": Edit(("pages",)),
    "a result has Markdown": Edit(("markdown",)),
    "a result has elements": Edit(("elements",)),
    "a page has a number": Edit((*PAGE, "number")),
    "a page has a width": Edit((*PAGE, "width")),
    "a page has a height": Edit((*PAGE, "height")),
    "a page has a unit": Edit((*PAGE, "unit")),
    "a page number is at least 1": Edit((*PAGE, "number"), 0),
    "a page width is positive": Edit((*PAGE, "width"), 0),
    "a page height is positive": Edit((*PAGE, "height"), 0),
    "an element has an ID": Edit((*PARAGRAPH, "id")),
    "an element has a type": Edit((*PARAGRAPH, "type")),
    "an element has a page": Edit((*PARAGRAPH, "page")),
    "an element has a bounding box": Edit(BOX),
    "an element has a reading-order position": Edit((*PARAGRAPH, "reading_order")),
    "an element has a status": Edit((*PARAGRAPH, "status")),
    "an element ID is not empty": Edit((*PARAGRAPH, "id"), ""),
    "a layout label is not empty": Edit((*PARAGRAPH, "layout_label"), ""),
    "an element's page is at least 1": Edit((*PARAGRAPH, "page"), 0),
    "a reading-order position is at least 0": Edit((*PARAGRAPH, "reading_order"), -1),
    "a box has no fewer than 4 numbers": Edit(BOX, [0.1, 0.1, 0.9]),
    "a box has no more than 4 numbers": Edit(BOX, [0.1, 0.1, 0.9, 0.2, 0.3]),
    "x0 is at least 0": Edit((*BOX, 0), -0.1),
    "y0 is at least 0": Edit((*BOX, 1), -0.1),
    "x1 is at most 1": Edit((*BOX, 2), 1.1),
    "y1 is at most 1": Edit((*BOX, 3), 1.1),
    "confidence is at least 0": Edit((*PARAGRAPH, "confidence"), -0.1),
    "confidence is at most 1": Edit((*PARAGRAPH, "confidence"), 1.1),
    "a succeeded element has text": Edit((*PARAGRAPH, "text")),
    "a succeeded element has no error": Edit((*PARAGRAPH, "error"), {"message": "no"}),
    "a paragraph has no text format": Edit((*PARAGRAPH, "text_format"), "markdown"),
    "a table has a text format": Edit((*TABLE, "text_format")),
    "a table is not LaTeX": Edit((*TABLE, "text_format"), "latex"),
    "a formula is not HTML": Edit((*TABLE, "type"), "formula"),
    "a failed element has an error": Edit((*FAILED, "error")),
    "a failed element has no text": Edit((*FAILED, "text"), ""),
    "a failed element has no text format": Edit((*FAILED, "text_format"), "html"),
    "a failed element has no confidence": Edit((*FAILED, "confidence"), 0.5),
    "an error has a message": Edit((*FAILED, "error", "message")),
    "an error message is not empty": Edit((*FAILED, "error", "message"), ""),
    "pages are an array": Edit(("pages",), {}),
    "Markdown is a string": Edit(("markdown",), 1),
    "elements are an array": Edit(("elements",), {}),
    "a page is an object": Edit(PAGE, "1"),
    "a page number is a whole number": Edit((*PAGE, "number"), 1.5),
    "a page width is a number": Edit((*PAGE, "width"), "612"),
    "a page height is a number": Edit((*PAGE, "height"), "792"),
    "an element is an object": Edit(PARAGRAPH, "e1"),
    "an element ID is a string": Edit((*PARAGRAPH, "id"), 1),
    "a layout label is a string": Edit((*PARAGRAPH, "layout_label"), 1),
    "an element's page is a whole number": Edit((*PARAGRAPH, "page"), 1.5),
    "a reading-order position is a whole number": Edit(
        (*PARAGRAPH, "reading_order"), 0.5
    ),
    "a bounding box is an array": Edit(BOX, "0011"),
    "a box holds numbers": Edit((*BOX, 0), "0.1"),
    "text is a string": Edit((*PARAGRAPH, "text"), 1),
    "confidence is a number": Edit((*PARAGRAPH, "confidence"), "0.9"),
    "an error is an object": Edit((*FAILED, "error"), "timeout"),
    "an error message is a string": Edit((*FAILED, "error", "message"), 1),
}


def test_the_body_the_edits_start_from_is_accepted_by_both() -> None:
    schema_validator().validate(one_of_each())
    parse(one_of_each())


@pytest.mark.parametrize("rule", BOTH_REJECT)
def test_the_schema_and_the_types_both_reject(rule: str) -> None:
    edit = BOTH_REJECT[rule]
    body = edited(edit)

    # One error, so that the schema cannot lean on a second rule.
    assert len(list(schema_validator().iter_errors(body))) == 1
    with pytest.raises(ValidationError) as raised:
        parse(body)
    # Rejected at the page or element edited, not later by the semantic check.
    place = edit.at[:2]
    assert [error["loc"][: len(place)] for error in raised.value.errors()] == [place]


@pytest.mark.parametrize(
    "edit",
    [Edit((*TABLE, "text_format")), Edit((*TABLE, "text_format"), "markdown")],
    ids=["no text format", "Markdown"],
)
def test_a_formula_is_latex_and_says_so(edit: Edit) -> None:
    body = edited(edit)
    body["elements"][1]["type"] = "formula"

    assert not schema_validator().is_valid(body)
    with pytest.raises(ValidationError, match="latex"):
        parse(body)


# JSON has no NaN or infinity, so this is a rule of the types alone.
@pytest.mark.parametrize("value", [float("nan"), float("inf")], ids=["NaN", "infinity"])
@pytest.mark.parametrize("size", ["width", "height"])
def test_the_types_read_finite_numbers_only(size: str, value: float) -> None:
    with pytest.raises(ValidationError, match="finite"):
        parse(edited(Edit((*PAGE, size), value)))


def definitions() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["$defs"]


def test_the_types_and_the_schema_hold_the_same_closed_lists() -> None:
    defs = definitions()
    element = defs["element"]["properties"]

    assert list(ElementType) == defs["element_type"]["enum"]
    assert list(ElementStatus) == element["status"]["enum"]
    assert list(TextFormat) == element["text_format"]["enum"]
    assert list(PageUnit) == defs["page"]["properties"]["unit"]["enum"]


def test_the_types_write_a_version_the_schema_accepts() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    written = schema["properties"]["schema_version"]["enum"]

    assert SCHEMA_VERSION in written
    assert all(version.endswith(".0") for version in written)


def test_a_consumer_accepts_any_patch() -> None:
    assert parse(edited(Edit(("schema_version",), "1.0.7"))).schema_version == "1.0.7"


def test_the_schema_closes_every_object() -> None:
    objects: list[dict[str, Any]] = []

    def collect(node: dict[str, Any]) -> dict[str, Any]:
        if node.get("type") == "object":
            objects.append(node)
        return node

    json.loads(SCHEMA_PATH.read_text(encoding="utf-8"), object_hook=collect)

    assert objects
    assert all(node.get("additionalProperties") is False for node in objects)


def test_the_valid_examples_use_every_element_type() -> None:
    used = {
        element.type
        for path in VALID
        for element in Result.model_validate_json(path.read_bytes()).elements
    }

    assert used == set(ElementType)


def test_the_readme_describes_every_element_type() -> None:
    readme = (CONTRACTS / "README.md").read_text(encoding="utf-8")

    described = re.findall(r"^\| `([a-z_]+)` \|", readme, flags=re.MULTILINE)

    assert described == list(ElementType)


# The examples that were there before 1.1.0.
FROM_1_0_0 = [
    "blank-page",
    "partial-with-failed-elements",
    "single-stage-image",
    "two-stage-pdf",
]


@pytest.mark.parametrize("name", FROM_1_0_0)
def test_a_result_of_1_0_0_stays_valid_and_gains_nothing(name: str) -> None:
    path = CONTRACTS / "examples" / "valid" / f"{name}.json"
    original = load(path)

    schema_validator().validate(original)
    result = parse(original)

    assert original["schema_version"] == "1.0.0"
    assert (result.findings, result.checks) == ((), ())
    assert not {"findings", "checks"} & result.model_dump(mode="json").keys()


def test_the_types_write_the_newest_version_the_schema_lists() -> None:
    versions = load(SCHEMA_PATH)["properties"]["schema_version"]["enum"]

    assert versions == ["1.0.0", "1.1.0"]
    assert versions[-1] == SCHEMA_VERSION


def test_the_types_hold_the_kinds_and_states_of_the_schema() -> None:
    definitions = load(SCHEMA_PATH)["$defs"]

    kinds = definitions["finding"]["properties"]["kind"]["enum"]
    states = definitions["check"]["properties"]["state"]["enum"]

    assert kinds == [kind.value for kind in FindingKind]
    assert states == [state.value for state in CheckState]


def test_the_types_hold_every_field_of_a_finding_and_of_a_check() -> None:
    definitions = load(SCHEMA_PATH)["$defs"]

    assert list(definitions["finding"]["properties"]) == list(Finding.model_fields)
    assert list(definitions["check"]["properties"]) == list(Check.model_fields)


def test_a_consumer_takes_a_check_and_a_rule_it_does_not_know() -> None:
    body = load(CONTRACTS / "examples" / "valid" / "findings-and-checks.json")
    body["findings"][0] |= {"check": "newer", "rule": "newer_rule", "score": 0.5}
    body["checks"].append({"id": "newer", "state": "done"})

    result = parse(body)

    assert result.findings[0].check == "newer"
    assert "score" not in result.model_dump(mode="json")["findings"][0]


def test_a_consumer_reads_an_unknown_kind_of_finding_as_doubtful() -> None:
    result = parse(load(INVALID / "finding-of-unknown-kind.json"))

    assert result.findings[0].kind is FindingKind.DOUBTFUL
    assert result.findings[0].reason


def test_a_finding_about_the_whole_document_names_no_page() -> None:
    body = load(CONTRACTS / "examples" / "valid" / "findings-and-checks.json")

    result = parse(body)

    assert result.findings[0].page is None
    assert "page" not in result.model_dump(mode="json")["findings"][0]


@pytest.mark.parametrize(
    "named",
    [
        {"element": "p1-1"},
        {"element": "p1-1", "table": 1},
        {"element": "p1-1", "rows": [1]},
        {"element": "p1-1", "columns": [1]},
        {"element": "p1-1", "missing_after": 0},
        {"table": 1},
        {"rows": [1]},
        {"columns": [1]},
    ],
    ids=lambda named: "-".join(named),
)
def test_a_finding_without_a_page_names_no_place(named: dict[str, object]) -> None:
    body = load(CONTRACTS / "examples" / "valid" / "findings-and-checks.json")
    body["findings"][0] |= named

    assert list(schema_validator().iter_errors(body))
    with pytest.raises(ValidationError):
        parse(body)


def test_the_schema_bounds_the_lists_and_every_text_of_them() -> None:
    schema = load(SCHEMA_PATH)
    definitions = schema["$defs"]
    finding = definitions["finding"]["properties"]

    assert schema["properties"]["findings"]["maxItems"] == 5000
    assert schema["properties"]["checks"]["maxItems"] == 100
    assert definitions["word"]["maxLength"] == 40
    assert definitions["numbers"]["maxItems"] == 1000
    for name in ("found", "expected", "reason"):
        assert finding[name]["maxLength"] == 1000
    assert definitions["check"]["properties"]["why"]["maxLength"] == 1000


@pytest.mark.parametrize(
    ("where", "value"),
    [
        ("reason", "a" * 1001),
        ("found", "a" * 1001),
        ("expected", "a" * 1001),
        ("check", "a" * 41),
        ("rows", [1] * 1001),
    ],
)
def test_the_types_hold_the_bounds_of_a_finding(where: str, value: object) -> None:
    body = load(CONTRACTS / "examples" / "valid" / "findings-and-checks.json")
    body["findings"][1][where] = value

    assert list(schema_validator().iter_errors(body))
    with pytest.raises(ValidationError, match=where):
        parse(body)


@pytest.mark.parametrize(("where", "least"), [("findings", 5001), ("checks", 101)])
def test_the_types_hold_the_bounds_of_the_lists(where: str, least: int) -> None:
    body = load(CONTRACTS / "examples" / "valid" / "findings-and-checks.json")
    one = body[where][0]
    body[where] = [
        one | ({"id": f"c{n}"} if where == "checks" else {}) for n in range(least)
    ]

    with pytest.raises(ValidationError, match=where):
        parse(body)


@pytest.mark.parametrize("field", ["table", "rows", "columns", "missing_after"])
def test_a_place_inside_a_table_needs_the_element(field: str) -> None:
    body = load(CONTRACTS / "examples" / "valid" / "findings-and-checks.json")
    body["findings"][3][field] = [1] if field in ("rows", "columns") else 1

    assert list(schema_validator().iter_errors(body))
    with pytest.raises(ValidationError, match="element"):
        parse(body)
