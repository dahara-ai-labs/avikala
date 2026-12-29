"""The **local mode**: the document is read on this computer, with the local
engine that ``avikala setup`` installed (C138). Its pages stay here.

One server holds at most one **reader**, which is the engine and the pipeline
that reads with it. A call that finds none starts it, in a task of the server
that calls wait on: so the call's timeout covers the start, and a call that is
cancelled or gives up leaves the start to go on for the next one. Calls take
their turns at the reader, and it is closed, or its start stopped, when the
server ends or after it has been idle. What opens and reads is
``_reader_posix``, which needs ``avikala``, the ``local`` extra.
"""

import importlib.util
import logging
import platform
import threading
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from importlib.metadata import version
from typing import Protocol, cast

import anyio
from anyio.abc import TaskGroup

# Progress, its total where it is known, and what is being done.
Report = Callable[[float, float | None, str], Awaitable[None]]

INSTALL = (
    "Reading on this computer needs the reader, which is not installed. Run:\n"
    "  uv tool install --reinstall --python 3.12 "
    f'"avikala-mcp[local]=={version("avikala-mcp")}" '
    "--with-executables-from avikala\n"
    "  avikala setup\n"
    "then start this server again. If the avikala command is installed already, "
    "leave out --with-executables-from avikala. Or set AVIKALA_MCP_URL to a "
    "target."
)
_NEEDS_A_MAC = (
    "The local mode needs a Mac with an Apple chip. On this computer use the "
    "server mode: set AVIKALA_MCP_URL and AVIKALA_MCP_AUTH to send the file to "
    "a target, a server you run (docs/mcp.md, Sending to a target)."
)
_log = logging.getLogger("avikala_mcp")


class NotReadError(Exception):
    """Why a call has no result. Its message is the tool's answer."""


class Reader(Protocol):
    """An engine that answers, and what reads with it."""

    def stopped(self) -> bool:
        """Whether the engine has ended by itself."""
        ...

    async def read(
        self, data: bytes, report: Report, language: str | None
    ) -> dict[str, object]:
        """The result of the document in ``data``, which is in ``language`` if
        one was named, or ``NotReadError``."""
        ...

    async def close(self) -> None:
        """End the engine."""
        ...


# Opens a reader, and gives up if the event is set while it does.
OpenReader = Callable[[threading.Event], Reader]


def named_language(given: str | None) -> tuple[str | None, str | None]:
    """The language that ``given`` names, and what to tell of it where documents
    in it are not usable yet; ``NotReadError`` for a name that is not known.

    Where the reader is not installed, ``given`` is left as it is, for the
    opener to say how to install it.
    """
    if given is None or importlib.util.find_spec("avikala") is None:
        return given, None
    from avikala.pipeline.languages import language_of, not_usable_note

    try:
        language = language_of(given)
    except ValueError as error:
        raise NotReadError(f"language: {error}") from None
    return language.name, not_usable_note(language)


def open_reader(cancelled: threading.Event) -> Reader:
    """A reader with the engine that ``avikala setup`` installed. It blocks
    until the engine is ready. Raises ``NotReadError``."""
    # Asked first: where there is no local engine, the reader is of no use.
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise NotReadError(_NEEDS_A_MAC)
    if importlib.util.find_spec("avikala") is None:
        raise NotReadError(INSTALL)
    return _installed_engine(cancelled)


# Not measured: Windows cannot run what it imports.
def _installed_engine(cancelled: threading.Event) -> Reader:  # pragma: no cover
    from avikala_mcp._reader_posix import open_engine_reader

    return open_engine_reader(cancelled=cancelled)


def _fault(error: BaseException) -> str:
    """What to answer for an error that the reader did not expect: its kind and
    what to do, and nothing that it holds, which can name a file."""
    while isinstance(error, BaseExceptionGroup):
        error = cast("BaseExceptionGroup[BaseException]", error).exceptions[0]
    if isinstance(error, MemoryError):
        return (
            "The computer ran out of memory while the document was read. Close "
            "other programs, then call again."
        )
    if isinstance(error, OSError):
        reason = error.strerror or type(error).__name__
        return (
            f"A file operation failed while the document was read: {reason}. See "
            "to that, such as a full disk, then call again."
        )
    return (
        f"The document could not be read, for a fault of the reader "
        f"({type(error).__name__}) that the server's log gives. Call again; "
        "`avikala parse` on the file in a terminal shows the fault too."
    )


@dataclass
class _Start:
    """A reader that is being opened."""

    # Cancelled to stop it.
    scope: anyio.CancelScope = field(default_factory=anyio.CancelScope)
    done: anyio.Event = field(default_factory=anyio.Event)
    # Why there is no reader.
    error: BaseException | None = None


class LocalMode:
    """The one reader of a server."""

    def __init__(
        self, opener: OpenReader, *, idle_timeout: float, timeout: float
    ) -> None:
        self._opener = opener
        self._idle_timeout = idle_timeout
        self._timeout = timeout
        self._reader: Reader | None = None
        self._starting: _Start | None = None
        # The calls take their turns, and so does the end of an idle reader.
        self._turn = anyio.Lock()
        self._calls = 0
        # What waits to close the reader, while no call wants it.
        self._idle: anyio.CancelScope | None = None
        self._tasks: TaskGroup | None = None

    @asynccontextmanager
    async def serving(self) -> AsyncGenerator[None]:
        """Around the life of the server: at its end a start is stopped and the
        reader closed."""
        try:
            async with anyio.create_task_group() as tasks:
                self._tasks = tasks
                try:
                    yield
                finally:
                    tasks.cancel_scope.cancel()
        finally:
            # The tasks have ended, a start among them.
            self._starting = None
            with anyio.CancelScope(shield=True):
                await self._close()

    async def read(
        self, data: bytes, report: Report, language: str | None = None
    ) -> dict[str, object]:
        """The result of the document in ``data``, within the deadline, which
        starts when the call arrives and covers the wait for its turn and the
        start of an engine."""
        if self._idle is not None:
            self._idle.cancel()
            self._idle = None
        self._calls += 1
        waits = self._turn.locked()
        try:
            with anyio.move_on_after(self._timeout):
                async with self._turn:
                    return await self._read(data, report, language)
            raise self._out_of_time(waited=waits)
        except NotReadError:
            raise
        except Exception as error:
            _log.error("a fault of the reader", exc_info=error)
            raise NotReadError(_fault(error)) from None
        finally:
            self._calls -= 1
            if not self._calls and self._tasks is not None:
                self._idle = anyio.CancelScope()
                self._tasks.start_soon(self._close_when_idle, self._idle)

    def _out_of_time(self, *, waited: bool) -> NotReadError:
        if self._starting is not None:
            return NotReadError(
                f"The local engine was not ready after {self._timeout:g} s. It goes "
                "on starting: call again in a while, or set AVIKALA_MCP_TIMEOUT "
                "higher."
            )
        if waited:
            return NotReadError(
                f"This call's {self._timeout:g} s ran out, part of them or all while "
                "another document was being read. Call again when that one is done, "
                "or set AVIKALA_MCP_TIMEOUT higher."
            )
        return NotReadError(
            f"The document had not been read after {self._timeout:g} s, and the "
            "reading was stopped. Set AVIKALA_MCP_TIMEOUT higher for a long "
            "document."
        )

    async def _read(
        self, data: bytes, report: Report, language: str | None
    ) -> dict[str, object]:
        if self._reader is not None and self._reader.stopped():
            await self._close()
        if self._reader is None:
            start = self._starting
            if start is None:
                assert self._tasks is not None  # noqa: S101 - it is serving
                start = self._starting = _Start()
                self._tasks.start_soon(self._start, start)
            await report(0, None, "starting the local engine")
            await start.done.wait()
            if start.error is not None:
                raise start.error
        assert self._reader is not None  # noqa: S101 - it was started
        try:
            return await self._reader.read(data, report, language)
        finally:
            if self._reader.stopped():
                with anyio.CancelScope(shield=True):
                    await self._close()

    async def _start(self, start: _Start) -> None:
        """Open a reader, in a thread that is told to give up if this task is
        cancelled."""
        given_up = threading.Event()
        opened: list[Reader] = []

        def open_it() -> None:
            try:
                opened.append(self._opener(given_up))
            except BaseException as error:  # For who waits.
                start.error = error

        thread = threading.Thread(target=open_it, name="avikala-mcp-start")
        try:
            with start.scope:
                thread.start()
                await anyio.to_thread.run_sync(thread.join, abandon_on_cancel=True)
                if opened:
                    self._reader = opened.pop()
        finally:
            with anyio.CancelScope(shield=True):
                if thread.is_alive():
                    given_up.set()
                    await anyio.to_thread.run_sync(thread.join)
                for unwanted in opened:
                    await unwanted.close()
            self._starting = None  # No other start was made meanwhile.
            start.done.set()

    async def _close_when_idle(self, waiting: anyio.CancelScope) -> None:
        with waiting:
            await anyio.sleep(self._idle_timeout)
            async with self._turn:
                if self._reader is not None or self._starting is not None:
                    _log.info("the local engine was idle, and is stopped")
                with anyio.CancelScope(shield=True):
                    await self._close()

    async def _close(self) -> None:
        start = self._starting
        if start is not None:
            start.scope.cancel()
            await start.done.wait()
        reader, self._reader = self._reader, None
        if reader is not None:
            await reader.close()
