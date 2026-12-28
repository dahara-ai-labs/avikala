"""What a parse tells an observer as it reads (C303)."""

import asyncio
import json
import threading
from collections.abc import Callable
from functools import partial
from pathlib import Path

import httpx
import pytest

from avikala.pipeline.config import Shape
from avikala.pipeline.documents import (
    Document,
    DocumentConfig,
    PageImage,
    UnreadableDocumentError,
    open_document,
)
from avikala.pipeline.events import (
    DocumentOpened,
    ElementDone,
    Observer,
    PageDone,
    PageLaidOut,
    ParseEvent,
)
from avikala.pipeline.layout import LabelMapping, LayoutConfig, Region
from avikala.pipeline.parsing import Outcome, ParseOutcome, Pipeline
from avikala.pipeline.recognition import (
    RecognisedText,
    Recognition,
    RecognitionConfig,
    RecognitionFailure,
    RecognitionKind,
    RegionRef,
)
from avikala.result import Element, ElementStatus, ElementType, Page
from pipeline_support import (
    LayoutOfAllThePrint,
    ScriptedRecogniser,
    StandInLayout,
    completion,
    grid_of_regions,
    load_json,
    pipeline_config,
    small_pdf,
)
from test_pipeline_pictures import (
    BOTTOM,
    IN_PICTURE,
    LOWER_IN_PICTURE,
    LOWEST_IN_PICTURE,
    PAGE_TEXT,
    PICTURE,
    THREE_QUARTERS,
    TOP,
    Engine,
    page,
)

pytestmark = pytest.mark.anyio

TWO_PAGES = small_pdf(["page one", "page two"])
TWO_PAGE_REGIONS = {1: grid_of_regions(3), 2: grid_of_regions(2)}

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).resolve().parent / "golden"
CASES = sorted(path.name for path in GOLDEN.iterdir() if path.is_dir())


def scripted() -> ScriptedRecogniser:
    return ScriptedRecogniser(
        {
            RegionRef(page, region.order): RecognisedText(
                text=f"text {page}.{region.order}", attempts=1
            )
            for page, regions in TWO_PAGE_REGIONS.items()
            for region in regions
        }
    )


def put_together(events: list[ParseEvent]) -> tuple[tuple[Page, ...], list[Element]]:
    """The pages and the elements that ``events`` tell of, after holding them to
    what the interface promises: the document first, then each page laid out
    once, every element it lists done once and as listed, and the page done once,
    after all of them."""
    assert isinstance(events[0], DocumentOpened)
    pages = events[0].pages
    numbers = [page.number for page in pages]
    laid_out: dict[int, PageLaidOut] = {}
    done: dict[str, ElementDone] = {}
    finished: list[int] = []
    for event in events[1:]:
        match event:
            case DocumentOpened():
                raise AssertionError("the document was opened twice")
            case PageLaidOut():
                assert event.page in numbers
                assert event.page not in laid_out
                laid_out[event.page] = event
            case ElementDone():
                assert event.page not in finished
                assert event.id not in done
                (place,) = [
                    element
                    for element in laid_out[event.page].elements
                    if element.id == event.id
                ]
                assert (place.page, place.layout_label) == (
                    event.page,
                    event.layout_label,
                )
                # A picture read as the page is laid out as a figure, and its
                # type is settled by what was read in it.
                assert place.type == event.type or (
                    place.type,
                    event.type,
                    place.layout_label,
                ) == (ElementType.FIGURE, ElementType.OTHER, "image")
                assert place.bounding_box == event.bounding_box
                done[event.id] = event
            case PageDone():
                assert event.page not in finished
                assert all(e.id in done for e in laid_out[event.page].elements)
                finished.append(event.page)
    assert sorted(finished) == numbers
    elements: list[Element] = []
    for number in numbers:
        for place in laid_out[number].elements:
            told = done[place.id]
            elements.append(
                Element(
                    id=told.id,
                    type=told.type,
                    layout_label=told.layout_label,
                    page=told.page,
                    bounding_box=told.bounding_box,
                    reading_order=len(elements),
                    status=told.status,
                    text=told.text,
                    text_format=told.text_format,
                    error=told.error,
                )
            )
    return pages, elements


async def test_the_events_put_together_give_the_result() -> None:
    events: list[ParseEvent] = []
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72)),
        layout=StandInLayout(TWO_PAGE_REGIONS),
        recogniser=scripted(),
    )

    outcome = await pipeline.parse(TWO_PAGES, observer=events.append)

    assert outcome.result is not None
    pages, elements = put_together(events)
    assert pages == outcome.result.pages
    assert tuple(elements) == outcome.result.elements
    assert [element.id for element in elements] == [
        "p1-1",
        "p1-2",
        "p1-3",
        "p2-1",
        "p2-2",
    ]


class Held(ScriptedRecogniser):
    """Keeps each call waiting until the test lets it go."""

    def __init__(self, scripted: ScriptedRecogniser) -> None:
        super().__init__(scripted.table)
        self.waiting: dict[RegionRef, asyncio.Event] = {}

    async def recognise(
        self,
        payload: bytes,
        *,
        kind: RecognitionKind,
        element_type: ElementType,
        ref: RegionRef,
    ) -> Recognition:
        self.waiting[ref] = asyncio.Event()
        await self.waiting[ref].wait()
        return await super().recognise(
            payload, kind=kind, element_type=element_type, ref=ref
        )


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(30):
        while not condition():
            await asyncio.sleep(0.005)


def done_ids(events: list[ParseEvent]) -> list[str]:
    return [event.id for event in events if isinstance(event, ElementDone)]


def empty_pages(events: list[ParseEvent]) -> int:
    """The pages laid out with no element, which are done at once."""
    return sum(
        isinstance(event, PageLaidOut) and not event.elements for event in events
    )


def told_done(events: list[ParseEvent], count: int) -> bool:
    return len(done_ids(events)) >= count


async def read_last_first(
    pipeline: Pipeline, recogniser: Held, data: bytes, events: list[ParseEvent]
) -> ParseOutcome:
    """Parse ``data``, answering for the last region first, and each of the
    others only once the one after it has been told."""
    parse = asyncio.create_task(pipeline.parse(data, observer=events.append))
    await until(lambda: len(recogniser.waiting) == len(recogniser.table))
    # Every page is told as laid out before anything on it has been read.
    await until(lambda: bool(events))
    opened = events[0]
    assert isinstance(opened, DocumentOpened)
    await until(
        lambda: len(events) == 1 + len(opened.pages) + empty_pages(events),
    )
    refs = sorted(recogniser.waiting, key=lambda ref: (ref.page, ref.order))
    for answered, ref in enumerate(reversed(refs), start=1):
        recogniser.waiting[ref].set()
        await until(partial(told_done, events, answered))
    return await parse


def golden_in(name: str, shape: Shape) -> tuple[bytes, StandInLayout | None, Held]:
    """A golden case's document, with the layout and the answers to read it in
    ``shape``: the case's own if it was written for that shape, and otherwise
    made up."""
    case = GOLDEN / name
    spec = load_json(case / "case.json")
    data = (ROOT / spec["document"]).read_bytes()
    numbers = [page.number for page in open_document(data).pages]
    layout = None
    if Shape(spec["shape"]) is shape:
        if shape is Shape.TWO_STAGE:
            layout = LayoutOfAllThePrint.from_file(case / "layout.json")
        scripted_answers = ScriptedRecogniser.from_file(case / "recognitions.json")
    else:
        order = [0]
        if shape is Shape.TWO_STAGE:
            layout = LayoutOfAllThePrint(
                {number: grid_of_regions(2) for number in numbers}
            )
            order = [0, 1]
        scripted_answers = ScriptedRecogniser(
            {
                RegionRef(number, region): RecognisedText(text="read", attempts=1)
                for number in numbers
                for region in order
            }
        )
    return data, layout, Held(scripted_answers)


@pytest.mark.parametrize("shape", list(Shape))
@pytest.mark.parametrize("name", CASES)
async def test_a_golden_documents_events_give_its_result_however_it_finishes(
    name: str, shape: Shape
) -> None:
    data, layout, recogniser = golden_in(name, shape)
    pipeline = Pipeline(
        pipeline_config(shape=shape), layout=layout, recogniser=recogniser
    )
    events: list[ParseEvent] = []

    outcome = await read_last_first(pipeline, recogniser, data, events)

    assert outcome.result is not None
    pages, elements = put_together(events)
    assert pages == outcome.result.pages
    assert tuple(elements) == outcome.result.elements
    assert done_ids(events) == [e.id for e in reversed(outcome.result.elements)]


async def told(
    data: bytes,
    regions: dict[int, list[Region]],
    answers: dict[RegionRef, Recognition],
    layout: LayoutConfig | None = None,
) -> tuple[list[ParseEvent], ParseOutcome]:
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72), layout=layout),
        layout=StandInLayout(regions),
        recogniser=ScriptedRecogniser(answers),
    )
    events: list[ParseEvent] = []
    outcome = await pipeline.parse(data, observer=events.append)
    return events, outcome


async def test_a_page_with_ink_and_no_region_is_told_as_a_failed_element() -> None:
    events, outcome = await told(small_pdf(["words on a page"]), {}, {})

    opened, laid_out, done, finished = events
    assert isinstance(opened, DocumentOpened)
    assert isinstance(laid_out, PageLaidOut)
    (found,) = laid_out.elements
    assert (found.id, found.type, found.layout_label, found.bounding_box) == (
        "p1-1",
        ElementType.OTHER,
        None,
        (0, 0, 1, 1),
    )
    assert isinstance(done, ElementDone)
    assert done.status is ElementStatus.FAILED
    assert done.text is None
    assert done.error is not None
    assert done.error.message == (
        "layout detection found no region on this page, which has ink on it"
    )
    assert finished == PageDone(page=1)
    # There is no result, and what was told stays true: nothing was read.
    assert outcome.outcome is Outcome.FAILED
    assert outcome.result is None


async def test_a_blank_page_is_told_with_no_element() -> None:
    events, _ = await told(small_pdf([""]), {}, {})

    assert events[1:] == [PageLaidOut(page=1, elements=()), PageDone(page=1)]


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (
            RecognitionFailure(message="the engine is down", attempts=4),
            "the engine is down",
        ),
        (
            RecognisedText(text=" \n", attempts=1),
            "the recogniser's answer was empty, although there is ink to read",
        ),
    ],
    ids=["the recogniser failed", "an empty answer over ink"],
)
async def test_a_failed_element_is_told_as_failed_and_only_once(
    answer: Recognition, message: str
) -> None:
    # The region covers the words of the page, so an empty answer is a failure,
    # which the event has to say and not take back.
    over_the_words = Region(label="text", box=(0, 0, 200, 40), score=0.9, order=0)

    events, outcome = await told(
        small_pdf(["words on a page"]),
        {1: [over_the_words]},
        {RegionRef(1, 0): answer},
    )

    (done,) = [event for event in events if isinstance(event, ElementDone)]
    assert done.status is ElementStatus.FAILED
    assert done.text is None
    assert done.error is not None
    assert done.error.message == message
    assert outcome.result is None


async def test_an_element_that_is_not_sent_is_told_too() -> None:
    unread = LayoutConfig(
        label_mappings={
            "table": LabelMapping(element_type=ElementType.TABLE, kind=None)
        }
    )
    regions = {
        1: [
            Region(label="table", box=(0, 0, 200, 40), score=0.9, order=0),
            Region(label="text", box=(0, 100, 200, 140), score=0.9, order=1),
        ]
    }

    events, outcome = await told(
        small_pdf(["words on a page"]),
        regions,
        {RegionRef(1, 1): RecognisedText(text="read", attempts=1)},
        layout=unread,
    )

    assert outcome.result is not None
    _, elements = put_together(events)
    assert tuple(elements) == outcome.result.elements
    assert [(e.type, e.text) for e in elements] == [
        (ElementType.TABLE, ""),
        (ElementType.PARAGRAPH, "read"),
    ]


async def test_an_event_does_not_show_its_text_in_its_representation() -> None:
    events, _ = await told(
        small_pdf(["words on a page"]),
        {1: grid_of_regions(1)},
        {RegionRef(1, 0): RecognisedText(text="a secret of the page", attempts=1)},
    )

    assert "a secret of the page" not in repr(events)


@pytest.mark.parametrize(
    "data",
    [b"not a document", b"%PDF-1.7\nand nothing else", small_pdf(["one", "two"])],
    ids=["unsupported type", "unreadable", "too many pages"],
)
async def test_a_refused_document_tells_nothing(data: bytes) -> None:
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(max_pages=1)),
        layout=StandInLayout({}),
        recogniser=ScriptedRecogniser({}),
    )
    events: list[ParseEvent] = []

    outcome = await pipeline.parse(data, observer=events.append)

    assert outcome.outcome is Outcome.FAILED
    assert events == []


async def test_a_parse_that_fails_part_way_leaves_its_page_unfinished(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    render = Document.render
    events: list[ParseEvent] = []
    first_page_done = threading.Event()

    def second_page_is_broken(document: Document, number: int) -> PageImage:
        if number == 2:
            assert first_page_done.wait(10), "page 1 was not told as done"
            raise UnreadableDocumentError("a page of the PDF cannot be rendered")
        return render(document, number)

    def observer(event: ParseEvent) -> None:
        events.append(event)
        if event == PageDone(page=1):
            first_page_done.set()

    monkeypatch.setattr(Document, "render", second_page_is_broken)
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72)),
        layout=StandInLayout(TWO_PAGE_REGIONS),
        recogniser=scripted(),
    )

    outcome = await pipeline.parse(TWO_PAGES, observer=observer)

    assert outcome.outcome is Outcome.FAILED
    assert [type(event) for event in events] == [
        DocumentOpened,
        PageLaidOut,
        *[ElementDone] * 3,
        PageDone,
    ]


async def test_a_cancelled_parse_tells_nothing_after_it_has_ended() -> None:
    recogniser = Held(scripted())
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72)),
        layout=StandInLayout(TWO_PAGE_REGIONS),
        recogniser=recogniser,
    )
    events: list[ParseEvent] = []
    parse = asyncio.create_task(pipeline.parse(TWO_PAGES, observer=events.append))
    await until(lambda: len(recogniser.waiting) == len(recogniser.table))

    parse.cancel()
    with pytest.raises(asyncio.CancelledError):
        await parse
    at_the_end = list(events)
    for waiting in recogniser.waiting.values():
        waiting.set()
    await asyncio.sleep(0.1)

    assert events == at_the_end
    assert not done_ids(events)


@pytest.mark.parametrize(
    "stop_at", [DocumentOpened, PageLaidOut, ElementDone, PageDone]
)
async def test_nothing_is_told_after_the_observer_stops_the_parse(
    stop_at: type[ParseEvent],
) -> None:
    # Answers come at once, so that others are ready as the parse is stopped.
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72)),
        layout=StandInLayout(TWO_PAGE_REGIONS),
        recogniser=scripted(),
    )
    events: list[ParseEvent] = []
    stopped_after = 0

    def observer(event: ParseEvent) -> None:
        nonlocal stopped_after
        events.append(event)
        if isinstance(event, stop_at) and not stopped_after:
            stopped_after = len(events)
            parse.cancel()

    parse = asyncio.create_task(pipeline.parse(TWO_PAGES, observer=observer))
    with pytest.raises(asyncio.CancelledError):
        await parse

    assert len(events) == stopped_after


class ObserverError(Exception):
    pass


class ObserverStop(BaseException):
    pass


RAISED = {
    "its own": ObserverError("cannot go on"),
    # The pipeline answers this with an outcome when the document is at fault,
    # which here it is not.
    "a document's": UnreadableDocumentError("cannot go on"),
    # What `result()` of a cancelled future gives.
    "a cancellation": asyncio.CancelledError("cannot go on"),
    "not an Exception": ObserverStop("cannot go on"),
    "a group": ExceptionGroup("cannot go on", [ValueError("a"), KeyError("b")]),
}

# As many regions to a page as there may be requests in flight, so that the
# other pages wait for room.
EIGHT_PAGES = small_pdf([f"page {number}" for number in range(1, 9)])
EIGHT_PAGES_REGIONS = {number: grid_of_regions(2) for number in range(1, 9)}


def eight_pages_read() -> ScriptedRecogniser:
    return ScriptedRecogniser(
        {
            RegionRef(page, region): RecognisedText(text="read", attempts=1)
            for page in EIGHT_PAGES_REGIONS
            for region in (0, 1)
        }
    )


@pytest.mark.parametrize("error", RAISED.values(), ids=RAISED.keys())
@pytest.mark.parametrize(
    "raise_at", [DocumentOpened, PageLaidOut, ElementDone, PageDone]
)
async def test_what_the_observer_raises_ends_the_parse_at_once(
    raise_at: type[ParseEvent], error: BaseException
) -> None:
    recogniser = eight_pages_read()
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72), concurrency=2),
        layout=StandInLayout(EIGHT_PAGES_REGIONS),
        recogniser=recogniser,
    )
    sent_before: list[int] = []
    calls_after = 0

    def observer(event: ParseEvent) -> None:
        nonlocal calls_after
        if sent_before:
            calls_after += 1
        elif isinstance(event, raise_at):
            sent_before.append(len(recogniser.calls))
            raise error

    before = asyncio.all_tasks()
    # The limit is inside, so that a hang is not taken for the cancellation.
    with pytest.raises(type(error)) as raised:
        async with asyncio.timeout(10):
            await pipeline.parse(EIGHT_PAGES, observer=observer)

    assert raised.value is error
    assert calls_after == 0
    assert sent_before == [len(recogniser.calls)]
    assert asyncio.all_tasks() == before
    async with asyncio.timeout(10):
        assert (await pipeline.parse(EIGHT_PAGES)).outcome is Outcome.SUCCEEDED


class AnswersTogether(ScriptedRecogniser):
    """Every request that has been sent is answered in the same turn."""

    async def recognise(
        self,
        payload: bytes,
        *,
        kind: RecognitionKind,
        element_type: ElementType,
        ref: RegionRef,
    ) -> Recognition:
        await asyncio.sleep(0)
        return await super().recognise(
            payload, kind=kind, element_type=element_type, ref=ref
        )


async def test_an_observer_that_raised_is_not_told_of_what_came_with_it() -> None:
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72)),
        layout=StandInLayout(TWO_PAGE_REGIONS),
        recogniser=AnswersTogether(scripted().table),
    )
    told_to_it: list[ElementDone] = []

    def observer(event: ParseEvent) -> None:
        if isinstance(event, ElementDone):
            told_to_it.append(event)
            raise ObserverError("cannot go on")

    with pytest.raises(ObserverError):
        await pipeline.parse(TWO_PAGES, observer=observer)

    assert len(told_to_it) == 1


class SlowToGiveUp(ScriptedRecogniser):
    """Page 1's second request takes a while to be cancelled, and no other is
    answered until the first region of page 1 has been."""

    def __init__(self) -> None:
        super().__init__(eight_pages_read().table)
        self.first_answered = asyncio.Event()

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
        if ref == RegionRef(1, 1):
            try:
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0.3)
        if ref != RegionRef(1, 0):
            await self.first_answered.wait()
        self.first_answered.set()
        return answer


async def test_no_request_is_sent_while_the_parse_is_ending() -> None:
    recogniser = SlowToGiveUp()
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72), concurrency=3),
        layout=StandInLayout(EIGHT_PAGES_REGIONS),
        recogniser=recogniser,
    )
    sent_before: list[int] = []

    def observer(event: ParseEvent) -> None:
        if isinstance(event, ElementDone):
            sent_before.append(len(recogniser.calls))
            raise ObserverError("cannot go on")

    with pytest.raises(ObserverError):
        async with asyncio.timeout(10):
            await pipeline.parse(EIGHT_PAGES, observer=observer)

    assert sent_before == [len(recogniser.calls)]


@pytest.mark.parametrize(
    "fault",
    [UnreadableDocumentError("cannot be rendered"), ZeroDivisionError("a bug")],
    ids=["of the document", "of the code"],
)
async def test_the_observers_error_is_not_replaced_by_a_later_fault(
    fault: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    render = Document.render
    observer_raised = threading.Event()

    def second_page_fails_late(document: Document, number: int) -> PageImage:
        if number == 2:
            assert observer_raised.wait(10)
            raise fault
        return render(document, number)

    monkeypatch.setattr(Document, "render", second_page_fails_late)
    recogniser = SlowToGiveUp()
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72)),
        layout=StandInLayout(EIGHT_PAGES_REGIONS),
        recogniser=recogniser,
    )
    error = ObserverError("cannot go on")

    def observer(event: ParseEvent) -> None:
        if isinstance(event, ElementDone):
            observer_raised.set()
            raise error

    with pytest.raises(ObserverError) as raised:
        async with asyncio.timeout(20):
            await pipeline.parse(EIGHT_PAGES, observer=observer)

    assert raised.value is error


async def test_the_observer_is_called_on_the_event_loops_thread() -> None:
    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72)),
        layout=StandInLayout(TWO_PAGE_REGIONS),
        recogniser=scripted(),
    )
    threads: set[threading.Thread] = set()

    await pipeline.parse(
        TWO_PAGES, observer=lambda _: threads.add(threading.current_thread())
    )

    assert threads == {threading.current_thread()}


def reported(outcome: ParseOutcome) -> str:
    """Everything a parse gives back but how long it took."""
    return json.dumps(
        {
            "outcome": outcome.outcome,
            "result": outcome.result and outcome.result.model_dump(mode="json"),
            "report": outcome.report.model_dump(mode="json", exclude={"seconds"}),
        }
    )


@pytest.mark.parametrize("shape", list(Shape))
@pytest.mark.parametrize("name", CASES)
async def test_an_observer_changes_nothing_that_is_sent_or_given_back(
    name: str, shape: Shape
) -> None:
    # The engine here answers some requests with nothing and cuts others off, by
    # their length, so that failed elements are compared too.
    case = GOLDEN / name
    data = (ROOT / load_json(case / "case.json")["document"]).read_bytes()
    numbers = [page.number for page in open_document(data).pages]
    sent: list[bytes] = []

    def engine(request: httpx.Request) -> httpx.Response:
        sent.append(request.content)
        answer = (("", "stop"), ("half", "length"), ("read", "stop"))
        content, finish = answer[len(request.content) % 3]
        return httpx.Response(200, json=completion(content, finish))

    layout = None
    if shape is Shape.TWO_STAGE:
        layout = StandInLayout({number: grid_of_regions(3) for number in numbers})

    async def parsed(observer: Observer | None) -> tuple[str, list[bytes]]:
        sent.clear()
        async with Pipeline(
            pipeline_config(shape=shape),
            layout=layout,
            transport=httpx.MockTransport(engine),
        ) as pipeline:
            outcome = await pipeline.parse(data, observer=observer)
        return reported(outcome), sorted(sent)

    events: list[ParseEvent] = []

    assert await parsed(events.append) == await parsed(None)
    assert isinstance(events[0], DocumentOpened)


async def test_later_pages_are_told_as_done_while_the_first_is_being_read() -> None:
    regions = {number: grid_of_regions(1) for number in range(1, 7)}
    first_page_may_be_answered = asyncio.Event()

    class HoldsTheFirstPage(ScriptedRecogniser):
        async def recognise(
            self,
            payload: bytes,
            *,
            kind: RecognitionKind,
            element_type: ElementType,
            ref: RegionRef,
        ) -> Recognition:
            if ref.page == 1:
                await first_page_may_be_answered.wait()
            return await super().recognise(
                payload, kind=kind, element_type=element_type, ref=ref
            )

    recogniser = HoldsTheFirstPage(
        {
            RegionRef(number, 0): RecognisedText(text=f"page {number}", attempts=1)
            for number in regions
        }
    )
    events: list[ParseEvent] = []
    finished: list[int] = []

    def observer(event: ParseEvent) -> None:
        events.append(event)
        if isinstance(event, PageDone):
            finished.append(event.page)
            if len(finished) == len(regions) - 1:
                first_page_may_be_answered.set()

    pipeline = Pipeline(
        pipeline_config(documents=DocumentConfig(dpi=72)),
        layout=StandInLayout(regions),
        recogniser=recogniser,
    )
    data = small_pdf([f"page {number}" for number in regions])

    async with asyncio.timeout(30):
        outcome = await pipeline.parse(data, observer=observer)

    assert finished[-1] == 1
    assert outcome.result is not None
    _, elements = put_together(events)
    assert tuple(elements) == outcome.result.elements


async def told_of_pictures(
    data: bytes, found: list[tuple[str, tuple[float, float, float, float]]]
) -> tuple[list[ParseEvent], ParseOutcome]:
    """What a parse with a profile that leaves pictures unsent tells and gives,
    for the regions ``found`` on the page of ``data``."""
    events: list[ParseEvent] = []
    async with Pipeline(
        pipeline_config(recognition=RecognitionConfig(profile="paddleocr-vl-1.8")),
        layout=StandInLayout(
            {
                1: [
                    Region(label=label, box=box, score=0.9, order=order)
                    for order, (label, box) in enumerate(found)
                ]
            }
        ),
        transport=httpx.MockTransport(Engine(PAGE_TEXT)),
    ) as pipeline:
        outcome = await pipeline.parse(data, observer=events.append)
    assert outcome.result is not None
    pages, elements = put_together(events)
    assert pages == outcome.result.pages
    assert tuple(elements) == outcome.result.elements
    return events, outcome


def laid_out_of(events: list[ParseEvent]) -> list[tuple[str, str | None, ElementType]]:
    (laid_out,) = [event for event in events if isinstance(event, PageLaidOut)]
    return [(e.id, e.layout_label, e.type) for e in laid_out.elements]


def done_of(events: list[ParseEvent]) -> list[tuple[str, ElementType, str | None]]:
    done = [event for event in events if isinstance(event, ElementDone)]
    return sorted((e.id, e.type, e.text) for e in done)


async def test_a_picture_that_is_not_sent_is_told_as_the_result_has_it() -> None:
    events, outcome = await told_of_pictures(
        page(TOP, IN_PICTURE), [("text", TOP), ("chart", PICTURE)]
    )

    assert done_of(events) == [
        ("p1-1", ElementType.PARAGRAPH, PAGE_TEXT),
        ("p1-2", ElementType.FIGURE, ""),
    ]
    assert outcome.report.pictures_not_read == 1


async def test_what_gives_way_to_a_page_is_never_told() -> None:
    events, outcome = await told_of_pictures(
        page(IN_PICTURE, LOWER_IN_PICTURE, LOWEST_IN_PICTURE, BOTTOM),
        [("image", THREE_QUARTERS), ("text", IN_PICTURE), ("number", BOTTOM)],
    )

    # The text region inside the picture is not laid out, and the picture that
    # was read as the page is done as `other`, having been laid out as a figure.
    assert laid_out_of(events) == [
        ("p1-1", "image", ElementType.FIGURE),
        ("p1-2", "number", ElementType.PAGE_NUMBER),
    ]
    assert done_of(events) == [
        ("p1-1", ElementType.OTHER, PAGE_TEXT),
        ("p1-2", ElementType.PAGE_NUMBER, PAGE_TEXT),
    ]
    assert outcome.report.regions == 2


async def test_a_picture_that_grew_is_told_with_the_box_it_is_done_with() -> None:
    # A paragraph that sticks out of a picture below, which a recogniser that is
    # sent every picture reads with it.
    events: list[ParseEvent] = []
    async with Pipeline(
        pipeline_config(),
        layout=StandInLayout(
            {
                1: [
                    Region(label="image", box=PICTURE, score=0.9, order=0),
                    Region(label="text", box=(40, 340, 560, 460), score=0.9, order=1),
                ]
            }
        ),
        transport=httpx.MockTransport(Engine()),
    ) as pipeline:
        outcome = await pipeline.parse(
            page(IN_PICTURE, (60, 430, 540, 460)), observer=events.append
        )

    assert outcome.result is not None
    (element,) = outcome.result.elements
    assert element.bounding_box[3] > PICTURE[3] / 800
    _, elements = put_together(events)
    assert tuple(elements) == outcome.result.elements
