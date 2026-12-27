"""What gives way to a picture lies wholly inside what is sent: a region that
sticks out of the picture makes the crop grow, and what is read by another
region stays out of the grown part."""

import base64
import json
import math
from collections.abc import Sequence
from io import BytesIO

import httpx
import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFont

from pipeline_support import StandInLayout, completion, pipeline_config
from slm_ocr.pipeline import parsing
from slm_ocr.pipeline.ink import PageInk
from slm_ocr.pipeline.layout import LayoutConfig, Region, postprocess
from slm_ocr.pipeline.parsing import ParseOutcome, Pipeline
from slm_ocr.pipeline.recognition import RecognitionConfig, crop_region
from slm_ocr.result import Element

pytestmark = pytest.mark.anyio

Box = tuple[float, float, float, float]

PAGE = (600, 800)
# Large enough to be taken for the page by a profile that sends no pictures.
PICTURE: Box = (100, 150, 500, 750)
# A region each, about a sixth of it outside the picture, and the part outside.
STICKING: dict[str, tuple[Box, Box]] = {
    "left": ((50, 300, 350, 360), (50, 300, 100, 360)),
    "right": ((250, 400, 550, 460), (500, 400, 550, 460)),
    "top": ((200, 120, 400, 320), (200, 120, 400, 150)),
    "bottom": ((200, 600, 400, 780), (200, 750, 400, 780)),
}


def page(*marks: Box) -> bytes:
    """A white page with print at the top left of each box of ``marks``, and
    words in the middle of the picture."""
    image = Image.new("RGB", PAGE, "white")
    draw = ImageDraw.Draw(image)
    for x0, y0, _, _ in marks:
        draw.text((x0 + 4, y0 + 4), "due", fill="black", font_size=20)
    draw.text((200, 500), "Total due: 42 EUR", fill="black", font_size=28)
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


def dark_in(sent: Image.Image, extent: Box, box: Box) -> bool:
    """Whether ``sent``, a crop of ``extent`` at any size, has print where the
    page has ``box``."""
    x0, y0, x1, y1 = extent
    across, down = sent.width / (x1 - x0), sent.height / (y1 - y0)
    part = sent.crop(
        (
            round((box[0] - x0) * across),
            round((box[1] - y0) * down),
            round((box[2] - x0) * across),
            round((box[3] - y0) * down),
        )
    )
    darkest = part.getextrema()[0]
    assert isinstance(darkest, int)
    return darkest < 128


def grown_to(element: Element) -> Box:
    """The element's box in the pixels of the page."""
    x0, y0, x1, y1 = element.bounding_box
    return (x0 * PAGE[0], y0 * PAGE[1], x1 * PAGE[0], y1 * PAGE[1])


def holds(outer: Box, inner: Box) -> bool:
    return (
        outer[0] <= inner[0] + 1e-6
        and outer[1] <= inner[1] + 1e-6
        and outer[2] >= inner[2] - 1e-6
        and outer[3] >= inner[3] - 1e-6
    )


def ink_of(data: bytes, within: Box) -> Box:
    """The box of the dark pixels of the page in ``data`` within ``within``."""
    x0, y0, x1, y1 = (int(side) for side in within)
    grey = Image.open(BytesIO(data)).convert("L").crop((x0, y0, x1, y1))
    found = grey.point([255 if value < 128 else 0 for value in range(256)]).getbbox()
    assert found is not None
    return (found[0] + x0, found[1] + y0, found[2] + x0, found[3] + y0)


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
    extent = grown_to(element)
    assert holds(extent, ink_of(page(outside), outside))
    assert holds(union(PICTURE, region), extent)
    (sent,) = engine.images
    assert dark_in(sent, extent, ink_of(page(outside), outside))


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
    (element,) = parsed.result.elements
    extent = grown_to(element)
    data = page(*[outside for _, outside in STICKING.values()])
    (sent,) = engine.images
    for _, outside in STICKING.values():
        assert holds(extent, ink_of(data, outside))
        assert dark_in(sent, extent, ink_of(data, outside))


# A region below the picture, beside the one that sticks out, in the part the
# crop grows by.
NEIGHBOUR: Box = (50, 755, 190, 798)


@pytest.mark.parametrize("profile", PROFILES)
async def test_what_another_region_reads_stays_out_of_the_grown_part(
    profile: str,
) -> None:
    region, outside = STICKING["bottom"]
    engine = Engine()

    parsed = await parse(
        page(outside, NEIGHBOUR),
        [("image", PICTURE), ("text", region), ("text", NEIGHBOUR)],
        engine,
        profile,
    )

    assert parsed.result is not None
    assert len(parsed.result.elements) == 2
    extent = grown_to(parsed.result.elements[0])
    picture = max(engine.images, key=lambda image: image.height)
    assert dark_in(picture, extent, ink_of(page(outside), outside))
    # The neighbour's print is in the neighbour's crop alone.
    assert not dark_in(picture, extent, (100, 755, 190, extent[3]))


@pytest.mark.parametrize("profile", PROFILES)
async def test_a_page_where_nothing_sticks_out_is_sent_as_before(
    profile: str,
) -> None:
    inside: Box = (150, 300, 300, 360)
    engine, alone = Engine(), Engine()

    await parse(page(), [("image", PICTURE), ("text", inside)], engine, profile)
    await parse(page(), [("image", PICTURE)], alone, profile)

    assert engine.urls == alone.urls


# By a pixel or two, and by a strip of blank paper.
@pytest.mark.parametrize(
    "region",
    [(150, 400, 502, 460), (300, 300, 540, 360), (200, 700, 400, 760)],
    ids=["two-pixels", "right", "bottom"],
)
@pytest.mark.parametrize("profile", PROFILES)
async def test_the_crop_does_not_grow_to_hold_blank_paper(
    region: Box, profile: str
) -> None:
    engine, alone = Engine(), Engine()

    parsed = await parse(
        page(), [("image", PICTURE), ("text", region)], engine, profile
    )
    await parse(page(), [("image", PICTURE)], alone, profile)

    assert engine.urls == alone.urls
    assert parsed.result is not None
    (element,) = parsed.result.elements
    assert element.bounding_box == pytest.approx(
        (100 / 600, 150 / 800, 500 / 600, 750 / 800)
    )


# Between two boxes that are not pictures, the one inside gives way as it did,
# and what is cut off it is blank paper on a page like this one.
async def test_a_box_that_sticks_out_of_a_text_box_loses_no_print() -> None:
    outer: Box = (100, 450, 500, 560)
    inner: Box = (150, 500, 520, 540)  # 95 % inside, out by 20 pixels.
    data = page()
    engine = Engine()

    parsed = await parse(data, [("text", outer), ("text", inner)], engine, "glm-ocr")

    assert parsed.result is not None
    assert len(parsed.result.elements) == 1
    ink = PageInk.of(Image.open(BytesIO(data)))
    assert not ink.in_picture(inner, without=[outer])


def test_the_crop_of_a_box_is_as_before_where_all_it_took_is_inside_it() -> None:
    image = Image.effect_noise(PAGE, 80).convert("RGB")

    plain = crop_region(image, PICTURE, margin=10)
    grown = crop_region(image, PICTURE, margin=10, also=[(95, 145, 300, 300)])

    assert plain.size == grown.size
    assert ImageChops.difference(plain, grown).getbbox() is None


def test_the_crop_leaves_out_the_boxes_it_is_given_and_nothing_else() -> None:
    black = Image.new("RGB", PAGE, "black")
    also: list[Box] = [(60, 150, 500, 780)]
    blank: list[Box] = [(100, 200, 200, 220), (590, 790, 600, 800)]

    grown = crop_region(black, PICTURE, also=also, blank=blank).convert("L")

    assert grown.size == (440, 630)
    painted = grown.point([255 if value else 0 for value in range(256)])
    assert painted.getbbox() == (40, 50, 140, 70)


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
    assert kept.extent == (50, 150, 500, 750)


@pytest.mark.parametrize("profile", PROFILES)
async def test_a_line_the_edge_cuts_through_is_sent_whole(profile: str) -> None:
    # A region of two lines, the lower one half above and half below the
    # picture's lower edge.
    region: Box = (200, 660, 400, 766)
    image = Image.open(BytesIO(page())).convert("RGB")
    draw = ImageDraw.Draw(image)
    for y in (668, 741):
        draw.text((204, y), "due this week", fill="black", font_size=20)
    out = BytesIO()
    image.save(out, format="PNG")
    engine = Engine()

    parsed = await parse(
        out.getvalue(), [("image", PICTURE), ("text", region)], engine, profile
    )

    assert parsed.result is not None
    (element,) = parsed.result.elements
    lower = ink_of(out.getvalue(), (200, 735, 400, 790))
    assert holds(grown_to(element), lower)


class Sent:
    """What the pipeline cut out of the page: each crop, and what it was asked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.crops: list[tuple[Box, Image.Image]] = []
        real = crop_region

        def cut(
            image: Image.Image,
            box: Box,
            *,
            margin: int = 0,
            also: Sequence[Box] = (),
            blank: Sequence[Box] = (),
        ) -> Image.Image:
            made = real(image, box, margin=margin, also=also, blank=blank)
            self.crops.append((union(box, *also), made))
            return made

        monkeypatch.setattr(parsing, "crop_region", cut)


def written(
    size: tuple[int, int], at: Sequence[tuple[float, float]], words: str
) -> tuple[Image.Image, list[Box]]:
    """A page with ``words`` written at each place of ``at``, and the box of the
    ink of each."""
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(round(size[1] * 0.012))
    boxes: list[Box] = []
    for place in at:
        draw.text(place, words, font=font, fill="black")
        x0, y0, x1, y1 = (int(side) for side in draw.textbbox(place, words, font=font))
        # The box of what is dark enough to be ink, without the faint fringe.
        found = (
            image.convert("L")
            .crop((x0, y0, x1, y1))
            .point([255 if value < 207 else 0 for value in range(256)])
            .getbbox()
        )
        assert found is not None
        boxes.append((x0 + found[0], y0 + found[1], x0 + found[2], y0 + found[3]))
    return image, boxes


def whole(crop: tuple[Box, Image.Image], page_image: Image.Image, line: Box) -> str:
    """What became of the ``line`` of the page in a crop: it is all there as it
    was, ``kept``, all there and white, ``painted``, clear of the crop, ``out``,
    or else ``halved``."""
    (left, top, right, bottom), made = crop
    left, top = math.floor(left), math.floor(top)
    x0, y0, x1, y1 = (round(side) for side in line)
    if x1 <= left or y1 <= top or x0 >= math.ceil(right) or y0 >= math.ceil(bottom):
        return "out"
    if x0 < left or y0 < top or x1 > math.ceil(right) or y1 > math.ceil(bottom):
        return "halved"
    there = made.crop((x0 - left, y0 - top, x1 - left, y1 - top)).convert("L")
    if (
        ImageChops.difference(
            there, page_image.crop((x0, y0, x1, y1)).convert("L")
        ).getbbox()
        is None
    ):
        return "kept"
    return "painted" if there.getextrema() == (255, 255) else "halved"


async def parse_image(
    image: Image.Image,
    found: Sequence[tuple[str, Box]],
    profile: str,
) -> ParseOutcome:
    out = BytesIO()
    image.save(out, format="PNG")
    return await parse(out.getvalue(), found, Engine(), profile)


WORDS = "Total due this week: forty two euros, payable by return of post."
SIZES = [(1654, 2339), (2480, 3500)]


@pytest.mark.parametrize("profile", ["glm-ocr", "paddleocr-vl-1.8"])
@pytest.mark.parametrize("share", [0.03, 0.2, 0.36, 0.6, 0.97])
@pytest.mark.parametrize("edge", ["top", "bottom"])
@pytest.mark.parametrize("size", SIZES, ids=["1654", "2480"])
async def test_no_line_is_on_both_sides_of_an_upper_or_lower_edge(
    size: tuple[int, int],
    edge: str,
    share: float,
    profile: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    width, height = size
    picture: Box = (width * 0.08, height * 0.15, width * 0.92, height * 0.85)
    _, (probe,) = written(size, [(0, 0)], WORDS)
    high, above = probe[3] - probe[1], probe[1]
    leading = high * 1.8
    # A block of six lines, the outermost with ``share`` of its height outside.
    if edge == "bottom":
        last = picture[3] - high * (1 - share) - above
        places = [(width * 0.12, last - leading * n) for n in range(6)]
    else:
        first = picture[1] - high * share - above
        places = [(width * 0.12, first + leading * n) for n in range(6)]
    middle = [(width * 0.12, height * 0.4 + leading * n) for n in range(10)]
    image, lines = written(size, [*places, *middle], WORDS)
    block = union(*lines[:6])
    sent = Sent(monkeypatch)

    parsed = await parse_image(image, [("image", picture), ("text", block)], profile)

    assert parsed.result is not None
    assert len(parsed.result.elements) == 1
    (crop,) = sent.crops
    assert [whole(crop, image, line) for line in lines] == ["kept"] * 16


@pytest.mark.parametrize("profile", ["glm-ocr", "paddleocr-vl-1.8"])
@pytest.mark.parametrize("share", [0.02, 0.1, 0.16])
@pytest.mark.parametrize("edge", ["left", "right"])
@pytest.mark.parametrize("size", SIZES, ids=["1654", "2480"])
async def test_no_line_is_on_both_sides_of_a_side_edge(
    size: tuple[int, int],
    edge: str,
    share: float,
    profile: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    width, height = size
    picture: Box = (width * 0.2, height * 0.05, width * 0.8, height * 0.95)
    _, (probe,) = written(size, [(0, 0)], WORDS)
    long = probe[2] - probe[0]
    x = (
        picture[0] - long * share - probe[0]
        if edge == "left"
        else picture[2] - long * (1 - share) - probe[0]
    )
    places = [(x, height * 0.2 + height * 0.03 * n) for n in range(4)]
    middle = [(width * 0.3, height * 0.45 + height * 0.03 * n) for n in range(10)]
    image, lines = written(size, [*places, *middle], WORDS)
    sent = Sent(monkeypatch)

    await parse_image(image, [("image", picture), ("text", union(*lines[:4]))], profile)

    (crop,) = sent.crops
    assert [whole(crop, image, line) for line in lines] == ["kept"] * 14


@pytest.mark.parametrize("label", ["table", "figure_title"])
@pytest.mark.parametrize("into", [3, 7, 10, 12, 20])
async def test_a_box_kept_in_a_page_that_runs_into_the_next_line_halves_none(
    into: int, label: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    size = (1654, 2339)
    picture: Box = (100, 300, 1550, 2000)
    places = [(200.0, 500.0 + 60 * n) for n in range(10)]
    image, lines = written(size, places, WORDS)
    # The second and third lines, and ``into`` pixels of the fourth.
    kept: Box = (lines[1][0] - 2, lines[1][1] - 2, lines[2][2] + 2, lines[3][1] + into)
    sent = Sent(monkeypatch)

    await parse_image(image, [("image", picture), (label, kept)], "paddleocr-vl-1.8")

    page_crop = max(sent.crops, key=lambda crop: crop[1].height)
    fates = [whole(page_crop, image, line) for line in lines]
    assert fates[1:3] == ["painted", "painted"]
    assert fates[:1] + fates[3:] == ["kept"] * 8


@pytest.mark.parametrize("profile", ["glm-ocr", "paddleocr-vl-1.8"])
async def test_a_line_that_the_grown_edge_would_cut_is_held_too(
    profile: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    size = (1654, 2339)
    picture: Box = (100, 300, 1550, 2000)
    # A block that sticks out below, and beside it a line that no region holds,
    # a little lower than the block's last: the grown edge would go through it.
    block_at = [(200.0, 1855.0 + 50 * n) for n in range(4)]
    beside_at = [(1100.0, 2020.0)]
    middle = [(200.0, 700.0 + 60 * n) for n in range(10)]
    image, lines = written(size, [*block_at, *beside_at, *middle], "Total due: 42.")
    block = union(*lines[:4])
    sent = Sent(monkeypatch)

    await parse_image(image, [("image", picture), ("text", block)], profile)

    (crop,) = sent.crops
    assert [whole(crop, image, line) for line in lines] == ["kept"] * len(lines)
