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

A table at the top of a page that goes on from the page before is read with the
headings of the page where they stand above it (``carried_headings``).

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
import html
import math
import re
import time
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import StrEnum
from importlib.metadata import version
from types import TracebackType
from typing import NamedTuple, Self, cast

import httpx
from PIL import Image

from avikala.certainty import Certainty
from avikala.engine import EngineClient, Timeouts
from avikala.pipeline import layout_onnx, models
from avikala.pipeline.assembly import ReadPage, ReadRegion, assembled, element_id
from avikala.pipeline.carried_headings import (
    ABOVE,
    BELOW,
    Carried,
    Cut,
    Edges,
    Source,
    headings_of,
    joined_picture,
    same_place,
    seen,
    without_headings,
)
from avikala.pipeline.config import PipelineConfig, Shape
from avikala.pipeline.documents import (
    Document,
    DocumentError,
    DocumentPage,
    ErrorCode,
    PageImage,
    open_document,
    too_large,
)
from avikala.pipeline.engine_recogniser import ASKING, Asking, EngineRecogniser
from avikala.pipeline.events import Observer, Teller
from avikala.pipeline.figure_lines import (
    LANGUAGE_CHECK,
    LEFT_OUT,
    LEFT_OUT_IN_SEVERAL,
    TOO_LITTLE_READ,
)
from avikala.pipeline.ink import PageInk
from avikala.pipeline.language_check import check_language
from avikala.pipeline.languages import Language, language_of
from avikala.pipeline.layout import (
    LABEL_TABLE,
    Box,
    LabelMapping,
    LayoutDetector,
    Region,
    area,
    blocks,
    grown_to_hold,
    inside,
    low_scored,
    postprocess,
    rescued,
)
from avikala.pipeline.markdown import is_furniture
from avikala.pipeline.profiles import load_profile
from avikala.pipeline.recognition import (
    RecognisedText,
    Recogniser,
    Recognition,
    RecognitionFailure,
    RecognitionKind,
    RegionRef,
    crop_region,
)
from avikala.pipeline.report import (
    CarriedHeadings,
    PageSignals,
    ParseReport,
    RegionFailure,
    StageSeconds,
    described,
)
from avikala.pipeline.table_columns import (
    NO_PICTURES,
    NotSeen,
    SeenColumns,
    check_columns,
    columns_seen,
)
from avikala.pipeline.triage import PageTriage, RecogniseEveryPage, TriageDecision
from avikala.pipeline.unsure_check import check_unsure
from avikala.result import Check, Element, ElementType, Finding, Result

_EMPTY_ANSWER = "the recogniser's answer was empty, although there is ink to read"
_NO_REGION = "layout detection found no region on this page, which has ink on it"

# A picture of this share of its page or more, with print that nothing else reads,
# is taken for the page itself, such as a photographed one.
_MOSTLY_THE_PAGE = 0.5

# A region taken back though it scored under the threshold is kept for an answer
# of this many letters or digits. A blot or a mark of the hand is answered with
# one or two.
_LEAST_READ = 3

# What of an answer is not a character of its text: the tags of a table, and of
# a LaTeX command all but one.
_TABLE_TAG = re.compile(
    r"</?(?:table|thead|tbody|tfoot|tr|td|th|caption|colgroup|col|br)"
    r"(?![A-Za-z0-9])[^<>]*>",
    re.IGNORECASE,
)
_COMMAND = re.compile(r"\\[A-Za-z]+")
_MATH = re.compile(r"\$[^$]+\$|\\\(.+?\\\)|\\\[.+?\\\]", re.DOTALL)

# What came back from a picture read as the page is taken for a page's text where
# at least half of its characters stand in lines this long, and those lines hold
# at least this many: paragraphs, not labels or bullets.
_LONG_LINE = 25
_LEAST_IN_LONG_LINES = 300

# A caption found inside an image that is read as the page keeps its own reading
# besides, so that the figure can be told by it.
_CAPTION_LABELS = frozenset({"figure_title", "vision_footnote"})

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

    @property
    def findings(self) -> tuple[Finding, ...]:
        """What the checks of the parse found, in reading order. They change no
        element, nor the outcome."""
        return self.report.findings

    @property
    def checks(self) -> tuple[Check, ...]:
        """The checks that ran, or were to: without one, nobody looked."""
        return self.report.checks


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

    taken_back: bool = False
    """Whether its region scored under the threshold and is read for the print no
    other region covers, so that a very short answer is not written."""

    columns: SeenColumns | NotSeen | None = None
    """Of a table that is sent, what its picture shows of its columns, by which
    a column lost in reading is looked for, or why it shows nothing."""

    source: Source | None = None
    """Of a table from which headings may be carried to the pages after it."""

    carried: Carried | None = None
    """Of a table that goes on from an earlier page, what it is read with."""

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


class _Pictures(NamedTuple):
    """What becomes of a page's pictures, by their places among its regions."""

    left: frozenset[int] = frozenset()
    """Those the profile does not send that are left unread."""

    printed: frozenset[int] = frozenset()
    """Those of ``left`` that hold print nothing else reads."""

    pages: frozenset[int] = frozenset()
    """The images that are read as the page."""

    figures: frozenset[int] = frozenset()
    """Those of ``pages`` that a caption names as figures."""

    given_way: frozenset[int] = frozenset()
    """The regions that give way to ``pages``."""

    grown: Mapping[int, Region] = {}
    """Those of ``pages`` that grew to hold what sticks out of them."""


class _AtEdge(NamedTuple):
    """A table with nothing but furniture before it on its page, or after it."""

    place: int
    """Its place among the page's cuts."""

    cut: Cut


class _Ends(NamedTuple):
    """The tables that a page starts and ends with, by which one that goes on
    from page to page is told."""

    first: _AtEdge | None = None
    last: _AtEdge | None = None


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
    language: Language | None = None
    """That the caller named, of the document."""

    seconds: dict[str, float] = field(default_factory=dict[str, float])
    pages: int = 0
    regions: int = 0
    requests: int = 0
    retries: int = 0
    unread_pictures: int = 0
    unread_pictures_with_print: int = 0
    empty_pictures: int = 0
    rescued: int = 0

    added: set[tuple[int, int]] = field(default_factory=set[tuple[int, int]])
    """The elements, by page and place, that the print no kept region covers
    brought: marks, and regions taken back."""

    added_requests: int = 0
    """How many of ``requests`` were for those."""

    failures: dict[tuple[int, int], RegionFailure] = field(
        default_factory=dict[tuple[int, int], RegionFailure]
    )
    """By page and position on it, so that they can be put in reading order."""

    triage: dict[int, PageSignals] = field(default_factory=dict[int, PageSignals])
    """By page."""

    figure_line_lookalikes: int = 0
    unseen_characters_shown: int = 0

    pictures: dict[str, SeenColumns | NotSeen] = field(
        default_factory=dict[str, SeenColumns | NotSeen]
    )
    """What the picture of each element cut out as a table showed, by its ID."""

    carried: dict[int, CarriedHeadings] = field(
        default_factory=dict[int, CarriedHeadings]
    )
    """The tables sent with the headings of an earlier page, by page."""

    certainties: dict[str, Certainty | None] = field(
        default_factory=dict[str, Certainty | None]
    )
    """Of each element with text read, by its ID: what the recogniser said of how
    probable it held that."""

    asking: Asking = field(default_factory=Asking)
    """Whether the engine has refused to say that."""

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

    edges: Edges | None
    """``None`` if no table of this parse can go on from a page to the next."""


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
        self._asks_probabilities = False  # Of a recogniser of the caller's.
        # The labels of the pictures the profile does not send, where its
        # recogniser is the reader, and whether the setting sends them all the same.
        self._pictures: frozenset[str] = frozenset()
        self._send_pictures = config.recognition.read_pictures
        if recogniser is None:
            profile = load_profile(config.recognition.profile)
            if not config.recognition.mark_unsure:
                profile = profile.model_copy(update={"token_probabilities": False})
            # Whether the check of an unsure reading is run.
            self._asks_probabilities = profile.token_probabilities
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
        # The sizes a picture is taken at, by which it is told whether the
        # headings set above a table would shrink its writing too much.
        self._geometry = load_profile(config.recognition.profile).geometry
        self._configuration = described(config)
        self._package_version = version("avikala")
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
        self,
        data: bytes,
        *,
        observer: Observer | None = None,
        language: str | None = None,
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

        ``language`` names the language of the document, as
        ``languages.language_of`` takes it: a part of 20 letters or more that
        comes back mostly in another script is then said to be doubtful
        (``language_check``, which says what passes). Nothing else changes. A
        name that is not known raises ``ValueError``.

        Cancelling it cancels its requests.
        """
        tally = _Tally(language=None if language is None else language_of(language))
        teller = Teller(observer, self._config.layout.label_mappings)
        asked = ASKING.set(tally.asking)
        try:
            pages = await self._read_watched(data, tally, teller)
        except DocumentError as error:
            if error is teller.raised:
                raise
            return self._failed(tally, error.code, str(error))
        finally:
            ASKING.reset(asked)
        with tally.timing("assemble"):
            result, written = assembled(
                pages,
                self._config.layout.label_mappings,
                lambda elements: self._checked(elements, tally),
            )
        tally.figure_line_lookalikes = written.figure_line_lookalikes
        tally.unseen_characters_shown = written.unseen_characters_shown
        failed = [
            element.error for element in result.elements if element.error is not None
        ]
        if not failed:
            return self._outcome(tally, Outcome.SUCCEEDED, result=result)
        # Of what was sent: an element that was not is succeeded, and says
        # nothing about whether the recogniser could be reached (question 4).
        # What the print outside the kept regions added can make a parse partial,
        # and never a failure: without it the parse would be as it was.
        own = [
            failure
            for key, failure in sorted(tally.failures.items())
            if key not in tally.added
        ]
        sent_and_failed = sum(failure.attempts > 0 for failure in own)
        if not own or sent_and_failed < tally.requests - tally.added_requests:
            return self._outcome(tally, Outcome.PARTIAL, result=result)
        if sent_and_failed < len(own):  # Some of them were never sent.
            message = f"nothing could be read; the first: {own[0].message}"
        else:
            everything = len(own) == len(result.elements) - len(tally.added)
            sent = "" if everything else " sent to the recogniser"
            message = (
                f"recognition failed for all {len(own)} elements{sent}; "
                f"the first: {own[0].message}"
            )
        return self._failed(tally, ErrorCode.PROCESSING_FAILED, message)

    def _checked(
        self, elements: Sequence[Element], tally: _Tally
    ) -> tuple[tuple[Finding, ...], tuple[Check, ...]]:
        """What the checks of a parse say of ``elements``."""
        findings: tuple[Finding, ...] = ()
        if self._layout is None:
            checks = (NO_PICTURES,)
        else:
            findings, column_check = check_columns(elements, tally.pictures)
            checks = (column_check,)
        if tally.language is None and not self._asks_probabilities:
            return findings, checks
        if tally.language is not None:
            doubted, language_check = check_language(elements, tally.language)
            findings, checks = (*findings, *doubted), (*checks, language_check)
        if self._asks_probabilities:
            # A part is not said twice to be read wrongly.
            marked = {
                found.element
                for found in findings
                if found.check == LANGUAGE_CHECK and found.element
            }
            unsure, unsure_check = check_unsure(
                elements,
                tally.certainties,
                marked,
                refused=tally.asking.refused,
            )
            findings, checks = (*findings, *unsure), (*checks, unsure_check)
        order = {element.id: element.reading_order for element in elements}
        # In reading order: the whole document first, and one about a page before
        # those of its elements.
        findings = tuple(
            sorted(
                findings,
                key=lambda found: (found.page or 0, order.get(found.element or "", -1)),
            )
        )
        return findings, checks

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
        report = self._report(tally, result)
        return ParseOutcome(outcome=outcome, result=result, error=error, report=report)

    def _report(self, tally: _Tally, result: Result | None) -> ParseReport:
        # Of a parse with no result nothing is claimed to have been looked at.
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
            regions_rescued=tally.rescued,
            failures=tuple(tally.failures[key] for key in sorted(tally.failures)),
            figure_line_lookalikes=tally.figure_line_lookalikes,
            unseen_characters_shown=tally.unseen_characters_shown,
            headings_carried=tuple(
                tally.carried[page] for page in sorted(tally.carried)
            ),
            findings=result.findings if result else (),
            checks=result.checks if result else (),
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
            Edges(tally.pages)
            if self._config.carry_headings
            and self._layout is not None
            and tally.pages > 1
            else None,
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
            size, cuts, unread, (left, joined), ends = await self._cut_page(parse, page)
        finally:
            parse.page_images.release()
        # Before its crops are counted as waiting: a page waits here for the one
        # before it, which waits for room among them.
        if parse.edges is not None:
            await self._carry(parse, parse.edges, page.number, cuts, ends)
        del ends  # With it the pictures of the tables at the page's edges go.
        parse.backlog.add(sum(cut.reading is not None for cut in cuts))
        parse.tally.regions += len(cuts)
        if unread is not None:  # It has no region, so this is its only element.
            parse.tally.failed(page.number, 1, unread)
            whole = Region(label=None, box=(0, 0, *size), score=None, order=0)
            read = ReadRegion(region=whole, recognition=unread)
            parse.teller.laid_out(page, size, [whole])
            parse.teller.element_done(page, size, 1, read)
            parse.teller.page_done(page.number)
            return ReadPage(page=page, size=size, regions=[read])
        # What no region covers follows the regions, and is done already.
        lost: list[ReadRegion] = []
        for position, box in enumerate(left, start=len(cuts) + 1):
            failure = RecognitionFailure(
                message=LEFT_OUT_IN_SEVERAL if joined else LEFT_OUT,
                nothing_read=True,
                attempts=0,
            )
            parse.tally.failed(page.number, position, failure)
            parse.tally.added.add((page.number, position))
            order = max(cut.region.order for cut in cuts) + len(lost) + 1
            region = Region(label=None, box=box, score=None, order=order)
            lost.append(ReadRegion(region=region, recognition=failure))
        parse.teller.laid_out(
            page,
            size,
            [cut.region for cut in cuts] + [read.region for read in lost],
        )
        for position, read in enumerate(lost, start=len(cuts) + 1):
            parse.teller.element_done(page, size, position, read)
        parse.tally.pictures.update(
            (element_id(page.number, position), cut.columns)
            for position, cut in enumerate(cuts, start=1)
            if cut.columns is not None
        )
        async with asyncio.TaskGroup() as group:
            regions = [
                group.create_task(self._read_and_tell(parse, page, size, position, cut))
                for position, cut in enumerate(cuts, start=1)
            ]
            # Each task holds its own payload, and only until it is done with it.
            del cuts
        parse.teller.page_done(page.number)
        return ReadPage(
            page=page, size=size, regions=[task.result() for task in regions] + lost
        )

    async def _cut_page(
        self, parse: _Parse, page: DocumentPage
    ) -> tuple[
        tuple[int, int],
        list[_Cut],
        RecognitionFailure | None,
        tuple[list[Box], bool],
        _Ends,
    ]:
        """The size of the page image of ``page``, its regions cut out of it and
        prepared, in reading order, the failure of a page with ink on which no
        region was found, the boxes around the print of a page that no region
        covers, and the tables it starts and ends with. The page image is let go
        of on return."""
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
            return size, [cut], None, ([], False), _Ends()
        # In a worker thread, so that recognition of earlier pages goes on.
        with tally.timing("layout"):
            found, regions, judged = await asyncio.to_thread(
                self._detect, self._layout, page_image
            )
        with tally.timing("crop"):
            ink = await asyncio.to_thread(PageInk.of, page_image.image)
            cuts = await asyncio.to_thread(self._cut, page_image, regions, judged, ink)
            # Every decision about the page is made of what is kept alone.
            left, taken_back = await asyncio.to_thread(
                self._cover,
                page_image,
                found,
                [cut.region.extent for cut in cuts],
                ink,
            )
            if taken_back:
                back = await asyncio.to_thread(
                    self._cut, page_image, taken_back, [], ink
                )
                cuts += [replace(cut, taken_back=True) for cut in back]
                cuts.sort(key=lambda cut: cut.region.order)
        tally.rescued += len(taken_back)
        unread = None
        # With no region the page is judged as a whole.
        if not cuts and await asyncio.to_thread(ink.on_page):
            unread = RecognitionFailure(
                message=_NO_REGION, nothing_read=True, attempts=0
            )
        ends = _Ends()
        if parse.edges is not None:
            with tally.timing("crop"):
                ends = self._ends(page_image, page.number, tally.pages, cuts, left)
        return size, cuts, unread, blocks(left), ends

    def _ends(
        self,
        page_image: PageImage,
        page: int,
        pages: int,
        cuts: Sequence[_Cut],
        left: Sequence[Box],
    ) -> _Ends:
        """The tables that page ``page``, of ``pages``, starts and ends with,
        where it has any: nothing but furniture stands before the first or after
        the last, nor does print that no region covers, ``left``."""
        first = last = None
        if page > 1:
            first = self._at_edge(page_image, cuts, range(len(cuts)), ABOVE)
        if page < pages:
            back = range(len(cuts) - 1, -1, -1)
            last = self._at_edge(page_image, cuts, back, BELOW)
        # Twice the heights of the middles, to tell what is above and below.
        lost = [box[1] + box[3] for box in left]
        if first is not None:
            middle = first.cut.box[1] + first.cut.box[3]
            if any(other < middle for other in lost):
                first = None
        if last is not None:
            middle = last.cut.box[1] + last.cut.box[3]
            if any(other > middle for other in lost):
                last = None
        return _Ends(first, last)

    def _at_edge(
        self,
        page_image: PageImage,
        cuts: Sequence[_Cut],
        order: range,
        furniture: frozenset[ElementType],
    ) -> _AtEdge | None:
        """The first of ``cuts``, taken in ``order``, that is not of
        ``furniture`` or side text, cut out if it is a table that is read."""
        for index in order:
            cut = cuts[index]
            if cut.element_type in furniture or cut.region.label == "aside_text":
                continue
            if (
                cut.element_type is not ElementType.TABLE
                or cut.reading is None
                or cut.reading[1] is not RecognitionKind.TABLE
                or cut.taken_back
            ):
                return None
            margin = self._config.recognition.crop_margin
            image = crop_region(page_image.image, cut.region.extent, margin=margin)
            left = max(0, math.floor(cut.region.extent[0]) - margin)
            width = page_image.image.width
            return _AtEdge(index, Cut(image, left, cut.region.extent, width))
        return None

    async def _carry(
        self,
        parse: _Parse,
        edges: Edges,
        page: int,
        cuts: list[_Cut],
        ends: _Ends,
    ) -> None:
        """Tell the table that page ``page`` starts with what it is read with,
        if it goes on from the page before, and leave word for the next page of
        the table this one ends with. It changes ``cuts``."""
        first, last = ends
        before = None
        if first is None:
            edges.drop(page - 1)
        elif (before := await edges.before(page)) is not None:
            with parse.tally.timing("crop"):
                payload = await asyncio.to_thread(self._joined, before, first.cut)
            if payload is not None:
                carried = Carried(before, payload)
                cuts[first.place] = replace(cuts[first.place], carried=carried)
        source = None
        if last is not None and edges.wanted(page):
            cut = cuts[last.place]
            if cut.carried is not None:  # The headings stand where they did.
                source = cut.carried.source
            else:
                source = Source(element_id(page, last.place + 1), page, last.cut)
                cuts[last.place] = replace(cut, source=source)
        if before is not None and before is not source:
            before.forget()
        edges.ends(page, source)

    def _joined(self, source: Source, later: Cut) -> bytes | None:
        """What the recogniser prepares of ``later`` with the headings of
        ``source`` above it, or ``None`` if it does not go on from it."""
        if source.known_to_have_none or not same_place(source, later):
            return None
        head, under = source.seen(), seen(later)
        if head is None or under is None:
            return None
        together = joined_picture(head, under, self._geometry)
        if not isinstance(together, Image.Image):
            return None
        return self._recogniser.prepare(together)

    def _detect(
        self, layout: LayoutDetector, page_image: PageImage
    ) -> tuple[Sequence[Region], list[Region], list[Region]]:
        """All that ``layout`` finds on the page, the regions of it to read, and
        those there would be with no picture sent, by which it is judged what a
        picture is."""
        found = layout.detect(page_image)

        def read(unsent: frozenset[str]) -> list[Region]:
            return postprocess(
                found,
                page_image.image.size,
                self._config.layout,
                # What is not sent takes nothing inside it with it.
                unsent=unsent | self._without_a_kind(),
            )

        judged = read(self._pictures)
        if not self._send_pictures or not self._pictures:
            return found, judged, judged
        return found, read(frozenset()), judged

    def _without_a_kind(self) -> frozenset[str]:
        """The labels that nothing is read as."""
        return frozenset(
            label
            for label, mapping in self._config.layout.label_mappings.items()
            if mapping.kind is None
        )

    def _cover(
        self,
        page_image: PageImage,
        found: Sequence[Region],
        kept: Sequence[Box],
        ink: PageInk,
    ) -> tuple[list[Box], list[Region]]:
        """The boxes of the print that none of ``kept``, the boxes of the regions
        of the page, covers by what is sent of each, being the lines of print and
        any mark in a region of ``found`` that was dropped for its score; and
        those of the dropped regions that are taken back, whose print is then not
        among the boxes."""
        if not kept:  # A page with no region is judged as a whole.
            return [], []
        margin = self._config.recognition.crop_margin
        sent = [
            (x0 - margin, y0 - margin, x1 + margin, y1 + margin)
            for x0, y0, x1, y1 in kept
        ]
        pictures = frozenset[str]() if self._send_pictures else self._pictures
        low = low_scored(
            found,
            page_image.image.size,
            self._config.layout,
            unsent=pictures | self._without_a_kind(),
        )
        left = ink.print_outside(sent, claimed=[region.box for region in low])
        taken: list[Region] = []
        if left and self._config.layout.rescue:
            taken, left = rescued(
                low,
                kept,
                left,
                self._config.layout.rescue_score,
                lambda box: ink.extent(box, outside=sent),
                page_image.image.size,
            )
        return left, taken

    def _cut(
        self,
        page_image: PageImage,
        regions: Sequence[Region],
        judged: Sequence[Region],
        ink: PageInk,
    ) -> list[_Cut]:
        mappings = self._config.layout.label_mappings
        pictures = self._pictures_left(page_image, judged, ink)
        # Regions are told apart by their places in the reading order.
        left_at = {judged[index].order for index in pictures.left}
        printed_at = {judged[index].order for index in pictures.printed}
        page_at = {judged[index].order for index in pictures.pages - pictures.figures}
        sending = self._send_pictures
        unsent = frozenset[int]() if sending else pictures.left
        dropped = frozenset[int]() if sending else pictures.given_way
        cuts: list[_Cut] = []
        for index, region in enumerate(regions):
            if region.label is None:
                raise ValueError("a region that was detected has a label")
            if index in dropped:
                continue
            mapping = mappings[region.label]
            left_alone = region.order in left_at
            order = region.order
            if not sending:  # The regions are then those that were judged.
                region = pictures.grown.get(index, region)
            reading = columns = None
            if mapping.kind is not None and index not in unsent:
                payload, columns = self._prepared(page_image, region, mapping)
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
                    columns=columns,
                )
            )
        return cuts

    def _prepared(
        self, page_image: PageImage, region: Region, mapping: LabelMapping
    ) -> tuple[bytes, SeenColumns | NotSeen | None]:
        """What the recogniser prepares of ``region``, and of a table what its
        picture shows of its columns. The crop is let go of on return."""
        crop = crop_region(
            page_image.image,
            region.extent,
            margin=self._config.recognition.crop_margin,
        )
        table = mapping.element_type is ElementType.TABLE
        return self._recogniser.prepare(crop), columns_seen(crop) if table else None

    def _pictures_left(
        self, page_image: PageImage, regions: Sequence[Region], ink: PageInk
    ) -> _Pictures:
        """Which of the pictures among ``regions`` are left unread, and which are
        read as the page.

        A picture the profile does not send is sent all the same where it is the
        page's content: where no region of the page's body would be read, or it
        covers ``_MOSTLY_THE_PAGE`` of it and what it holds would else be lost.
        An ``image`` that large is lost where most of the print in it lies in no
        region that is read. It is then read as the page: what was found inside
        it gives way, so that no word comes twice, but for a caption, and for what
        it cannot grow to hold. A chart or a seal that large,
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
            return _Pictures()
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
        grown: dict[int, Region] = {}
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
                inner = {
                    other: found
                    for other, found in enumerate(regions)
                    if other != index
                    and found.label not in _CAPTION_LABELS
                    and inside(found.box, region.box) >= containment
                }
                grown[index], left_out = grown_to_hold(
                    region,
                    [
                        found
                        for found in inner.values()
                        if mappings[cast("str", found.label)].kind is not None
                    ],
                    [regions[other] for other in read if other not in inner],
                    containment,
                )
                for other, found in inner.items():
                    if found not in left_out:
                        given_way.add(other)
                        read.pop(other, None)
                read[index] = grown[index].extent
                continue
            if any(inside(box, region.box) >= containment for box in body):
                continue
            read[index] = region.box
        if not body:  # The pictures are all there is to read of the page.
            return _Pictures(
                pages=frozenset(pages),
                figures=frozenset(figures),
                given_way=frozenset(given_way),
                grown=grown,
            )
        left = frozenset(pictures) - frozenset(read) - given_way
        printed = frozenset(
            index
            for index in left
            if ink.in_picture(pictures[index].box, without=list(read.values()))
        )
        return _Pictures(
            left,
            printed,
            frozenset(pages),
            frozenset(figures),
            frozenset(given_way),
            grown,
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
            recognition, sent = None, False
            carried = cut.carried
            if carried is not None and not carried.source.known_to_have_none:
                recognition = await self._read_carried(
                    parse, page, position, cut, carried
                )
                sent = True
            if recognition is None:
                recognition = await self._ask(
                    parse, page, position, cut, payload, kind, again=sent
                )
        finally:
            parse.backlog.done()
        if (
            cut.taken_back
            and isinstance(recognition, RecognisedText)
            and _characters(recognition.text, cut.element_type) < _LEAST_READ
        ):
            # The region was not sure and nor is the answer: it is marked as
            # print that was not read.
            parse.tally.rescued -= 1
            recognition = RecognitionFailure(
                message=TOO_LITTLE_READ,
                nothing_read=True,
                attempts=recognition.attempts,
            )
        elif (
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
        if cut.source is not None:
            cut.source.answered(
                headings_of(recognition.text, recognition.text_format)
                if isinstance(recognition, RecognisedText)
                else None
            )
        element_type = None
        if isinstance(recognition, RecognisedText):
            if recognition.text.strip():
                identifier = element_id(page, position)
                parse.tally.certainties[identifier] = recognition.certainty
                if cut.is_page and _is_page_text(recognition.text):
                    # The page's text, not a figure's lettering.
                    element_type = ElementType.OTHER
            elif cut.for_page:
                parse.tally.empty_pictures += 1
        return ReadRegion(
            region=cut.region, recognition=recognition, element_type=element_type
        )

    async def _ask(
        self,
        parse: _Parse,
        page: int,
        position: int,
        cut: _Cut,
        payload: bytes,
        kind: RecognitionKind,
        *,
        again: bool = False,
    ) -> Recognition:
        """What the recogniser reads of ``payload``, a picture of ``cut``.
        ``again`` if another of it was sent before."""
        async with self._slots:
            parse.teller.go_on()
            # Counted as it is sent: a parse that fails part-way cancels
            # requests the engine has had.
            parse.tally.requests += not again
            if cut.taken_back:
                parse.tally.added.add((page, position))
                parse.tally.added_requests += 1
            with parse.tally.timing("recognise"):
                return await self._recogniser.recognise(
                    payload,
                    kind=kind,
                    element_type=cut.element_type,
                    ref=RegionRef(page, cut.region.order),
                )

    async def _read_carried(
        self,
        parse: _Parse,
        page: int,
        position: int,
        cut: _Cut,
        carried: Carried,
    ) -> RecognisedText | None:
        """The table of ``cut``, read with the headings of an earlier page above
        it, without them; ``None`` if the answer is not that, so that the table
        is to be read by itself.

        It is sent at once, and its answer waits for the headings, which are
        read beside it.
        """
        kind = RecognitionKind.TABLE
        answer = await self._ask(parse, page, position, cut, carried.payload, kind)
        source = carried.source
        headings = await source.headings()
        text = None
        if headings is not None and isinstance(answer, RecognisedText):
            text = without_headings(answer.text, answer.text_format, headings)
        parse.tally.carried[page] = CarriedHeadings(
            element_id=element_id(page, position),
            page=page,
            from_element_id=source.element_id,
            from_page=source.page,
            used=text is not None,
        )
        if isinstance(answer, RecognisedText) and text is not None:
            return replace(answer, text=text)
        parse.tally.retries += answer.attempts - 1
        return None


def _characters(text: str, element_type: ElementType) -> int:
    """The letters and digits of ``text``, an answer for an element of
    ``element_type``."""
    if element_type is ElementType.TABLE:
        text = _TABLE_TAG.sub("", html.unescape(text))
    elif element_type is ElementType.FORMULA:
        text = _COMMAND.sub("x", text)
    else:
        text = _MATH.sub(lambda found: _COMMAND.sub("x", found[0]), text)
    return sum(map(str.isalnum, text))


def _first(errors: BaseExceptionGroup[BaseException]) -> BaseException:
    """The first exception of a task group, which only wraps it."""
    error = errors.exceptions[0]
    if isinstance(error, BaseExceptionGroup):
        return _first(cast("BaseExceptionGroup[BaseException]", error))
    return error
