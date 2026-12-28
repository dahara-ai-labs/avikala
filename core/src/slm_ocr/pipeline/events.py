"""What ``Pipeline.parse`` tells an observer as it reads (C303).

An **observer** is a function that is given each event. A parse tells it, in
this order:

1. ``DocumentOpened``, once;
2. for each page, ``PageLaidOut``, then one ``ElementDone`` for every element it
   lists, then ``PageDone``. Pages are read side by side, so the events of two
   pages can come between one another, and the elements of a page are done in any
   order.

What an event holds is what the result will hold, so nothing told is taken back,
but for one field: the type told at layout is provisional, and the one in
``ElementDone`` holds. So it is for a photographed page, a picture read as the
page: what it is depends on what was read in it, and it is laid out as a figure.
``docs/pipeline.md`` says what an observer may rely on.
"""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from slm_ocr.pipeline.assembly import (
    ReadPage,
    ReadRegion,
    element_id,
    element_of,
    fractions,
)
from slm_ocr.pipeline.documents import DocumentPage
from slm_ocr.pipeline.layout import LabelMapping, Region
from slm_ocr.result import (
    ElementError,
    ElementStatus,
    ElementType,
    Page,
    TextFormat,
)


@dataclass(frozen=True, kw_only=True)
class DocumentOpened:
    """The document passed its checks. A refused one is never told."""

    pages: tuple[Page, ...]
    """Every page, in order, as the result will have them."""


@dataclass(frozen=True, kw_only=True)
class FoundElement:
    """An element as far as it is known before it is read. The fields are those
    of ``result.v1``."""

    id: str
    page: int
    type: ElementType
    layout_label: str | None
    bounding_box: tuple[float, float, float, float]


@dataclass(frozen=True, kw_only=True)
class PageLaidOut:
    """A page's regions are found: what will be on it."""

    page: int

    elements: tuple[FoundElement, ...]
    """Every element the page will have, in reading order.

    A single-stage pipeline has one for every page, over the whole of it. In a
    two-stage one a blank page has none, and a page on which layout detection
    found no region, and which has ink on it, has the one element that says
    so."""


@dataclass(frozen=True, kw_only=True)
class ElementDone(FoundElement):
    """An element is read, or has failed, or is not one that is read.

    The fields are those of ``result.v1``, but for ``reading_order``, which
    counts across pages and so is not known until every page before this one has
    been laid out: it is the element's place when every page's elements are put
    one after another, in page order, each page's as ``PageLaidOut`` lists them.
    """

    status: ElementStatus

    text: str | None = field(repr=False)
    """Left out of the representation, so that no log can hold it."""

    text_format: TextFormat | None
    error: ElementError | None


@dataclass(frozen=True, kw_only=True)
class PageDone:
    """Every element of the page is done."""

    page: int


ParseEvent = DocumentOpened | PageLaidOut | ElementDone | PageDone

Observer = Callable[[ParseEvent], None]
"""An ordinary function, not an ``async`` one. It is called on the event loop,
and nothing else of the loop runs until it returns, so it returns at once: what
takes time, it hands on."""


class _ObserverError(Exception):
    """What ends a parse from the inside once its observer has raised.

    It takes the place of what was raised, which may be of a kind, such as
    ``CancelledError``, that ends only the task it is raised in: the other tasks
    of the parse would go on, or wait for good.
    """


class Teller:
    """Tells one parse's observer, if it has one, what the parse has found.

    ``Pipeline.parse`` makes one, in the task it runs in. Nothing is told once
    that task has been asked to stop, or once the observer has raised.
    """

    def __init__(
        self,
        observer: Observer | None,
        label_mappings: Mapping[str, LabelMapping],
    ) -> None:
        self._observer = observer
        self.raised: BaseException | None = None
        """What the observer raised, if it did: the parse's to raise, whatever
        its type and whatever else ended the reading, and never to answer with an
        outcome."""
        self._label_mappings = label_mappings
        self._task = asyncio.current_task()
        self._cancelling = self._requests_to_stop()

    def opened(self, pages: Sequence[DocumentPage]) -> None:
        if self._observer is None:
            return
        self._tell(
            DocumentOpened(
                pages=tuple(
                    Page(
                        number=page.number,
                        width=page.width,
                        height=page.height,
                        unit=page.unit,
                    )
                    for page in pages
                )
            )
        )

    def go_on(self) -> None:
        """Raise if the observer has raised, so that nothing more is sent while
        the parse ends."""
        if self.raised is not None:
            raise _ObserverError

    def laid_out(
        self, page: DocumentPage, size: tuple[int, int], regions: Sequence[Region]
    ) -> None:
        """``regions`` are the page's, in reading order, on a page image of
        ``size``."""
        if self._observer is None:
            return
        self._tell(
            PageLaidOut(
                page=page.number,
                elements=tuple(
                    FoundElement(
                        id=element_id(page.number, position),
                        page=page.number,
                        type=ElementType.OTHER
                        if region.label is None
                        else self._label_mappings[region.label].element_type,
                        layout_label=region.label,
                        bounding_box=fractions(region.extent, size),
                    )
                    for position, region in enumerate(regions, start=1)
                ),
            )
        )

    def element_done(
        self,
        page: DocumentPage,
        size: tuple[int, int],
        position: int,
        read: ReadRegion,
    ) -> None:
        """``read`` is what became of the region at ``position`` on the page."""
        if self._observer is None:
            return
        # What assembly makes of it, so that the two cannot differ.
        element = element_of(
            read,
            ReadPage(page=page, size=size, regions=()),
            self._label_mappings,
            identifier=element_id(page.number, position),
            reading_order=0,  # Not told: see ``ElementDone``.
        )
        self._tell(
            ElementDone(
                id=element.id,
                page=element.page,
                type=element.type,
                layout_label=element.layout_label,
                bounding_box=element.bounding_box,
                status=element.status,
                text=element.text,
                text_format=element.text_format,
                error=element.error,
            )
        )

    def page_done(self, number: int) -> None:
        if self._observer is None:
            return
        self._tell(PageDone(page=number))

    def _requests_to_stop(self) -> int:
        return 0 if self._task is None else self._task.cancelling()

    def _tell(self, event: ParseEvent) -> None:
        # A task that is asked to stop, by its caller or because part of it
        # failed, runs on until it next waits, and so does the work under it.
        if self._observer is None or self._requests_to_stop() > self._cancelling:
            return
        try:
            self._observer(event)
        except BaseException as error:
            self._observer = None
            self.raised = error
            raise _ObserverError from None
