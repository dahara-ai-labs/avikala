"""A page or region with ink on it that nothing was read of is a failure, never
empty success (V5, #239)."""

import base64
import json
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path
from typing import cast

import httpx
import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator
from PIL import Image, ImageDraw, ImageFont

from avikala.engine import EngineClient
from avikala.pipeline.config import Shape
from avikala.pipeline.documents import ErrorCode, open_document
from avikala.pipeline.engine_recogniser import EngineRecogniser
from avikala.pipeline.layout import Region
from avikala.pipeline.parsing import Outcome, ParseOutcome, Pipeline
from avikala.pipeline.profiles import load_profile
from avikala.pipeline.recognition import (
    RecognisedText,
    RegionRef,
    crop_region,
)
from avikala.result import ElementStatus, ElementType
from pipeline_support import (
    ScriptedRecogniser,
    StandInLayout,
    completion,
    pipeline_config,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA: Validator = Draft202012Validator(
    json.loads(
        (ROOT / "contracts" / "result.v1.schema.json").read_text(encoding="utf-8")
    )
)

pytestmark = pytest.mark.anyio

EMPTY = "the recogniser's answer was empty, although there is ink to read"
NO_REGION = "layout detection found no region on this page, which has ink on it"

# Where the pages below have their words, and where they are bare.
WORDS = (40.0, 40.0, 560.0, 140.0)
MORE_WORDS = (40.0, 200.0, 560.0, 300.0)
BARE = (40.0, 400.0, 560.0, 500.0)


def png(image: Image.Image) -> bytes:
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def written_page(*, second_line: bool = True) -> bytes:
    """A page with two lines of words near its top, or the first of them."""
    image = Image.new("RGB", (600, 800), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(36)
    draw.text((60, 70), "Total due: 42 EUR", font=font, fill="black")
    if second_line:
        draw.text((60, 230), "Payable by Friday", font=font, fill="black")
    return png(image)


def blank_page() -> bytes:
    return png(Image.new("RGB", (600, 800), "white"))


def ruled_page() -> bytes:
    """A form that was never filled in: lines and nothing else."""
    image = Image.new("RGB", (600, 800), "white")
    draw = ImageDraw.Draw(image)
    for y in range(80, 760, 40):
        draw.line((50, y, 550, y), fill="black", width=2)
    return png(image)


def region(
    label: str = "text",
    box: tuple[float, float, float, float] = WORDS,
    order: int = 0,
) -> Region:
    return Region(label=label, box=box, score=0.9, order=order)


def answers(*texts: str) -> ScriptedRecogniser:
    """A recogniser that reads ``texts`` in the regions of page 1, in order."""
    return ScriptedRecogniser(
        {
            RegionRef(1, order): RecognisedText(text=text, attempts=1)
            for order, text in enumerate(texts)
        }
    )


async def parsed(
    data: bytes,
    regions: Sequence[Region],
    recogniser: ScriptedRecogniser,
) -> ParseOutcome:
    pipeline = Pipeline(
        pipeline_config(),
        layout=StandInLayout({1: regions}),
        recogniser=recogniser,
    )
    return await pipeline.parse(data)


def schema_valid(outcome: ParseOutcome) -> None:
    assert outcome.result is not None
    SCHEMA.validate(outcome.result.model_dump(mode="json"))


@pytest.mark.parametrize("text", ["", "  \n\t"])
async def test_an_empty_answer_for_a_region_with_ink_is_a_failed_element(
    text: str,
) -> None:
    both = [region(order=0), region(box=MORE_WORDS, order=1)]

    outcome = await parsed(written_page(), both, answers("Total due", text))

    assert outcome.outcome is Outcome.PARTIAL
    assert outcome.result is not None
    read, unread = outcome.result.elements
    assert (read.status, read.text) == (ElementStatus.SUCCEEDED, "Total due")
    assert (unread.status, unread.text) == (ElementStatus.FAILED, None)
    assert unread.error is not None
    assert unread.error.message == EMPTY
    assert "<!-- element p1-2 failed -->" in outcome.result.markdown
    (failure,) = outcome.report.failures
    assert (failure.element_id, failure.message) == ("p1-2", EMPTY)
    assert (failure.nothing_read, failure.cut_off, failure.attempts) == (
        True,
        False,
        1,
    )
    schema_valid(outcome)


@pytest.mark.parametrize("answer", ["", "```\n```", "```\nTotal\n```"])
async def test_an_answer_that_is_empty_once_normalised_is_a_failure(
    answer: str,
) -> None:
    def engine(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=completion(answer))

    pipeline = Pipeline(
        pipeline_config(),
        layout=StandInLayout({1: [region()]}),
        transport=httpx.MockTransport(engine),
    )

    async with pipeline:
        outcome = await pipeline.parse(written_page(second_line=False))

    empty = not answer.strip("`\n")
    assert outcome.outcome is (Outcome.FAILED if empty else Outcome.SUCCEEDED)


async def test_a_parse_that_read_nothing_of_its_ink_failed() -> None:
    outcome = await parsed(written_page(), [region()], answers(""))

    assert outcome.outcome is Outcome.FAILED
    assert outcome.result is None
    assert outcome.error is not None
    assert outcome.error.code is ErrorCode.PROCESSING_FAILED
    assert EMPTY in outcome.error.message


@pytest.mark.parametrize(
    "label", ["image", "chart", "seal", "header_image", "footer_image"]
)
async def test_an_empty_answer_for_a_picture_is_no_failure(label: str) -> None:
    # A picture need hold no lettering, so its empty text is what was read.
    outcome = await parsed(
        written_page(second_line=False), [region(label)], answers("")
    )

    assert outcome.outcome is Outcome.SUCCEEDED
    assert outcome.result is not None
    assert [(e.status, e.text) for e in outcome.result.elements] == [
        (ElementStatus.SUCCEEDED, "")
    ]


@pytest.mark.parametrize(
    ("data", "box"),
    [(written_page(), BARE), (blank_page(), WORDS), (ruled_page(), WORDS)],
    ids=["bare-part-of-a-written-page", "blank-page", "ruled-lines"],
)
async def test_an_empty_answer_for_a_region_without_ink_is_no_failure(
    data: bytes, box: tuple[float, float, float, float]
) -> None:
    # Beside a bare region of a written page, one over its words, which else
    # would be marked as print that no region covers.
    regions = [region(box=box)]
    if box == BARE:
        regions.append(region(box=(0.0, 0.0, 600.0, 320.0), order=1))

    outcome = await parsed(data, regions, answers("", "Total due"))

    assert outcome.outcome is Outcome.SUCCEEDED
    assert outcome.result is not None
    first = outcome.result.elements[0]
    assert (first.status, first.text) == (ElementStatus.SUCCEEDED, "")


async def test_an_inked_page_with_no_region_is_a_failed_element_over_it() -> None:
    outcome = await parsed(written_page(), [], answers())

    assert outcome.outcome is Outcome.FAILED
    assert outcome.result is None
    assert outcome.error is not None
    assert outcome.error.code is ErrorCode.PROCESSING_FAILED
    assert outcome.error.message == f"nothing could be read; the first: {NO_REGION}"
    (failure,) = outcome.report.failures
    assert (failure.element_id, failure.page, failure.message) == (
        "p1-1",
        1,
        NO_REGION,
    )
    assert (failure.nothing_read, failure.attempts) == (True, 0)
    assert (outcome.report.regions, outcome.report.recognition_requests) == (0, 0)


async def test_an_inked_page_with_no_region_beside_one_that_was_read() -> None:
    two_pages = BytesIO()
    first = Image.open(BytesIO(written_page()))
    first.save(two_pages, format="PDF", save_all=True, append_images=[first.copy()])
    recogniser = answers("Total due")
    pipeline = Pipeline(
        pipeline_config(),
        layout=StandInLayout({1: [region(box=(0.0, 0.0, 1600.0, 1000.0))]}),
        recogniser=recogniser,
    )

    outcome = await pipeline.parse(two_pages.getvalue())

    assert outcome.outcome is Outcome.PARTIAL
    assert outcome.result is not None
    _, lost = outcome.result.elements
    assert (lost.id, lost.page, lost.reading_order) == ("p2-1", 2, 1)
    assert (lost.type, lost.layout_label) == (ElementType.OTHER, None)
    assert lost.bounding_box == (0, 0, 1, 1)
    assert (lost.status, lost.text) == (ElementStatus.FAILED, None)
    assert lost.error is not None
    assert lost.error.message == NO_REGION
    assert outcome.result.markdown.endswith("<!-- element p2-1 failed -->\n")
    schema_valid(outcome)


@pytest.mark.parametrize(
    "data", [blank_page(), ruled_page()], ids=["blank", "ruled-lines"]
)
async def test_a_page_without_ink_and_no_region_stays_a_clean_success(
    data: bytes,
) -> None:
    outcome = await parsed(data, [], answers())

    assert outcome.outcome is Outcome.SUCCEEDED
    assert outcome.result is not None
    assert outcome.result.elements == ()
    assert outcome.result.markdown == ""
    assert outcome.report.failures == ()


@pytest.mark.parametrize(
    ("data", "expected"),
    [(written_page(), Outcome.FAILED), (blank_page(), Outcome.SUCCEEDED)],
    ids=["inked", "blank"],
)
async def test_a_single_stage_page_with_an_empty_answer(
    data: bytes, expected: Outcome
) -> None:
    recogniser = ScriptedRecogniser(
        {RegionRef(1, 0): RecognisedText(text="", attempts=1)}
    )
    config = pipeline_config(shape=Shape.SINGLE_STAGE)

    outcome = await Pipeline(config, recogniser=recogniser).parse(data)

    assert outcome.outcome is expected


async def test_looking_for_ink_changes_no_request_and_asks_nothing_again() -> None:
    # January's comparison runs on this code: each region is sent once, as the
    # crop of the page image and nothing else, whatever comes back.
    data = written_page()
    sent: list[bytes] = []

    def engine(request: httpx.Request) -> httpx.Response:
        sent.append(request.content)
        return httpx.Response(200, json=completion(""))

    config = pipeline_config()
    boxes = [WORDS, BARE]
    pipeline = Pipeline(
        config,
        layout=StandInLayout(
            {1: [region(box=box, order=order) for order, box in enumerate(boxes)]}
        ),
        transport=httpx.MockTransport(engine),
    )

    async with pipeline:
        await pipeline.parse(data)

    profile = load_profile("glm-ocr")
    page = open_document(data).render(1).image
    preparing = EngineRecogniser(cast("EngineClient", None), profile)
    expected = [preparing.prepare(crop_region(page, box)) for box in boxes]
    images = [
        json.loads(body)["messages"][0]["content"][0]["image_url"]["url"]
        for body in sent
    ]
    assert sorted(images) == sorted(
        "data:image/png;base64," + base64.b64encode(payload).decode()
        for payload in expected
    )
