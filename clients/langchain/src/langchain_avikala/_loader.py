"""``AvikalaLoader`` (C401)."""

import asyncio
import hashlib
import inspect
import logging
import math
import threading
from collections.abc import (
    AsyncGenerator,
    Callable,
    Collection,
    Generator,
    Iterable,
)
from typing import Literal, get_args

from langchain_core.document_loaders import BaseLoader
from langchain_core.documents import Document

from avikala.pipeline.details import PERSONAL_KINDS, DateOrder, Details
from avikala.pipeline.markdown import has_figure_line
from avikala.result import CheckState, ElementStatus, ElementType, Result
from langchain_avikala import _server, _sources
from langchain_avikala._details import Stated
from langchain_avikala._errors import (
    DocumentNotReadError,
    LoaderSetupError,
    LoadStoppedError,
    NotRead,
    WithheldError,
)
from langchain_avikala._pieces import Mode, counted, not_read, pieces
from langchain_avikala._server import Auth
from langchain_avikala._sources import Given, Source
from langchain_avikala._ways import Here, Through, Way

_log = logging.getLogger("langchain_avikala")

# What `on_details` is told of one document: its source, the SHA-256 of its bytes
# and its details.
type _Told = tuple[str, str, Details]
# The pieces of one document, whether no later one needs the engine, and what
# `on_details` is to be told before them.
type _Step = tuple[list[Document], bool, _Told | None]


class AvikalaLoader(BaseLoader):
    """Reads PDF, PNG and JPEG documents, on this computer with the local engine
    that ``avikala setup`` installs or through a server, and gives them as
    LangChain ``Document``s, called **pieces** here.

    ``sources`` is a path, a ``Blob``, or several of them. A ``Blob`` with bytes
    that are in no file names its source in ``metadata["source"]``. The loader
    downloads nothing.

    ``mode`` is what a piece is: a whole ``"document"``, a ``"page"`` (the
    default) or an ``"element"``, which is a paragraph, table, figure or other
    part with its place on the page.

    Without ``server`` the documents are read on this computer, which needs a
    Mac with an Apple chip, and nothing is sent anywhere. ``server`` is the
    address of a server that serves Avikala's API, a **target**, to which each
    document is then sent: ``https``, or ``http`` on this computer only, with no
    user name, password, query or fragment. ``auth`` is what that server's
    perimeter asks for, and is required with it: ``"gateway"``, ``"modal"``, or
    ``"none"`` for a server on this computer. The credentials are read from
    ``AVIKALA_LANGCHAIN_API_KEY``, or ``AVIKALA_LANGCHAIN_MODAL_KEY`` and
    ``AVIKALA_LANGCHAIN_MODAL_SECRET``, or the files that the same names with
    ``_FILE`` give; ``AVIKALA_LANGCHAIN_CA_FILE`` is the certificate of a
    private certificate authority. A credential has at least 8 characters.

    A document that cannot be read at all raises ``DocumentNotReadError``. With
    ``on_error="mark"`` it gives one piece with ``status`` ``"failed"`` in its
    place, and the load goes on. ``LoaderSetupError`` is raised either way: no
    document could be read. A document of which some parts were not read is
    always given, with those parts marked in the text or the metadata.

    ``timeout`` is how long, in seconds, one document may take to be read: on
    this computer once the engine is ready, with none by default; with a server
    900 by default, so that one that was idle can start.

    A server that has answered nothing in a load, and cannot be reached within
    120 seconds, or ``timeout`` if that is shorter, raises ``LoaderSetupError``.
    Once it has answered, a document that cannot be sent is not read, with the
    code ``unreachable``.

    With a server a document is sent again only where it certainly made no job.
    Where that is not known, it is not sent again, and the error says that a job
    may exist. A job that outlasts ``timeout`` runs on, and loading the same file
    from the same server again in the same process continues it.

    On this computer, the engine is started at the first document that needs it,
    and ends with the load. There is one in a process, shared by loads that
    overlap, which take turns. An iterator from ``lazy_load`` that is kept and
    not finished keeps the engine: close it, for example with
    ``contextlib.closing``.

    Each piece says in its metadata what stands in it, counted without a search:
    words, tables, pictures, headings and so on.

    With ``dates=True`` it also says how many dates it and its document state,
    and from when to when. **It is off by default**: a date can be somebody's
    birth date where nothing near it says so, and then stands in the metadata.
    It suits invoices, contracts, letters and minutes, not identity papers,
    certificates, or forms and lists about people.

    ``on_details`` is called once for each document that was read, with or
    without ``dates``, before its first piece is given, with the source, the
    SHA-256 of the document's bytes and its
    ``avikala.pipeline.details.Details``. That list holds as plain dates also the
    birth dates that nothing marks as such. It runs in the thread that runs the
    load, under ``aload`` in the event loop's, so it must be quick, and it is no
    coroutine or generator function. What it raises ends the load. It is not
    called for a document that was not read, or whose details could not be taken
    out. ``personal`` names the kinds of value known to be personal that the list
    is to hold, such as ``("email",)``; the pieces are the same with it or
    without.

    ``date_order``, for ``dates`` and for the list, says how a date such as
    03/04/2026 is read, ``"dmy"`` for the day first or ``"mdy"``; without it both
    readings are given, unless another date of the document shows the order.
    """

    def __init__(
        self,
        sources: Given | Iterable[Given],
        *,
        mode: Mode = "page",
        server: str | None = None,
        auth: Auth | None = None,
        on_error: Literal["raise", "mark"] = "raise",
        timeout: float | None = None,
        dates: bool = False,
        date_order: DateOrder | None = None,
        personal: Collection[str] = (),
        on_details: Callable[[str, str, Details], object] | None = None,
    ) -> None:
        if mode not in get_args(Mode):
            raise ValueError(f'mode is "document", "page" or "element", not {mode!r}')
        if on_error not in ("raise", "mark"):
            raise ValueError(f'on_error is "raise" or "mark", not {on_error!r}')
        if timeout is not None and not (math.isfinite(timeout) and timeout > 0):
            raise ValueError(f"timeout is a number of seconds above 0, not {timeout!r}")
        if server is None and auth is not None:
            raise ValueError("auth is for a server: give server= too, or leave it out")
        # Not what is only true or false in an `if`: "no" would switch it on.
        if not isinstance(dates, bool):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise ValueError(f"dates is True or False, not {dates!r}")
        if date_order is not None and date_order not in get_args(DateOrder):
            raise ValueError(f'date_order is "dmy" or "mdy", not {date_order!r}')
        # A str is a collection too, of its letters. What is named is not
        # quoted: a value may have been given where its kind was meant.
        named = None if isinstance(personal, str) else tuple(personal)
        if named is None or not set(named) <= set(PERSONAL_KINDS):
            raise ValueError(
                f"personal names kinds, each one of {', '.join(PERSONAL_KINDS)}, "
                'as in ("email",)'
            )
        if on_details is not None and not _runs_when_called(on_details):
            raise TypeError(
                "on_details is a function of the source, the document's SHA-256 and "
                "its details, and no coroutine or generator function"
            )
        if named and on_details is None:
            raise ValueError(
                "personal is for on_details: give on_details= too, or leave it out"
            )
        if date_order is not None and not dates and on_details is None:
            raise ValueError(
                "date_order is for dates=True or on_details: give one of them too, "
                "or leave it out"
            )
        self._dates = dates
        self._date_order: DateOrder | None = date_order
        self._personal = named
        self._on_details = on_details
        self._server = None if server is None else _server.address(server, auth)
        self._sources = _sources.as_sources(sources)
        self._mode: Mode = mode
        self._mark = on_error == "mark"
        self._timeout = timeout

    def lazy_load(self) -> Generator[Document]:
        """The pieces, document by document: each document is read whole before
        its first piece is given."""
        way = self._way()
        load = self._load(way)
        try:
            while (step := way.wait(load.next())) is not None:
                found, finished, told = step
                if finished:  # Its pieces are in hand, and nothing is left.
                    way.release()
                self._tell(told)
                yield from found
        finally:
            way.release()

    async def alazy_load(self) -> AsyncGenerator[Document]:
        """``lazy_load`` for an event loop. Cancelling it stops the reading."""
        way = self._way()
        load = self._load(way)
        try:
            while (step := await way.run(load.next())) is not None:
                found, finished, told = step
                if finished:
                    await way.arelease()
                self._tell(told)
                for piece in found:
                    yield piece
        finally:
            await way.arelease()

    def _way(self) -> Way:
        if self._server is None:
            return Here(self._timeout)
        return Through(*self._server, self._timeout)

    def _load(self, way: Way) -> "_Load":
        personal = None if self._on_details is None else self._personal
        return _Load(
            self._sources,
            self._mode,
            self._mark,
            way,
            dates=self._dates,
            date_order=self._date_order,
            personal=personal,
        )

    def _tell(self, told: _Told | None) -> None:
        """Call ``on_details`` here, in the caller's thread: what it raises is
        the caller's own error, and no document's."""
        if told is not None and self._on_details is not None:
            self._on_details(*told)


# A call of one of these gives something to wait for or to step through, and runs
# nothing of it.
_NOT_RUN_BY_A_CALL = (
    inspect.iscoroutinefunction,
    inspect.isgeneratorfunction,
    inspect.isasyncgenfunction,
)


def _runs_when_called(given: object) -> bool:
    if not callable(given):
        return False
    # An object's own `__call__` may be such a function.
    called = (given, type(given).__call__)
    return not any(is_one(each) for each in called for is_one in _NOT_RUN_BY_A_CALL)


class _Load:
    """The one loop over the documents (C407): one at a time, in the order
    given. Each step of it is one document."""

    def __init__(
        self,
        sources: tuple[Source, ...],
        mode: Mode,
        mark: bool,
        way: Way,
        *,
        dates: bool,
        date_order: DateOrder | None,
        personal: tuple[str, ...] | None,
    ) -> None:
        self._sources = sources
        self._mode: Mode = mode
        self._mark = mark
        self._way = way
        self._dates = dates
        self._date_order: DateOrder | None = date_order
        # The personal values of the list for `on_details`; `None` with none to
        # make, as there is no `on_details`.
        self._personal = personal
        # Why each document cannot be taken, once they have been looked at.
        self._refused: list[NotRead | None] | None = None
        self._next = 0

    async def next(self) -> _Step | None:
        """The pieces of the next document, or ``None`` after the last."""
        try:
            refused = self._refused
            if refused is None:
                refused = self._refused = await self._looked_at()
            if self._next == len(self._sources):
                return None
            index, self._next = self._next, self._next + 1
            return await self._read(index, refused)
        except RuntimeError as error:
            _check_the_program_goes_on(error)
            raise

    async def _looked_at(self) -> list[NotRead | None]:
        """All are looked at before any is read."""
        await self._way.prepare()  # Before any document is opened.
        limit = self._way.max_document_bytes
        refused = await asyncio.to_thread(
            lambda: [_sources.looked_at(source, limit) for source in self._sources]
        )
        if not self._mark:
            for index, why in enumerate(refused):
                if why is not None:
                    others = (*self._sources[:index], *self._sources[index + 1 :])
                    raise _error(self._sources[index], why, others)
        return refused

    async def _read(self, index: int, refused: list[NotRead | None]) -> _Step:
        source = self._sources[index]
        sha, outcome = None, refused[index]
        if outcome is None:
            data = await asyncio.to_thread(
                _sources.read, source, self._way.max_document_bytes
            )
            if isinstance(data, NotRead):
                outcome = data
            else:
                sha = hashlib.sha256(data).hexdigest()
                try:
                    outcome = await self._way.read(data, source.name)
                except LoadStoppedError as stopped:
                    after = self._sources[index + 1 :]
                    raise _stopped(stopped, source, after) from None
        finished = all(why is not None for why in refused[index + 1 :])
        if not isinstance(outcome, NotRead):
            assert sha is not None  # noqa: S101 - what was read has its hash
            stated = Stated(
                outcome,
                source=source.name,
                dates=self._dates,
                date_order=self._date_order,
            )
            found = pieces(
                outcome, source=source.name, sha=sha, mode=self._mode, stated=stated
            )
            told = None
            if self._personal is not None:
                details = stated.listed(self._personal)
                told = None if details is None else (source.name, sha, details)
            _say(source.name, outcome)
            return found, finished, told
        # A fault of the reader may be of the program's end, and no later
        # document could be read.
        _check_the_program_goes_on()
        if not self._mark:
            raise _error(source, outcome, self._sources[index + 1 :])
        sha = sha or await asyncio.to_thread(_sources.digest, source)
        _log_not_read(source.name, outcome)
        piece = not_read(
            source=source.name,
            sha=sha,
            mode=self._mode,
            code=outcome.code,
            reason=outcome.reason,
            dates=self._dates,
        )
        return [piece], finished, None


def _stopped(
    stopped: LoadStoppedError, source: Source, after: tuple[Source, ...]
) -> LoaderSetupError:
    """The error of a load that ends at ``source``, with ``after`` still to
    come."""
    said = stopped.why
    not_read = (source, *after)
    if stopped.job:
        said += (
            f". {source.name} was not read: job {stopped.job} was made for it and "
            "is kept, and loading it again from the same server in this process "
            "continues it"
        )
        not_read = after
    if not_read:
        said += f". Not read: {', '.join(other.name for other in not_read)}"
    return LoaderSetupError(said)


def _check_the_program_goes_on(cause: BaseException | None = None) -> None:
    """Raise ``LoaderSetupError`` in a thread that goes on after the main thread
    has ended: Python then runs no more work of this kind for it."""
    if not threading.main_thread().is_alive():
        raise LoaderSetupError(
            "no document can be read from a thread that goes on after the "
            "program's main thread has ended: have the main thread wait for "
            "this one, for example with join()"
        ) from cause


def _log_not_read(source: str, why: NotRead) -> None:
    exc_info = None
    if why.cause is not None:
        withheld = WithheldError(
            f"{type(why.cause).__name__}; its message is left out, as it may quote "
            "the document"
        )
        exc_info = (WithheldError, withheld, why.cause.__traceback__)
    job = f" (job {why.job})" if why.job else ""
    _log.warning("%r was not read: %s%s", source, why.code, job, exc_info=exc_info)


def _error(
    source: Source, why: NotRead, not_read: tuple[Source, ...]
) -> DocumentNotReadError:
    job = f"job {why.job}" if why.job else ""
    reason = "; ".join(filter(None, (why.reason, job, why.detail)))
    error = DocumentNotReadError(
        source.name, why.code, reason, tuple(other.name for other in not_read)
    )
    error.__cause__ = why.cause
    return error


def _say(source: str, result: Result) -> None:
    """One warning for a document with a part that was not read, a chart whose
    numbers are missing or a doubt, with the numbers and none of its text.
    Pictures are no fault of the reading, and most documents have some: they are
    told a level below, which a notebook does not show by itself."""
    failed = sum(e.status is ElementStatus.FAILED for e in result.elements)
    empty = [
        e
        for e in result.elements
        if e.status is ElementStatus.SUCCEEDED and not (e.text or "").strip()
    ]
    # With the pictures of page headers and footers, such as a logo.
    figures = [e for e in empty if e.type is ElementType.FIGURE or has_figure_line(e)]
    charts = sum(e.layout_label == "chart" for e in figures)
    blank = len(empty) - len(figures)
    judged, not_judged = counted(result.findings)
    unfinished = any(check.state is not CheckState.DONE for check in result.checks)

    said = [
        _counted(failed, "part could not be read", "parts could not be read"),
        _counted(
            charts,
            "chart was not read, so its numbers are missing",
            "charts were not read, so their numbers are missing",
        ),
        _counted(
            blank,
            "part came back without text",
            "parts came back without text",
        ),
        _counted(judged, "doubt about what was read", "doubts about what was read"),
        _counted(
            not_judged,
            "place could not be judged by a check",
            "places could not be judged by a check",
        ),
        "not every check could finish" if unfinished else "",
    ]
    if any(said):
        _log.warning(
            '%r: please compare with the page: %s. See "remarks" in the metadata, and '
            "any lines in brackets in the text.",
            source,
            "; ".join(filter(None, said)),
        )
    if pictures := len(figures) - charts:
        _log.info(
            "%r: %s",
            source,
            _counted(
                pictures,
                "picture found; what it shows is not read",
                "pictures found; what they show is not read",
            ),
        )


def _counted(number: int, one: str, several: str) -> str:
    return f"{number} {one if number == 1 else several}" if number else ""
