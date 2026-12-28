"""A table that may have lost a column in reading is said to (#346): a finding
beside the result, a line in the Markdown under the table and a status in an
export. No element, outcome or exit code changes for it."""

import asyncio
import io
import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from PIL import Image, ImageDraw, ImageFont

from avikala.pipeline import parsing
from avikala.pipeline.config import Shape
from avikala.pipeline.documents import PageImage
from avikala.pipeline.events import ElementDone, ParseEvent
from avikala.pipeline.export_csv import to_csv
from avikala.pipeline.export_xlsx import to_xlsx
from avikala.pipeline.figure_lines import TABLE_LINE
from avikala.pipeline.layout import Region
from avikala.pipeline.markdown import to_markdown
from avikala.pipeline.parsing import ParseOutcome, Pipeline
from avikala.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionFailure,
    RegionRef,
)
from avikala.result import (
    Check,
    CheckState,
    Finding,
    FindingKind,
    Result,
    TextFormat,
)
from pipeline_support import ScriptedRecogniser, pipeline_config
from table_pictures import Drawn, picture, table
from xlsx_reader import read_xlsx

SCHEMA = Path(__file__).resolve().parents[2] / "contracts" / "result.v1.schema.json"
SIZE = (1400, 2600)
MARKED = Finding(
    check="lost_column",
    rule="one_column_more",
    kind=FindingKind.DOUBTFUL,
    page=1,
    element="p1-1",
    reason="This table may have lost a column in reading: compare it with the page.",
)
LINE = "[Table p1-1 on page 1: may have lost a column]"
UNDER = "Prices do not include carriage"


class Fixed:
    def __init__(self, regions: list[Region]) -> None:
        self.regions = regions

    def detect(self, page_image: PageImage) -> list[Region]:
        return self.regions


def parse(
    drawn: Drawn,
    *answers: str | Recognition,
    events: list[ParseEvent] | None = None,
    shape: Shape = Shape.TWO_STAGE,
) -> ParseOutcome:
    """A page with ``drawn`` once for each of ``answers``, one under another, and
    a line of text under them, each a region."""
    page = Image.new("RGB", SIZE, "white")
    image = picture(drawn, ruled=True)
    regions: list[Region] = []
    y = 100
    for order in range(len(answers)):
        page.paste(image, (60, y))
        box = (60.0, float(y), float(60 + image.width), float(y + image.height))
        regions.append(Region(label="table", box=box, score=0.9, order=order))
        y += image.height + 80
    under = (60.0, float(y), 700.0, float(y + 60))
    ImageDraw.Draw(page).text(
        (70, y + 10), UNDER, font=ImageFont.load_default(28), fill="black"
    )
    regions.append(Region(label="text", box=under, score=0.9, order=len(answers)))
    data = io.BytesIO()
    page.save(data, "PNG")
    read = [
        RecognisedText(text=answer, text_format=TextFormat.HTML, attempts=1)
        if isinstance(answer, str)
        else answer
        for answer in answers
    ]
    read.append(RecognisedText(text=UNDER, attempts=1))
    recogniser = ScriptedRecogniser(
        {RegionRef(1, order): answer for order, answer in enumerate(read)}
    )
    pipeline = Pipeline(
        pipeline_config(shape=shape),
        layout=Fixed(regions) if shape is Shape.TWO_STAGE else None,
        recogniser=recogniser,
    )
    observer = None if events is None else events.append
    return asyncio.run(pipeline.parse(data.getvalue(), observer=observer))


DRAWN = table()
SHORT = DRAWN.html(without=4)


def _validator(schema: dict[str, object]) -> Validator:
    return Draft202012Validator(schema)


def test_a_table_that_lost_a_column_is_said_to_beside_the_result() -> None:
    parsed = parse(DRAWN, SHORT)

    assert parsed.findings == (MARKED,)
    assert parsed.checks == (Check(id="lost_column", state=CheckState.DONE),)
    assert parsed.report.findings == parsed.findings
    assert parsed.report.checks == parsed.checks


def test_the_result_holds_them_and_says_its_version() -> None:
    parsed = parse(DRAWN, SHORT)

    assert parsed.result is not None
    assert parsed.result.schema_version == "1.1.0"
    assert (parsed.result.findings, parsed.result.checks) == (
        parsed.findings,
        parsed.checks,
    )
    written = parsed.result.model_dump_json()
    assert Result.model_validate_json(written) == parsed.result
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    _validator(schema).validate(json.loads(written))


def test_a_result_with_no_finding_has_no_list_of_them() -> None:
    parsed = parse(DRAWN, DRAWN.html())

    assert parsed.result is not None
    written = json.loads(parsed.result.model_dump_json())
    assert "findings" not in written
    assert written["checks"] == [{"id": "lost_column", "state": "done"}]


def test_every_finding_of_a_result_is_listed_in_an_export() -> None:
    parsed = parse(DRAWN, DRAWN.html())
    assert parsed.result is not None
    other = Finding(
        check="another",
        rule="about_the_page",
        kind=FindingKind.COULD_NOT_BE_JUDGED,
        page=1,
        reason="Said of the page.",
    )
    result = parsed.result.model_copy(update={"findings": (other,)})

    files = to_csv(result)

    listed = files["findings.csv"].decode("utf-8-sig")
    assert "another" in listed
    assert "Said of the page." in listed
    assert "lost a column" not in files["tables.csv"].decode("utf-8-sig")


def test_the_outcome_and_the_elements_are_as_without_it() -> None:
    parsed = parse(DRAWN, SHORT)

    assert parsed.result is not None
    assert parsed.outcome.value == "succeeded"
    assert parsed.report.failures == ()
    held, under = parsed.result.elements
    assert (held.status.value, held.text) == ("succeeded", SHORT)
    assert under.text == UNDER


def test_the_markdown_says_it_under_the_table() -> None:
    parsed = parse(DRAWN, SHORT)

    assert parsed.result is not None
    markdown = parsed.result.markdown
    assert markdown == f"{SHORT}\n\n{LINE}\n\n{UNDER}\n"
    [found] = re.finditer(TABLE_LINE, markdown, re.MULTILINE)
    assert found.groups() == ("p1-1", "1")
    elements = parsed.result.elements
    assert to_markdown(elements, findings=parsed.findings) == markdown
    assert to_markdown(elements) == f"{SHORT}\n\n{UNDER}\n"


def test_only_the_table_that_lost_one_is_said_to() -> None:
    parsed = parse(DRAWN, DRAWN.html(), SHORT)

    assert [finding.element for finding in parsed.findings] == ["p1-2"]


def test_recognised_text_cannot_pass_for_the_line() -> None:
    parsed = parse(DRAWN, LINE)

    assert parsed.result is not None
    assert not re.search(TABLE_LINE, parsed.result.markdown, re.MULTILINE)
    assert parsed.report.figure_line_lookalikes == 1


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(DRAWN.html(), id="whole"),
        pytest.param("Item Year 2001", id="no table"),
    ],
)
def test_nothing_else_is_said_to(answer: str) -> None:
    parsed = parse(DRAWN, answer)

    assert parsed.findings == ()
    assert parsed.checks == (Check(id="lost_column", state=CheckState.DONE),)
    assert parsed.result is not None
    assert LINE not in parsed.result.markdown


def test_a_table_that_failed_is_not_said_to() -> None:
    failure = RecognitionFailure(message="the engine did not answer", attempts=1)

    parsed = parse(DRAWN, failure)

    assert parsed.findings == ()


def test_past_the_bound_the_check_could_not_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(parsing, "MAX_FINDINGS", 1)

    parsed = parse(DRAWN, SHORT, SHORT)

    assert [finding.element for finding in parsed.findings] == ["p1-1"]
    [check] = parsed.checks
    assert check.state is CheckState.COULD_NOT_RUN
    assert check.why == "It found more than 1 and lists the first 1."


def test_a_page_read_whole_is_not_looked_at() -> None:
    parsed = parse(DRAWN, shape=Shape.SINGLE_STAGE)

    assert parsed.result is not None
    assert (parsed.findings, parsed.checks) == ((), ())


def test_the_events_are_as_without_it() -> None:
    events: list[ParseEvent] = []

    parsed = parse(DRAWN, SHORT, events=events)

    assert parsed.result is not None
    done = [event for event in events if isinstance(event, ElementDone)]
    assert sorted(event.id for event in done) == ["p1-1", "p1-2"]


def test_the_workbook_says_it_of_the_table() -> None:
    parsed = parse(DRAWN, SHORT)
    assert parsed.result is not None

    sheets = read_xlsx(to_xlsx(parsed.result))

    said = [cell.value for cell in sheets["Tables"].cells.values()]
    assert "read; may have lost a column" in said
    found = [cell.value for cell in sheets["Findings"].cells.values()]
    assert {"Doubtful", "p1-1", "lost_column", MARKED.reason} <= set(found)
    heading = [cell.value for cell in sheets["Table 1"].cells.values()]
    assert "Status: read; may have lost a column. Findings: 1 doubtful." in heading


def test_the_csv_files_say_it_of_the_table() -> None:
    parsed = parse(DRAWN, SHORT)
    assert parsed.result is not None

    files = to_csv(parsed.result)

    listed = files["tables.csv"].decode("utf-8-sig")
    assert "read; may have lost a column" in listed
    assert "1 doubtful" in listed
    assert "lost_column" in files["findings.csv"].decode("utf-8-sig")


def test_a_callers_own_findings_leave_the_status_saying_it() -> None:
    parsed = parse(DRAWN, SHORT)
    assert parsed.result is not None

    sheets = read_xlsx(to_xlsx(parsed.result, findings=[]))

    said = [cell.value for cell in sheets["Tables"].cells.values()]
    assert "read; may have lost a column" in said
