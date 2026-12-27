"""Where the app's documents come from (C302). The browser knows only the app's
interface; behind it is a source for each way a document got here: an opened
result, a recording, and from 14.5 the library that reads here."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from slm_ocr_app.shapes import Document, Listed, Page


@dataclass(frozen=True)
class Picture:
    content: bytes
    media_type: str


type NoPicture = Literal["gone", "changed", "failed", "dropped"]

# Whether whoever asked for a picture still waits for it.
type Wanted = Callable[[], Awaitable[bool]]


class PictureError(Exception):
    """A page whose picture cannot be had: ``gone``, its document's file is no
    longer there; ``changed``, the file is another now; ``failed``, it could not
    be drawn; ``dropped``, it was not drawn, as nobody waits for it any more or
    the app is stopping."""

    def __init__(self, reason: NoPicture) -> None:
        super().__init__(reason)
        self.reason: NoPicture = reason


@dataclass(frozen=True)
class AsRead:
    """A document as it was read, which is what corrections are of."""

    document: str
    """``sha256:`` and the hash of the document."""
    result: str
    """``sha256:`` and the hash of its result: another reading has another."""
    pages: Sequence[Page]
    """In order, with their elements and findings. Each block holds what was read
    at it in its source form, in which it is corrected."""


class Source(Protocol):
    """One document. Pages are counted from 1."""

    id: str

    async def listed(self) -> Listed:
        """What the list of documents says of it."""
        ...

    async def document(self, since: int) -> Document:
        """The document, with the pages that changed after revision ``since``."""
        ...

    async def page(self, number: int) -> Page | None:
        """What was read on a page, or ``None`` for a page it does not have."""
        ...

    async def as_read(self) -> AsRead | None:
        """What was read, once it is, or ``None`` if the document is not
        read."""
        ...

    async def picture(
        self, number: int, width: int | None, wanted: Wanted, again: bool
    ) -> Picture | None:
        """The picture of a page, about ``width`` pixels wide if given, or ``None``
        for a page it does not have; ``PictureError``. ``wanted`` says, when its
        turn to be drawn comes, whether it is still to be. ``again`` asks once
        more for one that could not be drawn."""
        ...
