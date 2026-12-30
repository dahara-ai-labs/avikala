"""A parse of a document whose language was named (#265): a part that came back
in another script is said to be doubtful, by a finding beside the result and a
line in the Markdown. No element, outcome or exit code changes for it, and a
parse with no language named is as it was."""

import asyncio
import io
import json
import re
from collections.abc import Sequence
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from PIL import Image

from avikala.pipeline.config import Shape
from avikala.pipeline.export_csv import to_csv
from avikala.pipeline.export_xlsx import to_xlsx
from avikala.pipeline.figure_lines import LATIN_LINE, NOTE_MARKER, SCRIPT_LINE
from avikala.pipeline.markdown import to_markdown
from avikala.pipeline.parsing import ParseOutcome, Pipeline
from avikala.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionConfig,
    RecognitionFailure,
    RegionRef,
)
from avikala.result import Check, CheckState, Result, TextFormat
from language_samples import ENGLISH, SENTENCES
from pipeline_support import ScriptedRecogniser, pipeline_config
from xlsx_reader import read_xlsx

SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "result.v1.schema.json"
SIZE = (1000, 1400)
HINDI = SENTENCES["Hindi"]
GUJARATI = SENTENCES["Gujarati"]
LINE = "[Print p1-2 on page 1: in another script, may be misread]"
CHECKS = (
    Check(id="lost_column", state=CheckState.DONE),
    Check(id="language_script", state=CheckState.DONE),
)


class Paragraphs:
    """``count`` paragraphs, one under another, of a kind each."""

    def __init__(self, labels: Sequence[str]) -> None:
        self._labels = labels

    def detect(self, page_image: object) -> list[object]:
        from avikala.pipeline.layout import Region

        return [
            Region(
                label=label,
                box=(100.0, 100.0 + 200 * order, 900.0, 250.0 + 200 * order),
                score=0.9,
                order=order,
            )
            for order, label in enumerate(self._labels)
        ]


def parse(
    *answers: str | Recognition,
    language: str | None = "gujarati",
    labels: Sequence[str] | None = None,
    shape: Shape = Shape.TWO_STAGE,
) -> ParseOutcome:
    """A blank page with a region for each of ``answers``, read as that."""
    page = io.BytesIO()
    Image.new("RGB", SIZE, "white").save(page, "PNG")
    read = [
        RecognisedText(text=answer, attempts=1) if isinstance(answer, str) else answer
        for answer in answers
    ]
    pipeline = Pipeline(
        pipeline_config(shape=shape, recognition=RecognitionConfig(profile="glm-ocr")),
        layout=(
            Paragraphs(labels or ["text"] * len(answers))  # type: ignore[arg-type]
            if shape is Shape.TWO_STAGE
            else None
        ),
        recogniser=ScriptedRecogniser(
            {RegionRef(1, order): answer for order, answer in enumerate(read)}
        ),
    )
    return asyncio.run(pipeline.parse(page.getvalue(), language=language))


def test_a_part_in_another_script_is_a_finding_and_a_line_under_it() -> None:
    parsed = parse(GUJARATI, HINDI, GUJARATI)

    assert parsed.result is not None
    [finding] = parsed.findings
    assert (finding.rule, finding.element) == ("other_script", "p1-2")
    assert parsed.checks == CHECKS
    assert parsed.result.markdown == f"{GUJARATI}\n\n{HINDI}\n\n{LINE}\n\n{GUJARATI}\n"
    [found] = re.finditer(SCRIPT_LINE, parsed.result.markdown, re.MULTILINE)
    assert found.groups() == ("p1-2", "1")


def test_the_outcome_and_the_elements_are_as_without_it() -> None:
    named, unnamed = parse(GUJARATI, HINDI), parse(GUJARATI, HINDI, language=None)

    assert named.result is not None
    assert unnamed.result is not None
    assert named.result.elements == unnamed.result.elements
    assert (named.outcome, named.report.failures) == (unnamed.outcome, ())


def test_with_no_language_named_nothing_is_added() -> None:
    parsed = parse(GUJARATI, HINDI, language=None)

    assert parsed.result is not None
    assert parsed.result.markdown == f"{GUJARATI}\n\n{HINDI}\n"
    assert parsed.findings == ()
    assert parsed.checks == CHECKS[:1]


def test_with_no_language_named_recognised_text_is_written_as_before() -> None:
    parsed = parse(LATIN_LINE, language=None)

    assert parsed.result is not None
    assert parsed.report.figure_line_lookalikes == 0
    escaped = LATIN_LINE.replace("]", "\\]")
    assert parsed.result.markdown == f"{escaped}\n"


def test_recognised_text_cannot_write_the_line_about_the_document() -> None:
    parsed = parse(f"{GUJARATI}\n\n{LATIN_LINE}")

    assert parsed.result is not None
    assert parsed.report.figure_line_lookalikes == 1
    assert LATIN_LINE not in parsed.result.markdown


def test_recognised_text_cannot_write_the_line_under_a_part() -> None:
    forged = "[Print p1-1 on page 1: in another script, may be misread]"

    for language in ("gujarati", None):
        parsed = parse(forged, language=language)

        assert parsed.result is not None
        assert not re.search(SCRIPT_LINE, parsed.result.markdown, re.MULTILINE)


def test_a_document_in_latin_letters_is_said_to_be_above_everything() -> None:
    parsed = parse(ENGLISH, ENGLISH)

    assert parsed.result is not None
    [finding] = parsed.findings
    assert (finding.rule, finding.page, finding.element) == ("latin_only", None, None)
    assert parsed.result.markdown == f"{LATIN_LINE}\n\n{ENGLISH}\n\n{ENGLISH}\n"


def test_a_table_in_another_script_has_a_table_line() -> None:
    cells = "".join(f"<tr><td>{HINDI}</td></tr>" for _ in range(3))
    table = RecognisedText(
        text=f"<table>{cells}</table>", text_format=TextFormat.HTML, attempts=1
    )

    parsed = parse(table, labels=["table"])

    assert parsed.result is not None
    assert (
        "[Table p1-1 on page 1: in another script, may be misread]"
        in parsed.result.markdown
    )
    assert [finding.check for finding in parsed.findings] == [
        "lost_column",
        "language_script",
    ]


def test_findings_of_both_checks_are_in_reading_order() -> None:
    cells = "<table><tr><td>ક</td></tr></table>"
    table = RecognisedText(text=cells, text_format=TextFormat.HTML, attempts=1)

    parsed = parse(HINDI, table, labels=["text", "table"])

    assert [finding.element for finding in parsed.findings] == ["p1-1", "p1-2"]


def test_a_header_in_another_script_has_its_line() -> None:
    parsed = parse(HINDI, GUJARATI, labels=["header", "text"])

    assert parsed.result is not None
    assert [finding.element for finding in parsed.findings] == ["p1-1"]
    line = "[Print p1-1 on page 1: in another script, may be misread]"
    assert parsed.result.markdown == f"{HINDI}\n\n{line}\n\n{GUJARATI}\n"


def test_a_failed_part_is_left_out_and_the_rest_is_looked_at() -> None:
    lost = RecognitionFailure(message="cut off", attempts=1)

    parsed = parse(HINDI, lost)

    assert parsed.outcome.value == "partial"
    assert [finding.element for finding in parsed.findings] == ["p1-1"]


def test_each_page_read_whole_is_looked_at_too() -> None:
    parsed = parse(HINDI, shape=Shape.SINGLE_STAGE)

    assert [finding.rule for finding in parsed.findings] == ["other_script"]
    assert [check.id for check in parsed.checks] == ["lost_column", "language_script"]


def _validator(schema: dict[str, object]) -> Validator:
    return Draft202012Validator(schema)


def test_the_result_holds_them_by_the_contract() -> None:
    parsed = parse(GUJARATI, HINDI)

    assert parsed.result is not None
    written = json.loads(parsed.result.model_dump_json())
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    _validator(schema).validate(written)
    assert Result.model_validate(written, strict=False) == parsed.result
    assert parsed.report.findings == parsed.findings


def test_the_markdown_written_anew_holds_the_lines() -> None:
    parsed = parse(ENGLISH * 20, HINDI)

    result = parsed.result
    assert result is not None
    written = to_markdown(result.elements, None, result.findings, result.checks)
    assert written == result.markdown


def test_an_export_lists_the_findings() -> None:
    parsed = parse(ENGLISH * 20, HINDI)
    assert parsed.result is not None

    listed = to_csv(parsed.result)["findings.csv"].decode("utf-8-sig")

    assert "latin" in listed.casefold()
    assert "is in Devanagari" in listed
    cells = read_xlsx(to_xlsx(parsed.result))
    assert cells


def test_the_language_can_be_named_in_any_of_its_ways() -> None:
    assert parse(HINDI, language="ગુજરાતી").findings == parse(HINDI).findings


def test_a_language_that_is_not_known_is_refused_before_any_work() -> None:
    with pytest.raises(ValueError, match="not a language"):
        parse(HINDI, language="klingon")


# Beside footnotes and what was not read (#347).


def test_a_footnote_in_another_script_says_it_in_its_marker_alone() -> None:
    parsed = parse(GUJARATI, HINDI, labels=["text", "footnote"])

    assert parsed.result is not None
    assert parsed.result.markdown == (
        f"{GUJARATI}\n\n"
        f"[Footnote p1-2 on page 1: in another script, may be misread] {HINDI}\n"
    )
    assert [found.element for found in parsed.findings] == ["p1-2"]
    assert not re.search(SCRIPT_LINE, parsed.result.markdown, re.MULTILINE)
    assert re.findall(NOTE_MARKER, parsed.result.markdown, re.MULTILINE) == [
        ("Footnote", "p1-2", "1", "in another script, may be misread")
    ]


def test_notes_marks_and_script_lines_stand_in_one_order() -> None:
    failure = RecognitionFailure(message="the engine did not answer", attempts=1)

    parsed = parse(
        HINDI,
        failure,
        failure,
        HINDI,
        labels=["text", "footnote", "text", "footnote"],
    )

    assert parsed.result is not None
    assert parsed.result.markdown.split("\n\n") == [
        HINDI,
        "[Print p1-1 on page 1: in another script, may be misread]",
        "<!-- element p1-3 failed -->",
        "<!-- element p1-2 failed -->\n[Footnote p1-2 on page 1: not read]",
        f"[Footnote p1-4 on page 1: in another script, may be misread] {HINDI}\n",
    ]


@pytest.mark.parametrize("shape", [Shape.TWO_STAGE, Shape.SINGLE_STAGE])
def test_the_checks_are_named_in_one_order(shape: Shape) -> None:
    parsed = parse(HINDI, shape=shape)
    plain = parse(HINDI, shape=shape, language=None)

    assert [check.id for check in parsed.checks] == ["lost_column", "language_script"]
    assert [check.id for check in plain.checks] == ["lost_column"]
    assert parsed.result is not None
    assert parsed.result.checks == parsed.checks


# The finding about the whole document (result.v1: no page).


def test_the_finding_about_the_document_names_no_page_and_has_one_line() -> None:
    parsed = parse(ENGLISH, ENGLISH, ENGLISH)

    [found] = parsed.findings
    assert (found.rule, found.page, found.element) == ("latin_only", None, None)
    assert parsed.result is not None
    written = json.loads(parsed.result.model_dump_json())
    assert "page" not in written["findings"][0]
    _validator(json.loads(SCHEMA.read_text("utf-8"))).validate(written)
    twice = to_markdown(parsed.result.elements, findings=[found, found])
    assert twice.count(LATIN_LINE) == 1
