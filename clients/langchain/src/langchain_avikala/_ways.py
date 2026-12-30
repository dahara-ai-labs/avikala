"""The two ways a load reads its documents: with the engine of this computer, or
through a server (C404). The loader's one loop over the documents asks either
for the same, and each says how a step of that loop is run.
"""

import asyncio
import concurrent.futures
import threading
from collections.abc import Coroutine
from contextlib import suppress
from typing import Any, Protocol

from avikala.result import Result
from langchain_avikala import _host
from langchain_avikala._errors import NotRead
from langchain_avikala._server import Auth, Server
from langchain_avikala._sources import MAX_DOCUMENT_BYTES

# Seconds after which a wait in the caller's thread looks up. On Windows, Ctrl-C
# ends no wait that has no limit: it would be seen when the document was read.
_LOOK_UP = 0.2


class Way(Protocol):
    """Where the documents of one load are read."""

    max_document_bytes: int

    async def prepare(self) -> None:
        """Before any document is opened: raise ``LoaderSetupError`` if none
        could be read."""
        ...

    async def read(self, data: bytes, source: str) -> Result | NotRead:
        """The result of the document in ``data``, which is called ``source``,
        or why there is none."""
        ...

    def wait[T](self, step: Coroutine[Any, Any, T]) -> T:
        """What ``step`` returns, for a caller that waits."""
        ...

    async def run[T](self, step: Coroutine[Any, Any, T]) -> T:
        """What ``step`` returns, for a caller on an event loop."""
        ...

    def release(self) -> None:
        """The load needs nothing more. It may be said twice."""
        ...

    async def arelease(self) -> None:
        """``release`` for a caller on an event loop."""
        ...


class Here:
    """With the one engine of this process, on the reader's own thread."""

    max_document_bytes = MAX_DOCUMENT_BYTES

    def __init__(self, timeout: float | None) -> None:
        self._timeout = timeout
        self._host = _host.host()
        self._hold = self._host.hold()

    async def prepare(self) -> None:
        await asyncio.to_thread(_check_this_computer)

    async def read(self, data: bytes, source: str) -> Result | NotRead:
        return await self._host.read(data, self._timeout)

    def wait[T](self, step: Coroutine[Any, Any, T]) -> T:
        return self._host.wait(step)

    async def run[T](self, step: Coroutine[Any, Any, T]) -> T:
        return await asyncio.wrap_future(self._host.submit(step))

    def release(self) -> None:
        self._hold.release()

    async def arelease(self) -> None:
        await self._hold.arelease()


class Through:
    """Through a server. Nothing is kept from one step to the next: no thread,
    event loop or connection, so that a load that is left half way holds
    nothing."""

    def __init__(self, url: str, auth: Auth, timeout: float | None) -> None:
        self._server = Server(url, auth, timeout)
        self.max_document_bytes = self._server.max_document_bytes

    async def prepare(self) -> None:
        await self._server.prepare()

    async def read(self, data: bytes, source: str) -> Result | NotRead:
        return await self._server.read(data, source)

    def wait[T](self, step: Coroutine[Any, Any, T]) -> T:
        # The caller may be on a loop, which stands still until this returns.
        self._server.holds_up = None
        with suppress(RuntimeError):
            self._server.holds_up = asyncio.get_running_loop()
        return _run_apart(step)

    async def run[T](self, step: Coroutine[Any, Any, T]) -> T:
        return await step

    def release(self) -> None:
        pass

    async def arelease(self) -> None:
        pass


def _check_this_computer() -> None:
    # Imported when a load starts: it loads ONNX Runtime.
    from langchain_avikala import _engine

    _engine.check_this_computer()


def _run_apart[T](step: Coroutine[Any, Any, T]) -> T:
    """``step`` run to its end on a thread and an event loop of its own, which
    are gone when this returns: the caller may itself be on an event loop, as in
    a notebook. Whatever ends the wait, such as Ctrl-C, cancels the step, and
    waits until it has ended."""
    done: concurrent.futures.Future[T] = concurrent.futures.Future()
    done.set_running_or_notify_cancel()
    started = threading.Event()
    running: list[tuple[asyncio.AbstractEventLoop, asyncio.Task[Any]]] = []

    async def main() -> T:
        task = asyncio.current_task()
        assert task is not None  # noqa: S101 - a coroutine that runs is in one
        running.append((asyncio.get_running_loop(), task))
        started.set()
        return await step

    def run() -> None:
        try:
            value = asyncio.run(main())
        except BaseException as error:  # For who waits.
            done.set_exception(error)
        else:
            done.set_result(value)
        finally:
            started.set()

    thread = threading.Thread(target=run, name="langchain-avikala-server", daemon=True)
    thread.start()
    try:
        while not concurrent.futures.wait((done,), timeout=_LOOK_UP).done:
            pass
        return done.result()
    except BaseException:
        if not done.done():  # The wait itself was ended.
            started.wait()
            for loop, task in running:
                with suppress(RuntimeError):  # The loop has closed.
                    loop.call_soon_threadsafe(task.cancel)
        raise
    finally:
        while thread.is_alive():
            thread.join(_LOOK_UP)
