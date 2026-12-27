"""What gives way to a picture lies wholly inside what is sent: a region that
sticks out of the picture makes the crop grow, and what is read by another
region stays out of the grown part."""

import base64
import itertools
import json
from collections.abc import Sequence
from io import BytesIO

import httpx
import pytest
from PIL import Image, ImageChops, ImageDraw

from pipeline_support import StandInLayout, completion, pipeline_config
from slm_ocr.pipeline.layout import LayoutConfig, Region, postprocess
from slm_ocr.pipeline.parsing import ParseOutcome, Pipeline
from slm_ocr.pipeline.recognition import RecognitionConfig, crop_region

pytestmark = pytest.mark.anyio

Box = tuple[float, float, float, float]

PAGE = (600, 800)
# Large enough to be taken for the page by a profile that sends no pictures.
PICTURE: Box = (100, 150, 500, 750)
# A region each, a sixth of it outside the picture, and the part outside.
STICKING: dict[str, tuple[Box, Box]] = {
    "left": ((60, 300, 300, 360), (60, 300, 100, 360)),
    "right": ((300, 300, 540, 360), (500, 300, 540, 360)),
    "top": ((200, 140, 400, 200), (200, 140, 400, 150)),
    "bottom": ((200, 700, 400, 760), (200, 750, 400, 760)),
}


def page(*marks: Box) -> bytes:
    """A white page with something black inside each box of ``marks``, and words
    in the middle of the picture."""
    image = Image.new("RGB", PAGE, "white")
    draw = ImageDraw.Draw(image)
    for x0, y0, x1, y1 in marks:
        draw.rectangle((x0 + 2, y0 + 2, x1 - 3, y1 - 3), fill="black")
    draw.text((200, 450), "Total due: 42 EUR", fill="black", font_size=28)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


class Engine:
    def __init__(self) -> None:
        self.images: list[Image.Image] = []
        self.urls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = json.loads(request.content)["messages"][0]["content"][0]["image_url"][
            "url"
        ]
        self.urls.append(url)
        data = base64.b64decode(url.split(",", 1)[1])
        self.images.append(Image.open(BytesIO(data)).convert("L"))
        return httpx.Response(200, json=completion("read"))


async def parse(
    data: bytes,
    found: Sequence[tuple[str, Box]],
    engine: Engine,
    profile: str,
) -> ParseOutcome:
    layout = StandInLayout(
        {
            1: [
                Region(label=label, box=box, score=0.9, order=order)
                for order, (label, box) in enumerate(found)
            ]
        }
    )
    async with Pipeline(
        pipeline_config(recognition=RecognitionConfig(profile=profile)),
        layout=layout,
        transport=httpx.MockTransport(engine),
    ) as pipeline:
        return await pipeline.parse(data)


def value_at(image: Image.Image, at: tuple[int, int]) -> int:
    value = image.getpixel(at)
    assert isinstance(value, int)
    return value


def dark_at(sent: Image.Image, extent: Box, point: tuple[float, float]) -> bool:
    """Whether ``sent``, a crop of ``extent`` at any size, is dark where the page
    has ``point``."""
    x0, y0, x1, y1 = extent
    x = round((point[0] - x0) / (x1 - x0) * (sent.width - 1))
    y = round((point[1] - y0) / (y1 - y0) * (sent.height - 1))
    return value_at(sent, (x, y)) < 128


def middle(box: Box) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def union(*boxes: Box) -> Box:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


PROFILES = ["glm-ocr", "paddleocr-vl-1.8", "qwen3.5-4b"]


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("edge", STICKING)
async def test_what_sticks_out_of_a_picture_is_sent_with_it(
    edge: str, profile: str
) -> None:
    region, outside = STICKING[edge]
    engine = Engine()

    parsed = await parse(
        page(outside), [("image", PICTURE), ("text", region)], engine, profile
    )

    assert parsed.result is not None
    (element,) = parsed.result.elements
    extent = union(PICTURE, region)
    assert element.bounding_box == pytest.approx(
        (extent[0] / 600, extent[1] / 800, extent[2] / 600, extent[3] / 800)
    )
    (sent,) = engine.images
    assert dark_at(sent, extent, middle(outside))


@pytest.mark.parametrize("profile", PROFILES)
async def test_what_sticks_out_at_every_edge_at_once(profile: str) -> None:
    engine = Engine()

    parsed = await parse(
        page(*[outside for _, outside in STICKING.values()]),
        [("image", PICTURE), *[("text", region) for region, _ in STICKING.values()]],
        engine,
        profile,
    )

    assert parsed.result is not None
    assert len(parsed.result.elements) == 1
    extent = union(PICTURE, *[region for region, _ in STICKING.values()])
    (sent,) = engine.images
    for _, outside in STICKING.values():
        assert dark_at(sent, extent, middle(outside))


# A region below the picture that overlaps the part the crop grows by.
NEIGHBOUR: Box = (100, 752, 400, 798)


@pytest.mark.parametrize("profile", PROFILES)
async def test_what_another_region_reads_stays_out_of_the_grown_part(
    profile: str,
) -> None:
    region, outside = STICKING["bottom"]
    engine = Engine()

    parsed = await parse(
        page(outside, (120, 752, 180, 798)),
        [("image", PICTURE), ("text", region), ("text", NEIGHBOUR)],
        engine,
        profile,
    )

    assert parsed.result is not None
    assert len(parsed.result.elements) == 2
    extent = union(PICTURE, region)
    picture = max(engine.images, key=lambda image: image.height)
    assert dark_at(picture, extent, middle(outside))
    # The neighbour's mark is in the neighbour's crop alone.
    assert not dark_at(picture, extent, (150, 756))


@pytest.mark.parametrize("profile", PROFILES)
async def test_a_page_where_nothing_sticks_out_is_sent_as_before(
    profile: str,
) -> None:
    inside: Box = (150, 300, 300, 360)
    engine, alone = Engine(), Engine()

    await parse(page(), [("image", PICTURE), ("text", inside)], engine, profile)
    await parse(page(), [("image", PICTURE)], alone, profile)

    assert engine.urls == alone.urls


def test_the_crop_of_a_box_is_as_before_where_all_it_took_is_inside_it() -> None:
    image = Image.effect_noise(PAGE, 80).convert("RGB")

    plain = crop_region(image, PICTURE, margin=10)
    grown = crop_region(image, PICTURE, margin=10, also=[(95, 145, 300, 300)])

    assert plain.size == grown.size
    assert ImageChops.difference(plain, grown).getbbox() is None


def test_only_what_is_read_elsewhere_is_painted_and_never_the_box_itself() -> None:
    black = Image.new("RGB", PAGE, "black")
    also: list[Box] = [(60, 300, 300, 360), (300, 700, 400, 780)]
    # All of the page, the worst there is, and a box clear of the crop.
    apart: list[Box] = [(0, 0, 600, 800), (590, 790, 600, 800)]

    grown = crop_region(black, PICTURE, also=also, apart=apart).convert("L")

    extent = union(PICTURE, *also)
    assert grown.size == (round(extent[2] - extent[0]), round(extent[3] - extent[1]))
    inner = grown.crop(
        (
            round(PICTURE[0] - extent[0]),
            round(PICTURE[1] - extent[1]),
            round(PICTURE[2] - extent[0]),
            round(PICTURE[3] - extent[1]),
        )
    )
    assert inner.getextrema() == (0, 0)
    # What the box took stays, and the rest of the grown part is white.
    assert value_at(grown, (5, 180)) == 0
    assert value_at(grown, (5, 5)) == 255


@pytest.mark.parametrize(
    ("over_x", "over_y"), list(itertools.product([0, 0.1, 0.2], repeat=2))
)
def test_a_grown_crop_is_never_mostly_paint(over_x: float, over_y: float) -> None:
    # A region gives way only where four fifths of it are inside, so it can
    # stick out by no more than a fifth of itself, and the box stays most of
    # the crop.
    black = Image.new("RGB", PAGE, "black")
    also: list[Box] = [
        (100 - over_x * 240, 300, 340 - over_x * 240, 360),
        (200, 750 - 60 * (1 - over_y), 400, 750 + 60 * over_y),
    ]

    grown = crop_region(black, PICTURE, also=also, apart=[(0, 0, 600, 800)])

    histogram = grown.convert("L").histogram()
    assert histogram[255] < sum(histogram) / 2


def test_what_gave_way_to_a_picture_is_kept_on_it() -> None:
    region, _ = STICKING["left"]
    found = [
        Region(label="image", box=PICTURE, score=0.9, order=0),
        Region(label="text", box=region, score=0.9, order=1),
        Region(label="text", box=(150, 400, 300, 460), score=0.9, order=2),
    ]

    (kept,) = postprocess(found, PAGE, LayoutConfig())

    assert kept.box == PICTURE
    assert kept.taken == (region,)
    assert kept.extent == (60, 150, 500, 750)
