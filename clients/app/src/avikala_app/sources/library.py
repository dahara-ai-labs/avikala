"""The documents the app takes in and reads here (C302, C315).

A document is taken in whole, opened in the pictures' process to be judged, and
kept under the hash of its content. Documents are read one at a time, in the order
they were taken, each in a process of its own (``reading``). What that process
tells is kept as it comes, in a journal, so that what was read before a stop or a
crash is kept, and shown as not finished. At the end the result and its report are
kept, and the journal goes.

The app holds a claim on a document while it reads it or means to, so that another
app on the same folder leaves it alone, and so that a reading whose app is gone is
known to have stopped with it.
"""

import asyncio
import contextlib
import hashlib
import itertools
import math
import re
import tempfile
import time
from collections import deque
from collections.abc import (
    AsyncIterable,
    Awaitable,
    Callable,
    Container,
    Generator,
    Sequence,
)
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from avikala.local import engine as local_engine
from avikala.local.engine import LocalEngineError
from avikala.pipeline.config import PipelineConfig
from avikala.pipeline.figure_lines import LANGUAGE_CHECK
from avikala.pipeline.models import FETCH_COMMAND
from avikala.result import Element as ReadElement
from avikala.result import Page as ResultPage
from avikala.result import Result
from avikala_app import engine as engines
from avikala_app import findings, language, reading
from avikala_app.commands import as_run
from avikala_app.content import by_page, page_of
from avikala_app.engine import EngineAddress, ReadSettings
from avikala_app.keep import (
    ABOUT,
    DOCUMENT,
    Claim,
    Incoming,
    Journal,
    Keep,
    NotKeptError,
)
from avikala_app.pictures import NotOpenedError, Opened, Pictures
from avikala_app.processes import DocumentProcessError, TellingProcess
from avikala_app.shapes import (
    Check,
    CheckState,
    Counts,
    Document,
    DocumentPage,
    DocumentState,
    Element,
    Error,
    ErrorCode,
    Finding,
    Gaps,
    Listed,
    Page,
    ReadBy,
    StoppedBy,
    UnreadPart,
)
from avikala_app.sources import AsRead, Held, Picture, PictureError, Wanted
from avikala_app.sources.opened import refusal_of, too_large

_LIVE: tuple[DocumentState, ...] = ("waiting", "reading")
# A reading that ended before it was done.
_ENDED_SHORT: tuple[DocumentState, ...] = ("stopped", "failed")


async def _nothing_changed(document: "Kept") -> bool:
    return False


_RESULT = "result.json"
_REPORT = "report.json"
# Who read a result and where its pictures went, kept beside it once a new
# reading is begun, as ``about.json`` then tells of that one.
_TOLD_BY = "by.json"
_MAX_TOLD_BY = 64 * 1024
# What the checks said of a result, kept beside it.
_MARKS = "marks.json"
_MAX_MARKS = 64 * 1024**2
_MAX_FACTS = language.MAX_FACTS
# Why a check of a document that was not read to its end did not look at it all.
_ONLY_WHAT_WAS_READ = "Only what was read was checked."
# After what could not be checked or kept, so long until it is tried again.
_TRY_AGAIN = 30.0
# How long the list of documents waits for checks, and what it says of those that
# are still at work; the page asks again for a list that says so.
_LIST_WAIT = 1.0
_NOT_YET = "Not checked yet."
# What is read of a file of the app's own; a larger one was not written by it.
_MAX_ABOUT = 4 * 1024**2
_MAX_RESULT = 256 * 1024**2
_CHUNK = 1024**2
# The ID of a document given on the command line that is too large to be hashed.
_GIVEN = "given"
# A name is only ever shown, and no more of it than this.
MAX_NAME = 1000


@dataclass(frozen=True)
class Limits:
    """How long the reading process may take, in seconds."""

    silence: float = 60.0
    """To say nothing at all, not even that it is there."""
    own: float = reading.STEP_LIMIT
    """For one step of its own on the document: opening, rendering, finding the
    layout, cutting. The process holds itself to it; no wait for the engine is in
    it."""
    step: float = 600.0
    """To tell the next thing, while nothing is with the engine."""
    margin: float = 300.0
    """While something is, beyond the engine's own time limit for one request."""


class RefusedError(Exception):
    """A document that is not taken in: the answer's status, and why."""

    def __init__(self, status: int, error: Error) -> None:
        super().__init__(error.message)
        self.status = status
        self.error = error


class ElsewhereError(Exception):
    """A document that another app on this computer is reading."""


class StaleError(Exception):
    """A call from a reading of a document that does not stand any more."""


class _ToldBy(BaseModel):
    """``by.json``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    read_by: ReadBy | None = None
    sent_to: str | None = None


class _About(BaseModel):
    """What the app keeps of a document beside it, as ``about.json``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1] = 1
    name: str
    added: datetime
    pages: list[DocumentPage]
    """As the document was opened, each with the state ``done``."""
    state: DocumentState
    stopped_by: StoppedBy | None = None
    error: Error | None = None
    read_by: ReadBy | None = None
    sent_to: str | None = None
    # What is shown: the journal of a reading that is not finished, or the hash of
    # the finished one's result. Both name files, so both are held to a form.
    journal: Annotated[str, Field(pattern=r"^journal-[0-9]+\.jsonl$")] | None = None
    result: Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")] | None = None
    failed: int = 0
    pages_read: int = 0
    pages_in_part: int = 0
    parts_not_read: int = 0


class _KeptMarks(BaseModel):
    """``marks.json``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    """The app's: another may check otherwise, and then the checks run again."""
    findings: list[Finding]
    checks: list[Check]


@dataclass
class _Marks:
    """What the checks say of a document as it was read."""

    result: str
    """``sha256:`` and the hash of what was checked: the result, or what was read
    of a document that was not read to its end."""
    told: language.Told
    """What the checks said, with what the document's language adds."""
    unkept: str | None = None
    """What is still to be kept beside the result."""
    again: float = 0
    """When keeping it may be tried again, by the monotonic clock."""

    @property
    def said(self) -> findings.Marked:
        return self.told.marked


type _Count = asyncio.Task[tuple[language.Facts, bool]]
_COUNTS_WAITED_FOR = 4


@dataclass(frozen=True)
class _Before:
    """What was shown of a document when it was queued to be read again."""

    account: reading.Account | None
    """What was told of a reading that did not finish; ``None``: the result."""


def _read_so_far(account: reading.Account) -> Result | None:
    """What was read of a document, as a result of it: the parts that were read or
    failed, and none of those that were only found; ``None`` where none was."""
    elements: list[ReadElement] = []
    for number, found in sorted(account.found.items()):
        read = account.read[number]
        for one in found:
            if (element := read.get(one.id)) is not None:
                order = {"reading_order": len(elements)}
                elements.append(element.model_copy(update=order))
    if not elements:
        return None
    return Result(
        schema_version="1.0.0",
        pages=tuple(account.pages),
        markdown="",
        elements=tuple(elements),
    )


def _name_of(path: Path) -> str:
    return path.name.encode("utf-8", "replace").decode("utf-8")[:MAX_NAME]


def expected_id(path: Path, max_bytes: int) -> str:
    """The ID that the document at ``path`` will have once it is taken in, for
    the address that the browser is opened at."""
    with contextlib.suppress(OSError):
        if path.stat().st_size <= max_bytes:
            with path.open("rb") as file:
                return hashlib.file_digest(file, "sha256").hexdigest()
    return _GIVEN


class Kept:
    """One document of the app's own folder."""

    def __init__(self, library: "Library", key: str, about: _About) -> None:
        self._library = library
        self.key = key
        """``sha256:`` and the hash of its content."""
        self.id = key.removeprefix("sha256:")
        self.about = about
        self.account: reading.Account | None = None
        """What was told of the reading shown, where it is not finished."""
        self._result_pages: list[list[ReadElement]] | None = None
        self.claim: Claim | None = None
        self.elsewhere = False
        """Whether another app is reading it."""
        self.stamp: tuple[int, int, int] | None = None
        """Which writing of ``about.json`` the app last saw."""
        self.choice: language.Choice | None = None
        """What was said of its language."""
        self.choice_stamp: tuple[int, int, int] | None = None
        self.checked: tuple[str, findings.Marked] | None = None
        """What the checks said of a result, without its language: by the hash of
        what was checked, so that another language does not run them again."""
        self.letters: tuple[tuple[str, str | None], _Count] | None = None
        """The count of the letters of a result, in a language, by both."""
        self.waits_for: _Count | None = None
        """The count that the document was last shown without, as it was not yet
        there."""
        self.before: _Before | None = None
        """What is still shown until a new reading has laid out a page."""
        self.given_again = False
        """Whether the file was given again and this reading of it was opened."""
        self.seen = -1
        """Of one that another app is reading: how much of its journal was read."""
        self.why_stopped: StoppedBy = "app"
        self.ending = False
        """Whether the reading has told how it ended, and is only being closed."""
        self.engine_starting = False
        """Whether its reading waits for the app's own engine to start."""
        self.marking: asyncio.Task[_Marks | None] | None = None
        self.try_again = math.inf  # When a check that could not be made may be.
        """The checks of what is shown, once somebody has asked for them."""
        self.settled = asyncio.Event()
        """Set while no reading of it runs."""
        self.settled.set()
        self.revision = library.revised()
        self.page_revisions: dict[int, int] = {}
        self.changed_all()

    # --- What it holds ---

    @property
    def state(self) -> DocumentState:
        return self.about.state

    def changed_all(self) -> None:
        self.revision = self._library.revised()
        self.page_revisions = {page.number: self.revision for page in self.about.pages}

    def changed_page(self, number: int) -> None:
        self.revision = self._library.revised()
        self.page_revisions[number] = self.revision

    def blank_account(self) -> reading.Account:
        return reading.Account(
            [
                ResultPage.model_validate(
                    page.model_dump(exclude={"state"}), strict=False
                )
                for page in self.about.pages
            ]
        )

    def show(self, account: reading.Account | None) -> None:
        """Show what ``account`` tells, or with ``None`` the finished result."""
        self.marking = None  # What is checked is what is shown.
        self.account = account
        self.before = None
        self._result_pages = None
        self.changed_all()

    def tally(self) -> dict[str, object]:
        """What a reading that ends without a result leaves to be listed: nothing
        where it told nothing, as what was there before is what is there."""
        if self.account is None or not self.account.found:
            return {}
        return {
            "failed": self.account.failed,
            "pages_read": self.account.pages_whole,
            "pages_in_part": len(self.account.pages_in_part),
            "parts_not_read": self.account.parts_not_read,
        }

    def kept_whole(self) -> bool:
        """Whether a reading ended short with nothing to show for it, so that what
        is shown and kept is the whole result of the one before."""
        return (
            self.state in _ENDED_SHORT
            and self.account is None
            and self.about.result is not None
        )

    def shown_reading(self) -> str:
        """The name of the reading shown: of its journal, or of its result."""
        return self.about.journal or self.about.result or "none"

    def told_by(self) -> tuple[ReadBy | None, str | None]:
        """What read what is shown, and where its pictures went."""
        if not self.kept_whole():
            return self.about.read_by, self.about.sent_to
        assert self.about.result is not None  # noqa: S101 - of a whole result
        try:
            data = self._library.keep.read(
                self.key, self.about.result, _TOLD_BY, _MAX_TOLD_BY
            )
            if data is not None:
                by = _ToldBy.model_validate_json(data)
                return by.read_by, by.sent_to
        except (NotKeptError, ValueError):
            pass
        # Not noted: what read it is not said to be what failed to read it again.
        return None, self.about.sent_to

    def nothing_read(self) -> bool:
        """Whether what is shown is a reading that ended with no part read, so
        that there is no result of it."""
        account = self.account
        return (
            self.state not in _LIVE
            and account is not None
            and not any(
                one.id in account.read[number]
                for number, found in account.found.items()
                for one in found
            )
        )

    def counts(self) -> tuple[int, int]:
        """The elements that failed, and the pages that have been read."""
        if self.account is None:
            return self.about.failed, self.about.pages_read
        return self.account.failed, self.account.pages_whole

    def _ended(self) -> "reading.Account | None":
        """What was told of a reading that ended without a result."""
        return None if self.state in _LIVE else self.account

    def _pages(self) -> list[DocumentPage]:
        ended = self._ended()
        in_part = set[int]() if ended is None else ended.pages_in_part
        return [
            page.model_copy(
                update={
                    "state": self._page_state(page.number),
                    "in_part": True if page.number in in_part else None,
                }
            )
            for page in self.about.pages
        ]

    def _page_state(
        self, number: int
    ) -> Literal["waiting", "reading", "done", "failed"]:
        if self.account is None or number in self.account.done:
            return "done"
        if self.state not in _LIVE:
            # It was not read, and no reading is going to.
            return "done" if self.account.read_whole(number) else "failed"
        return "reading" if number in self.account.found else "waiting"

    def _checks(self, marks: _Marks | None) -> list[Check]:
        """What was checked and what was not. While it is read, nothing is said to
        be; of one not read to its end, what was not read was not checked."""
        if self.state in _LIVE or self.state == "opening":
            return []
        made = [] if marks is None else list(marks.said.checks)
        # A reading that found nothing leaves the whole result of the one before,
        # and what was checked of that.
        restored = self.account is None and self.about.result is not None
        if self.state == "finished" or restored:
            # Where nothing could be checked, that is said: no list of checks
            # would read as that nothing was found.
            why = "What was read could not be checked."
            failed = Check(
                id="reading",
                name="Every part found was read",
                state="could_not_run",
                why=why,
            )
            return made or [failed]
        total = len(self.about.pages)
        pages = "page" if total == 1 else "pages"
        read = self.counts()[1]
        was = "was" if total == 1 or read == 1 else "were"
        in_part = len(self.account.pages_in_part) if self.account else 0
        how = f"read whole, and {in_part} in part" if in_part else "read"
        why = f"The reading did not finish: {read} of {total} {pages} {was} {how}."
        unended = Check(
            id="reading",
            name="Every part found was read",
            state="could_not_run",
            why=why,
        )
        # Another check looked at what was read, where anything was.
        state: CheckState = "incomplete" if read or in_part else "could_not_run"
        return [
            unended,
            *(
                one.model_copy(update={"state": state, "why": _ONLY_WHAT_WAS_READ})
                if one.state == "done"
                else one
                for one in made
                if one.id != unended.id
            ),
        ]

    def _counts(self, marks: _Marks | None) -> Counts:
        """The findings, or while it is read the parts that have failed."""
        if marks is None:
            return Counts(failed=self.counts()[0])
        return marks.said.counts()

    async def listed(self) -> Listed:
        self._library.refresh(self)
        try:
            async with asyncio.timeout(_LIST_WAIT):
                marks = await self._library.marks(self)
            checks = self._checks(marks)
        except TimeoutError:
            marks = None
            checks = [
                Check(
                    id="reading",
                    name="Every part found was read",
                    state="could_not_run",
                    why=_NOT_YET,
                )
            ]
        _, pages_read = self.counts()
        return Listed(
            id=self.id,
            name=self.about.name,
            source="library",
            state=self.state,
            error=self.about.error,
            stopped_by=self.about.stopped_by,
            read_by=self.told_by()[0],
            pages=len(self.about.pages),
            pages_read=pages_read,
            pages_in_part=len(ended.pages_in_part)
            if (ended := self._ended()) and ended.pages_in_part
            else None,
            findings=self._counts(marks),
            checks=checks,
            caution=None if marks is None else marks.told.caution,
            unsure=None if marks is None else marks.told.unsure,
        )

    async def document(self, since: int) -> Document:
        self._library.refresh(self)
        # The first to ask once a reading has ended waits for its checks, so
        # that its end and its marks arrive together.
        marks = await self._library.marks(self)
        read_by, sent_to = self.told_by()
        return Document(
            id=self.id,
            name=self.about.name,
            source="library",
            state=self.state,
            error=self.about.error,
            stopped_by=self.about.stopped_by,
            sent_to=sent_to,
            engine_starting=True if self.engine_starting else None,
            revision=self.revision,
            changed=[
                number
                for number, changed in sorted(self.page_revisions.items())
                if changed > since
            ],
            read_by=read_by,
            parts_not_read=(ended.parts_not_read or None)
            if (ended := self._ended())
            else None,
            pages=self._pages(),
            findings=self._counts(marks),
            checks=self._checks(marks),
            kept_whole=True if self.kept_whole() else None,
            reading=self.shown_reading(),
            given_again=True if self.given_again else None,
            language=language.named(self.choice) if marks is None else marks.told.line,
            asks=None if marks is None else marks.told.asks,
            caution=None if marks is None else marks.told.caution,
            unsure=None if marks is None else marks.told.unsure,
        )

    async def _page_with_marks(self, number: int) -> tuple[_Marks | None, Page | None]:
        """A page and the marks of the very result or reading it is shown from: a
        mark of another is worse than none."""
        while True:
            marks = await self._library.marks(self)
            told = self.marking
            shown = await self.shown_page(number)
            if self.marking is told:
                return marks, shown

    async def page(self, number: int) -> Page | None:
        self._library.refresh(self)
        marks, shown = await self._page_with_marks(number)
        if shown is None or marks is None:
            return shown
        return shown.model_copy(update={"findings": marks.said.of_page(number)})

    async def counted(self) -> None:
        # Another language named meanwhile starts another count, in place of the
        # one waited for.
        for _ in range(_COUNTS_WAITED_FOR):
            await self._library.marks(self)
            count = self.waits_for
            if count is None or (count.done() and not count.cancelled()):
                return
            await asyncio.wait({count})

    async def as_read(self) -> AsRead | None:
        self._library.refresh(self)
        while True:
            marks = await self._library.marks(self)
            if marks is None:
                return None
            told = self.marking
            pages: list[Page] = []
            for one in self.about.pages:
                shown = await self.shown_page(one.number)
                assert shown is not None  # noqa: S101 - one of its pages
                said = marks.said.of_page(one.number)
                pages.append(shown.model_copy(update={"findings": said}))
            if self.marking is told:
                return AsRead(self.key, marks.result, pages, marks.told.code)

    def _gaps(self) -> Gaps:
        """What a reading that ended early left unread."""
        account = self._ended()
        if account is None:
            return Gaps()
        parts = [
            UnreadPart(
                page=number,
                id=one.id,
                type=one.type,
                label=one.layout_label,
                box=one.box,
            )
            for number, found in sorted(account.found.items())
            for one in found
            if one.id not in account.read[number]
        ]
        pages = [
            page.number
            for page in self.about.pages
            if self._page_state(page.number) == "failed"
            and not account.found.get(page.number)
        ]
        return Gaps(parts=parts, pages=pages, in_part=sorted(account.pages_in_part))

    async def held(self) -> Held | None:
        self._library.refresh(self)
        while True:
            marks = await self._library.marks(self)
            if marks is None:
                return None
            told = self.marking
            sha256 = marks.result.removeprefix("sha256:")
            result: Path | bytes = self._library.keep.path(
                self.key, marks.result, _RESULT
            )
            if not result.is_file():
                # One read so far that could not be kept is made again.
                made = None if self.account is None else _read_so_far(self.account)
                if made is None:
                    return None
                result = made.model_dump_json().encode()
            gaps = self._gaps()
            if self.marking is told:
                return Held(
                    result,
                    sha256,
                    self.about.name,
                    gaps=gaps,
                    document=self._library.keep.file(self.key, DOCUMENT),
                )

    async def shown_page(self, number: int) -> Page | None:
        """What is shown of a page, without its findings."""
        if not 1 <= number <= len(self.about.pages):
            return None
        account = self.account if self.before is None else self.before.account
        if account is not None:
            elements = self.elements_of(account, number)
            return Page(number=number, elements=elements, findings=[])
        if self._result_pages is None:
            try:
                self._result_pages = await asyncio.to_thread(
                    self._library.result_pages, self
                )
            except NotKeptError as error:
                self._library.say(f"avikala app: {error}")
                return Page(number=number, elements=[], findings=[])
        return await asyncio.to_thread(page_of, number, self._result_pages[number - 1])

    def elements_of(self, account: reading.Account, number: int) -> list[Element]:
        """What is known of each element of a page that is not finished."""
        read = account.read.get(number, {})
        whole = (
            self.about.read_by is not None
            and self.about.read_by.shape == "single-stage"
        )
        elements: list[Element] = []
        for found in account.found.get(number, []):
            done = read.get(found.id)
            if done is not None:
                elements.extend(page_of(number, [done]).elements)
                continue
            elements.append(
                Element.model_validate(
                    {
                        "id": found.id,
                        "type": found.type,
                        **({"label": found.layout_label} if found.layout_label else {}),
                        "box": list(found.box),
                        "status": "waiting",
                        **(
                            {"whole_page": True}
                            if whole and found.layout_label is None
                            else {}
                        ),
                        "blocks": [],
                    }
                )
            )
        return elements

    async def picture(
        self, number: int, width: int | None, wanted: Wanted, again: bool
    ) -> Picture | None:
        if not 1 <= number <= len(self.about.pages):
            return None
        path = self._library.keep.file(self.key, DOCUMENT)
        if not path.is_file():
            raise PictureError("gone")
        content = await self._library.pictures.draw(
            path, self.id, number, width, wanted, again=again
        )
        return Picture(content, "image/jpeg")


class _Given:
    """The document of the command line, while it is being taken in, and after if
    it was refused. It is not kept."""

    def __init__(self, id_: str, path: Path) -> None:
        self.id = id_
        self.path = path
        self.error: Error | None = None

    @property
    def _state(self) -> DocumentState:
        return "opening" if self.error is None else "failed"

    async def listed(self) -> Listed:
        return Listed(
            id=self.id,
            name=_name_of(self.path),
            source="library",
            state=self._state,
            error=self.error,
            pages=0,
            findings=Counts(),
            checks=[],
        )

    async def document(self, since: int) -> Document:
        return Document(
            id=self.id,
            name=_name_of(self.path),
            source="library",
            state=self._state,
            error=self.error,
            revision=1,
            changed=[],
            pages=[],
            findings=Counts(),
            checks=[],
        )

    async def page(self, number: int) -> Page | None:
        return None

    async def counted(self) -> None:
        return None

    async def as_read(self) -> AsRead | None:
        return None

    async def held(self) -> Held | None:
        return None

    async def picture(
        self, number: int, width: int | None, wanted: Wanted, again: bool
    ) -> Picture | None:
        return None


_LIMITS = Limits()


class Library:
    """The documents of the app's folder, and the one queue they are read in.

    ``start`` it on the server's event loop, and ``close`` it."""

    def __init__(
        self,
        keep: Keep,
        pictures: Pictures,
        settings: ReadSettings,
        engine: EngineAddress,
        own: engines.LocalEngine,
        *,
        say: Callable[[str], None],
        checker: findings.Checker,
        letters: language.LanguageCheck,
        version: str,
        command: Sequence[str] = reading.COMMAND,
        limits: Limits = _LIMITS,
    ) -> None:
        self._checker = checker
        self._letters = letters
        self._version = version
        self._marking: set[asyncio.Task[_Marks | None]] = set()
        self._counting: set[_Count] = set()
        self.keep = keep
        self.pictures = pictures
        self.say = say
        self._settings = settings
        self._engine = engine
        self._own = own
        self._command = tuple(command)
        self._limits = limits
        self._max_bytes = settings.config.documents.max_document_bytes
        self._max_pages = settings.config.documents.max_pages
        self._documents: dict[str, Kept] = {}
        self.deleted: set[str] = set()
        """The IDs of the documents deleted since the app started."""
        self._given: _Given | None = None
        self._queue: deque[Kept] = deque()
        self._queued = asyncio.Event()
        self._current: tuple[Kept, asyncio.Task[None]] | None = None
        self._worker: asyncio.Task[None] | None = None
        self._taking: asyncio.Task[None] | None = None
        self._changing = asyncio.Lock()
        self._ending: set[asyncio.Task[None]] = set()
        # Whether something was changed in what is shown of a document; set by
        # what keeps the changes.
        self.holds_changes: Callable[[Kept], Awaitable[bool]] = _nothing_changed
        # Later than any revision of an app that ran before, whose page may still
        # be open.
        self._revisions = itertools.count(time.time_ns() // 1_000_000)

    def revised(self) -> int:
        return next(self._revisions)

    # --- The start and the end ---

    def expect(self, path: Path) -> None:
        """Take in the document at ``path`` once the library has started."""
        self._given = _Given(expected_id(path, self._max_bytes), path)

    async def start(self) -> None:
        try:
            self.keep.tidy()
            self._sync()
        except NotKeptError as error:
            self.say(f"avikala app: {error}")
        self._worker = asyncio.create_task(self._work())
        if self._given is not None:
            self._taking = asyncio.create_task(self._take_given(self._given))

    async def marks(self, document: Kept) -> _Marks | None:
        """What the checks say of what is shown of a document, once its reading
        has ended; ``None`` while it is read, and where nothing was. What is
        returned is of what is shown now."""
        while document.state not in _LIVE and document.state != "opening":
            task = document.marking
            if task is None or (
                task.done()
                and not task.cancelled()
                and task.result() is None
                and time.monotonic() >= document.try_again
            ):
                task = document.marking = asyncio.create_task(self._mark(document))
                self._marking.add(task)
                task.add_done_callback(self._marking.discard)
            # One who goes does not end the checks, which others may wait for.
            found = await asyncio.shield(task)
            if document.marking is task:
                if found is not None and found.unkept is not None:
                    self._keep_marks(document, found)
                return found
            # What is shown is another by now.
        return None

    async def _mark(self, document: Kept) -> _Marks | None:
        """Check what is shown, or take what was found when it was last checked."""
        task = asyncio.current_task()
        document.try_again = math.inf
        try:
            checked = await self._checked(document)
        except Exception as error:
            # A full disk, say. Only what the app itself wrote is quoted.
            why = error if isinstance(error, NotKeptError) else type(error).__name__
            self.say(f"avikala app: not checked: {why}")
            document.try_again = time.monotonic() + _TRY_AGAIN
            return None
        if checked is not None and document.marking is task:
            # So that whoever follows the document asks for these pages again.
            for number in {one.page for one in checked.said.findings}:
                document.changed_page(number)
        return checked

    async def _checked(self, document: Kept) -> _Marks | None:
        key, account = document.key, document.account
        if self._documents.get(document.id) is not document:  # Deleted.
            return None
        # The hash and the pages are of one and the same state: what is shown may
        # be another by the time the checks run.
        data = b""
        shown: list[Page] | None = None
        if account is None:
            hashed = document.about.result
            if hashed is None:
                return None
        else:
            # Not read to its end: what was read stands for the result.
            made = _read_so_far(account)
            if made is None:
                return None
            data = made.model_dump_json().encode()
            hashed = f"sha256:{hashlib.sha256(data).hexdigest()}"
            shown = [
                Page(
                    number=one.number,
                    elements=document.elements_of(account, one.number),
                    findings=[],
                )
                for one in document.about.pages
            ]
            if not document.elsewhere:
                try:
                    self.keep.write(key, hashed, _RESULT, data)
                except NotKeptError as error:
                    self.say(f"avikala app: what was read so far is not kept: {error}")
        said = self._marks_kept(key, hashed)
        if said is None and document.checked and document.checked[0] == hashed:
            said = document.checked[1]
        unkept = None
        path = self.keep.path(key, hashed, _RESULT)
        code = document.choice.language if document.choice else None
        if not path.is_file() and account is None:
            if said is None:
                return None
            # What was found is kept, and the result is not: it is shown as it
            # is, and nothing more can be counted.
            facts = language.failed(code, self._version)
            return _Marks(hashed, self._told(document, said, facts, ran=False))
        # Beside the checks, and in a queue of its own.
        counting = self._count(document, hashed, data, code)
        if said is None:
            if shown is None:
                shown = await asyncio.to_thread(self._result_shown, document, hashed)
            pages: asyncio.Future[list[Page]] = (
                asyncio.get_running_loop().create_future()
            )
            pages.set_result(shown)
            with self._file_of(path, data) as result:
                said = await self._run_checks(result, hashed, pages)
            content = _KeptMarks(
                version=self._version,
                findings=list(said.findings),
                checks=list(said.checks),
            )
            # As the shapes are: what does not apply is absent.
            unkept = content.model_dump_json(exclude_none=True)
        document.checked = (hashed, said)
        done, _ = await asyncio.wait({counting}, timeout=self._letters.wait)
        if counting in done and not counting.cancelled():
            facts, ran = counting.result()
            document.waits_for = None
            told = self._told(document, said, facts, ran=ran)
        else:
            document.waits_for = counting
            facts = language.pending(code, self._version)
            told = self._told(document, said, facts, counting=True)
        checked = _Marks(hashed, told, unkept)
        self._keep_marks(document, checked)
        return checked

    def _told(
        self,
        document: Kept,
        said: findings.Marked,
        facts: language.Facts,
        *,
        ran: bool = True,
        counting: bool = False,
    ) -> language.Told:
        return language.told(
            said,
            facts,
            document.choice,
            ran=ran,
            counting=counting,
            pages=len(document.about.pages),
            asked=self._letters.how_sure,
            # A reading that reached its end; one that did not has its button too,
            # and nothing to say of what it was read before.
            again=document.account is None,
        )

    @contextlib.contextmanager
    def _file_of(self, path: Path, data: bytes) -> Generator[Path]:
        """The result's file: what could not be kept is held in one for as long as
        it is looked at."""
        if path.is_file():
            yield path
            return
        with tempfile.NamedTemporaryFile(suffix=".json") as held:
            held.write(data)
            held.flush()
            yield Path(held.name)

    def _count(
        self, document: Kept, hashed: str, data: bytes, code: str | None
    ) -> _Count:
        """The count of the letters of this result in this language: the one that
        is under way or done, or else a new one, which ends one that nobody is
        going to ask for."""
        held = document.letters
        if held is not None and held[0] == (hashed, code) and not held[1].cancelled():
            return held[1]
        self._uncounted(document)
        count = asyncio.create_task(self._facts(document, hashed, data, code))
        document.letters = ((hashed, code), count)
        self._counting.add(count)
        count.add_done_callback(self._counting.discard)
        count.add_done_callback(lambda done: self._counted_late(document, done))
        return count

    def _uncounted(self, document: Kept) -> None:
        if document.letters is not None:
            document.letters[1].cancel()
            document.letters = None

    def _counted_late(self, document: Kept, count: _Count) -> None:
        """Say the marks anew where the document was shown without this count."""
        if count.cancelled() or document.waits_for is not count:
            return
        document.waits_for = None
        document.marking = None
        document.revision = self.revised()
        for one in count.result()[0].findings:
            document.changed_page(one.page)

    async def _facts(
        self, document: Kept, hashed: str, data: bytes, code: str | None
    ) -> tuple[language.Facts, bool]:
        """What the check of the language says of the result, as it was kept or
        else made now, and whether it ran."""
        try:
            kept_ = self.keep.read(document.key, hashed, language.FACTS, _MAX_FACTS)
        except NotKeptError as error:
            self.say(f"avikala app: {error}")
            kept_ = None
        if kept_ is not None and len(kept_) <= _MAX_FACTS:
            with contextlib.suppress(ValueError):
                facts = language.Facts.model_validate_json(kept_)
                if facts.version == self._version and facts.language == code:
                    return facts, True
        sha256 = hashed.removeprefix("sha256:")
        path = self.keep.path(document.key, hashed, _RESULT)
        try:
            with self._file_of(path, data) as result:
                size = result.stat().st_size
                found = await self._letters.run(result, sha256, size, code)
        except OSError as error:
            self.say(f"avikala app: the letters were not counted: {error.strerror}")
            found = None
        if found is None:
            return language.failed(code, self._version), False
        self._keep_facts(document, hashed, found)
        return found, True

    def _keep_facts(self, document: Kept, hashed: str, found: language.Facts) -> None:
        # As ``_keep_marks``: nothing of one deleted, or held by another.
        path = self.keep.path(document.key, hashed, _RESULT)
        content = found.model_dump_json(exclude_none=True).encode()
        try:
            with self.keep.changing():
                if document.elsewhere or not path.is_file():
                    return
                self.keep.write(document.key, hashed, language.FACTS, content)
        except (NotKeptError, OSError) as error:
            self.say(f"avikala app: what was counted is not kept: {error}")

    def _result_shown(self, document: Kept, hashed: str) -> list[Page]:
        read = self.result_pages(document, hashed)
        return [page_of(number, found) for number, found in enumerate(read, 1)]

    async def _run_checks(
        self, path: Path, hashed: str, pages: "asyncio.Future[list[Page]]"
    ) -> findings.Marked:
        # Its size is taken before anything is waited for: it is there now.
        return await self._checker.run(
            path, hashed.removeprefix("sha256:"), path.stat().st_size, pages
        )

    def _keep_marks(self, document: Kept, checked: _Marks) -> None:
        """Keep what the checks found. Where it cannot be, it is shown from
        memory, and keeping it is tried again later."""
        if checked.unkept is None or time.monotonic() < checked.again:
            return
        # Of one deleted while it was checked, or held by another, nothing is
        # written, and nothing of a result that is not kept.
        path = self.keep.path(document.key, checked.result, _RESULT)
        try:
            if document.elsewhere or not path.is_file():
                return
            data = checked.unkept.encode()
            self.keep.write(document.key, checked.result, _MARKS, data)
        except (NotKeptError, OSError) as error:
            self.say(f"avikala app: what the checks found is not kept: {error}")
            checked.again = time.monotonic() + _TRY_AGAIN
        else:
            checked.unkept = None

    def _marks_kept(self, key: str, hashed: str) -> findings.Marked | None:
        data = self.keep.read(key, hashed, _MARKS, _MAX_MARKS)
        if data is None or len(data) > _MAX_MARKS:
            return None
        try:
            kept = _KeptMarks.model_validate_json(data)
        except ValueError:
            return None
        if kept.version != self._version:
            return None
        return findings.Marked(kept.findings, kept.checks)

    async def close(self) -> None:
        """Stop the reading and the queue. What was read is kept."""
        for task in (*self._marking, *self._counting):
            task.cancel()
        await asyncio.gather(*self._marking, return_exceptions=True)
        await asyncio.gather(*self._counting, return_exceptions=True)
        if self._taking is not None:
            self._taking.cancel()
            await asyncio.gather(self._taking, return_exceptions=True)
        for document in [*self._queue]:
            await self._halt(document, "app")
        if self._current is not None:
            await self._halt(self._current[0], "app")
        if self._worker is not None:
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
        await asyncio.gather(*self._ending, return_exceptions=True)

    # --- The documents ---

    def get(self, id_: str) -> "Kept | _Given | None":
        if self._given is not None and id_ == self._given.id:
            return self._given
        if not re.fullmatch("[0-9a-f]{64}", id_):
            return None
        document = self._documents.get(id_) or self._load(f"sha256:{id_}")
        if document is not None and not self._there(document):
            return None
        return document

    def ids(self) -> list[str]:
        """The documents' IDs, the last taken first."""
        try:
            self._sync()
        except NotKeptError as error:
            self.say(f"avikala app: {error}")
        found = [
            one.id
            for one in sorted(
                self._documents.values(), key=lambda one: one.about.added, reverse=True
            )
        ]
        if self._given is not None and self._given.id not in found:
            found.insert(0, self._given.id)
        return found

    def _sync(self) -> None:
        """Take note of what other apps added to the folder or removed from it."""
        for key in self.keep.documents():
            if key.removeprefix("sha256:") not in self._documents:
                self._load(key)
        for document in [*self._documents.values()]:
            self._there(document)

    def _there(self, document: Kept) -> bool:
        """Whether the document is still kept; one that is not is forgotten."""
        if document.claim is not None or self.keep.file(document.key, ABOUT).is_file():
            return True
        self._documents.pop(document.id, None)
        return False

    def _about(self, key: str) -> _About | None:
        data = self.keep.read_file(key, ABOUT, _MAX_ABOUT)
        if data is None:
            return None
        try:
            return _About.model_validate_json(data)
        except ValidationError:
            self.say(
                f"avikala app: what is kept in {self.keep.file(key, ABOUT)} is not "
                "the app's, and the document is left out"
            )
            return None

    def _load(self, key: str) -> Kept | None:
        """The document as the folder has it, added to those the app holds."""
        try:
            stamp = self.keep.stamp(key, ABOUT)
            about = self._about(key)
            if about is None:
                return None
            document = Kept(self, key, about)
            document.stamp = stamp
            document.choice_stamp = self.keep.stamp(key, language.CHOICE)
            document.choice = self._choice(key)
            self._restore(document)
            self._claimed_elsewhere(document)
        except NotKeptError as error:
            self.say(f"avikala app: {error}")
            return None
        self._documents[document.id] = document
        return document

    def _claimed_elsewhere(self, document: Kept) -> None:
        """Note whether another app holds a document that is being read, and where
        none does, that its reading stopped with the app that ran it."""
        if document.state not in _LIVE:
            document.elsewhere = False
            return
        claim = self.keep.claim(document.key)
        if claim is None:
            document.elsewhere = True
            return
        try:
            document.elsewhere = False
            self._update_or_say(
                document, state="stopped", stopped_by="app", **document.tally()
            )
            document.changed_all()
        finally:
            claim.release()

    def refresh(self, document: Kept) -> None:
        """What the folder has of a document now, which another app on it may
        have changed. One that this app holds, only this app changes."""
        if document.claim is not None:
            return
        try:
            chosen = self.keep.stamp(document.key, language.CHOICE)
            if chosen != document.choice_stamp:
                document.choice_stamp = chosen
                self._retell(document, self._choice(document.key))
            stamp = self.keep.stamp(document.key, ABOUT)
            if stamp == document.stamp and not document.elsewhere:
                return
            about = self._about(document.key)
            if about is None:
                return
            journal = about.journal
            seen = len(self.keep.lines(document.key, journal)) if journal else 0
            held = self._held(document.key)
            document.stamp = stamp
            if (
                about == document.about
                and held == document.elsewhere
                and (not held or seen == document.seen)
            ):
                return
            document.about, document.seen = about, seen
            self._restore(document)
            self._claimed_elsewhere(document)
        except NotKeptError as error:
            self.say(f"avikala app: {error}")

    def _held(self, key: str) -> bool:
        """Whether another app holds the document; ``NotKeptError``."""
        claim = self.keep.claim(key)
        if claim is None:
            return True
        claim.release()
        return False

    def _ours_to_change(self, document: Kept) -> bool:
        """Look at a document again before anything of it is changed: ``False``
        where another app on the folder holds it, and then nothing is written;
        ``NotKeptError``."""
        self.refresh(document)
        return document.claim is not None or not self._held(document.key)

    async def _settled(self, document: Kept) -> None:
        """A reading that has just ended still holds the document for a moment,
        until its process is gone."""
        if document.claim is not None and (
            document.ending or document.state not in _LIVE
        ):
            await document.settled.wait()

    def _restore(self, document: Kept) -> None:
        """Show what the folder has of the document: its journal where it has one,
        else its result, else nothing read."""
        about = document.about
        if about.journal is None and about.result is not None:
            document.show(None)
            return
        account = document.blank_account()
        account.apply(reading.Opened(pages=account.pages))
        if about.journal is not None:
            for line in self.keep.lines(document.key, about.journal):
                try:
                    account.apply(reading.TOLD.validate_json(line))
                except (ValueError, reading.OutOfOrderError):
                    break  # What the app did not write, or not all of.
        document.show(account)

    def result_pages(
        self, document: Kept, hashed: str | None = None
    ) -> list[list[ReadElement]]:
        """The elements of each page of the finished result, or of the one that
        ``hashed`` names; ``NotKeptError``."""
        hashed = hashed or document.about.result
        assert hashed is not None  # noqa: S101 - asked of a finished one
        data = self.keep.read(document.key, hashed, _RESULT, _MAX_RESULT)
        try:
            result = Result.model_validate_json(data or b"")
            if len(result.pages) != len(document.about.pages):
                raise ValueError("pages")
        except ValueError:
            raise NotKeptError(
                "The result kept of a document cannot be read."
            ) from None
        return by_page(result)

    def _update(self, document: Kept, **changes: object) -> None:
        """Change what is kept of the document; ``NotKeptError``, and then nothing
        of it is changed."""
        about = document.about.model_copy(update=changes)
        unflushed = self.keep.write_file(
            document.key, ABOUT, about.model_dump_json(exclude_none=True).encode()
        )
        if unflushed:
            self.say(f"avikala app: {unflushed}")
        document.about = about
        if "state" in changes or "result" in changes:
            document.marking = None
        document.revision = self.revised()
        document.stamp = self.keep.stamp(document.key, ABOUT)

    def _update_or_say(self, document: Kept, **changes: object) -> None:
        """As ``_update``, for what is so whether or not it can be written."""
        try:
            self._update(document, **changes)
        except NotKeptError as error:
            document.about = document.about.model_copy(update=changes)
            document.revision = self.revised()
            self.say(f"avikala app: {error}")

    # --- The language ---

    def _choice(self, key: str) -> language.Choice | None:
        """What was said of a document's language; ``NotKeptError``."""
        data = self.keep.read_file(key, language.CHOICE, language.MAX_CHOICE)
        return language.choice_of(data)

    def last_chosen(self) -> language.Choice | None:
        """The choice last made where documents are given."""
        try:
            data = self.keep.read_own(language.LAST, language.MAX_CHOICE)
        except NotKeptError as error:
            self.say(f"avikala app: {error}")
            return None
        return language.choice_of(data)

    def keep_last(self, choice: language.Choice) -> None:
        """``NotKeptError``."""
        self.keep.write_own(language.LAST, choice.written())

    async def choose(self, document: Kept, choice: language.Choice) -> None:
        """Keep what a person said of a document's language; ``ElsewhereError``,
        ``NotKeptError``, ``KeyError`` for one that was deleted."""
        async with self._changing:
            if not self._ours_to_change(document):
                raise ElsewhereError
            self._write_choice(document, choice)

    def _write_choice(self, document: Kept, choice: language.Choice) -> None:
        with self.keep.changing():
            # One that was deleted is not made again.
            if not self.keep.file(document.key, ABOUT).is_file():
                raise KeyError(document.id)
            unflushed = self.keep.write_file(
                document.key, language.CHOICE, choice.written()
            )
            document.choice_stamp = self.keep.stamp(document.key, language.CHOICE)
        if unflushed:
            self.say(f"avikala app: {unflushed}")
        self._retell(document, choice)

    def _retell(self, document: Kept, choice: language.Choice | None) -> None:
        """Say the document's marks anew in this language: the pages that had or
        may have marks of one are asked for again."""
        task = document.marking
        before = None
        if task is not None and task.done() and not task.cancelled():
            before = task.result()
        document.choice = choice
        document.marking = None
        document.revision = self.revised()
        if before is None:
            return
        for one in before.said.findings:
            if one.check == LANGUAGE_CHECK:
                document.changed_page(one.page)

    # --- Taking a document in ---

    async def take(
        self,
        chunks: AsyncIterable[bytes],
        name: str,
        length: int | None,
        *,
        unsaved: Container[str] = (),
        said: language.Choice | None = None,
    ) -> str:
        """Take in the document whose bytes are ``chunks``, ``length`` of them if
        that is known, and give its ID; ``RefusedError``. One that is kept already
        is not read again where it was read to the end, nor where something was
        changed in it, or is held unsaved by the page, as ``unsaved`` says by ID:
        that is asked for."""
        if length is not None and length > self._max_bytes:
            raise self._too_large(length)
        try:
            with self.keep.incoming() as incoming:
                async for chunk in chunks:
                    if incoming.size + len(chunk) > self._max_bytes:
                        raise self._too_large(None)
                    incoming.write(chunk)
                if not incoming.size:
                    raise RefusedError(
                        422,
                        Error(
                            code="unsupported_document_type",
                            message="It is empty: there is nothing in it to read.",
                        ),
                    )
                try:
                    opened = await self.pictures.open(incoming.path)
                except NotOpenedError as refused:
                    raise RefusedError(
                        422, refusal_of(refused, self._max_bytes, self._max_pages)
                    ) from None
                async with self._changing:
                    there = incoming.sha256.removeprefix("sha256:")
                    if (held := self._documents.get(there)) is not None:
                        await self._settled(held)
                    return self._keep_it(
                        incoming,
                        name[:MAX_NAME],
                        opened,
                        waits=await self._waits(there, unsaved),
                        said=said,
                    )
        except NotKeptError as error:
            message = f"It could not be kept: {error}"
            raise RefusedError(
                507, Error(code="processing_failed", message=message)
            ) from None

    def _too_large(self, size: int | None) -> RefusedError:
        message = (
            f"{too_large(size, self._max_bytes, 'documents')} A copy saved with "
            "smaller pictures, or in parts, may fit."
        )
        return RefusedError(413, Error(code="document_too_large", message=message))

    async def _waits(self, id_: str, unsaved: Container[str]) -> bool:
        """Whether a document that was stopped or failed is left as it is, as a
        new reading would start without what was changed in it."""
        # Not ``get``: a file named on the command line stands there meanwhile.
        document = self._documents.get(id_) or self._load(f"sha256:{id_}")
        if document is None or document.state not in _ENDED_SHORT:
            return False
        return id_ in unsaved or await self.holds_changes(document)

    def _keep_it(
        self,
        incoming: Incoming,
        name: str,
        opened: Opened,
        *,
        waits: bool,
        said: language.Choice | None,
    ) -> str:
        key = incoming.sha256
        id_ = key.removeprefix("sha256:")
        document = self._documents.get(id_) or self._load(key)
        if document is not None and self._there(document):
            # One that another app holds is opened as it stands.
            if self._ours_to_change(document):
                self._update(document, name=name)
                self._given_a_language(document, said)
                # A whole result is not given up for a file that is given again.
                short = document.state != "finished" and not document.kept_whole()
                if short and not waits and document.claim is None:
                    self._enqueue(document)
                elif document.state == "finished" or document.kept_whole():
                    document.given_again = True
                    document.revision = self.revised()
            return id_
        claim = self.keep.claim(key)
        if claim is None:
            raise NotKeptError("another copy of the app is taking it in.")
        try:
            incoming.keep_as(DOCUMENT)
            about = _About(
                name=name,
                added=datetime.now(UTC),
                pages=opened.pages,
                state="waiting",
            )
            document = Kept(self, key, about)
            self._enqueue(document, claim)
        except BaseException:
            self.keep.withdraw(key)
            claim.release()
            raise
        self._documents[id_] = document
        self._given_a_language(document, said or self._as_remembered())
        return id_

    def _as_remembered(self) -> language.Choice | None:
        """The last choice, for a document of which nothing was said."""
        last = self.last_chosen()
        return last and last.model_copy(update={"by": "remembered", "asked": None})

    def _given_a_language(self, document: Kept, said: language.Choice | None) -> None:
        """The choice that came with a document. One chosen for this giving takes
        the place of any that was not chosen at the document; a remembered one,
        which nobody chose, takes the place of none. That it cannot be kept does
        not refuse the document."""
        held = document.choice
        if said is None:
            return
        if held is None:
            if not said.says_something:
                return
        elif held.by == "person" or said.by == "remembered":
            return
        try:
            self._write_choice(document, said)
        except (NotKeptError, KeyError) as error:
            self.say(f"avikala app: its language is not kept: {error}")

    async def _take_given(self, given: _Given) -> None:
        async def chunks() -> AsyncIterable[bytes]:
            with given.path.open("rb") as file:
                while chunk := await asyncio.to_thread(file.read, _CHUNK):
                    yield chunk

        try:
            size = given.path.stat().st_size
            await self.take(chunks(), _name_of(given.path), size)
        except RefusedError as refused:
            given.error = refused.error
        except OSError as error:
            given.error = Error(
                code="processing_failed",
                message=f"The file cannot be read: {error.strerror}.",
            )
        else:
            self._given = None
            return
        said = "".join(one if one.isprintable() else "?" for one in given.error.message)
        self.say(f"avikala app: not read: {said}")

    # --- The queue ---

    def _enqueue(self, document: Kept, claim: Claim | None = None) -> None:
        """Put the document at the end of the queue; ``NotKeptError``, or
        ``ElsewhereError`` where another app holds it."""
        claim = claim or self.keep.claim(document.key)
        if claim is None:
            document.elsewhere = True
            raise ElsewhereError
        # What is kept of the reading before stays, and is shown, until this one
        # has something to show in its place.
        about = document.about
        before = None
        if about.journal is not None or about.result is not None:
            before = _Before(None if about.journal is None else document.account)
        if about.state == "finished" and about.result is not None:
            self._note_told_by(document.key, about.result, about)
        try:
            self._update(
                document,
                state="waiting",
                stopped_by=None,
                error=None,
                sent_to=self._sent_to(),
            )
        except NotKeptError:
            claim.release()
            raise
        document.claim = claim
        document.elsewhere = False
        document.ending = False
        document.given_again = False
        document.settled.clear()
        document.show(document.blank_account())
        document.before = before
        self._queue.append(document)
        self._queued.set()

    def _note_told_by(self, key: str, result: str, about: _About) -> None:
        """Note beside a result what read it, as far as that can be written:
        reading again does not wait for it."""
        by = _ToldBy(read_by=about.read_by, sent_to=about.sent_to)
        data = by.model_dump_json(exclude_none=True).encode()
        try:
            if unflushed := self.keep.write(key, result, _TOLD_BY, data):
                self.say(f"avikala app: {unflushed}")
        except NotKeptError as error:
            self.say(f"avikala app: what read a result is not noted: {error}")

    def _sent_to(self) -> str | None:
        return None if self._engine.on_this_computer else self._engine.host

    async def read_again(self, document: Kept, meant: str | None = None) -> None:
        """Read it from the start; ``ElsewhereError``, ``NotKeptError``, or
        ``StaleError`` where ``meant``, the name of the reading that it was asked
        from, is not the one that stands."""
        async with self._changing:
            if not self._ours_to_change(document):
                raise ElsewhereError
            await self._settled(document)
            if meant is not None and meant != document.shown_reading():
                raise StaleError
            if document.claim is None:
                self._enqueue(document)

    async def stop(self, document: Kept) -> None:
        """Stop its reading, or take it out of the queue; ``ElsewhereError``,
        ``NotKeptError``."""
        if not self._ours_to_change(document):
            raise ElsewhereError
        await self._halt(document, "person")

    async def _halt(self, document: Kept, why: StoppedBy) -> None:
        if document in self._queue:
            self._queue.remove(document)
            self._ended_early(document, why)
            return
        if self._current is not None and self._current[0] is document:
            # One that has said how it ended has ended: it is waited for, so that
            # what was finished, or failed, is not then said to be stopped.
            if not document.ending and document.state in _LIVE:
                document.why_stopped = why
                self._current[1].cancel()
            await document.settled.wait()

    def _ended_early(self, document: Kept, why: StoppedBy) -> None:
        """A reading that was stopped, or never began."""
        self._update_or_say(
            document, state="stopped", stopped_by=why, **document.tally()
        )
        self._settle(document)

    def _settle(self, document: Kept) -> None:
        """Show what is kept of a reading that has ended, and let it go."""
        account = document.account
        if account is not None and not account.found:
            # It read nothing, so what there was before is what there is.
            try:
                self._restore(document)
            except NotKeptError as error:
                self.say(f"avikala app: {error}")
        # Of a finished one, what is shown is as ``show`` made it: a change told
        # here would reach whoever has just been told that it is finished.
        if account is not None:
            document.changed_all()
        if document.claim is not None:
            document.claim.release()
            document.claim = None
        document.settled.set()

    async def _work(self) -> None:
        while True:
            while not self._queue:
                self._queued.clear()
                await self._queued.wait()
            document = self._queue.popleft()
            document.why_stopped = "app"
            task = asyncio.create_task(self._read(document))
            self._current = (document, task)
            await asyncio.wait({task})
            self._current = None
            if task.cancelled():
                self._ended_early(document, document.why_stopped)
                continue
            if (error := task.exception()) is not None:
                self.say(f"avikala app: reading failed: {type(error).__name__}")
                self._failed(
                    document,
                    "processing_failed",
                    "The reading failed. The app itself is not affected.",
                )
            self._settle(document)

    # --- Reading one ---

    async def _read(self, document: Kept) -> None:
        config = self._settings.config
        self._update(
            document,
            state="reading",
            read_by=ReadBy(recogniser=config.engine.model, shape=config.shape.value),
            sent_to=self._sent_to(),
        )
        address, wait_ready = self._engine, self._settings.wait_ready
        try:
            if started_here := await self._own.wanted(address):
                address = await self._start_engine(document)
                config = _at(config, address)
                wait_ready = None  # It answers: there is nothing to wait for.
        except engines.NotSetUpError as error:
            said = f"{_sentence(error)} Set it up again, then read the document again."
            self._failed(document, "engine_not_started", said, self._own.setup_command)
            return
        except (LocalEngineError, OSError) as error:
            said = f"{_sentence(error)} Read the document again to try once more."
            self._failed(document, "engine_not_started", said)
            return
        if not started_here and address.on_this_computer and document.about.read_by:
            # Said on the page: the app did not start what reads it.
            read_by = document.about.read_by.model_copy(
                update={"engine_at": address.host}
            )
            self._update(document, read_by=read_by)
        request = reading.asked(
            self.keep.file(document.key, DOCUMENT),
            document.id,
            config,
            wait_ready=wait_ready,
            named=self._engine.named,
            local=address.on_this_computer,
            step_limit=self._limits.own,
        )
        journal: Journal | None = None
        try:
            journal = await self._hear(document, request, wait_ready, started_here)
        except DocumentProcessError as error:
            self._failed(document, "processing_failed", _process_words(error))
        except (ValueError, reading.OutOfOrderError):
            self._failed(
                document,
                "processing_failed",
                "The process that reads it sent what is not an answer.",
            )
        except NotKeptError as error:
            self._failed(
                document,
                "processing_failed",
                f"The reading stopped, as what was read could not be kept: {error}",
            )
        finally:
            if journal is not None:
                journal.close()

    async def _start_engine(self, document: Kept) -> EngineAddress:
        """Where the app's own engine answers, once it does. While it does not,
        the document says that it is starting."""
        if self._own.state != "running":
            document.engine_starting = True
            document.revision = self.revised()
        try:
            return await self._own.started()
        finally:
            if document.engine_starting:
                document.engine_starting = False
                document.revision = self.revised()

    async def _hear(
        self,
        document: Kept,
        request: bytes,
        wait_ready: float | None,
        started_here: bool,
    ) -> Journal | None:
        """Keep what the process tells until it ends. The journal it opened is
        the caller's to close."""
        account = document.account
        assert account is not None  # noqa: S101 - made as it was queued
        overall = self._settings.config.engine.overall_timeout
        journal: Journal | None = None
        # An engine that is waited for is waited for before anything is told.
        engine_wait = wait_ready or 0.0
        try:
            async with TellingProcess(
                self._command, silence=self._limits.silence
            ) as process:
                await process.start(request)
                while True:
                    within = self._limits.step + engine_wait
                    if account.outstanding:
                        within = max(within, overall + self._limits.margin)
                    frame = await process.next(within)
                    engine_wait = 0.0
                    if frame is None:
                        raise DocumentProcessError("crashed", "it ended too soon")
                    told = reading.TOLD.validate_json(frame)
                    page = account.apply(told)
                    if isinstance(told, reading.Finished | reading.Failed):
                        document.ending = True
                    match told:
                        case reading.Finished():
                            await self._finished(document, told)
                            return journal
                        case reading.Failed():
                            self._failed(document, *self._why(told, started_here))
                            return journal
                        case reading.Opened():
                            continue
                        case _:
                            pass
                    if journal is None:
                        journal = self._begin_journal(document)
                    journal.add(frame)
                    if isinstance(told, reading.PageRead):
                        journal.to_disk()
                    if page is not None:
                        document.changed_page(page)
        except BaseException:
            if journal is not None:
                journal.close()
            raise

    def _begin_journal(self, document: Kept) -> Journal:
        """A journal of this reading, which takes the place of what was shown."""
        before = document.about.journal
        if document.before is not None:  # What was shown until now gives way.
            document.before = None
            document.changed_all()
        name = f"journal-{self.revised()}.jsonl"
        journal = self.keep.journal(document.key, name)
        self._update(
            document,
            journal=name,
            result=None,
            failed=0,
            pages_read=0,
            pages_in_part=0,
            parts_not_read=0,
        )
        if before is not None:
            self.keep.remove_file(document.key, before)
        return journal

    async def _finished(self, document: Kept, told: reading.Finished) -> None:
        if told.result is None:
            assert told.error is not None  # noqa: S101 - the account holds it
            code: ErrorCode = (
                "unreadable_document"
                if told.error.code == "unreadable_document"
                else "processing_failed"
            )
            self._failed(
                document, code, f"Nothing could be read: {told.error.message}."
            )
            return
        data = told.result.model_dump_json().encode()
        hashed = f"sha256:{hashlib.sha256(data).hexdigest()}"
        report = told.report.model_dump_json().encode()
        await asyncio.to_thread(self._write_result, document.key, hashed, data, report)
        journal = document.about.journal
        account = document.account
        assert account is not None  # noqa: S101
        self._update(
            document,
            state="finished",
            journal=None,
            result=hashed,
            failed=account.failed,
            pages_read=len(account.done),
        )
        if journal is not None:
            self.keep.remove_file(document.key, journal)
        document.show(None)
        # Where the checks of a finished reading run (task 14.7): the result is at
        # ``keep.path(document.key, hashed, "result.json")``.

    def _write_result(
        self, key: str, hashed: str, result: bytes, report: bytes
    ) -> None:
        for name, content in ((_RESULT, result), (_REPORT, report)):
            if unflushed := self.keep.write(key, hashed, name, content):
                self.say(f"avikala app: {unflushed}")

    def _failed(
        self,
        document: Kept,
        code: ErrorCode,
        message: str,
        command: str | None = None,
    ) -> None:
        error = Error(code=code, message=message, command=command)
        self._update_or_say(document, state="failed", error=error, **document.tally())

    def _why(
        self, told: reading.Failed, started_here: bool
    ) -> tuple[ErrorCode, str, str | None]:
        """Why a reading could not be run to its end, in the app's words, and what
        to run about it. ``started_here``: it was read with the local engine that
        the app started."""
        host = self._engine.host
        profile = self._settings.config.recognition.profile
        if started_here and told.why in (
            "no_engine",
            "engine_not_answering",
            "engine_stopped",
        ):
            log = self._own.keep_log()
            why = (
                ""
                if log is None
                else f", for want of memory or another reason it has written to {log}"
            )
            said = (
                f"The local engine stopped{why}. What was read before is kept. Read "
                "the document again to start it once more."
            )
            return "engine_stopped", said, None
        match told.why:
            case "no_engine":
                said = (
                    f"No engine is running at {host}. Start one, then read the "
                    "document again."
                )
                return "no_engine", said, self._own.command()
            case "engine_not_answering":
                said = (
                    f"Nothing that can read answers at {host}. Once it does, read the "
                    "document again."
                )
                return "engine_not_answering", said, None
            case "engine_stopped":
                said = (
                    f"The engine at {host} stopped answering part-way. What was read "
                    "before is kept. Start it again, then read the document again."
                )
                return "engine_stopped", said, None
            case "engine_wrong_model" if not self._engine.named:
                model = self._settings.config.engine.model
                serves = (
                    f"it serves {told.detail}, not {model}"
                    if told.detail
                    else f"it does not say that it serves {model}"
                )
                command = self._own.command()
                advice = (
                    "Set up an engine with the command below"
                    if command
                    else f"Stop it, or start an engine with {model} there"
                )
                said = (
                    f"Something else listens at {host}: {serves}, so nothing was sent "
                    f"to it. {advice}, then read the document again."
                )
                return "no_engine", said, command
            case "engine_wrong_model":
                model = self._settings.config.engine.model
                served = told.detail or "another model"
                said = (
                    f"The engine at {host} serves {served}, and the {profile} "
                    f"profile reads with {model}. Start the engine for this profile, "
                    "or start the app again with the --profile and --model of the one "
                    "it serves."
                )
                return "engine_wrong_model", said, None
            case "layout_model_missing":
                said = (
                    "The layout model's weights are not on this computer. Fetch them, "
                    "then read the document again."
                )
                command = local_engine.with_options(
                    as_run(FETCH_COMMAND),
                    local_engine.DEFAULT_PROFILE,  # Which it does not name.
                    self._settings.config.models_dir,
                )
                return "layout_model_missing", said, command
            case "too_long":
                said = (
                    "Reading it took longer than the app allows for one step. The "
                    "app itself is not affected."
                )
                return "processing_failed", said, None
            case "no_memory":
                said = (
                    "Reading it needed more memory than the app allows. The app "
                    "itself is not affected."
                )
                return "processing_failed", said, None
            case "fault":
                said = (
                    f"The process that reads it failed ({told.detail}). The app "
                    "itself is not affected."
                )
                return "processing_failed", said, None

    # --- Deleting ---

    def dismiss(self) -> bool:
        """Take the refused document of the command line off the list, of which
        nothing is kept: ``False`` if there is none."""
        if self._given is None or self._given.error is None:
            return False
        self._given = None
        return True

    async def delete(self, document: Kept) -> None:
        """Remove everything kept of the document, its corrections among it;
        ``ElsewhereError``, ``NotKeptError``."""
        async with self._changing:
            if not self._ours_to_change(document):
                raise ElsewhereError
            await self._halt(document, "person")
            self._uncounted(document)
            self._remove(document.key)
            self._documents.pop(document.id, None)
            self.deleted.add(document.id)
            self._let_pictures_go()

    async def delete_all(self) -> None:
        """Remove every document and all that is kept of any; ``ElsewhereError``
        where another app holds one, which stays."""
        async with self._changing:
            for document in [*self._queue]:
                await self._halt(document, "person")
            if self._current is not None:
                await self._halt(self._current[0], "person")
            held = False
            # Those with nothing but corrections among them.
            for document in [*self._documents.values()]:
                self._uncounted(document)
            for key in self.keep.hashes():
                try:
                    self._remove(key)
                except ElsewhereError:
                    held = True
                else:
                    self._documents.pop(key.removeprefix("sha256:"), None)
                    self.deleted.add(key.removeprefix("sha256:"))
            self._given = None
            self._let_pictures_go()
            if held:
                raise ElsewhereError

    def _let_pictures_go(self) -> None:
        """End the pictures' process, and with it what it holds of a document that
        was deleted. It reads the file and writes nothing, so the answer does not
        wait for a page that is being drawn."""
        ending = asyncio.create_task(self.pictures.close())
        self._ending.add(ending)
        ending.add_done_callback(self._ending.discard)

    def _remove(self, key: str) -> None:
        claim = self.keep.claim(key)
        if claim is None:
            raise ElsewhereError
        try:
            self.keep.remove(key)
        finally:
            claim.release()


def _at(config: PipelineConfig, address: EngineAddress) -> PipelineConfig:
    """``config``, with the engine at ``address``."""
    at = {"base_url": address.url, "headers": dict(address.headers)}
    return config.model_copy(update={"engine": config.engine.model_copy(update=at)})


def _sentence(error: Exception) -> str:
    said = str(error).rstrip(".")
    return f"{said[:1].upper()}{said[1:]}."


def _process_words(error: DocumentProcessError) -> str:
    """What happened to the process that reads, for the person."""
    match error.reason:
        case "timed_out":
            said = "The process that reads it did not answer in time."
        case "crashed":
            said = "The process that reads it ended before it had finished."
        case "not_started":
            said = "The process that reads it could not be started."
        case _:
            said = "The process that reads it sent what is not an answer."
    return (
        f"{said} The app itself is not affected. Read the document again to try once "
        "more."
    )
