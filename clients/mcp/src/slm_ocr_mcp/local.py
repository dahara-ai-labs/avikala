"""The **local mode**: the document is read on this computer, with the local
engine that ``slm-ocr setup`` installed, and sent nowhere (C138).

One server holds at most one **reader**, which is the engine and the pipeline
that reads with it. The first call opens it, calls take their turns at it, and
it is closed when the server ends or after it has been idle. What opens
and reads is ``_reader_posix``, which needs ``slm-ocr``, the ``local`` extra.
"""

import importlib.util
import logging
import sys
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Protocol

import anyio
from anyio.abc import TaskGroup

# Progress, its total where it is known, and what is being done.
Report = Callable[[float, float | None, str], Awaitable[None]]

INSTALL = (
    "Reading on this computer needs the reader, which is not installed. Run:\n"
    "  uv tool install --reinstall "
    '"slm-ocr-mcp[local] @ git+https://github.com/daharalabs/slm-ocr-pipeline.git'
    '#subdirectory=clients/mcp" --with-executables-from slm-ocr\n'
    "  slm-ocr setup\n"
    "then start this server again. If the slm-ocr command is installed already, "
    "leave out --with-executables-from slm-ocr. Or set SLM_OCR_MCP_URL to a "
    "target."
)
_NOT_ON_WINDOWS = (
    "There is a local engine for an Apple-silicon Mac only. Set SLM_OCR_MCP_URL "
    "to a target."
)
_log = logging.getLogger("slm_ocr_mcp")


class NotReadError(Exception):
    """Why a call has no result. Its message is the tool's answer."""


class Reader(Protocol):
    """An engine that answers, and what reads with it."""

    def stopped(self) -> bool:
        """Whether the engine has ended by itself."""
        ...

    async def read(self, data: bytes, report: Report) -> dict[str, object]:
        """The result of the document in ``data``, or ``NotReadError``."""
        ...

    async def close(self) -> None:
        """End the engine."""
        ...


def open_reader() -> Reader:
    """A reader with the engine that ``slm-ocr setup`` installed. It blocks
    until the engine is ready. Raises ``NotReadError``."""
    if importlib.util.find_spec("slm_ocr") is None:
        raise NotReadError(INSTALL)
    # The engine is supervised with what POSIX has. Each system's part is in a
    # block of its own: neither is measured, as the other's runs cannot cover it.
    if sys.platform != "win32":  # pragma: no cover
        from slm_ocr_mcp._reader_posix import open_engine_reader

        return open_engine_reader()
    raise NotReadError(_NOT_ON_WINDOWS)  # pragma: no cover


class LocalMode:
    """The one reader of a server."""

    def __init__(
        self,
        opener: Callable[[], Reader],
        *,
        idle_timeout: float,
        timeout: float,
    ) -> None:
        self._opener = opener
        self._idle_timeout = idle_timeout
        self._timeout = timeout
        self._reader: Reader | None = None
        # The calls take their turns, and so does the end of an idle reader.
        self._turn = anyio.Lock()
        self._calls = 0
        # What waits to close the reader, while no call wants it.
        self._idle: anyio.CancelScope | None = None
        self._tasks: TaskGroup | None = None

    @asynccontextmanager
    async def serving(self) -> AsyncGenerator[None]:
        """Around the life of the server: the reader is closed at its end."""
        async with anyio.create_task_group() as tasks:
            self._tasks = tasks
            try:
                yield
            finally:
                tasks.cancel_scope.cancel()
                with anyio.CancelScope(shield=True):
                    await self._close()

    async def read(self, data: bytes, report: Report) -> dict[str, object]:
        """The result of the document in ``data``, within the deadline, which
        starts when the call has its turn."""
        if self._idle is not None:
            self._idle.cancel()
            self._idle = None
        self._calls += 1
        try:
            async with self._turn:
                with anyio.move_on_after(self._timeout):
                    return await self._read(data, report)
                raise NotReadError(
                    f"The document had not been read after {self._timeout:g} s, and "
                    "the reading was stopped. Set SLM_OCR_MCP_TIMEOUT higher for a "
                    "long document."
                )
        finally:
            self._calls -= 1
            if not self._calls and self._tasks is not None:
                self._idle = anyio.CancelScope()
                self._tasks.start_soon(self._close_when_idle, self._idle)

    async def _read(self, data: bytes, report: Report) -> dict[str, object]:
        if self._reader is not None and self._reader.stopped():
            await self._close()
        if self._reader is None:
            await report(0, None, "starting the local engine")

            def start() -> None:
                # Kept here, so that a call cancelled meanwhile loses no engine.
                self._reader = self._opener()

            await anyio.to_thread.run_sync(start)
        assert self._reader is not None  # noqa: S101 - just opened
        try:
            return await self._reader.read(data, report)
        finally:
            if self._reader.stopped():
                with anyio.CancelScope(shield=True):
                    await self._close()

    async def _close_when_idle(self, waiting: anyio.CancelScope) -> None:
        with waiting:
            await anyio.sleep(self._idle_timeout)
            async with self._turn:
                _log.info("the local engine was idle, and is stopped")
                with anyio.CancelScope(shield=True):
                    await self._close()

    async def _close(self) -> None:
        reader, self._reader = self._reader, None
        if reader is not None:
            await reader.close()
