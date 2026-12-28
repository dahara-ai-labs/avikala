"""The pictures a recogniser profile does not send: not read by choice, and
counted; what is read around and inside them; and where one is read after all,
since it is the page."""

import base64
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
from slm_ocr.result import ElementType

pytestmark = pytest.mark.anyio

EMPTY = "the recogniser's answer was empty, although there is ink to read"
PICTURES = ["chart", "footer_image", "header_image", "image", "seal"]

Box = tuple[float, float, float, float]

PAGE = (600, 800)
# As a page of text comes back: its paragraphs, a line each.
PAGE_TEXT = "\n".join(
    ["This is a paragraph of a letter, which runs on and tells its reader much."] * 7
)

# Where things stand on the pages below, in pixels.
TOP: Box = (40, 20, 560, 80)
PICTURE: Box = (40, 120, 560, 440)  # 35 % of the page.
THREE_QUARTERS: Box = (30, 80, 570, 747)
IN_PICTURE: Box = (60, 140, 540, 260)
LOWER_IN_PICTURE: Box = (60, 300, 540, 420)
LOWEST_IN_PICTURE: Box = (60, 460, 540, 580)
BOTTOM: Box = (280, 740, 340, 780)


def page(*written: Box, photograph: Box | None = None) -> bytes:
    """A page with a line of words at the top left of each box in ``written``,
    cut where the box ends so that no print lies outside, and a photograph
    without lettering, a soft gradient, at ``photograph``."""
    image = Image.new("RGB", PAGE, "white")
    if photograph is not None:
        x0, y0, x1, y1 = (int(side) for side in photograph)
        gradient = Image.linear_gradient("L").resize((x1 - x0, y1 - y0))
        # Between two greys, so that nothing in it is as dark as print.
        light = Image.new("L", gradient.size, 215)
        dark = Image.new("L", gradient.size, 90)
        image.paste(Image.composite(light, dark, gradient), (x0, y0))
    font = ImageFont.load_default(28)
    for x0, y0, x1, y1 in written:
        words = Image.new("L", (int(x1 - x0), int(y1 - y0)))
        ImageDraw.Draw(words).text((8, 8), "Total due: 42 EUR", font=font, fill=255)
        image.paste("black", (int(x0), int(y0)), words)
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
        self.images: list[Image.Image] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        content = json.loads(request.content)["messages"][0]["content"]
        url, prompt = content[0]["image_url"]["url"], content[1]["text"]
        data = base64.b64decode(url.split(",", 1)[1])
        self.images.append(Image.open(BytesIO(data)).convert("L"))
        self.prompts.append(prompt)
        answer = "<fcel>12<nl>" if prompt == "Table Recognition:" else self.text
        return httpx.Response(200, json=completion(answer))


class Refusing(Engine):
    """Refuses every request but one for a table."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        response = super().__call__(request)
        if self.prompts[-1] == "Table Recognition:":
            return response
        return httpx.Response(400, json={"message": "no"})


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


def counted(parsed: ParseOutcome) -> tuple[int, int]:
    """The pictures the report says were not read, and those of them with print
    that nothing else read."""
    report = parsed.report
    return report.pictures_not_read, report.pictures_not_read_with_print


@pytest.mark.parametrize("label", PICTURES)
@pytest.mark.parametrize(
    ("data", "printed"),
    [(page(TOP, photograph=PICTURE), 0), (page(TOP, IN_PICTURE), 1)],
    ids=["photograph", "print"],
)
async def test_a_picture_that_is_not_sent_is_not_read_by_choice(
    label: str, data: bytes, printed: int
) -> None:
    parsed = await parse(data, [("text", TOP), (label, PICTURE)])

    # No failure: it keeps its place, with no text, and the report counts it.
    assert elements(parsed) == [("text", "read"), (label, "")]
    assert parsed.outcome is Outcome.SUCCEEDED
    assert parsed.report.failures == ()
    assert (parsed.report.regions, parsed.report.recognition_requests) == (2, 1)
    assert counted(parsed) == (1, printed)


# A picture of this much of the page or more, with print that nothing else
# reads, is taken for the page itself.
@pytest.mark.parametrize("label", ["image", "chart", "seal"])
async def test_a_picture_that_is_mostly_the_page_is_read_beside_other_body(
    label: str,
) -> None:
    # A photographed page at three quarters of the area, under a header and a
    # title that layout detection found outside it.
    parsed = await parse(
        page(TOP, IN_PICTURE, BOTTOM),
        [("header", TOP), (label, THREE_QUARTERS), ("paragraph_title", BOTTOM)],
    )

    assert elements(parsed) == [
        ("header", "read"),
        (label, "read"),
        ("paragraph_title", "read"),
    ]
    assert counted(parsed) == (0, 0)


@pytest.mark.parametrize(
    ("share", "text"), [(0.49, ""), (0.51, "read")], ids=["under", "over"]
)
async def test_the_line_between_a_picture_and_the_page(share: float, text: str) -> None:
    box: Box = (0, 90, PAGE[0], 90 + round(PAGE[1] * share))

    parsed = await parse(page(TOP, IN_PICTURE), [("text", TOP), ("image", box)])

    assert elements(parsed) == [("text", "read"), ("image", text)]


async def test_a_large_photograph_beside_text_is_not_read() -> None:
    parsed = await parse(
        page(TOP, photograph=THREE_QUARTERS),
        [("text", TOP), ("image", THREE_QUARTERS)],
    )

    assert elements(parsed) == [("text", "read"), ("image", "")]
    assert counted(parsed) == (1, 0)


async def test_a_large_picture_with_regions_read_inside_is_not_read_again() -> None:
    parsed = await parse(
        page(TOP, IN_PICTURE, LOWER_IN_PICTURE, LOWEST_IN_PICTURE),
        [
            ("text", TOP),
            ("image", THREE_QUARTERS),
            ("text", IN_PICTURE),
            ("text", LOWER_IN_PICTURE),
        ],
    )

    assert elements(parsed) == [
        ("text", "read"),
        ("image", ""),
        ("text", "read"),
        ("text", "read"),
    ]
    # The line under the text regions is read by nothing, which is counted.
    assert counted(parsed) == (1, 1)


async def test_a_large_picture_of_the_page_furniture_is_not_read() -> None:
    parsed = await parse(
        page(TOP, IN_PICTURE), [("text", TOP), ("header_image", THREE_QUARTERS)]
    )

    assert elements(parsed) == [("text", "read"), ("header_image", "")]


async def test_a_body_region_with_nothing_in_it_does_not_keep_a_picture_unread() -> (
    None
):
    # A text region found on bare paper reads nothing, so the page has no body
    # but the picture.
    bare: Box = (40, 660, 560, 720)

    parsed = await parse(page(IN_PICTURE), [("image", PICTURE), ("text", bare)])

    assert elements(parsed) == [("image", "read"), ("text", "read")]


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
    ("written", "printed"),
    [
        # The table is all the print in the chart.
        ([TOP, LOWER_IN_PICTURE], 0),
        # An axis label stands beside it, which nothing reads.
        ([TOP, IN_PICTURE, LOWER_IN_PICTURE], 1),
    ],
    ids=["table-only", "labels-outside-the-table"],
)
async def test_a_chart_with_a_table_in_it_has_its_table_read(
    written: list[Box], printed: int
) -> None:
    parsed = await parse(
        page(*written),
        [("text", TOP), ("chart", PICTURE), ("table", LOWER_IN_PICTURE)],
    )

    assert parsed.outcome is Outcome.SUCCEEDED
    assert parsed.result is not None
    assert "<table><tr><td>12</td></tr></table>" in parsed.result.markdown
    assert counted(parsed) == (1, printed)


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
    assert "read" in parsed.result.markdown.split("\n")


async def test_a_page_sized_picture_that_is_not_sent_is_kept() -> None:
    # One that is sent would swallow the page, and gives way (layout); one that
    # is not is all there is to the page's body, and is read as the page, with
    # the page number inside it.
    whole: Box = (0, 0, *PAGE)

    parsed = await parse(
        page(IN_PICTURE, BOTTOM), [("image", whole), ("number", BOTTOM)]
    )

    assert elements(parsed) == [("image", "read")]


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


def types(parsed: ParseOutcome) -> list[tuple[str | None, ElementType]]:
    assert parsed.result is not None
    return [(e.layout_label, e.type) for e in parsed.result.elements]


# A picture read as the page holds the page's text, not a figure's lettering, so
# it is no figure. The setting that sends every picture changes nothing of that.
@pytest.mark.parametrize("read_pictures", [False, True])
@pytest.mark.parametrize(
    ("written", "found", "expected"),
    [
        ([IN_PICTURE], [("image", THREE_QUARTERS)], [("image", ElementType.OTHER)]),
        (
            [IN_PICTURE, BOTTOM],
            [("image", THREE_QUARTERS), ("number", BOTTOM)],
            [("image", ElementType.OTHER), ("number", ElementType.PAGE_NUMBER)],
        ),
        (
            [TOP, IN_PICTURE, BOTTOM],
            [("header", TOP), ("image", THREE_QUARTERS), ("paragraph_title", BOTTOM)],
            [
                ("header", ElementType.PAGE_HEADER),
                ("image", ElementType.OTHER),
                ("paragraph_title", ElementType.SECTION_HEADING),
            ],
        ),
    ],
    ids=["alone", "beside-a-page-number", "beside-other-body"],
)
async def test_a_photographed_page_is_read_as_the_page_not_as_a_figure(
    written: list[Box],
    found: list[tuple[str, Box]],
    expected: list[tuple[str, ElementType]],
    read_pictures: bool,
) -> None:
    parsed = await parse(
        page(*written),
        found,
        engine=Engine(PAGE_TEXT),
        read_pictures=read_pictures,
    )

    assert types(parsed) == expected
    assert elements(parsed) == [(label, PAGE_TEXT) for label, _ in found]


@pytest.mark.parametrize(
    ("data", "label", "box", "profile"),
    [
        # A chart's or a seal's lettering is a figure's, however large it is.
        (page(IN_PICTURE), "chart", THREE_QUARTERS, "paddleocr-vl-1.8"),
        (page(IN_PICTURE), "seal", THREE_QUARTERS, "paddleocr-vl-1.8"),
        # Under half of the page, or with no print, it is not taken for one.
        (page(IN_PICTURE), "image", PICTURE, "paddleocr-vl-1.8"),
        (page(photograph=THREE_QUARTERS), "image", THREE_QUARTERS, "paddleocr-vl-1.8"),
        # A recogniser that is sent every picture changes nothing.
        (page(IN_PICTURE), "image", THREE_QUARTERS, "glm-ocr"),
        (page(IN_PICTURE), "image", THREE_QUARTERS, "qwen3.5-4b"),
    ],
    ids=["chart", "seal", "small", "photograph", "glm-ocr", "qwen"],
)
async def test_any_other_picture_stays_a_figure(
    data: bytes, label: str, box: Box, profile: str
) -> None:
    parsed = await parse(data, [(label, box)], profile=profile)

    assert types(parsed) == [(label, ElementType.FIGURE)]


SECOND_PICTURE: Box = (40, 460, 560, 740)
IN_SECOND_PICTURE: Box = (60, 480, 540, 600)


async def test_two_photographs_of_text_and_nothing_else_are_both_read() -> None:
    # Each is under half of the page, and neither is left unread for that.
    parsed = await parse(
        page(IN_PICTURE, IN_SECOND_PICTURE),
        [("image", PICTURE), ("image", SECOND_PICTURE)],
    )

    assert elements(parsed) == [("image", "read"), ("image", "read")]
    assert parsed.report.recognition_requests == 2
    assert counted(parsed) == (0, 0)


async def test_two_photographs_of_text_that_come_back_empty_fail() -> None:
    parsed = await parse(
        page(IN_PICTURE, IN_SECOND_PICTURE),
        [("image", PICTURE), ("image", SECOND_PICTURE)],
        engine=Engine(""),
    )

    assert parsed.outcome is Outcome.FAILED
    assert [f.message for f in parsed.report.failures] == [EMPTY, EMPTY]


@pytest.mark.parametrize("read_pictures", [False, True])
async def test_a_photographed_page_that_comes_back_empty_fails(
    read_pictures: bool,
) -> None:
    parsed = await parse(
        page(IN_PICTURE),
        [("image", THREE_QUARTERS)],
        engine=Engine(""),
        read_pictures=read_pictures,
    )

    assert parsed.outcome is Outcome.FAILED
    assert [f.message for f in parsed.report.failures] == [EMPTY]


def photographed(share: float) -> tuple[Box, list[Box]]:
    """A box of ``share`` of the page, and eight lines of words down it."""
    height = round(share * PAGE[0] * PAGE[1] / 560)
    step = height // 8
    lines: list[Box] = [
        (40, 30 + step * n + 4, 400, 30 + step * (n + 1)) for n in range(8)
    ]
    return (20, 30, 580, 30 + height), lines


@pytest.mark.parametrize("read_pictures", [False, True])
@pytest.mark.parametrize("found", [1, 3], ids=["one-line", "three-lines"])
@pytest.mark.parametrize("share", [0.55, 0.60, 0.75, 0.85])
async def test_a_line_found_in_a_photographed_page_does_not_leave_the_rest_unread(
    share: float, found: int, read_pictures: bool
) -> None:
    box, lines = photographed(share)
    engine = Engine(PAGE_TEXT)

    parsed = await parse(
        page(*lines),
        [("image", box), *[("text", line) for line in lines[:found]]],
        engine=engine,
        read_pictures=read_pictures,
    )

    # Read whole, once: what was found inside gives way.
    assert elements(parsed) == [("image", PAGE_TEXT)]
    assert types(parsed) == [("image", ElementType.OTHER)]
    assert engine.prompts == ["OCR:"]
    assert parsed.report.regions == 1
    assert counted(parsed) == (0, 0)


async def test_what_is_found_in_a_page_gives_way_whatever_it_is() -> None:
    box, lines = photographed(0.75)

    parsed = await parse(
        page(*lines, BOTTOM),
        [
            ("text", BOTTOM),
            ("image", box),
            ("header", lines[0]),
            ("table", lines[1]),
            ("seal", lines[2]),
        ],
    )

    # What stands outside the picture stays.
    assert elements(parsed) == [("text", "read"), ("image", "read")]
    assert parsed.report.recognition_requests == 2


async def test_a_figure_with_its_own_caption_and_paragraphs_is_not_changed() -> None:
    # Most of the print in the large picture is read region by region.
    box, lines = photographed(0.75)
    found = [("figure_title", lines[0]), *[("text", line) for line in lines[1:6]]]

    parsed = await parse(page(*lines), [("image", box), *found])

    assert elements(parsed) == [("image", ""), *[(label, "read") for label, _ in found]]
    assert types(parsed)[0] == ("image", ElementType.FIGURE)
    assert counted(parsed) == (1, 1)


@pytest.mark.parametrize("label", ["chart", "seal"])
async def test_a_large_chart_or_seal_with_a_table_in_it_keeps_the_table(
    label: str,
) -> None:
    box, lines = photographed(0.75)

    parsed = await parse(page(*lines), [(label, box), ("table", lines[0])])

    assert elements(parsed)[0] == (label, "")
    assert parsed.result is not None
    assert "<table><tr><td>12</td></tr></table>" in parsed.result.markdown


@pytest.mark.parametrize(
    "engine",
    [Engine(""), Refusing()],
    ids=["empty", "failed"],
)
async def test_a_photographed_page_that_is_not_read_stays_a_figure(
    engine: Engine,
) -> None:
    box, lines = photographed(0.75)

    # A table below the picture, so that the parse has a result.
    parsed = await parse(
        page(*lines, BOTTOM),
        [("image", box), ("text", lines[0]), ("table", BOTTOM)],
        engine=engine,
    )

    assert parsed.outcome is Outcome.PARTIAL
    assert types(parsed)[0] == ("image", ElementType.FIGURE)


@pytest.mark.parametrize("found", [[], [("number", BOTTOM)]], ids=["alone", "number"])
async def test_a_faint_page_that_comes_back_empty_is_counted(
    found: list[tuple[str, Box]],
) -> None:
    # No print is seen on it, so an empty answer is no failure, but the report
    # says that a picture read as the page's content gave nothing.
    parsed = await parse(page(), [("image", THREE_QUARTERS), *found], engine=Engine(""))

    assert parsed.outcome is Outcome.SUCCEEDED
    assert types(parsed)[0] == ("image", ElementType.FIGURE)
    assert parsed.report.pictures_read_empty == 1


async def test_a_page_read_from_a_picture_is_not_counted_as_empty() -> None:
    parsed = await parse(page(IN_PICTURE), [("image", THREE_QUARTERS)])

    assert parsed.report.pictures_read_empty == 0


# What the Markdown says of them (#308)


@pytest.mark.parametrize(
    ("label", "line"),
    [
        ("image", "Figure p1-2 on page 1: content not read"),
        ("chart", "Chart p1-2 on page 1: content not read"),
        ("seal", "Seal p1-2 on page 1: content not read"),
        (
            "header_image",
            "Figure p1-2 on page 1: content not read, in the header or footer",
        ),
        (
            "footer_image",
            "Figure p1-2 on page 1: content not read, in the header or footer",
        ),
    ],
)
async def test_a_picture_that_is_not_sent_has_its_line_and_no_failure(
    label: str, line: str
) -> None:
    parsed = await parse(page(TOP, IN_PICTURE), [("text", TOP), (label, PICTURE)])

    assert parsed.result is not None
    assert parsed.result.markdown == f"read\n\n[{line}]\n"
    assert parsed.outcome is Outcome.SUCCEEDED
    assert parsed.report.failures == ()


async def test_a_table_inside_an_unsent_chart_is_not_called_its_lettering() -> None:
    parsed = await parse(
        page(TOP, IN_PICTURE),
        [("text", TOP), ("chart", PICTURE), ("table", IN_PICTURE)],
    )

    assert parsed.result is not None
    assert parsed.result.markdown.split("\n\n") == [
        "read",
        "[Chart p1-2 on page 1: content not read]",
        "<table><tr><td>12</td></tr></table>\n",
    ]


async def test_a_page_read_as_one_picture_has_no_figure_line() -> None:
    # Paragraphs come back, as from a photographed page of text.
    text = "\n".join(["The harbour trust measures the river each spring."] * 8)

    parsed = await parse(
        page(IN_PICTURE), [("image", THREE_QUARTERS)], engine=Engine(text)
    )

    assert types(parsed) == [("image", ElementType.OTHER)]
    assert parsed.result is not None
    assert parsed.result.markdown == f"{text}\n"


# A diagram's labels, and a slide's bullets: not the lines of a page.
LABELS = "\n".join(["Input store", "Queue", "Worker cache", "Router"] * 8)
BULLETS = "\n".join(["- Supply by annual are meeting north policy and trade."] * 5)


@pytest.mark.parametrize(
    ("answer", "element_type"),
    [
        (PAGE_TEXT, ElementType.OTHER),
        (LABELS, ElementType.FIGURE),
        (BULLETS, ElementType.FIGURE),
        ("read", ElementType.FIGURE),
    ],
    ids=["paragraphs", "labels", "bullets", "a-word"],
)
async def test_what_came_back_says_whether_it_was_a_page_of_text(
    answer: str, element_type: ElementType
) -> None:
    parsed = await parse(
        page(IN_PICTURE), [("image", THREE_QUARTERS)], engine=Engine(answer)
    )

    assert types(parsed) == [("image", element_type)]


LARGE: Box = (30, 80, 570, 600)  # 58 % of the page.
BELOW: Box = (60, 612, 540, 650)
ABOVE: Box = (60, 30, 540, 70)
WITHIN: Box = (60, 540, 540, 580)
FAR: Box = (60, 700, 540, 740)


@pytest.mark.parametrize("read_pictures", [False, True])
@pytest.mark.parametrize("label", ["figure_title", "vision_footnote"])
@pytest.mark.parametrize(
    "caption", [BELOW, ABOVE, WITHIN], ids=["below", "above", "in"]
)
async def test_a_captioned_figure_stays_a_figure(
    caption: Box, label: str, read_pictures: bool
) -> None:
    parsed = await parse(
        page(IN_PICTURE, LOWER_IN_PICTURE, caption),
        [("image", LARGE), (label, caption)],
        engine=Engine(PAGE_TEXT),
        read_pictures=read_pictures,
    )

    assert types(parsed)[0] == ("image", ElementType.FIGURE)
    assert parsed.result is not None
    assert parsed.result.elements[0].text == PAGE_TEXT


@pytest.mark.parametrize(
    "caption", [BELOW, ABOVE, WITHIN], ids=["below", "above", "in"]
)
async def test_the_caption_of_a_figure_read_whole_is_read_on_its_own(
    caption: Box,
) -> None:
    parsed = await parse(
        page(IN_PICTURE, LOWER_IN_PICTURE, caption),
        [("image", LARGE), ("figure_title", caption)],
        engine=Engine(PAGE_TEXT),
    )

    assert [label for label, _ in elements(parsed)] == ["image", "figure_title"]
    assert parsed.report.recognition_requests == 2


async def test_a_caption_far_from_a_picture_is_not_its_caption() -> None:
    parsed = await parse(
        page(IN_PICTURE, FAR),
        [("image", LARGE), ("figure_title", FAR)],
        engine=Engine(PAGE_TEXT),
    )

    assert types(parsed)[0] == ("image", ElementType.OTHER)


@pytest.mark.parametrize("read_pictures", [False, True])
async def test_a_figure_whose_regions_hold_its_print_stays_a_figure(
    read_pictures: bool,
) -> None:
    box, lines = photographed(0.75)

    parsed = await parse(
        page(*lines),
        [("image", box), *[("text", line) for line in lines[:6]]],
        engine=Engine(PAGE_TEXT),
        read_pictures=read_pictures,
    )

    assert types(parsed)[0] == ("image", ElementType.FIGURE)


async def test_a_table_in_a_photographed_page_is_read_once_as_the_pages_text() -> None:
    box, lines = photographed(0.75)
    engine = Engine(PAGE_TEXT)

    parsed = await parse(
        page(*lines), [("image", box), ("table", lines[0])], engine=engine
    )

    assert types(parsed) == [("image", ElementType.OTHER)]
    assert engine.prompts == ["OCR:"]


async def test_a_table_in_a_picture_that_is_not_sent_stays_a_table() -> None:
    engine = Engine()

    parsed = await parse(
        page(TOP, IN_PICTURE, BOTTOM),
        [("text", TOP), ("image", PICTURE), ("table", IN_PICTURE)],
        engine=engine,
    )

    assert types(parsed)[2] == ("table", ElementType.TABLE)
    assert engine.prompts == ["OCR:", "Table Recognition:"]
    assert parsed.report.pictures_not_read == 1


async def test_print_in_the_part_a_picture_grew_by_is_not_called_unread() -> None:
    # The picture grows down to hold the text box that sticks out of it, and so
    # takes the word beside that box, which is in no region of its own.
    taller: Box = (60, 450, 300, 650)
    with Image.open(BytesIO(page(IN_PICTURE, LOWER_IN_PICTURE, taller))) as written:
        image = written.copy()
    ImageDraw.Draw(image).text(
        (400, 624), "and more", font=ImageFont.load_default(22), fill="black"
    )
    data = BytesIO()
    image.save(data, "PNG")

    parsed = await parse(
        data.getvalue(),
        [("image", (30, 60, 570, 620)), ("text", taller)],
        engine=Engine(PAGE_TEXT),
    )

    assert elements(parsed) == [("image", PAGE_TEXT)]
    assert parsed.outcome is Outcome.SUCCEEDED
