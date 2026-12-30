"""One local engine in a process (C406), and the thread that reads with it
(C405).

Everything here belongs to one background thread with an event loop of its own:
how many loads hold the engine, whose turn it is, and the engine. What another
thread asks for is posted to that loop, which does not make it wait, so that a
load can be ended from any thread, a finaliser's among them, and no load waits
for another while it keeps the engine: each document is read in a turn of its
own, and no turn outlasts the document.
"""

import asyncio
import atexit
import concurrent.futures
import logging
import os
import sys
import threading
from collections.abc import Callable, Coroutine
from contextlib import suppress
from functools import partial
from typing import Any, Protocol

from avikala.result import Result
from langchain_avikala._errors import NotRead

# How long a load waits, at its end, for the engine to be gone. The engine is
# given 30 s to stop before it is killed.
_END_SECONDS = 120.0

_log = logging.getLogger("langchain_avikala")


class Engine(Protocol):
    """An engine that answers, and what reads with it."""

    def stopped(self) -> bool:
        """Whether the engine has ended by itself."""
        ...

    async def read(self, data: bytes, timeout: float | None) -> Result | NotRead:
        """The result of the document in ``data``, or why there is none."""
        ...

    async def close(self) -> None:
        """End the engine."""
        ...

    def end(self) -> None:
        """End the engine from any thread, blocking until it is gone. Once it is,
        this does nothing."""
        ...


# Opens an engine, which blocks, and gives up if the event is set while it does.
Opener = Callable[[threading.Event], Engine]


class Host:
    """The one engine of a process, and the thread it is read with on."""

    def __init__(self, opener: Opener) -> None:
        self._opener = opener
        self.pid = os.getpid()
        self.loop = asyncio.new_event_loop()
        # Owned by the loop's thread alone.
        self._holders = 0
        self._engine: Engine | None = None
        self._turn = asyncio.Lock()
        self._ending: set[asyncio.Task[None]] = set()
        # The last engine that was started, and what is starting one: for the
        # end of the program, which does not wait for the loop.
        self._latest: Engine | None = None
        self._opening: tuple[threading.Event, asyncio.Future[Engine]] | None = None
        self._opened = threading.Event()
        self._opened.set()
        self.thread = threading.Thread(
            target=self.loop.run_forever, name="langchain-avikala", daemon=True
        )
        self.thread.start()

    def submit[T](
        self, coroutine: Coroutine[Any, Any, T]
    ) -> "concurrent.futures.Future[T]":
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop)

    def wait[T](self, coroutine: Coroutine[Any, Any, T]) -> T:
        """What ``coroutine`` returns, run on the reader's thread. Whatever ends
        the wait, such as Ctrl-C, ends the coroutine too."""
        future = self.submit(coroutine)
        try:
            return future.result()
        except BaseException:
            future.cancel()
            raise

    def hold(self) -> "Hold":
        """A hold on the engine, which lasts until it is released."""
        self.loop.call_soon_threadsafe(self._take)
        return Hold(self)

    async def read(self, data: bytes, timeout: float | None) -> Result | NotRead:
        """``Engine.read`` in this document's turn, with an engine that is
        started if there is none."""
        async with self._turn:
            if self._engine is not None and self._engine.stopped():
                await self._discard()
            if self._engine is None:
                self._engine = await self._start()
            try:
                return await self._engine.read(data, timeout)
            finally:
                if self._engine.stopped():
                    await asyncio.shield(self._discard())

    async def _start(self) -> Engine:
        """Open an engine in a thread of its own. A read that is cancelled tells
        it to give up, and waits until it has."""
        given_up = threading.Event()
        opening = in_thread(partial(self._open, given_up))
        self._opening = (given_up, opening)
        try:
            return await asyncio.shield(opening)
        except asyncio.CancelledError:
            given_up.set()
            while not opening.done():
                with suppress(asyncio.CancelledError):
                    await asyncio.wait([opening])
            if opening.exception() is None:  # It was ready all the same.
                await opening.result().close()
            raise

    def _open(self, given_up: threading.Event) -> Engine:
        self._opened.clear()
        try:
            self._latest = self._opener(given_up)
            return self._latest
        finally:
            self._opened.set()

    def end_at_exit(self) -> None:
        """End the engine, or its start, as the program ends with a load
        unfinished. It has to be done while the interpreter still runs threads:
        an engine that is left to its shutdown can keep the program from ever
        ending, as ``avikala.local.engine`` then waits on a lock that a thread
        which is stopped holds."""
        if self.pid != os.getpid():
            return
        if self._opening is not None:
            self._opening[0].set()
        self._opened.wait(timeout=_END_SECONDS)
        if self._latest is not None:
            try:
                self._latest.end()
            except Exception:
                _log.warning("the local engine could not be ended", exc_info=True)

    async def _discard(self) -> None:
        engine, self._engine = self._engine, None
        if engine is None:
            return
        try:
            await engine.close()
        except Exception:
            _log.warning("the local engine could not be ended", exc_info=True)

    def _take(self) -> None:
        self._holders += 1

    def give(self, ended: "concurrent.futures.Future[None]") -> None:
        """On the loop: one hold less, and ``ended`` is set once that is dealt
        with, the engine gone if it was the last."""
        self._holders -= 1
        task = self.loop.create_task(self._end_if_unheld())
        self._ending.add(task)

        def done(task: "asyncio.Task[None]") -> None:
            self._ending.discard(task)
            ended.set_result(None)

        task.add_done_callback(done)

    async def _end_if_unheld(self) -> None:
        if self._holders:
            return
        async with self._turn:  # A read that was cancelled may still be ending.
            if not self._holders:
                await self._discard()


class Hold:
    """One load's hold on the engine."""

    def __init__(self, host: Host) -> None:
        self._host = host
        self._ended: concurrent.futures.Future[None] | None = None

    def _release(self) -> "concurrent.futures.Future[None]":
        """Release the hold, once, without waiting."""
        if self._ended is None:
            self._ended = concurrent.futures.Future()
            # Nobody can cancel it: whoever stops waiting leaves it to be done.
            self._ended.set_running_or_notify_cancel()
            if self._host.pid == os.getpid():
                self._host.loop.call_soon_threadsafe(self._host.give, self._ended)
            else:  # A forked process: the engine is its parent's.
                self._ended.set_result(None)
        return self._ended

    def release(self) -> None:
        """Release the hold and, if it was the last, wait until the engine is
        gone. It does not wait on the reader's own thread, where a finaliser can
        run, nor while the interpreter ends."""
        ended = self._release()
        if threading.current_thread() is self._host.thread or sys.is_finalizing():
            return
        with suppress(TimeoutError):
            ended.result(timeout=_END_SECONDS)

    async def arelease(self) -> None:
        """``release`` for a caller on an event loop of its own."""
        await asyncio.shield(asyncio.wrap_future(self._release()))


def in_thread[T](function: Callable[[], T]) -> "asyncio.Future[T]":
    """``function`` run in a thread of its own, not one of the loop's executor,
    which takes no more work once the interpreter is ending."""
    loop = asyncio.get_running_loop()
    future: asyncio.Future[T] = loop.create_future()

    def run() -> None:
        try:
            value = function()
        except BaseException as error:  # For who waits.
            loop.call_soon_threadsafe(future.set_exception, error)
        else:
            loop.call_soon_threadsafe(future.set_result, value)

    threading.Thread(target=run, name="langchain-avikala-engine", daemon=True).start()
    return future


_lock = threading.Lock()
_host: Host | None = None
# Those of a parent process, kept so that nothing of theirs is finalised here:
# that would end the parent's engine.
_inherited: list[Host] = []


def _local_engine(given_up: threading.Event) -> Engine:
    # Imported when the first document needs it: it loads ONNX Runtime.
    from langchain_avikala import _engine

    return _engine.open_engine(given_up)


def _end_at_exit() -> None:
    if _host is not None:
        _host.end_at_exit()


atexit.register(_end_at_exit)


def host() -> Host:
    """This process's host."""
    global _host
    with _lock:
        if _host is None or _host.pid != os.getpid():
            if _host is not None:
                _inherited.append(_host)
            _host = Host(_local_engine)
        return _host


def _unlock_in_child() -> None:
    global _lock
    _lock = threading.Lock()


if hasattr(os, "register_at_fork"):  # pragma: no branch - not on Windows
    os.register_at_fork(after_in_child=_unlock_in_child)
