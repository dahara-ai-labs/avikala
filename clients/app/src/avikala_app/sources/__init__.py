"""Where the app's documents come from (C302). The browser knows only the app's
interface; behind it is a source for each way a document got here: an opened
result, a recording, and from 14.5 the library that reads here."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from avikala_app.shapes import Document, Gaps, Listed, Page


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
    language: str | None = None
    """The code of the language that the findings of a language were made for,
    ``None`` where none was named."""


@dataclass(frozen=True)
class Held:
    """The result of what was read, for the files a person takes away."""

    result: Path | bytes
    """``result.v1``: the file of it, or what stands for one that was not kept."""
    sha256: str
    """Of its content, without ``sha256:``."""
    name: str
    """The document's, as it is shown."""
    made_up: bool = False
    gaps: Gaps = field(default_factory=Gaps)
    """What a reading that ended early left unread."""
    document: Path | None = None
    """The document's own file, from which its pictures are cut; ``None`` where
    there is none, as of a sample, which holds pictures of its pages."""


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

    async def counted(self) -> None:
        """Wait until the letters are counted, where they are being: what is
        written to stay says what was found, not that it is being looked for."""
        ...

    async def as_read(self) -> AsRead | None:
        """What was read, once it is, or ``None`` if the document is not
        read."""
        ...

    async def held(self) -> Held | None:
        """The result of what ``as_read`` gives, or ``None`` if the document is
        not read."""
        ...

    async def picture(
        self, number: int, width: int | None, wanted: Wanted, again: bool
    ) -> Picture | None:
        """The picture of a page, about ``width`` pixels wide if given, or ``None``
        for a page it does not have; ``PictureError``. ``wanted`` says, when its
        turn to be drawn comes, whether it is still to be. ``again`` asks once
        more for one that could not be drawn."""
        ...
