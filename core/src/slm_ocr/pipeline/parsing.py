"""The **pipeline**: a document's bytes in, its result out (C16).

``Pipeline`` is built once, and ``await pipeline.parse(data)`` gives a
``ParseOutcome``: the outcome, the result or the error, and a parse report.

The document is opened and checked, and each page goes through page triage and
rasterisation, then layout detection and cropping (**two-stage**) or goes whole
to the recogniser (**single-stage**). What is to be read is prepared by the
recogniser, resized and encoded, before the page image is let go of. Both shapes
read through the same recogniser interface. Assembly makes the result from what
was read. A caller that wants to know what is read as it is read gives an
observer (``events``).

Nothing read is not the same as nothing there (V5). Where an answer is empty, or
layout detection finds no region on a page, the page image's ink is asked
(``ink``), and what has ink is a failed element. Looking for it changes nothing
that is sent.

A picture that the recogniser profile does not send is another matter: it is not
read by choice, which is no failure, and the report counts it. It is sent all the
same where it is the page: where no region of the page's body would be read, or
it is mostly the page and holds print that nothing else reads.

What is bounded:

- recognition requests in flight, by ``concurrency``, over every parse the
  pipeline runs (C24);
- page images a parse holds, by ``page_images``, and with them the crops, each of
  which is let go of as soon as it is prepared;
- rasterising ahead: a page is rasterised only while fewer crops of its parse
  than ``concurrency`` wait for recognition or are in it (C29).

So what waits for recognition is payloads, not pixels, in both shapes: a whole
page counts as a crop here. The payloads a parse holds are bounded by
``concurrency`` and the regions of the pages in hand, and nothing grows with the
page count but the text that was read.

An element is failed if the recogniser says so, by an engine error or an answer
cut off, or if nothing was read of ink. Any other exception fails the parse
(C25). No file is written (R9).
"""

import asyncio
import time
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import StrEnum
from importlib.metadata import version
from types import TracebackType
from typing import Self, cast

import httpx

from slm_ocr.engine import EngineClient, Timeouts
from slm_ocr.pipeline import layout_onnx, models
from slm_ocr.pipeline.assembly import ReadPage, ReadRegion, assemble, element_id
from slm_ocr.pipeline.config import PipelineConfig, Shape
from slm_ocr.pipeline.documents import (
    Document,
    DocumentError,
    DocumentPage,
    ErrorCode,
    PageImage,
    open_document,
    too_large,
)
from slm_ocr.pipeline.engine_recogniser import EngineRecogniser
from slm_ocr.pipeline.events import Observer, Teller
from slm_ocr.pipeline.ink import PageInk, line_boxes
from slm_ocr.pipeline.layout import (
    LABEL_TABLE,
    Box,
    LayoutDetector,
    Region,
    area,
    inside,
    postprocess,
)
from slm_ocr.pipeline.markdown import is_furniture
from slm_ocr.pipeline.profiles import load_profile
from slm_ocr.pipeline.recognition import (
    RecognisedText,
    Recogniser,
    Recognition,
    RecognitionFailure,
    RecognitionKind,
    RegionRef,
    crop_region,
)
from slm_ocr.pipeline.report import (
    PageSignals,
    ParseReport,
    RegionFailure,
    StageSeconds,
    described,
)
from slm_ocr.pipeline.triage import PageTriage, RecogniseEveryPage, TriageDecision
from slm_ocr.result import ElementType, Result

_EMPTY_ANSWER = "the recogniser's answer was empty, although there is ink to read"
_NO_REGION = "layout detection found no region on this page, which has ink on it"

# A picture of this share of its page or more, with print that nothing else reads,
# is taken for the page itself, such as a photographed one.
_MOSTLY_THE_PAGE = 0.5

# What came back from a picture read as the page is taken for a page's text where
# at least half of its characters stand in lines this long, and those lines hold
# at least this many: paragraphs, not labels or bullets.
_LONG_LINE = 25
_LEAST_IN_LONG_LINES = 300

# Regions found inside an image that is read as the page, which keep their own
# reading: a table stays a table, and a caption names a figure.
_CAPTION_LABELS = frozenset({"figure_title", "vision_footnote"})
_KEPT_IN_A_PAGE = _CAPTION_LABELS | {"table"}

# A line is another region's where this much of it lies in that region's box,
# and belongs to what gave way to a picture where this much of it lay there.
_OF_A_LINE, _OF_WHAT_GAVE_WAY = 0.9, 0.5

# A letter's faint fringe lies just past what is taken for its ink: the pixels
# added around a line that is kept in a crop or painted out of it.
_FRINGE = 3

# A caption beside a picture is no farther from it than this share of the page's
# height, and lies across at least half of its own width.
_BESIDE_CAPTION = 0.03

# The labels of pictures that are not of the type `figure`. A picture need hold
# no lettering, so an empty answer for one is what was read.
_PICTURE_LABELS = frozenset({"header_image", "footer_image"})


class Outcome(StrEnum):
    """How a parse ended: a job's final status (C3)."""

    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass(frozen=True, kw_only=True)
class ParseError:
    """Why a parse failed."""

    code: ErrorCode
    message: str
    """For people. It quotes nothing of the document."""


@dataclass(frozen=True, kw_only=True)
class ParseOutcome:
    outcome: Outcome
    result: Result | None
    """``None`` if the parse failed."""

    error: ParseError | None
    """``None`` unless the parse failed."""

    report: ParseReport


@dataclass(frozen=True, eq=False)
class _Cut:
    """A region of a page, with what is to be read in it."""

    region: Region
    element_type: ElementType

    reading: tuple[bytes, RecognitionKind] | None
    """What the recogniser prepared of the region, and what to read it as;
    ``None`` if it is not sent."""

    ink: PageInk
    """Of the page the region is on, to ask if the answer is empty."""

    for_page: bool = False
    """Whether it is a picture the recogniser profile does not send, sent because
    it is the page's content (``Pipeline._pictures_left``)."""

    is_page: bool = False
    """Whether it is an image read as the page, so that the text read in it makes
    its element no figure."""

    printed: bool = False
    """Whether it is not sent for that, and holds print no other region reads."""

    def holds_ink(self) -> bool:
        """Whether there is something in the region that an answer should have
        read."""
        if self.for_page:  # It was read as the page, so it is asked as one.
            return self.ink.in_picture(self.region.extent)
        if self.element_type is ElementType.FIGURE:
            return False
        if self.region.label is None:  # A whole page.
            return self.ink.on_page()
        if self.region.label in _PICTURE_LABELS:
            return False
        return self.ink.in_box(self.region.box)


def _is_page_text(text: str) -> bool:
    """Whether ``text``, read of a picture, is that of a page: paragraphs, not
    scattered labels or a slide's bullets."""
    lengths = [len("".join(line.split())) for line in text.splitlines()]
    long = sum(length for length in lengths if length >= _LONG_LINE)
    return long >= _LEAST_IN_LONG_LINES and 2 * long >= sum(lengths)


def _captions(picture: Box, caption: Box, containment: float, height: int) -> bool:
    """Whether ``caption`` lies in ``picture``, or right above or below it."""
    if inside(caption, picture) >= containment:
        return True
    across = min(picture[2], caption[2]) - max(picture[0], caption[0])
    between = max(caption[1] - picture[3], picture[1] - caption[3])
    return 2 * across >= caption[2] - caption[0] and between <= _BESIDE_CAPTION * height


def _within(inner: Box, outer: Box, grace: float = 0) -> bool:
    return (
        inner[0] >= outer[0] - grace
        and inner[1] >= outer[1] - grace
        and inner[2] <= outer[2] + grace
        and inner[3] <= outer[3] + grace
    )


def _meets(first: Box, second: Box) -> bool:
    return (
        first[0] < second[2]
        and second[0] < first[2]
        and first[1] < second[3]
        and second[1] < first[3]
    )


def _around(boxes: Sequence[Box]) -> Box:
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def _cuts(crop: Box, line: Box, box: Box) -> bool:
    """Whether a side of ``crop`` that lies outside ``box`` goes through
    ``line``."""
    return _meets(line, crop) and (
        (crop[0] < box[0] and line[0] < crop[0])
        or (crop[1] < box[1] and line[1] < crop[1])
        or (crop[2] > box[2] and line[2] > crop[2])
        or (crop[3] > box[3] and line[3] > crop[3])
    )


def _padded(line: Box) -> Box:
    return (
        line[0] - _FRINGE,
        line[1] - _FRINGE,
        line[2] + _FRINGE,
        line[3] + _FRINGE,
    )


def _whole_lines(region: Region, lines: Sequence[Box], margin: int) -> Region:
    """``region``, a picture that something gave way to or that holds a region
    read on its own, with its crop grown so that it cuts no line of its own, and
    with the lines that it leaves out. ``lines`` are the boxes of the page's
    lines of ink.

    A line is another region's where nearly all of it lies in that region's box,
    and the picture's own otherwise. The crop grows to hold each of its own lines
    that lies in what gave way to it, and those the grown sides would cut. A line
    is left out only where all of it is in another region's box and it touches
    none of the picture's own, so that a word may come twice and none is lost or
    halved.
    """
    x0, y0, x1, y1 = region.box
    shown = (x0 - margin, y0 - margin, x1 + margin, y1 + margin)
    others = (*region.apart, *region.blank)
    theirs = [
        line
        for line in lines
        if any(inside(line, other) >= _OF_A_LINE for other in others)
    ]
    own = [line for line in lines if line not in theirs]
    wanted = [
        line
        for line in own
        if not _within(line, shown)
        and any(inside(line, box) >= _OF_WHAT_GAVE_WAY for box in region.taken)
    ]
    extent = _around((shown, *map(_padded, wanted)))
    while cut := [line for line in own if _cuts(extent, line, shown)]:
        extent = _around((extent, *map(_padded, cut)))
    blank = tuple(
        _padded(line)
        for line in theirs
        if _meets(line, extent)
        and (
            any(_within(line, box, 1) for box in region.blank)
            or (
                not _within(line, shown)
                and any(_within(line, box, 1) for box in region.apart)
            )
        )
        and not any(_meets(_padded(line), mine) for mine in own)
    )
    taken = () if extent == shown else (extent,)
    return replace(region, taken=taken, apart=(), blank=blank)


class _Backlog:
    """The crops of one parse that wait for recognition or are in it."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._count = 0
        self._shrunk = asyncio.Event()

    def add(self, count: int) -> None:
        self._count += count

    def done(self) -> None:
        self._count -= 1
        self._shrunk.set()

    async def wait_for_room(self) -> None:
        """Return once there are fewer crops than the limit."""
        while self._count >= self._limit:
            self._shrunk.clear()
            await self._shrunk.wait()


@dataclass(eq=False)
class _Tally:
    """What a parse has done so far, for its report."""

    started: float = field(default_factory=time.perf_counter)
    seconds: dict[str, float] = field(default_factory=dict[str, float])
    pages: int = 0
    regions: int = 0
    requests: int = 0
    retries: int = 0
    unread_pictures: int = 0
    unread_pictures_with_print: int = 0
    empty_pictures: int = 0

    failures: dict[tuple[int, int], RegionFailure] = field(
        default_factory=dict[tuple[int, int], RegionFailure]
    )
    """By page and position on it, so that they can be put in reading order."""

    triage: dict[int, PageSignals] = field(default_factory=dict[int, PageSignals])
    """By page."""

    @contextmanager
    def timing(self, stage: str) -> Generator[None]:
        """Add the time the block takes to ``stage``."""
        started = time.perf_counter()
        try:
            yield
        finally:
            taken = time.perf_counter() - started
            self.seconds[stage] = self.seconds.get(stage, 0.0) + taken

    def recognised(self, page: int, position: int, answer: Recognition) -> None:
        """Count what the answer to a request says."""
        self.retries += answer.attempts - 1
        if isinstance(answer, RecognitionFailure):
            self.failed(page, position, answer)

    def failed(self, page: int, position: int, failure: RecognitionFailure) -> None:
        """Note the failure of the element at ``position`` on ``page``."""
        self.failures[page, position] = RegionFailure(
            element_id=element_id(page, position),
            page=page,
            message=failure.message,
            cut_off=failure.cut_off,
            nothing_read=failure.nothing_read,
            attempts=failure.attempts,
        )


@dataclass(frozen=True, eq=False)
class _Parse:
    """What the steps of one parse share."""

    document: Document
    tally: _Tally
    backlog: _Backlog

    page_images: asyncio.Semaphore
    """One permit for each page image the parse may hold."""

    teller: Teller


class Pipeline:
    """Turns documents into results, as ``config`` says.

    It loads the layout model and holds the engine client, so build one and keep
    it, and close it with ``aclose`` or ``async with``. Its parses can run at
    once, on one event loop, and share the limit on requests in flight.

    ``layout``, ``recogniser`` and ``triage`` take the place of the layout model,
    of the engine-backed recogniser and of page triage. The fields that configure
    what one of them replaces then do nothing: ``layout.threads`` and
    ``models_dir``; ``engine``, ``recognition.profile`` (with it the pictures it
    leaves unread, and so ``recognition.read_pictures``) and
    ``recognition.max_tokens``. ``transport`` takes the place of the network in
    tests.

    Raises ``models.MissingWeightsError`` if a two-stage pipeline has no weights
    for the layout model. Nothing is downloaded.
    """

    def __init__(
        self,
        config: PipelineConfig,
        *,
        layout: LayoutDetector | None = None,
        recogniser: Recogniser | None = None,
        triage: PageTriage | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._config = config
        self._triage = triage or RecogniseEveryPage()
        # Only of the layout model, not of a detector the caller gave.
        self._layout_model_revision: str | None = None
        if config.shape is Shape.SINGLE_STAGE:
            if layout is not None:
                raise ValueError("a single-stage pipeline has no layout detection")
        elif layout is None:
            layout = layout_onnx.OnnxLayoutDetector(
                config.models_dir, threads=config.layout.threads
            )
            self._layout_model_revision = models.LAYOUT_REVISION
        self._layout = layout
        # After the weights are loaded, so that nothing is left open if they are
        # not there.
        self._client: EngineClient | None = None
        # The labels of the pictures the profile does not send, where its
        # recogniser is the reader, and whether the setting sends them all the same.
        self._pictures: frozenset[str] = frozenset()
        self._send_pictures = config.recognition.read_pictures
        if recogniser is None:
            profile = load_profile(config.recognition.profile)
            mappings = config.layout.label_mappings
            self._pictures = frozenset(
                label
                for label in profile.unread_labels
                if mappings[label] == LABEL_TABLE[label]
            )
            self._client = EngineClient(
                config.engine.base_url,
                config.engine.model,
                headers={
                    name: value.get_secret_value()
                    for name, value in config.engine.headers.items()
                },
                timeouts=Timeouts(
                    read=config.engine.read_timeout,
                    overall=config.engine.overall_timeout,
                ),
                transport=transport,
            )
            recogniser = EngineRecogniser(
                self._client,
                profile,
                max_tokens=config.recognition.max_tokens,
            )
        self._recogniser = recogniser
        self._configuration = described(config)
        self._package_version = version("slm-ocr")
        # Recognition requests in flight, over every parse of this pipeline.
        self._slots = asyncio.Semaphore(config.concurrency)

    async def wait_until_ready(self, *, timeout: float) -> None:
        """Return once the engine answers, for a **cold start**.

        It asks as ``EngineClient.wait_until_ready`` does, and raises its
        ``EngineError`` if the engine is not ready within ``timeout`` seconds or
        refuses the question. A pipeline given a recogniser of the caller's has
        no engine to wait for, and returns at once.
        """
        if self._client is not None:
            await self._client.wait_until_ready(timeout=timeout)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def parse(
        self, data: bytes, *, observer: Observer | None = None
    ) -> ParseOutcome:
        """The result of the document in ``data``, the outcome and a report.

        The outcome is ``succeeded`` with no failed element, a blank document
        among them; ``partial`` with at least one element failed and at least one
        sent to the recogniser and read; and ``failed``, with no result, for a
        document that cannot be processed or one with a failed element of which
        nothing was read, whatever elements were not sent. Only a fault raises.

        ``observer`` is told what is read as it is read (``events``). It changes
        nothing of the parse. Whatever it raises ends the parse, and comes out of
        it as it was raised.

        Cancelling it cancels its requests.
        """
        tally = _Tally()
        teller = Teller(observer, self._config.layout.label_mappings)
        try:
            pages = await self._read_watched(data, tally, teller)
        except DocumentError as error:
            if error is teller.raised:
                raise
            return self._failed(tally, error.code, str(error))
        with tally.timing("assemble"):
            result = assemble(pages, self._config.layout.label_mappings)
        failed = [
            element.error for element in result.elements if element.error is not None
        ]
        if not failed:
            return self._outcome(tally, Outcome.SUCCEEDED, result=result)
        # Of what was sent: an element that was not is succeeded, and says
        # nothing about whether the recogniser could be reached (question 4).
        sent_and_failed = sum(
            failure.attempts > 0 for failure in tally.failures.values()
        )
        if sent_and_failed < tally.requests:
            return self._outcome(tally, Outcome.PARTIAL, result=result)
        if sent_and_failed < len(failed):  # Some of them were never sent.
            message = f"nothing could be read; the first: {failed[0].message}"
        else:
            sent = (
                "" if len(failed) == len(result.elements) else " sent to the recogniser"
            )
            message = (
                f"recognition failed for all {len(failed)} elements{sent}; "
                f"the first: {failed[0].message}"
            )
        return self._failed(tally, ErrorCode.PROCESSING_FAILED, message)

    def refuse_size(self, size: int) -> ParseOutcome:
        """What ``parse`` gives for a document of ``size`` bytes, which has to
        be more than the configured ``max_document_bytes``, for a caller that has
        not read it.
        """
        error = too_large(size, self._config.documents.max_document_bytes)
        return self._failed(_Tally(), error.code, str(error))

    def _failed(self, tally: _Tally, code: ErrorCode, message: str) -> ParseOutcome:
        error = ParseError(code=code, message=message)
        return self._outcome(tally, Outcome.FAILED, error=error)

    def _outcome(
        self,
        tally: _Tally,
        outcome: Outcome,
        *,
        result: Result | None = None,
        error: ParseError | None = None,
    ) -> ParseOutcome:
        return ParseOutcome(
            outcome=outcome, result=result, error=error, report=self._report(tally)
        )

    def _report(self, tally: _Tally) -> ParseReport:
        seconds = {
            stage: tally.seconds.get(stage, 0.0) for stage in StageSeconds.model_fields
        }
        seconds["total"] = time.perf_counter() - tally.started
        return ParseReport(
            package_version=self._package_version,
            profile=self._config.recognition.profile,
            layout_model_revision=self._layout_model_revision,
            configuration=self._configuration,
            seconds=StageSeconds(**seconds),
            pages=tally.pages,
            regions=tally.regions,
            recognition_requests=tally.requests,
            retries=tally.retries,
            pictures_not_read=tally.unread_pictures,
            pictures_not_read_with_print=tally.unread_pictures_with_print,
            pictures_read_empty=tally.empty_pictures,
            failures=tuple(tally.failures[key] for key in sorted(tally.failures)),
            triage=tuple(tally.triage[page] for page in sorted(tally.triage)),
        )

    async def _read_watched(
        self, data: bytes, tally: _Tally, teller: Teller
    ) -> list[ReadPage]:
        """``_read_pages``, ending with what the observer raised if it did,
        whatever else ended the reading."""
        try:
            return await self._read_pages(data, tally, teller)
        except BaseException:
            if teller.raised is None:
                raise
        # Outside the handler, so that what ended the reading is not its context.
        raise teller.raised

    async def _read_pages(
        self, data: bytes, tally: _Tally, teller: Teller
    ) -> list[ReadPage]:
        """What is read on each page of the document in ``data``."""
        with tally.timing("open"):
            document = await asyncio.to_thread(
                open_document, data, self._config.documents
            )
        tally.pages = len(document.pages)
        teller.opened(document.pages)
        parse = _Parse(
            document,
            tally,
            _Backlog(self._config.concurrency),
            asyncio.Semaphore(self._config.page_images),
            teller,
        )
        failure: BaseException
        try:
            async with asyncio.TaskGroup() as group:
                pages: list[asyncio.Task[ReadPage]] = []
                for page in parse.document.pages:
                    # Released once the page is cut up, and held until then, so
                    # that the next page waits for it.
                    await parse.page_images.acquire()
                    pages.append(group.create_task(self._read_page(parse, page)))
        except BaseExceptionGroup as errors:
            failure = _first(errors)
        else:
            return [task.result() for task in pages]
        # Outside the handler, so that the group is not its context.
        raise failure

    async def _read_page(self, parse: _Parse, page: DocumentPage) -> ReadPage:
        try:
            size, cuts, unread = await self._cut_page(parse, page)
            parse.backlog.add(sum(cut.reading is not None for cut in cuts))
        finally:
            parse.page_images.release()
        parse.tally.regions += len(cuts)
        if unread is not None:  # It has no region, so this is its only element.
            parse.tally.failed(page.number, 1, unread)
            whole = Region(label=None, box=(0, 0, *size), score=None, order=0)
            read = ReadRegion(region=whole, recognition=unread)
            parse.teller.laid_out(page, size, [whole])
            parse.teller.element_done(page, size, 1, read)
            parse.teller.page_done(page.number)
            return ReadPage(page=page, size=size, regions=[read])
        parse.teller.laid_out(page, size, [cut.region for cut in cuts])
        async with asyncio.TaskGroup() as group:
            regions = [
                group.create_task(self._read_and_tell(parse, page, size, position, cut))
                for position, cut in enumerate(cuts, start=1)
            ]
            # Each task holds its own payload, and only until it is done with it.
            del cuts
        parse.teller.page_done(page.number)
        return ReadPage(
            page=page, size=size, regions=[task.result() for task in regions]
        )

    async def _cut_page(
        self, parse: _Parse, page: DocumentPage
    ) -> tuple[tuple[int, int], list[_Cut], RecognitionFailure | None]:
        """The size of the page image of ``page``, its regions cut out of it and
        prepared, in reading order, and the failure of a page with ink on which
        no region was found. The page image is let go of on return."""
        tally = parse.tally
        with tally.timing("triage"):
            triage = await asyncio.to_thread(self._triage.triage, parse.document, page)
        tally.triage[page.number] = PageSignals(
            page=page.number,
            decision=triage.decision,
            text_characters=triage.signals.text_characters,
            image_coverage=triage.signals.image_coverage,
            from_image=triage.signals.from_image,
        )
        if triage.decision is not TriageDecision.RECOGNISE:
            raise NotImplementedError(
                "reading a page from the file comes with milestone 11"
            )
        # Not rasterised while recognition has enough to do.
        await parse.backlog.wait_for_room()
        with tally.timing("rasterise"):
            page_image = await asyncio.to_thread(parse.document.render, page.number)
        size = page_image.image.size
        if self._layout is None:
            # The page is its own crop.
            with tally.timing("crop"):
                ink = await asyncio.to_thread(PageInk.of, page_image.image)
                payload = await asyncio.to_thread(
                    self._recogniser.prepare, page_image.image
                )
            cut = _Cut(
                Region.whole_page(page_image),
                ElementType.OTHER,
                (payload, RecognitionKind.PAGE),
                ink,
            )
            return size, [cut], None
        # In a worker thread, so that recognition of earlier pages goes on.
        with tally.timing("layout"):
            regions, judged = await asyncio.to_thread(
                self._detect, self._layout, page_image
            )
        with tally.timing("crop"):
            ink = await asyncio.to_thread(PageInk.of, page_image.image)
            cuts = await asyncio.to_thread(self._cut, page_image, regions, judged, ink)
        unread = None
        if not cuts and await asyncio.to_thread(ink.on_page):
            unread = RecognitionFailure(
                message=_NO_REGION, nothing_read=True, attempts=0
            )
        return size, cuts, unread

    def _detect(
        self, layout: LayoutDetector, page_image: PageImage
    ) -> tuple[list[Region], list[Region]]:
        """The regions to read, and those there would be with no picture sent,
        by which it is judged what a picture is."""
        # What is not sent takes nothing inside it with it.
        without_a_kind = {
            label
            for label, mapping in self._config.layout.label_mappings.items()
            if mapping.kind is None
        }
        found = layout.detect(page_image)

        def read(unsent: frozenset[str]) -> list[Region]:
            return postprocess(
                found,
                page_image.image.size,
                self._config.layout,
                unsent=unsent | without_a_kind,
            )

        judged = read(self._pictures)
        if not self._send_pictures or not self._pictures:
            return judged, judged
        return read(frozenset()), judged

    def _cut(
        self,
        page_image: PageImage,
        regions: Sequence[Region],
        judged: Sequence[Region],
        ink: PageInk,
    ) -> list[_Cut]:
        mappings = self._config.layout.label_mappings
        left, printed, pages, figures, given_way = self._pictures_left(
            page_image, judged, ink
        )
        # Regions are told apart by their places in the reading order.
        left_at = {judged[index].order for index in left}
        printed_at = {judged[index].order for index in printed}
        page_at = {judged[index].order for index in pages - figures}
        sending = self._send_pictures
        unsent = frozenset[int]() if sending else left
        dropped = frozenset[int]() if sending else given_way
        cuts: list[_Cut] = []
        lines: list[Box] | None = None  # Found once a picture needs them.
        for index, region in enumerate(regions):
            if region.label is None:
                raise ValueError("a region that was detected has a label")
            if index in dropped:
                continue
            mapping = mappings[region.label]
            left_alone = region.order in left_at
            order = region.order
            if not sending and index in pages:
                region = self._grown(index, regions, given_way, unsent)
            if region.taken or region.blank:
                if lines is None:
                    lines = line_boxes(page_image.image)
                region = _whole_lines(
                    region, lines, self._config.recognition.crop_margin
                )
            reading = None
            if mapping.kind is not None and index not in unsent:
                # The crop is not named, so that it is gone once it is prepared.
                payload = self._recogniser.prepare(
                    crop_region(
                        page_image.image,
                        region.box,
                        margin=self._config.recognition.crop_margin,
                        also=region.taken,
                        blank=region.blank,
                    )
                )
                reading = (payload, mapping.kind)
            cuts.append(
                _Cut(
                    region,
                    mapping.element_type,
                    reading,
                    ink,
                    for_page=region.label in self._pictures and not left_alone,
                    is_page=order in page_at,
                    printed=order in printed_at,
                )
            )
        return cuts

    def _grown(
        self,
        index: int,
        regions: Sequence[Region],
        given_way: frozenset[int],
        unsent: frozenset[int],
    ) -> Region:
        """The image at ``index`` that is read as the page, holding what gave way
        to it and sticks out of it."""
        page = regions[index]
        containment = self._config.layout.containment
        mappings = self._config.layout.label_mappings
        taken = tuple(
            regions[other].box
            for other in sorted(given_way)
            if containment <= inside(regions[other].box, page.box) < 1
        )
        blank = tuple(
            region.box
            for other, region in enumerate(regions)
            if other != index
            and other not in given_way
            and region.label in _KEPT_IN_A_PAGE
            and inside(region.box, page.box) >= containment
        )
        if blank:
            page = replace(page, blank=(*page.blank, *blank))
        apart = tuple(
            region.box
            for other, region in enumerate(regions)
            if other != index
            and other not in given_way
            and other not in unsent
            and mappings[cast("str", region.label)].kind is not None
        )
        return replace(page, taken=(*page.taken, *taken), apart=(*page.apart, *apart))

    def _pictures_left(
        self, page_image: PageImage, regions: Sequence[Region], ink: PageInk
    ) -> tuple[
        frozenset[int], frozenset[int], frozenset[int], frozenset[int], frozenset[int]
    ]:
        """By their places in ``regions``: the pictures the profile does not send
        that are left unread, those of them that hold print nothing else reads,
        the images that are read as the page, those of these that a caption
        names as figures, and the regions that give way to the images.

        A picture the profile does not send is sent all the same where it is the
        page's content: where no region of the page's body would be read, or it
        covers ``_MOSTLY_THE_PAGE`` of it and what it holds would else be lost.
        An ``image`` that large is lost where most of the print in it lies in no
        region that is read. It is then read as the page: what was found inside
        it gives way, so that no word comes twice, but for a table and a caption,
        which keep their own reading. A chart or a seal that large,
        which may hold a table worth keeping as one, is sent where nothing of the
        body is read inside it. None of this depends on the setting that sends
        every picture.
        """
        pictures = {
            index: region
            for index, region in enumerate(regions)
            if region.label in self._pictures
        }
        if not pictures:
            return frozenset(), frozenset(), frozenset(), frozenset(), frozenset()
        mappings = self._config.layout.label_mappings
        containment = self._config.layout.containment
        read: dict[int, Box] = {}  # What is sent, whatever becomes of the pictures.
        body: list[Box] = []
        for index, region in enumerate(regions):
            label = region.label
            if index in pictures or label is None or mappings[label].kind is None:
                continue
            read[index] = region.box
            # Page numbers and running headers and footers are not a page's body,
            # and a region on bare paper gives it none.
            if not is_furniture(mappings[label].element_type, label) and ink.in_box(
                region.box
            ):
                body.append(region.box)
        width, height = page_image.image.size
        pages: set[int] = set()
        figures: set[int] = set()
        given_way: set[int] = set()
        # The largest first, so that what it holds is gone before it is asked.
        for index, region in sorted(pictures.items(), key=lambda p: -area(p[1].box)):
            label = cast("str", region.label)
            if (
                index in given_way
                or is_furniture(mappings[label].element_type, label)
                or area(region.box) < _MOSTLY_THE_PAGE * width * height
            ):
                continue
            others = list(read.values())
            if not ink.in_picture(region.box, without=others):
                continue
            if label == "image":
                if ink.unread_share(region.box, read=others) <= 0.5:
                    continue
                pages.add(index)
                if any(
                    found.label in _CAPTION_LABELS
                    and _captions(region.box, found.box, containment, height)
                    for found in regions
                ):
                    figures.add(index)
                for other, found in enumerate(regions):
                    if (
                        other != index
                        and found.label not in _KEPT_IN_A_PAGE
                        and inside(found.box, region.box) >= containment
                    ):
                        given_way.add(other)
                        read.pop(other, None)
            elif any(inside(box, region.box) >= containment for box in body):
                continue
            read[index] = region.box
        if not body:  # The pictures are all there is to read of the page.
            return (
                frozenset(),
                frozenset(),
                frozenset(pages),
                frozenset(figures),
                frozenset(given_way),
            )
        left = frozenset(pictures) - frozenset(read) - given_way
        printed = frozenset(
            index
            for index in left
            if ink.in_picture(pictures[index].box, without=list(read.values()))
        )
        return (
            left,
            printed,
            frozenset(pages),
            frozenset(figures),
            frozenset(given_way),
        )

    async def _read_and_tell(
        self,
        parse: _Parse,
        page: DocumentPage,
        size: tuple[int, int],
        position: int,
        cut: _Cut,
    ) -> ReadRegion:
        read = await self._read_region(parse, page.number, position, cut)
        parse.teller.element_done(page, size, position, read)
        return read

    async def _read_region(
        self, parse: _Parse, page: int, position: int, cut: _Cut
    ) -> ReadRegion:
        if cut.reading is None:
            if cut.region.label in self._pictures:
                parse.tally.unread_pictures += 1
                parse.tally.unread_pictures_with_print += cut.printed
            return ReadRegion(region=cut.region, recognition=None, not_sent=True)
        payload, kind = cut.reading
        try:
            async with self._slots:
                parse.teller.go_on()
                # Counted as it is sent: a parse that fails part-way cancels
                # requests the engine has had.
                parse.tally.requests += 1
                with parse.tally.timing("recognise"):
                    recognition = await self._recogniser.recognise(
                        payload,
                        kind=kind,
                        element_type=cut.element_type,
                        ref=RegionRef(page, cut.region.order),
                    )
        finally:
            parse.backlog.done()
        if (
            isinstance(recognition, RecognisedText)
            and not recognition.text.strip()
            and await asyncio.to_thread(cut.holds_ink)
        ):
            recognition = RecognitionFailure(
                message=_EMPTY_ANSWER,
                nothing_read=True,
                attempts=recognition.attempts,
            )
        parse.tally.recognised(page, position, recognition)
        element_type = None
        if isinstance(recognition, RecognisedText):
            if recognition.text.strip():
                if cut.is_page and _is_page_text(recognition.text):
                    # The page's text, not a figure's lettering.
                    element_type = ElementType.OTHER
            elif cut.for_page:
                parse.tally.empty_pictures += 1
        return ReadRegion(
            region=cut.region, recognition=recognition, element_type=element_type
        )


def _first(errors: BaseExceptionGroup[BaseException]) -> BaseException:
    """The first exception of a task group, which only wraps it."""
    error = errors.exceptions[0]
    if isinstance(error, BaseExceptionGroup):
        return _first(cast("BaseExceptionGroup[BaseException]", error))
    return error
