"""The pictures a recogniser profile leaves unread: what is read around and
inside them, and that no print in one is dropped without a word."""

import json
from collections.abc import Sequence
from io import BytesIO

import httpx
import pytest
from PIL import Image, ImageDraw, ImageFont

from pipeline_support import StandInLayout, completion, pipeline_config
from slm_ocr.pipeline.layout import LabelMapping, LayoutConfig, Region
from slm_ocr.pipeline.parsing import Outcome, ParseOutcome, Pipeline
from slm_ocr.pipeline.recognition import RecognitionConfig, RecognitionKind
from slm_ocr.result import Element, ElementStatus, ElementType

pytestmark = pytest.mark.anyio

LEFT_UNREAD = "the recogniser is not sent this picture, and there is print in it"
EMPTY = "the recogniser's answer was empty, although there is ink to read"
PICTURES = ["chart", "footer_image", "header_image", "image", "seal"]

Box = tuple[float, float, float, float]

PAGE = (600, 800)
# Where things stand on the pages below, in pixels.
TOP: Box = (40, 20, 560, 80)
PICTURE: Box = (40, 120, 560, 640)
IN_PICTURE: Box = (60, 140, 540, 260)
LOWER_IN_PICTURE: Box = (60, 300, 540, 420)
BOTTOM: Box = (280, 740, 340, 780)


def page(*written: Box, photograph: Box | None = None) -> bytes:
    """A page with a line of words at the top left of each box in ``written``,
    and a photograph without lettering, a soft gradient, at ``photograph``."""
    image = Image.new("RGB", PAGE, "white")
    if photograph is not None:
        x0, y0, x1, y1 = (int(side) for side in photograph)
        gradient = Image.linear_gradient("L").resize((x1 - x0, y1 - y0))
        # Between two greys, so that nothing in it is as dark as print.
        light = Image.new("L", gradient.size, 215)
        dark = Image.new("L", gradient.size, 90)
        image.paste(Image.composite(light, dark, gradient), (x0, y0))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(28)
    for x0, y0, _, _ in written:
        draw.text((x0 + 8, y0 + 8), "Total due: 42 EUR", font=font, fill="black")
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def layout_of(*found: tuple[str, Box]) -> StandInLayout:
    return StandInLayout(
        {
            1: [
                Region(label=label, box=box, score=0.9, order=order)
                for order, (label, box) in enumerate(found)
            ]
        }
    )


class Engine:
    """Answers a table in OTSL and anything else with ``text``, and keeps the
    prompt of each request."""

    def __init__(self, text: str = "read") -> None:
        self.text = text
        self.prompts: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["messages"][0]["content"][1]["text"]
        self.prompts.append(prompt)
        answer = "<fcel>12<nl>" if prompt == "Table Recognition:" else self.text
        return httpx.Response(200, json=completion(answer))


async def parse(
    data: bytes,
    found: Sequence[tuple[str, Box]],
    *,
    engine: Engine | None = None,
    profile: str = "paddleocr-vl-1.8",
    layout: LayoutConfig | None = None,
    read_pictures: bool = False,
) -> ParseOutcome:
    async with Pipeline(
        pipeline_config(
            recognition=RecognitionConfig(profile=profile, read_pictures=read_pictures),
            layout=layout,
        ),
        layout=layout_of(*found),
        transport=httpx.MockTransport(engine or Engine()),
    ) as pipeline:
        return await pipeline.parse(data)


def elements(parsed: ParseOutcome) -> list[tuple[str | None, str | None]]:
    """Each element's label and text; ``None`` for one that failed."""
    assert parsed.result is not None
    return [(element.layout_label, element.text) for element in parsed.result.elements]


def failed(parsed: ParseOutcome) -> list[Element]:
    assert parsed.result is not None
    return [e for e in parsed.result.elements if e.status is ElementStatus.FAILED]


@pytest.mark.parametrize("label", ["chart", "image", "seal"])
async def test_a_picture_without_print_is_not_sent_and_has_no_text(
    label: str,
) -> None:
    parsed = await parse(
        page(TOP, photograph=PICTURE), [("text", TOP), (label, PICTURE)]
    )

    assert elements(parsed) == [("text", "read"), (label, "")]
    assert parsed.outcome is Outcome.SUCCEEDED
    assert (parsed.report.regions, parsed.report.recognition_requests) == (2, 1)


@pytest.mark.parametrize("label", ["chart", "image", "seal"])
async def test_a_picture_with_print_that_is_not_sent_is_a_failed_element(
    label: str,
) -> None:
    parsed = await parse(page(TOP, IN_PICTURE), [("text", TOP), (label, PICTURE)])

    assert parsed.outcome is Outcome.PARTIAL
    [picture] = failed(parsed)
    assert picture.layout_label == label
    assert picture.error is not None
    assert picture.error.message == LEFT_UNREAD
    assert parsed.result is not None
    assert "<!-- element p1-2 failed -->" in parsed.result.markdown
    [failure] = parsed.report.failures
    assert (failure.nothing_read, failure.attempts) == (True, 0)
    assert parsed.report.recognition_requests == 1


@pytest.mark.parametrize("label", ["header_image", "footer_image"])
async def test_a_picture_of_the_page_furniture_is_left_without_a_word(
    label: str,
) -> None:
    # The Markdown leaves page headers and footers out, read or not.
    parsed = await parse(page(TOP, IN_PICTURE), [("text", TOP), (label, PICTURE)])

    assert elements(parsed) == [("text", "read"), (label, "")]
    assert parsed.outcome is Outcome.SUCCEEDED


async def test_a_photographed_page_is_read_region_by_region() -> None:
    # Layout detection finds the whole photograph, and the text and table in it.
    engine = Engine()

    parsed = await parse(
        page(TOP, IN_PICTURE, LOWER_IN_PICTURE),
        [
            ("header", TOP),
            ("image", PICTURE),
            ("text", IN_PICTURE),
            ("table", LOWER_IN_PICTURE),
        ],
        engine=engine,
    )

    assert elements(parsed) == [
        ("header", "read"),
        ("image", ""),
        ("text", "read"),
        ("table", "<table><tr><td>12</td></tr></table>"),
    ]
    assert parsed.outcome is Outcome.SUCCEEDED
    assert sorted(engine.prompts) == ["OCR:", "OCR:", "Table Recognition:"]


@pytest.mark.parametrize("label", ["image", "seal"])
async def test_a_formula_inside_an_unsent_picture_is_read(label: str) -> None:
    parsed = await parse(
        page(TOP, IN_PICTURE),
        [("text", TOP), (label, PICTURE), ("inline_formula", IN_PICTURE)],
    )

    assert elements(parsed) == [
        ("text", "read"),
        (label, ""),
        ("inline_formula", "read"),
    ]


@pytest.mark.parametrize(
    ("written", "outcome"),
    [
        # The table is all the print in the chart.
        ([TOP, LOWER_IN_PICTURE], Outcome.SUCCEEDED),
        # An axis label stands beside it, which nothing reads.
        ([TOP, IN_PICTURE, LOWER_IN_PICTURE], Outcome.PARTIAL),
    ],
    ids=["table-only", "labels-outside-the-table"],
)
async def test_a_chart_with_a_table_in_it_has_its_table_read(
    written: list[Box], outcome: Outcome
) -> None:
    parsed = await parse(
        page(*written),
        [("text", TOP), ("chart", PICTURE), ("table", LOWER_IN_PICTURE)],
    )

    assert parsed.outcome is outcome
    assert parsed.result is not None
    assert "<table><tr><td>12</td></tr></table>" in parsed.result.markdown
    assert [e.layout_label for e in failed(parsed)] == (
        ["chart"] if outcome is Outcome.PARTIAL else []
    )


@pytest.mark.parametrize("furniture", ["number", "header", "footer"])
@pytest.mark.parametrize("label", ["image", "chart", "seal"])
async def test_a_page_with_no_body_but_a_picture_has_the_picture_read(
    label: str, furniture: str
) -> None:
    # A photographed letter, with a page number under it.
    parsed = await parse(
        page(IN_PICTURE, BOTTOM), [(label, PICTURE), (furniture, BOTTOM)]
    )

    assert elements(parsed) == [(label, "read"), (furniture, "read")]
    assert parsed.result is not None
    assert parsed.result.markdown == "read\n"


async def test_a_page_sized_picture_that_is_not_sent_is_kept() -> None:
    # One that is sent would swallow the page, and gives way (layout); one that
    # is not swallows nothing, and is all there is to the page's body.
    whole: Box = (0, 0, *PAGE)

    parsed = await parse(
        page(IN_PICTURE, BOTTOM), [("image", whole), ("number", BOTTOM)]
    )

    assert elements(parsed) == [("image", "read"), ("number", "read")]


@pytest.mark.parametrize(
    ("data", "outcome"),
    [(page(IN_PICTURE), Outcome.FAILED), (page(photograph=PICTURE), Outcome.SUCCEEDED)],
    ids=["print", "photograph"],
)
async def test_a_picture_read_after_all_that_comes_back_empty(
    data: bytes, outcome: Outcome
) -> None:
    parsed = await parse(data, [("image", PICTURE)], engine=Engine(""))

    assert parsed.outcome is outcome
    if outcome is Outcome.FAILED:
        assert parsed.error is not None
        assert EMPTY in parsed.error.message


async def test_a_text_box_the_same_as_an_unsent_picture_is_read() -> None:
    parsed = await parse(
        page(TOP, IN_PICTURE),
        [("text", TOP), ("image", PICTURE), ("text", PICTURE)],
    )

    assert elements(parsed) == [("text", "read"), ("text", "read")]


async def test_a_picture_the_caller_does_not_send_covers_nothing_either() -> None:
    layout = LayoutConfig(
        label_mappings={
            "image": LabelMapping(element_type=ElementType.FIGURE, kind=None)
        }
    )

    parsed = await parse(
        page(TOP, IN_PICTURE),
        [("text", TOP), ("image", PICTURE), ("text", IN_PICTURE)],
        profile="glm-ocr",
        layout=layout,
    )

    # As the caller asked, so the print in it is not reported.
    assert elements(parsed) == [("text", "read"), ("image", ""), ("text", "read")]
    assert parsed.outcome is Outcome.SUCCEEDED


async def test_a_label_the_caller_maps_otherwise_is_read_as_it_says() -> None:
    layout = LayoutConfig(
        label_mappings={
            "seal": LabelMapping(
                element_type=ElementType.OTHER, kind=RecognitionKind.TEXT
            )
        }
    )

    parsed = await parse(
        page(TOP, IN_PICTURE),
        [("text", TOP), ("seal", PICTURE), ("image", BOTTOM)],
        layout=layout,
    )

    assert elements(parsed) == [("text", "read"), ("seal", "read"), ("image", "")]


@pytest.mark.parametrize(
    ("profile", "read_pictures"),
    [("glm-ocr", False), ("qwen3.5-4b", False), ("paddleocr-vl-1.8", True)],
)
async def test_every_picture_is_sent_where_nothing_leaves_it_out(
    profile: str, read_pictures: bool
) -> None:
    found: list[tuple[str, Box]] = [("text", TOP)]
    found += [
        (label, (40, 120 + 100 * n, 560, 200 + 100 * n))
        for n, label in enumerate(PICTURES)
    ]
    # Text inside a picture that is sent is read with it.
    found += [("text", (60, 530, 540, 590))]

    parsed = await parse(page(TOP), found, profile=profile, read_pictures=read_pictures)

    assert elements(parsed) == [("text", "read")] + [
        (label, "read") for label in PICTURES
    ]
