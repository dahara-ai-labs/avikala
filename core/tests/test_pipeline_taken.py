"""What gives way to a picture and sticks out of it: the picture grows to the
smallest rectangle around both, unless the part added reaches into a region that
is read on its own, and then both are read."""

import base64
import json
from collections.abc import Sequence
from io import BytesIO

import httpx
import pytest
from PIL import Image, ImageChops

from avikala.engine import EngineClient
from avikala.pipeline.engine_recogniser import EngineRecogniser
from avikala.pipeline.layout import LayoutConfig, Region, postprocess
from avikala.pipeline.parsing import ParseOutcome, Pipeline
from avikala.pipeline.profiles import load_profile
from avikala.pipeline.recognition import RecognitionConfig
from pipeline_support import StandInLayout, completion, pipeline_config

pytestmark = pytest.mark.anyio

Box = tuple[float, float, float, float]

# Each way round: pictures sent to the recogniser, and pictures read as the page.
PROFILES = ["glm-ocr", "paddleocr-vl-1.8"]

SIZE = (600, 800)
MARGIN = 10
# Large enough to be taken for the page where no pictures are sent.
PICTURE: Box = (100, 150, 500, 750)
# A region each, about a sixth of it outside the picture.
EDGES: dict[str, Box] = {
    "left": (50, 300, 350, 360),
    "right": (250, 400, 550, 460),
    "top": (200, 120, 400, 320),
    "bottom": (200, 600, 400, 780),
}
CORNERS: dict[str, Box] = {
    "top-left": (80, 130, 300, 340),
    "top-right": (300, 130, 520, 340),
    "bottom-left": (80, 560, 300, 770),
    "bottom-right": (300, 560, 520, 770),
}
STICKING = EDGES | CORNERS
# A region in the part each makes the picture grow by, clear of the region.
IN_THE_STRIP: dict[str, Box] = {
    "left": (10, 600, 90, 660),
    "right": (510, 200, 590, 260),
    "top": (450, 60, 590, 145),
    "bottom": (10, 755, 190, 798),
    "top-left": (400, 100, 490, 145),
    "top-right": (110, 100, 200, 145),
    "bottom-left": (400, 755, 490, 798),
    "bottom-right": (110, 755, 200, 798),
}


def noise() -> bytes:
    """A page of which no two parts are alike, so that a crop that moves by a
    pixel is another image."""
    image = Image.effect_noise(SIZE, 90).convert("RGB")
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


class Engine:
    def __init__(self) -> None:
        self.sent: list[bytes] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        content = json.loads(request.content)["messages"][0]["content"]
        url = content[0]["image_url"]["url"]
        self.sent.append(base64.b64decode(url.split(",", 1)[1]))
        return httpx.Response(200, json=completion("read"))


def crop_of(data: bytes, box: Box, profile: str) -> bytes:
    """The request for the part of the page in ``data`` that ``box`` and the
    margin cover, worked out here and not by the pipeline."""
    x0, y0, x1, y1 = box
    part = (
        Image.open(BytesIO(data))
        .convert("RGB")
        .crop(
            (
                max(0, int(x0) - MARGIN),
                max(0, int(y0) - MARGIN),
                min(SIZE[0], int(x1) + MARGIN),
                min(SIZE[1], int(y1) + MARGIN),
            )
        )
    )
    recogniser = EngineRecogniser(
        EngineClient("http://127.0.0.1:1/v1", "none"), load_profile(profile)
    )
    return recogniser.prepare(part)


def around(*boxes: Box) -> Box:
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


async def parse(
    data: bytes, found: Sequence[tuple[str, Box]], profile: str
) -> tuple[ParseOutcome, list[bytes]]:
    engine = Engine()
    layout = StandInLayout(
        {
            1: [
                Region(label=label, box=box, score=0.9, order=order)
                for order, (label, box) in enumerate(found)
            ]
        }
    )
    async with Pipeline(
        pipeline_config(
            recognition=RecognitionConfig(profile=profile, crop_margin=MARGIN)
        ),
        layout=layout,
        transport=httpx.MockTransport(engine),
    ) as pipeline:
        outcome = await pipeline.parse(data)
    return outcome, sorted(engine.sent)


def boxes_of(outcome: ParseOutcome) -> list[Box]:
    """The boxes of the regions' elements in the pixels of the page. The noise
    that no region covers is marked as unread print, in an element with no
    label, which is left out here."""
    assert outcome.result is not None
    width, height = SIZE
    return [
        (
            round(x0 * width, 3),
            round(y0 * height, 3),
            round(x1 * width, 3),
            round(y1 * height, 3),
        )
        for x0, y0, x1, y1 in (
            e.bounding_box for e in outcome.result.elements if e.layout_label
        )
    ]


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("edge", STICKING)
async def test_a_picture_grows_to_hold_what_sticks_out_of_it(
    edge: str, profile: str
) -> None:
    data = noise()

    outcome, sent = await parse(
        data, [("image", PICTURE), ("text", STICKING[edge])], profile
    )

    grown = around(PICTURE, STICKING[edge])
    assert boxes_of(outcome) == [grown]
    assert sent == [crop_of(data, grown, profile)]


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("edge", STICKING)
async def test_it_does_not_grow_into_a_region_that_is_read_on_its_own(
    edge: str, profile: str
) -> None:
    data = noise()
    region, neighbour = STICKING[edge], IN_THE_STRIP[edge]

    outcome, sent = await parse(
        data, [("image", PICTURE), ("text", region), ("text", neighbour)], profile
    )

    assert boxes_of(outcome) == [PICTURE, region, neighbour]
    assert sent == sorted(
        crop_of(data, box, profile) for box in (PICTURE, region, neighbour)
    )


@pytest.mark.parametrize("profile", PROFILES)
async def test_a_picture_grows_to_hold_two_regions(profile: str) -> None:
    data = noise()
    left, bottom = STICKING["left"], STICKING["bottom"]

    outcome, sent = await parse(
        data, [("image", PICTURE), ("text", left), ("text", bottom)], profile
    )

    grown = around(PICTURE, left, bottom)
    assert boxes_of(outcome) == [grown]
    assert sent == [crop_of(data, grown, profile)]


@pytest.mark.parametrize("profile", PROFILES)
async def test_it_grows_to_the_one_of_two_regions_whose_strip_is_free(
    profile: str,
) -> None:
    data = noise()
    left, bottom = STICKING["left"], STICKING["bottom"]
    neighbour = IN_THE_STRIP["bottom"]

    outcome, sent = await parse(
        data,
        [("image", PICTURE), ("text", left), ("text", bottom), ("text", neighbour)],
        profile,
    )

    grown = around(PICTURE, left)
    assert boxes_of(outcome) == [grown, bottom, neighbour]
    assert sent == sorted(
        crop_of(data, box, profile) for box in (grown, bottom, neighbour)
    )


# A page on which nothing sticks out of the picture to make it grow: what is read,
# as it is cut, and what was found.
UNTOUCHED: dict[str, tuple[list[tuple[str, Box]], list[Box]]] = {
    "inside": (
        [("image", PICTURE), ("text", (150, 300, 300, 360))],
        [PICTURE],
    ),
    "against-its-edges": (
        [("image", PICTURE), ("text", (*PICTURE[:2], 300, 360))],
        [PICTURE],
    ),
    "beside": (
        [("image", PICTURE), ("text", (100, 10, 500, 100))],
        [PICTURE, (100, 10, 500, 100)],
    ),
    "over-its-edge": (  # Half in: it never gave way.
        [("image", PICTURE), ("text", (200, 700, 400, 800))],
        [PICTURE, (200, 700, 400, 800)],
    ),
}


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("case", UNTOUCHED)
async def test_a_page_where_nothing_sticks_out_is_cut_as_before(
    case: str, profile: str
) -> None:
    found, read = UNTOUCHED[case]
    data = noise()

    outcome, sent = await parse(data, found, profile)

    assert sent == sorted(crop_of(data, box, profile) for box in read)
    assert boxes_of(outcome) == read


def test_a_crop_moved_by_a_pixel_is_another_request() -> None:
    data = noise()
    x0, y0, x1, y1 = PICTURE

    for moved in ((x0 + 1, y0, x1, y1), (x0, y0, x1, y1 + 1)):
        assert crop_of(data, moved, "glm-ocr") != crop_of(data, PICTURE, "glm-ocr")
    image = Image.open(BytesIO(data))
    assert ImageChops.difference(image, ImageChops.offset(image, 1, 0)).getbbox()


def found(*regions: tuple[str, Box]) -> list[Region]:
    return [
        Region(label=label, box=box, score=0.9, order=order)
        for order, (label, box) in enumerate(regions)
    ]


def test_what_a_picture_grew_to_hold_is_kept_on_it() -> None:
    (kept,) = postprocess(
        found(
            ("image", PICTURE),
            ("text", STICKING["left"]),
            ("text", (150, 400, 300, 460)),
        ),
        SIZE,
        LayoutConfig(),
    )

    assert kept.box == PICTURE
    assert kept.taken == (STICKING["left"],)
    assert kept.extent == (50, 150, 500, 750)


def test_one_left_out_late_is_not_grown_over() -> None:
    # The first makes the picture grow downwards, past where the second lies,
    # which is left out for the region under it.
    first, second = (40, 600, 360, 760), (300, 690, 470, 770)
    under = (380, 765, 480, 800)

    kept = postprocess(
        found(("image", PICTURE), ("text", first), ("text", second), ("text", under)),
        SIZE,
        LayoutConfig(),
    )

    picture = kept[0]
    assert picture.taken == ()
    assert [region.box for region in kept] == [PICTURE, first, second, under]


def test_what_a_text_region_holds_is_left_to_it() -> None:
    # It lies in the picture and in a paragraph that is read on its own.
    paragraph, held = (10, 300, 350, 360), (90, 310, 200, 350)

    kept = postprocess(
        found(("image", PICTURE), ("text", paragraph), ("text", held)),
        SIZE,
        LayoutConfig(),
    )

    assert [region.box for region in kept] == [PICTURE, paragraph]
    assert kept[0].taken == ()


def test_of_two_boxes_that_are_left_out_the_inner_one_is_not_asked() -> None:
    outer, inner = (50, 300, 350, 360), (85, 310, 200, 350)
    neighbour = (10, 600, 90, 660)

    kept = postprocess(
        found(
            ("image", PICTURE),
            ("text", outer),
            ("text", inner),
            ("text", neighbour),
        ),
        SIZE,
        LayoutConfig(),
    )

    assert [region.box for region in kept] == [PICTURE, outer, neighbour]


# Between two boxes that are not pictures the one inside gives way as it did.
async def test_nothing_but_a_picture_grows() -> None:
    outer: Box = (100, 450, 500, 560)
    inner: Box = (150, 500, 520, 540)  # 95 % inside, out by 20 pixels.
    data = noise()

    outcome, sent = await parse(data, [("text", outer), ("text", inner)], "glm-ocr")

    assert boxes_of(outcome) == [outer]
    assert sent == [crop_of(data, outer, "glm-ocr")]
