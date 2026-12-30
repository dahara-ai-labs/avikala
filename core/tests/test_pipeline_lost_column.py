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

from avikala.pipeline import parsing, table_columns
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
    RecognitionConfig,
    RecognitionFailure,
    RegionRef,
)
from avikala.pipeline.table_columns import NotSeen
from avikala.result import (
    Check,
    CheckState,
    Element,
    ElementError,
    ElementStatus,
    ElementType,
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
    """Finds ``regions`` on the first page, and nothing on any other."""

    def __init__(self, regions: list[Region]) -> None:
        self.regions = regions

    def detect(self, page_image: PageImage) -> list[Region]:
        return self.regions if page_image.page.number == 1 else []


def parse(
    drawn: Drawn,
    *answers: str | Recognition,
    events: list[ParseEvent] | None = None,
    shape: Shape = Shape.TWO_STAGE,
    label: str = "table",
    pages: int = 1,
    under: Recognition | None = None,
) -> ParseOutcome:
    """A page with ``drawn`` once for each of ``answers``, one under another, and
    a line of text under them, each a region; after it, up to ``pages``, pages
    with print of which layout detection finds nothing."""
    page = Image.new("RGB", SIZE, "white")
    image = picture(drawn, ruled=True)
    regions: list[Region] = []
    y = 100
    for order in range(len(answers)):
        page.paste(image, (60, y))
        box = (60.0, float(y), float(60 + image.width), float(y + image.height))
        regions.append(Region(label=label, box=box, score=0.9, order=order))
        y += image.height + 80
    below = (60.0, float(y), 700.0, float(y + 60))
    ImageDraw.Draw(page).text(
        (70, y + 10), UNDER, font=ImageFont.load_default(28), fill="black"
    )
    regions.append(Region(label="text", box=below, score=0.9, order=len(answers)))
    data = io.BytesIO()
    if pages == 1:
        page.save(data, "PNG")
    else:
        # At the resolution it is rendered at, so that the boxes fit.
        others = [page] * (pages - 1)
        page.save(data, "PDF", resolution=200, save_all=True, append_images=others)
    read = [
        RecognisedText(text=answer, text_format=TextFormat.HTML, attempts=1)
        if isinstance(answer, str)
        else answer
        for answer in answers
    ]
    read.append(under or RecognisedText(text=UNDER, attempts=1))
    recogniser = ScriptedRecogniser(
        {RegionRef(1, order): answer for order, answer in enumerate(read)}
    )
    pipeline = Pipeline(
        pipeline_config(shape=shape, recognition=RecognitionConfig(profile="glm-ocr")),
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


def done(parsed: ParseOutcome) -> None:
    assert parsed.checks == (Check(id="lost_column", state=CheckState.DONE),)


def why_not_done(parsed: ParseOutcome, state: CheckState) -> str:
    [check] = parsed.checks
    assert (check.id, check.state) == ("lost_column", state)
    assert check.why is not None
    return check.why


def test_a_whole_table_is_looked_at_and_nothing_is_said() -> None:
    parsed = parse(DRAWN, DRAWN.html())

    assert parsed.findings == ()
    done(parsed)
    assert parsed.result is not None
    assert LINE not in parsed.result.markdown


def test_a_document_without_a_table_is_done() -> None:
    parsed = parse(DRAWN)

    assert parsed.findings == ()
    done(parsed)


def test_a_table_that_failed_is_not_said_again() -> None:
    failure = RecognitionFailure(message="the engine did not answer", attempts=1)

    parsed = parse(DRAWN, failure)

    assert parsed.findings == ()
    done(parsed)


NOT_LOOKED_AT = "This table was not looked at for a lost column: "


def not_judged(parsed: ParseOutcome, rule: str, why: str) -> None:
    """The one finding says that the table was not looked at, and no line in the
    Markdown does."""
    assert parsed.findings == (
        Finding(
            check="lost_column",
            rule=rule,
            kind=FindingKind.COULD_NOT_BE_JUDGED,
            page=1,
            element="p1-1",
            reason=NOT_LOOKED_AT + why,
        ),
    )
    done(parsed)
    assert parsed.result is not None
    assert LINE not in parsed.result.markdown


@pytest.mark.parametrize(
    ("answer", "rule", "why"),
    [
        pytest.param(
            table(rows=2).html(),
            "small_table",
            "it was read with fewer than three rows or two columns.",
            id="two rows",
        ),
        pytest.param(
            "<table><tr><td>a</td></tr><tr><td>b</td></tr><tr><td>c</td></tr></table>",
            "small_table",
            "it was read with fewer than three rows or two columns.",
            id="one column",
        ),
        pytest.param(
            "<table></table>",
            "no_grid",
            "it was not read as rows and columns.",
            id="no grid",
        ),
    ],
)
def test_a_table_that_cannot_be_judged_is_said_to_be(
    answer: str, rule: str, why: str
) -> None:
    not_judged(parse(DRAWN, answer), rule, why)


@pytest.mark.parametrize(
    ("seen", "rule", "why"),
    [
        (NotSeen.SIDEWAYS, "sideways", "its picture lies on its side."),
        (
            NotSeen.GRAINY,
            "grainy",
            "its picture is too grainy to tell its writing apart.",
        ),
        (
            NotSeen.LITTLE_WRITING,
            "little_writing",
            "its picture has too little writing to go by.",
        ),
    ],
)
def test_a_table_whose_picture_says_nothing_is_said_to_be(
    monkeypatch: pytest.MonkeyPatch, seen: NotSeen, rule: str, why: str
) -> None:
    def saw(image: Image.Image) -> NotSeen:
        return seen

    monkeypatch.setattr(parsing, "columns_seen", saw)

    not_judged(parse(DRAWN, SHORT), rule, why)


def test_a_table_read_of_a_part_that_is_no_table_is_said_to_be() -> None:
    parsed = parse(DRAWN, SHORT, label="content")

    [finding] = parsed.findings
    assert (finding.rule, finding.kind, finding.element) == (
        "no_picture",
        FindingKind.COULD_NOT_BE_JUDGED,
        "p1-1",
    )
    done(parsed)


SEVERAL = "its part holds more than one table, and their picture cannot show each."
MARKDOWN_PAIR = (
    "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n\nMore:\n\n"
    "| c | d |\n|---|---|\n| 5 | 6 |"
)


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(
            RecognisedText(
                text=MARKDOWN_PAIR, text_format=TextFormat.MARKDOWN, attempts=1
            ),
            id="Markdown",
        ),
        # A column short of the picture in the first, not in the second.
        pytest.param(SHORT + DRAWN.html(), id="HTML, the narrower first"),
        pytest.param(DRAWN.html() + SHORT, id="HTML, the narrower last"),
        pytest.param(SHORT + SHORT, id="HTML, both narrower"),
        pytest.param(f"{SHORT}<p>More:</p>{SHORT}", id="HTML, text between"),
    ],
)
def test_no_table_of_a_part_that_holds_several_passes_unsaid(
    answer: str | RecognisedText,
) -> None:
    not_judged(parse(DRAWN, answer), "further_table", SEVERAL)


@pytest.mark.parametrize("seen", [None, NotSeen.SIDEWAYS, NotSeen.GRAINY])
def test_several_tables_are_said_to_be_whatever_their_picture_shows(
    monkeypatch: pytest.MonkeyPatch, seen: NotSeen | None
) -> None:
    def saw(image: Image.Image) -> NotSeen | None:
        return seen

    if seen is not None:
        monkeypatch.setattr(parsing, "columns_seen", saw)

    # That a part holds several is known from what was read, and is what a
    # reader of the finding needs to count them by.
    not_judged(parse(DRAWN, SHORT + SHORT), "further_table", SEVERAL)


def test_a_table_inside_a_cell_is_no_further_table() -> None:
    nested = DRAWN.html().replace("<td>", "<td><table><tr><td>in</td></tr></table>", 1)

    parsed = parse(DRAWN, nested)

    assert parsed.findings == ()
    done(parsed)


def test_a_doubt_beside_a_page_of_which_nothing_was_read_is_not_done() -> None:
    parsed = parse(DRAWN, SHORT, pages=3)

    assert parsed.outcome.value == "partial"
    assert [finding.element for finding in parsed.findings] == ["p1-1"]
    assert why_not_done(parsed, CheckState.INCOMPLETE) == (
        "Nothing was read of pages 2 and 3, so no table on them was looked at."
    )


def test_past_the_bound_the_check_is_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(table_columns, "MAX_FINDINGS", 1)

    parsed = parse(DRAWN, SHORT, SHORT)

    assert [finding.element for finding in parsed.findings] == ["p1-1"]
    assert why_not_done(parsed, CheckState.INCOMPLETE) == (
        "It found more than 1 and lists the first 1."
    )


def test_where_nothing_at_all_was_read_the_check_could_not_run() -> None:
    error = ElementError(message="the engine did not answer")
    failed = Element(
        id="p1-1",
        type=ElementType.TABLE,
        page=1,
        bounding_box=(0.1, 0.1, 0.9, 0.2),
        reading_order=0,
        status=ElementStatus.FAILED,
        error=error,
    )

    findings, check = table_columns.check_columns([failed], {})

    assert findings == ()
    assert check == Check(
        id="lost_column",
        state=CheckState.COULD_NOT_RUN,
        why="Nothing was read of page 1, so no table on it was looked at.",
    )


def test_pages_read_whole_are_not_looked_at() -> None:
    parsed = parse(DRAWN, shape=Shape.SINGLE_STAGE)

    assert parsed.findings == ()
    assert why_not_done(parsed, CheckState.COULD_NOT_RUN) == (
        "Each page was read whole, so no table's picture was looked at."
    )


def test_a_parse_with_no_result_claims_nothing() -> None:
    failure = RecognitionFailure(message="the engine did not answer", attempts=1)

    parsed = parse(DRAWN, failure, under=failure)

    assert parsed.result is None
    assert (parsed.findings, parsed.checks) == ((), ())


def test_an_export_lists_a_table_that_was_not_looked_at() -> None:
    parsed = parse(DRAWN, table(rows=2).html())
    assert parsed.result is not None

    sheets = read_xlsx(to_xlsx(parsed.result))

    found = [cell.value for cell in sheets["Findings"].cells.values()]
    assert {"Could not be judged", "lost_column", "p1-1"} <= set(found)
    said = [str(cell.value) for cell in sheets["Tables"].cells.values()]
    assert "1 place could not be judged: see the Findings sheet." in said
    assert "read" in said
    assert not any("total could not be judged" in value for value in said)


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


def test_an_export_lists_a_doubt_about_the_whole_document_first() -> None:
    parsed = parse(DRAWN, SHORT)
    assert parsed.result is not None
    whole = Finding(
        check="language_script",
        rule="latin_only",
        kind=FindingKind.DOUBTFUL,
        reason="Said of the document.",
    )
    result = parsed.result.model_copy(
        update={"findings": (whole, *parsed.result.findings)}
    )

    rows = to_csv(result)["findings.csv"].decode("utf-8-sig").splitlines()
    sheets = read_xlsx(to_xlsx(result))

    # No element, and where a page stands, that it is of the whole document.
    assert rows[1].split(",")[1:3] == ['"Whole document"', '""']
    assert "Said of the document." in rows[1]
    top = [cell.value for cell in sheets["Tables"].cells.values()]
    assert "The whole document: doubtful" in top
    listed = [cell.value for cell in sheets["Findings"].cells.values()]
    assert "Said of the document." in listed
    assert not [value for value in [*top, *listed] if "None" in str(value)]


def test_a_callers_own_findings_leave_the_status_saying_it() -> None:
    parsed = parse(DRAWN, SHORT)
    assert parsed.result is not None

    sheets = read_xlsx(to_xlsx(parsed.result, findings=[]))

    said = [cell.value for cell in sheets["Tables"].cells.values()]
    assert "read; may have lost a column" in said
