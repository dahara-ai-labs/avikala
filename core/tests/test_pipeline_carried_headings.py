"""A table that goes on over the page is read with the headings of the page where
they stand (#252): that picture is read in place of the other, and the headings
are taken out of the answer again."""

import asyncio
import base64
import gc
import json
import unicodedata
import weakref
from collections.abc import Callable, Mapping, Sequence
from io import BytesIO

import httpx
import numpy as np
import pytest
from PIL import Image, ImageFilter

from avikala.pipeline import carried_headings, parsing
from avikala.pipeline.carried_headings import (
    Cut,
    Headings,
    NotJoined,
    headings_of,
    joined_picture,
    seen,
    without_headings,
)
from avikala.pipeline.config import PipelineConfig
from avikala.pipeline.documents import PageImage, open_document
from avikala.pipeline.events import ElementDone, ParseEvent
from avikala.pipeline.figure_lines import LATIN_LINE
from avikala.pipeline.layout import Region
from avikala.pipeline.parsing import Outcome, ParseOutcome, Pipeline
from avikala.pipeline.profiles import CropGeometry, load_profile
from avikala.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionConfig,
    RecognitionFailure,
    RecognitionKind,
    RegionRef,
    crop_region,
)
from avikala.pipeline.report import CarriedHeadings
from avikala.pipeline.table_check import check_result
from avikala.result import CheckState, Element, ElementType, TextFormat
from language_samples import SENTENCES
from pipeline_support import ENGINE, StandInLayout, completion
from statement_pictures import (
    HEADINGS,
    OTHER_HEADINGS,
    Page,
    Table,
    Text,
    html,
    pdf,
    rows,
    statement,
    without,
)

pytestmark = pytest.mark.anyio


def read(table: str, **changes: object) -> RecognisedText:
    return RecognisedText(
        text=table, text_format=TextFormat.HTML, attempts=1, **changes
    )  # type: ignore[arg-type]


def merged(body: Sequence[Sequence[str]]) -> str:
    """``body`` as it comes back without its headings: money out and money in as
    one column."""
    if len(body[0]) != len(HEADINGS):
        return html(body)
    return html([[*row[:3], row[3] or row[4], *row[5:]] for row in body])


def table_of(page: Page) -> Table:
    return next(part for part in page.parts if isinstance(part, Table))


def headed(page: Page, headings: Sequence[str] = HEADINGS) -> str:
    """What is read of the page's table with ``headings`` above it."""
    table = table_of(page)
    own = [table.headings] if table.headings else []
    return html([headings, *own, *table.body])


class Stand:
    """A recogniser that answers a table by its picture: as ``alone`` for its
    own crop, and as ``under`` says for a taller one."""

    def __init__(
        self,
        pages: Sequence[Page],
        *,
        under: Mapping[int, Recognition] | None = None,
        alone: Mapping[int, Recognition] | None = None,
    ) -> None:
        self.pages = pages
        self.under = dict(under or {})
        self.alone = dict(alone or {})
        self.sent: list[tuple[int, str, str]] = []
        """The page, what was sent of it, and for a table ``alone`` or
        ``headed``."""
        self.wait: dict[tuple[int, str], asyncio.Event] = {}
        self.arrived: dict[tuple[int, str], asyncio.Event] = {}

    def prepare(self, image: Image.Image) -> bytes:
        return b"%d %d" % image.size

    async def recognise(
        self,
        payload: bytes,
        *,
        kind: RecognitionKind,
        element_type: ElementType,
        ref: RegionRef,
    ) -> Recognition:
        page = self.pages[ref.page - 1]
        part = page.parts[ref.order]
        how = "alone"
        if isinstance(part, Table):
            height = int(payload.split()[1])
            box = page.regions[ref.order].box
            if height > box[3] - box[1] + 10:
                how = "headed"
        self.sent.append((ref.page, kind.value, how))
        key = ref.page, how
        if isinstance(part, Table):
            self.arrived.setdefault(key, asyncio.Event()).set()
            if key in self.wait:
                await self.wait[key].wait()
        if isinstance(part, Text):
            return RecognisedText(text=part.words, attempts=1)
        if how == "headed":
            return self.under.get(ref.page) or read(headed(page))
        return self.alone.get(ref.page) or read(
            part.html if part.headings else merged(part.body)
        )

    def tables(self) -> list[tuple[int, str]]:
        """The tables sent, by page."""
        return sorted((page, how) for page, kind, how in self.sent if kind == "table")


async def parse(
    pages: Sequence[Page],
    stand: Stand | None = None,
    *,
    events: list[ParseEvent] | None = None,
    language: str | None = None,
    **settings: object,
) -> tuple[ParseOutcome, Stand]:
    stand = stand or Stand(pages)
    config: dict[str, object] = {
        "engine": ENGINE,
        "recognition": RecognitionConfig(profile="glm-ocr"),
        **settings,
    }
    pipeline = Pipeline(
        PipelineConfig.model_validate(config),
        layout=StandInLayout(
            {number: page.regions for number, page in enumerate(pages, start=1)}
        ),
        recogniser=stand,
    )
    observer = events.append if events is not None else None
    async with pipeline:
        outcome = await asyncio.wait_for(
            pipeline.parse(
                pdf([page.image for page in pages]),
                observer=observer,
                language=language,
            ),
            60,
        )
    return outcome, stand


def tables(outcome: ParseOutcome) -> list[Element]:
    assert outcome.result is not None
    return [e for e in outcome.result.elements if e.type is ElementType.TABLE]


@pytest.mark.parametrize("ruled", [False, True], ids=["unruled", "ruled"])
async def test_the_headings_are_carried_to_every_later_page(ruled: bool) -> None:
    pages = statement(ruled=ruled)

    outcome, stand = await parse(pages)

    assert stand.tables() == [(1, "alone"), (2, "headed"), (3, "headed")]
    assert [table.text for table in tables(outcome)] == [
        table_of(page).html for page in pages
    ]
    assert outcome.outcome is Outcome.SUCCEEDED
    first = tables(outcome)[0].id
    assert outcome.report.headings_carried == tuple(
        CarriedHeadings(
            element_id=table.id,
            page=table.page,
            from_element_id=first,
            from_page=1,
            used=True,
        )
        for table in tables(outcome)[1:]
    )
    # A table read so counts once.
    assert outcome.report.recognition_requests == len(stand.sent)


async def test_the_element_keeps_its_own_box() -> None:
    pages = statement()

    with_headings, _ = await parse(pages)
    without_them, _ = await parse(pages, carry_headings=False)

    assert [t.bounding_box for t in tables(with_headings)] == [
        t.bounding_box for t in tables(without_them)
    ]


async def test_an_observer_is_told_the_table_without_the_added_row() -> None:
    pages = statement()
    events: list[ParseEvent] = []

    outcome, _ = await parse(pages, events=events)

    told = {e.id: e.text for e in events if isinstance(e, ElementDone)}
    assert all(told[table.id] == table.text for table in tables(outcome))


async def test_the_later_page_is_sent_before_the_headings_are_read() -> None:
    pages = statement(pages=2)
    stand = Stand(pages)
    stand.wait[1, "alone"] = stand.arrived[2, "headed"] = asyncio.Event()

    outcome, _ = await parse(pages, stand)

    assert outcome.outcome is Outcome.SUCCEEDED


@pytest.mark.parametrize(
    ("concurrency", "page_images"), [(1, 1), (1, 2), (2, 3), (1, 4)]
)
async def test_waiting_for_an_earlier_page_stops_nothing(
    concurrency: int, page_images: int
) -> None:
    pages = statement(pages=6, on_each=8)

    outcome, stand = await parse(
        pages, concurrency=concurrency, page_images=page_images
    )

    assert stand.tables() == [(1, "alone")] + [(n, "headed") for n in range(2, 7)]
    assert outcome.outcome is Outcome.SUCCEEDED


async def test_a_table_of_one_page_is_not_looked_at(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def never(*_: object) -> None:
        raise AssertionError("a picture was looked at")

    monkeypatch.setattr(parsing, "seen", never)

    outcome, stand = await parse(statement(pages=1))

    assert stand.tables() == [(1, "alone")]
    assert outcome.report.headings_carried == ()


async def test_a_page_that_ends_with_text_costs_the_next_one_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def never(*_: object) -> None:
        raise AssertionError("a picture was looked at")

    monkeypatch.setattr(carried_headings, "writing_of", never)
    first, second = statement(pages=2)
    first = Page([*first.parts, Text("Thank you for banking with us")])

    _, stand = await parse([first, second])

    assert stand.tables() == [(1, "alone"), (2, "alone")]


def _heading_between() -> list[Page]:
    first, second = statement(pages=2)
    title = Text("Deposits held for others", "paragraph_title")
    return [first, Page([title, *second.parts])]


def _text_after() -> list[Page]:
    first, second = statement(pages=2)
    table, number = first.parts[1], first.parts[2]
    return [Page([table, Text("All charges include tax"), number]), second]


def _other_columns() -> list[Page]:
    first, second = statement(pages=2)
    table = table_of(second)
    other = without(
        table,
        body=[[row[0], row[1], row[5]] for row in table.body],
        widths=(300, 500, 300),
    )
    return [first, Page([other])]


def _other_place_across() -> list[Page]:
    first, second = statement(pages=2)
    table = table_of(second)
    narrow = tuple(width * 3 // 4 for width in table.widths)
    return [first, Page([without(table, widths=narrow, left=200)])]


def _further_in() -> list[Page]:
    """The same columns, three hundredths of the page further in."""
    first, second = statement(pages=2)
    return [first, Page([without(table_of(second), left=110)])]


def _same_headings_again() -> list[Page]:
    first, second = statement(pages=2)
    return [first, Page([without(table_of(second), headings=HEADINGS)])]


def _headings_again_under_a_line() -> list[Page]:
    first, second = statement(pages=2)
    table = table_of(second)
    again = without(
        table, headings=("", "continued", "", "", "", ""), body=[HEADINGS, *table.body]
    )
    return [first, Page([again])]


def _turned_over() -> list[Page]:
    first, second = statement(pages=2)
    turned = Page([])
    box = second.regions[0].box
    width, height = turned.image.size
    turned.image = second.image.rotate(180)
    turned.parts = [table_of(second)]
    region = second.regions[0]
    turned.regions = [
        type(region)(
            label="table",
            box=(width - box[2], height - box[3], width - box[0], height - box[1]),
            score=0.9,
            order=0,
        )
    ]
    return [first, turned]


def _print_no_region_covers() -> list[Page]:
    first, second = statement(pages=2)
    lost = Page([Text("A second account follows"), *second.parts])
    del lost.regions[0]
    lost.parts = list(lost.parts[1:])
    lost.regions = [
        type(r)(label=r.label, box=r.box, score=r.score, order=order)
        for order, r in enumerate(lost.regions)
    ]
    return [first, lost]


@pytest.mark.parametrize(
    "made",
    [
        _heading_between,
        _text_after,
        _other_columns,
        _other_place_across,
        _further_in,
        _same_headings_again,
        _headings_again_under_a_line,
        _turned_over,
        _print_no_region_covers,
    ],
)
async def test_a_table_that_may_not_go_on_is_read_as_it_was(
    made: Callable[[], list[Page]],
) -> None:
    pages = made()

    outcome, stand = await parse(pages)

    assert (2, "headed") not in stand.tables()
    assert outcome.report.headings_carried == ()


async def test_furniture_between_them_does_not_part_the_tables() -> None:
    first, second = statement(pages=2)
    second = Page(
        [
            Text("Example Cooperative", "header"),
            Text("Page 2", "number"),
            *second.parts,
        ]
    )

    _, stand = await parse([first, second])

    assert (2, "headed") in stand.tables()


async def test_another_table_that_looks_the_same_keeps_its_own_headings() -> None:
    first, second = statement(pages=2)
    other = without(table_of(second), headings=OTHER_HEADINGS)
    pages = [first, Page([other])]

    outcome, _ = await parse(pages)

    assert tables(outcome)[1].text == other.html


async def test_headings_of_its_own_are_neither_doubled_nor_lost() -> None:
    """A page that repeats its headings, set otherwise across, is not told to by
    its picture and is joined: only the added row is taken out."""
    first, second = statement(pages=2)
    own = without(table_of(second), headings=HEADINGS, centred_headings=True)
    pages = [first, Page([own])]

    outcome, stand = await parse(pages)

    assert (2, "headed") in stand.tables()
    assert tables(outcome)[1].text == own.html
    assert [carried.used for carried in outcome.report.headings_carried] == [True]


async def test_a_last_page_with_only_the_totals_is_read_by_itself() -> None:
    first, second = statement(pages=2)
    totals = without(
        table_of(second), body=[["", "Total", "", "61,221.00", "12,000.00", ""]]
    )

    _, stand = await parse([first, Page([totals])])

    assert stand.tables() == [(1, "alone"), (2, "alone")]


async def test_a_table_is_compared_with_where_the_headings_stand() -> None:
    """Page 2 ends with the table; page 3's goes on from it, and the headings
    are still those of page 1, although page 2 starts with a line brought
    forward."""
    pages = statement()

    outcome, _ = await parse(pages)

    assert [c.from_page for c in outcome.report.headings_carried] == [1, 1]


def _wrong(page: Page) -> dict[str, Recognition]:
    table = table_of(page)
    body = list(table.body)
    other = ("Day", "Customer", "Voucher", "In", "Back", "Total")
    taken_in = [
        f"{heading} {cell}" for heading, cell in zip(HEADINGS, body[0], strict=True)
    ]
    return {
        "no row of headings": read(table.html),
        "other headings": read(html([other, *body])),
        "a column short": read(merged([HEADINGS, *body])),
        "a line taken into the headings": read(html([taken_in, *body[1:]])),
        "the headings alone": read(html([HEADINGS])),
        "a heading that runs into the table": read(
            headed(page).replace("<td>Date</td>", '<td rowspan="2">Date</td>', 1)
        ),
        "a second table": read(headed(page) + html([["a", "b"]])),
        "markdown": RecognisedText(
            text="|a|b|\n|-|-|\n|1|2|", text_format=TextFormat.MARKDOWN, attempts=1
        ),
        "cut off": RecognitionFailure(message="cut off", cut_off=True, attempts=1),
    }


@pytest.mark.parametrize("answer", _wrong(statement(pages=2)[1]))
async def test_a_refused_answer_has_the_table_read_by_itself(answer: str) -> None:
    pages = statement(pages=2)
    stand = Stand(pages, under={2: _wrong(pages[1])[answer]})

    outcome, _ = await parse(pages, stand)

    assert stand.tables() == [(1, "alone"), (2, "alone"), (2, "headed")]
    assert tables(outcome)[1].text == merged(table_of(pages[1]).body)
    assert outcome.outcome is Outcome.SUCCEEDED
    [carried] = outcome.report.headings_carried
    assert not carried.used
    assert outcome.report.recognition_requests == len(stand.sent) - 1


async def test_a_refused_answer_and_a_failed_one_is_a_failed_element() -> None:
    pages = statement(pages=2)
    failed = RecognitionFailure(message="no answer", attempts=4)
    stand = Stand(pages, under={2: failed}, alone={2: failed})

    outcome, _ = await parse(pages, stand)

    assert outcome.outcome is Outcome.PARTIAL
    assert [f.page for f in outcome.report.failures] == [2]
    assert outcome.report.retries == 6


def _no_headings_on_page_one(body: Sequence[Sequence[str]]) -> dict[str, str]:
    over = ["", "", "", "Money", "Money", ""]
    return {
        "a line of the table first": html(body),
        "two rows of headings": html([over, HEADINGS, *body]),
        "headings of years and dates": html([["31-03-2026"] * 6, *body]),
    }


@pytest.mark.parametrize("answer", _no_headings_on_page_one([["1"] * 6]))
async def test_nothing_is_carried_from_a_first_row_that_may_not_be_the_headings(
    answer: str,
) -> None:
    pages = statement()
    first = read(_no_headings_on_page_one(table_of(pages[0]).body)[answer])
    stand = Stand(pages, alone={1: first})

    outcome, _ = await parse(pages, stand, concurrency=1)

    assert all(table.text != headed(pages[1]) for table in tables(outcome))
    assert [t.text for t in tables(outcome)][1:] == [
        merged(table_of(page).body) for page in pages[1:]
    ]
    assert not any(c.used for c in outcome.report.headings_carried)


async def test_a_first_table_read_with_none_sends_no_later_one_twice() -> None:
    """Once it is read, a table with no headings to carry is known to have
    none, and a page after it that was not sent yet is sent once."""
    pages = statement(pages=2)
    stand = Stand(pages, alone={1: read(html(table_of(pages[0]).body))})
    layout = StandInLayout(
        {number: page.regions for number, page in enumerate(pages, start=1)}
    )
    read_first = asyncio.Event()

    class Late(StandInLayout):
        """Finds nothing on page 2 until page 1's table has been read."""

        def detect(self, page_image: PageImage) -> list[Region]:
            if page_image.page.number == 2:
                asyncio.run_coroutine_threadsafe(read_first.wait(), loop).result(30)
            return layout.detect(page_image)

    def told(event: ParseEvent) -> None:
        if isinstance(event, ElementDone) and event.type is ElementType.TABLE:
            read_first.set()

    loop = asyncio.get_running_loop()
    config = PipelineConfig(
        engine=ENGINE, recognition=RecognitionConfig(profile="glm-ocr")
    )
    async with Pipeline(config, layout=Late({}), recogniser=stand) as pipeline:
        outcome = await asyncio.wait_for(
            pipeline.parse(pdf([page.image for page in pages]), observer=told), 60
        )

    assert stand.tables() == [(1, "alone"), (2, "alone")]
    assert outcome.report.headings_carried == ()


async def test_a_first_table_that_failed_carries_nothing() -> None:
    pages = statement(pages=2)
    failed = RecognitionFailure(message="no answer", attempts=1)
    stand = Stand(pages, alone={1: failed})

    outcome, _ = await parse(pages, stand)

    assert tables(outcome)[1].text == merged(table_of(pages[1]).body)


async def test_the_checks_look_at_the_table_as_it_stands() -> None:
    pages = statement(pages=2)

    outcome, _ = await parse(pages)

    assert outcome.result is not None
    assert [check.state for check in outcome.checks] == [CheckState.DONE]
    assert outcome.findings == ()
    assert check_result(outcome.result).tables == 2


def _scanned(page: Page, seed: int, tilt: float, noise: int = 7) -> Page:
    """``page`` as a scan of it: grey paper, tilted, soft and grainy."""
    # Paper at 229 of 255 and ink at 20.
    paler = [value * 82 // 100 + 20 for value in range(256)]
    grey = page.image.convert("L").point(paler)
    grey = grey.rotate(tilt, fillcolor=228, resample=Image.Resampling.BICUBIC)
    grey = grey.filter(ImageFilter.GaussianBlur(0.6))
    values = np.asarray(grey, dtype=np.float32)
    grain = np.random.default_rng(seed).normal(0, noise, values.shape)
    made = Page([])
    made.parts, made.regions = page.parts, page.regions
    made.image = Image.fromarray(
        np.clip(values + grain, 0, 255).astype(np.uint8)
    ).convert("RGB")
    return made


def _photographed(page: Page, seed: int) -> Page:
    """``page`` as a photograph of it: the light falls off to one side."""
    made = _scanned(page, seed, 0.3, noise=4)
    values = np.asarray(made.image, dtype=np.float32)
    light = np.linspace(1.0, 0.72, values.shape[1], dtype=np.float32)
    lit = (values * light[None, :, None]).astype(np.uint8)
    made.image = Image.fromarray(lit)
    return made


@pytest.mark.parametrize("ruled", [False, True], ids=["unruled", "ruled"])
@pytest.mark.parametrize("tilts", [(0.0, 0.6), (-0.5, 0.5), (0.8, -0.3)])
async def test_scans_go_on(ruled: bool, tilts: tuple[float, float]) -> None:
    pages = [
        _scanned(page, seed, tilt)
        for seed, (page, tilt) in enumerate(
            zip(statement(pages=2, ruled=ruled), tilts, strict=True)
        )
    ]

    _, stand = await parse(pages)

    assert (2, "headed") in stand.tables()


@pytest.mark.parametrize("ruled", [False, True], ids=["unruled", "ruled"])
async def test_photographs_go_on(ruled: bool) -> None:
    pages = [
        _photographed(page, seed)
        for seed, page in enumerate(statement(pages=2, ruled=ruled))
    ]

    _, stand = await parse(pages)

    assert (2, "headed") in stand.tables()


async def test_the_switch_off_sends_each_table_as_its_own_crop() -> None:
    pages = statement()
    sent: list[str] = []

    async def engine(request: httpx.Request) -> httpx.Response:
        sent.append(request.content.decode())
        return httpx.Response(
            200, json=completion("<table><tr><td>a</td></tr></table>")
        )

    config = PipelineConfig(
        engine=ENGINE,
        recognition=RecognitionConfig(profile="glm-ocr"),
        carry_headings=False,
    )
    layout = StandInLayout(
        {number: page.regions for number, page in enumerate(pages, start=1)}
    )
    async with Pipeline(
        config, layout=layout, transport=httpx.MockTransport(engine)
    ) as pipeline:
        outcome = await pipeline.parse(pdf([page.image for page in pages]))
    assert outcome.result is not None

    images = sorted(
        base64.b64decode(
            json.loads(body)["messages"][0]["content"][0]["image_url"]["url"].split(
                ","
            )[1]
        )
        for body in sent
    )
    geometry = load_profile("glm-ocr").geometry
    document = open_document(pdf([page.image for page in pages]), config.documents)
    expected: list[bytes] = []
    for number, page in enumerate(pages, start=1):
        image = document.render(number).image
        for region in page.regions:
            crop = crop_region(image, region.box)
            sized = crop.resize(geometry.resized(*crop.size), Image.Resampling.BICUBIC)
            encoded = BytesIO()
            sized.save(encoded, format="png", quality=95)
            expected.append(encoded.getvalue())
    assert images == sorted(expected)


@pytest.mark.parametrize("parted", [False, True], ids=["joined", "parted"])
async def test_no_picture_is_held_once_no_later_page_can_ask_for_it(
    parted: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    pages = statement(pages=4, on_each=8)
    if parted:
        title = Text("Deposits held for others", "paragraph_title")
        pages = [pages[0], *(Page([title, *page.parts]) for page in pages[1:])]
    held: list[weakref.ref[Image.Image]] = []
    alive: list[int] = []

    def noted(image: Image.Image, *rest: object) -> Cut:
        held.append(weakref.ref(image))
        return Cut(image, *rest)  # type: ignore[arg-type]

    class Counting(Stand):
        async def recognise(
            self,
            payload: bytes,
            *,
            kind: RecognitionKind,
            element_type: ElementType,
            ref: RegionRef,
        ) -> Recognition:
            answer = await super().recognise(
                payload, kind=kind, element_type=element_type, ref=ref
            )
            # The first page's table is answered once every page is cut up.
            if (ref.page, ref.order) == (1, 1):
                gc.collect()
                alive.append(sum(image() is not None for image in held))
            return answer

    monkeypatch.setattr(parsing, "Cut", noted)
    stand = Counting(pages)
    stand.wait[1, "alone"] = asyncio.Event()
    every_page = asyncio.create_task(_cut_up(stand, len(pages), parted))

    await parse(pages, stand)

    await every_page
    assert held
    assert alive == [0]


async def _cut_up(stand: Stand, pages: int, parted: bool) -> None:
    how = "alone" if parted else "headed"
    for page in range(2, pages + 1):
        await stand.arrived.setdefault((page, how), asyncio.Event()).wait()
    stand.wait[1, "alone"].set()


# Both profiles that read tables, through the engine's own answers: HTML, and
# OTSL, the notation of cell tokens.


def _otsl(body: Sequence[Sequence[str]]) -> str:
    return "".join(
        "".join(f"<fcel>{cell}" if cell else "<ecel>" for cell in row) + "<nl>"
        for row in body
    )


@pytest.mark.parametrize(
    ("profile", "answered"), [("glm-ocr", html), ("paddleocr-vl-1.8", _otsl)]
)
async def test_a_profile_that_reads_tables_has_its_headings_carried(
    profile: str, answered: Callable[[Sequence[Sequence[str]]], str]
) -> None:
    first, second = statement(pages=2)
    short = without(table_of(second), body=table_of(second).body[:10])
    pages = [first, Page([short])]
    proportions: list[float] = []

    async def engine(request: httpx.Request) -> httpx.Response:
        content = json.loads(request.content)["messages"][0]["content"]
        if "Table" not in content[1]["text"]:
            return httpx.Response(200, json=completion("words"))
        data = base64.b64decode(content[0]["image_url"]["url"].split(",")[1])
        width, height = Image.open(BytesIO(data)).size
        proportions.append(height / width)
        # Page 1's table is the higher, with a row of headings and 14 lines.
        body = table_of(first).body if height / width > 0.55 else short.body
        return httpx.Response(200, json=completion(answered([list(HEADINGS), *body])))

    config = PipelineConfig(
        engine=ENGINE, recognition=RecognitionConfig(profile=profile)
    )
    layout = StandInLayout(
        {number: page.regions for number, page in enumerate(pages, start=1)}
    )
    async with Pipeline(
        config, layout=layout, transport=httpx.MockTransport(engine)
    ) as pipeline:
        outcome = await pipeline.parse(pdf([page.image for page in pages]))

    # The later table was sent once, as high as ten lines and the headings.
    low, high = sorted(proportions)
    assert 0.45 < low < 0.55 < high
    [carried] = outcome.report.headings_carried
    assert carried.used
    assert tables(outcome)[1].text == html(short.body)


# The rules for the pictures and for the text.

GEOMETRY = load_profile("glm-ocr").geometry


def _cut(page: Page) -> Cut:
    box = page.regions[[isinstance(p, Table) for p in page.parts].index(True)].box
    return Cut(crop_region(page.image, box), box[0], box, page.image.width)


def _pair(first: Page, second: Page, geometry: CropGeometry = GEOMETRY) -> object:
    head, under = seen(_cut(first)), seen(_cut(second))
    assert head is not None
    assert under is not None
    return joined_picture(head, under, geometry)


@pytest.mark.parametrize("ruled", [False, True], ids=["unruled", "ruled"])
def test_the_headings_are_set_above_at_the_same_places(ruled: bool) -> None:
    first, second = statement(pages=2, ruled=ruled)

    together = _pair(first, second)

    assert isinstance(together, Image.Image)
    own = _cut(second).image
    added = together.height - own.height
    assert 30 < added < 75
    assert together.crop((0, added, own.width, together.height)).tobytes() == (
        own.convert("RGB").tobytes()
    )


@pytest.mark.parametrize(
    ("made", "why"),
    [
        (_other_columns, NotJoined.OTHER_COLUMNS),
        (_same_headings_again, NotJoined.REPEATED),
        (_headings_again_under_a_line, NotJoined.REPEATED),
        (_turned_over, NotJoined.OTHER_COLUMNS),
    ],
)
def test_why_a_table_does_not_go_on(
    made: Callable[[], list[Page]], why: NotJoined
) -> None:
    first, second = made()
    assert _pair(first, second) is why


def test_writing_is_not_shrunk_much_for_the_headings() -> None:
    first = statement(pages=2)[0]
    short = Page([Table(rows(6, brought_forward=True))])
    small = CropGeometry(multiple=28, min_pixels=784, max_pixels=100_000)

    assert _pair(first, short, small) is NotJoined.TOO_LARGE
    assert isinstance(_pair(first, short), Image.Image)


HEADS = Headings(("date", "particulars", "out", "in"), "1seprent500")
ANSWER = (
    "<table><thead><tr><th>Date</th><th>Particulars</th><th>Out</th><th>In</th>"
    "</tr></thead><tbody><tr><td>7 Oct</td><td>Power</td><td></td><td>9.25</td>"
    "</tr></tbody></table>"
)


def test_the_headings_are_read_off_the_first_row() -> None:
    assert headings_of(ANSWER, TextFormat.HTML) == Headings(HEADS.cells, "7octpower925")


def test_a_line_of_the_first_page_set_above_with_the_headings_is_refused() -> None:
    again = ANSWER.replace("7 Oct", "1 Sep").replace("Power", "Rent")
    again = again.replace("<td></td><td>9.25</td>", "<td>5.00</td><td></td>")

    assert without_headings(again, TextFormat.HTML, HEADS) is None


def _under(
    headings: Sequence[str], read_as: Sequence[str], empty: int | None = None
) -> str | None:
    """What is left of an answer whose added row reads ``read_as`` where the
    headings are ``headings``, its first line of data with nothing in the column
    ``empty``."""
    body = [str(number + 1) for number in range(len(headings))]
    heads = headings_of(html([list(headings), body]), TextFormat.HTML)
    assert heads is not None
    later = [
        "" if number == empty else str(number + 7_000)
        for number in range(len(headings))
    ]
    return without_headings(html([list(read_as), later]), TextFormat.HTML, heads)


STATEMENT_HEADS = ("Txn date", "Particulars of payment", "Paid out", "Balance")


def test_one_heading_read_badly_is_taken() -> None:
    read_as = ("Taxation", *STATEMENT_HEADS[1:])

    assert _under(STATEMENT_HEADS, read_as) is not None


def test_a_badly_read_heading_over_an_empty_cell_is_refused() -> None:
    """What stood there may have been taken up into the added row."""
    read_as = ("Taxation", *STATEMENT_HEADS[1:])

    assert _under(STATEMENT_HEADS, read_as, empty=0) is None
    assert _under(STATEMENT_HEADS, read_as, empty=2) is not None


_PAID = ("Txn date", "Details", "Paid out", "Paid in", "Balance")
_BROUGHT = ("", "Balance brought forward", "", "", "9.00")


def _part(
    read_as: tuple[str, ...], first: tuple[str, ...] = _BROUGHT, lines: int = 8
) -> str | None:
    """What is left of a later part of a statement, its ``first`` line and
    ``lines`` more, whose added row reads ``read_as``."""
    above = html([list(_PAID), ["1 Sep", "Rent", "5.00", "", "9.00"]])
    heads = headings_of(above, TextFormat.HTML)
    assert heads is not None
    more = [
        [f"{day:02}.10.2026", "Rent", "5.00", "", f"{day}9.00"]
        for day in range(2, 2 + lines)
    ]
    table = html([list(read_as), list(first), *more])
    return without_headings(table, TextFormat.HTML, heads)


def test_a_misread_heading_over_a_line_brought_forward_is_taken() -> None:
    rest = _part(("Taxation", *_PAID[1:]))

    assert rest is not None
    assert rest.startswith(
        "<table><tr><td></td><td>Balance brought forward</td>"
        "<td></td><td></td><td>9.00</td></tr>"
    )


@pytest.mark.parametrize("drawn_up", ["01.10.2026", "1 Oct"])
def test_a_date_drawn_up_over_an_empty_cell_is_refused(drawn_up: str) -> None:
    assert _part((drawn_up, *_PAID[1:])) is None


def test_a_word_drawn_up_from_a_column_of_words_is_refused() -> None:
    read_as = (_PAID[0], "Tea", *_PAID[2:])

    assert _part(read_as, ("01.10.2026", "", "5.00", "", "9.00")) is None


def test_a_column_of_four_filled_cells_is_too_short_to_tell() -> None:
    read_as = ("Taxation", *_PAID[1:])

    assert _part(read_as, lines=4) is None
    assert _part(read_as, lines=5) is not None


def test_two_headings_read_badly_are_refused() -> None:
    read_as = ("Taxation", "Particulars of payment", "Dolphin", "Balance")

    assert _under(STATEMENT_HEADS, read_as) is None


def test_of_two_headings_neither_may_be_read_badly() -> None:
    heads = ("Txn date", "Particulars of the payment made")

    assert _under(heads, ("Taxation", heads[1])) is None


@pytest.mark.parametrize(
    ("headings", "read_as"),
    [
        (STATEMENT_HEADS, ("Txn date", "", "Paid out", "Balance")),
        (("Txn date", "Particulars of payment", "Paid out", ""), STATEMENT_HEADS),
    ],
    ids=["gone", "added"],
)
def test_a_heading_empty_on_one_side_alone_is_refused(
    headings: tuple[str, ...], read_as: tuple[str, ...]
) -> None:
    assert _under(headings, read_as) is None


_DATE, _WHAT = "Date of transaction", "Particulars of payment"


@pytest.mark.parametrize(
    ("headings", "changed"),
    [
        (
            (_DATE, _WHAT, "Paid out", "Paid in"),
            (_DATE, _WHAT, "Paid in", "Paid out"),
        ),
        (
            (_DATE, "Paid out", _WHAT, "Paid in"),
            (_DATE, "Paid in", _WHAT, "Paid out"),
        ),
        (
            (_DATE, _WHAT, "Debit (Rs.)", "Credit (Rs.)"),
            (_DATE, _WHAT, "Credit (Rs.)", "Debit (Rs.)"),
        ),
        (
            (_DATE, _WHAT, "Amount paid in 2025", "Amount paid in 2026"),
            (_DATE, _WHAT, "Amount paid in 2026", "Amount paid in 2025"),
        ),
        (
            ("लेनदेन की तारीख", "भुगतान का पूरा विवरण", "जमा", "नामे"),
            ("लेनदेन की तारीख", "भुगतान का पूरा विवरण", "नामे", "जमा"),
        ),
    ],
    ids=["beside", "apart", "in rupees", "a year apart", "hindi"],
)
def test_headings_in_changed_places_are_refused(
    headings: tuple[str, ...], changed: tuple[str, ...]
) -> None:
    assert _under(headings, headings) is not None
    assert _under(headings, changed) is None


@pytest.mark.parametrize(
    "heads",
    [
        ("Date", "Amount", "Date", "Amount"),
        ("Date", "Debit (Rs.)", "Credit (Rs.)", "Balance (Rs.)"),
    ],
    ids=["equal", "alike"],
)
def test_headings_that_are_alike_do_not_refuse_each_other(
    heads: tuple[str, ...],
) -> None:
    assert _under(heads, heads) is not None


def _heads(*cells: str) -> Headings | None:
    table = html([list(cells), [str(n) for n in range(len(cells))]])
    return headings_of(table, TextFormat.HTML)


@pytest.mark.parametrize(
    ("one", "other"),
    [("निकासी", "नकस"), ("জমা", "জমি"), ("வரவு", "வரவி")],
    ids=["hindi", "bengali", "tamil"],
)
def test_headings_that_differ_in_vowel_signs_alone_differ(one: str, other: str) -> None:
    assert _heads("Date", one) != _heads("Date", other)


@pytest.mark.parametrize(
    "word",
    ["\u09b9\u09c7\u09be", "\u0b95\u0bc6\u0bbe", "\u0928\u093c\u093e"],
    ids=["bengali", "tamil", "hindi"],
)
def test_a_heading_composed_or_not_is_the_same(word: str) -> None:
    composed = unicodedata.normalize("NFC", word)
    assert composed != word

    assert _heads("Date", composed) == _heads("Date", word)


@pytest.mark.parametrize("joiner", ["\u200c", "\u200d"], ids=["zwnj", "zwj"])
def test_a_joiner_makes_no_other_heading(joiner: str) -> None:
    assert _heads("Date", f"क्{joiner}ष") == _heads("Date", "क्ष")


def test_years_head_columns() -> None:
    table = html([["Item", "2025", "2026"], ["Rent", "5.00", "6.00"]])

    assert headings_of(table, TextFormat.HTML) is not None


@pytest.mark.parametrize(
    "table",
    [
        html([["Date", "Particulars"]]),
        html([["Date", "", "", ""], ["1", "a", "b", "c"]]),
        html([["2025", "2026"], ["5", "6"]]),
        html([["Note", "Remarks"], ["see below", "none"]]),
        "<table><tr><td colspan='2'>Money</td></tr>"
        "<tr><td>1</td><td>2</td></tr></table>",
        "<p>no table</p>",
    ],
    ids=["one row", "mostly empty", "no words", "text below", "spanning", "none"],
)
def test_a_first_row_that_may_not_be_the_headings(table: str) -> None:
    assert headings_of(table, TextFormat.HTML) is None


def test_the_added_row_is_taken_out_and_nothing_else() -> None:
    assert without_headings(ANSWER, TextFormat.HTML, HEADS) == (
        "<table><tbody><tr><td>7 Oct</td><td>Power</td><td></td><td>9.25</td>"
        "</tr></tbody></table>"
    )


def test_a_row_of_headings_read_a_little_wrong_is_still_theirs() -> None:
    read_as = ANSWER.replace("Particulars", "Particu1ars")

    assert without_headings(read_as, TextFormat.HTML, HEADS) is not None


@pytest.mark.parametrize(
    "answer",
    [
        ANSWER.replace("<th>Date</th>", "<th>01-09-2026</th>"),
        ANSWER.replace("<th>Date</th>", "<th>1 Sep</th>"),
        ANSWER.replace("<th>Date</th>", "<th>१ Sep</th>"),
        ANSWER.replace("<th>Out</th>", "<th></th>"),
        ANSWER.replace("<th>In</th>", "<th>Out</th>"),
        "<table><tr><td>Date</td><td>Particulars</td><td>Out</td></tr></table>",
        ANSWER.replace("<table>", "<table><caption>Out and in</caption>"),
    ],
    ids=[
        "a figure",
        "a value of the line",
        "with a Devanagari digit",
        "a heading gone",
        "another's heading",
        "fewer",
        "a caption",
    ],
)
def test_an_answer_that_is_not_the_table_under_its_headings(answer: str) -> None:
    assert without_headings(answer, TextFormat.HTML, HEADS) is None


# With a language named (#265), and with what the checks find.


async def test_a_named_language_changes_nothing_of_how_a_table_goes_on() -> None:
    pages = statement(pages=2)

    plain, without_it = await parse(pages)
    named, with_it = await parse(pages, language="english")
    other, with_another = await parse(pages, language="hindi")

    assert with_it.sent == with_another.sent == without_it.sent
    assert tables(named) == tables(other) == tables(plain)
    assert named.findings == ()
    assert [found.rule for found in other.findings] == ["latin_only"]
    assert other.result is not None
    assert plain.result is not None
    assert other.result.markdown == f"{LATIN_LINE}\n\n{plain.result.markdown}"
    assert [check.id for check in plain.checks] == ["lost_column"]
    assert [check.id for check in other.checks] == ["lost_column", "language_script"]


def _in_gujarati(body: Sequence[Sequence[str]]) -> list[list[str]]:
    """``body`` with what each line says of itself in another script."""
    return [[row[0], SENTENCES["Gujarati"], *row[2:]] for row in body]


async def test_what_both_checks_find_stands_under_its_table_in_one_order() -> None:
    pages = statement(pages=3)
    second, third = table_of(pages[1]), table_of(pages[2])
    narrower = [row[:-1] for row in _in_gujarati(second.body)]
    stand = Stand(
        pages,
        # The answer under the headings is refused on page 2, and there the table
        # is read by itself, a column short.
        under={
            2: read("<table><tr><td>x</td></tr></table>"),
            3: read(html([HEADINGS, *_in_gujarati(third.body)])),
        },
        alone={2: read(html(narrower))},
    )

    outcome, _ = await parse(pages, stand, language="hindi")

    assert [(entry.page, entry.used) for entry in outcome.report.headings_carried] == [
        (2, False),
        (3, True),
    ]
    assert [(found.element, found.check) for found in outcome.findings] == [
        ("p2-1", "lost_column"),
        ("p2-1", "language_script"),
        ("p3-1", "language_script"),
    ]
    assert outcome.result is not None
    assert (
        "</table>\n\n[Table p2-1 on page 2: may have lost a column]\n\n"
        "[Table p2-1 on page 2: in another script, may be misread]\n\n"
    ) in outcome.result.markdown
    assert outcome.result.markdown.count("may be misread]") == 2


async def test_the_finding_about_the_document_comes_before_those_of_page_1() -> None:
    pages = statement(pages=2)
    first = [HEADINGS[:-1], *(row[:-1] for row in table_of(pages[0]).body)]
    stand = Stand(pages, alone={1: read(html(first))})

    outcome, _ = await parse(pages, stand, language="hindi")

    assert [(found.page, found.rule) for found in outcome.findings[:2]] == [
        (None, "latin_only"),
        (1, "one_column_more"),
    ]
