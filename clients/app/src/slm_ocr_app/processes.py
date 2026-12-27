"""A process of its own for whatever opens a **document** (C305): the server
never decodes one. So a document can fail but cannot stop the app.

``DocumentProcess`` is the server's end. It starts one process, asks it one thing
at a time, and ends it when it does not answer within the time limit, crashes,
sends what is not an answer or more than an answer may hold, or is refused
memory. A process serves one document only. The next request is asked of a new
one, as it is where the process has ended on its own.

``serve`` is the process's own loop: it caps itself as the checker and the
**parse process** do (``process_caps``), and ends with the server. On Linux the
kernel is asked to end it then, and a thread of its own watches for it too.

Two things do not hold on macOS. It refuses the cap on address space, as
``process_caps`` records, so there the time limit is what holds. And it has no
such request of the kernel: the watching thread needs the interpreter's lock, so
a process whose native code holds that lock outlives a killed server until the
code returns, or until it has used the CPU time it is capped at.

A request is a JSON object, and an answer a JSON object and bytes. Each is sent
as two lengths of four bytes, big-endian, and then as much. An answer's object
holds the request's number as ``id``, the CPU seconds the process has used as
``cpu``, and either an object as ``ok`` or the name of an error's type as
``error``.
"""

import argparse
import asyncio
import contextlib
import json
import math
import os
import signal
import struct
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, BinaryIO, Literal, Self, cast

from slm_ocr.pipeline.process_caps import cap, prctl

# The most an answer may be, the document process's own bound on itself.
MAX_ANSWER = 64 * 1024**2

# As the worker's parse process (C73).
ADDRESS_SPACE = 6 * 1024**3

_LENGTHS = struct.Struct(">II")

# PR_SET_PDEATHSIG of <linux/prctl.h>.
_PR_SET_PDEATHSIG = 1

# How long a process that was killed is waited for.
_END = 5.0

# What the process is given of the server's environment: what it needs to run
# and to find the layout model's weights, and no secret, such as the engine's
# headers.
_KEPT = (
    "HOME",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "PATH",
    "SLM_OCR_MODELS_DIR",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "TMPDIR",
)
_SET = {
    "ORT_DISABLE_TELEMETRY": "1",
    # glibc reserves 64 MiB of address space for the arena of each of many
    # threads, which would fill the cap on a machine with many CPUs.
    "MALLOC_ARENA_MAX": "2",
}

type Reason = Literal[
    "timed_out", "crashed", "flooded", "no_memory", "failed", "not_started"
]


class DocumentProcessError(Exception):
    """A request that the document process did not answer. ``str`` says what
    happened and holds nothing of the document."""

    def __init__(self, reason: Reason, message: str) -> None:
        super().__init__(message)
        self.reason: Reason = reason


@dataclass(frozen=True)
class Answer:
    data: dict[str, Any]
    body: bytes


def _cpus() -> int:
    if sys.platform == "linux":
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def _is_answer(data: object, number: int) -> bool:
    """Whether ``data`` has the shape of the answer to request ``number``."""
    if not isinstance(data, dict):
        return False
    answer = cast("dict[str, object]", data)
    kind = answer.keys() - {"id", "cpu"}
    identifier, cpu = answer.get("id"), answer.get("cpu")
    # ``type``, not ``isinstance``: ``True`` is an ``int`` and equals 1.
    if type(identifier) is not int or identifier != number:
        return False
    if not isinstance(cpu, int | float) or isinstance(cpu, bool):
        return False
    if not 0 <= cpu < math.inf:
        return False
    if kind == {"ok"}:
        return isinstance(answer["ok"], dict)
    error = answer.get("error")
    return kind == {"error"} and isinstance(error, str) and error.isidentifier()


async def _unread(stream: asyncio.StreamReader) -> bytes | None:
    """What can be read without waiting: a byte, ``b""`` where the pipe has
    closed, or ``None``."""
    try:
        async with asyncio.timeout(0):
            return await stream.read(1)
    except TimeoutError:
        return None
    except ConnectionError:
        return b""


def _flooded() -> DocumentProcessError:
    return DocumentProcessError(
        "flooded", "the document process sent what is not an answer"
    )


class DocumentProcess:
    """Runs ``command``, a program that calls ``serve``, and asks it. Use it from
    one event loop, and ``close`` it."""

    def __init__(
        self,
        command: Sequence[str],
        *,
        time_limit: float,
        max_answer: int = MAX_ANSWER,
        cpu_seconds: int | None = None,
    ) -> None:
        """``time_limit`` is the seconds one request may take, the start of a
        process included. ``cpu_seconds`` caps the CPU time of one process over
        all its requests; by default twice what one request can use."""
        self._command = tuple(command)
        self._time_limit = time_limit
        self._max_answer = max_answer
        self._cpu_seconds = cpu_seconds or math.ceil(2 * time_limit * _cpus())
        self._process: asyncio.subprocess.Process | None = None
        self._document: str | None = None
        self._asked = 0
        self._lock = asyncio.Lock()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def ask(self, request: Mapping[str, object], *, document: str) -> Answer:
        """The process's answer to ``request``, or ``DocumentProcessError``.

        ``document`` names the document the request is about: where it is not the
        one of the request before, that request's process is ended and a new one
        is asked. ``request`` may hold no key ``id``, which numbers it here.

        Cancelling the call ends the process, so that no answer of one request is
        taken for another's.
        """
        if "id" in request:
            raise ValueError("a request cannot hold a key 'id', which numbers it")
        async with self._lock:
            if self._process is not None and (
                document != self._document or await self._unusable(self._process)
            ):
                await self._end()
            process = self._process or await self._start()
            self._document = document
            self._asked += 1
            heard = False
            try:
                async with asyncio.timeout(self._time_limit):
                    data, body = await self._exchange(
                        process, {**request, "id": self._asked}
                    )
                heard = True
            except TimeoutError:
                raise DocumentProcessError(
                    "timed_out",
                    f"the document process did not answer within {self._time_limit} s",
                ) from None
            finally:
                if not heard:
                    await self._end()
            error = data.get("error")
            # Half of the cap is kept free, so that no request meets it.
            if error == "MemoryError" or data["cpu"] >= self._cpu_seconds / 2:
                await self._end()
            if error == "MemoryError":
                raise DocumentProcessError(
                    "no_memory", "the document process was refused memory"
                )
            if error is not None:
                raise DocumentProcessError(
                    "failed", f"the document process raised {error}"
                )
            return Answer(cast("dict[str, Any]", data["ok"]), body)

    async def close(self) -> None:
        async with self._lock:
            await self._end()

    async def _start(self) -> asyncio.subprocess.Process:
        environment = {
            name: os.environ[name] for name in _KEPT if name in os.environ
        } | _SET
        try:
            self._process = await asyncio.create_subprocess_exec(
                *self._command,
                f"--cpu-seconds={self._cpu_seconds}",
                f"--address-space={ADDRESS_SPACE}",
                f"--server-pid={os.getpid()}",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                # What a library says about a document may hold its text.
                stderr=asyncio.subprocess.DEVNULL,
                env=environment,
                # A group of its own, so that Ctrl-C at the terminal does not
                # reach it and whatever it starts is killed with it.
                process_group=0,
            )
        except (OSError, ValueError) as error:
            raise DocumentProcessError(
                "not_started",
                f"the document process could not be started: {type(error).__name__}",
            ) from None
        return self._process

    async def _unusable(self, process: asyncio.subprocess.Process) -> bool:
        """Whether a process has ended since its last answer, or has sent more."""
        assert process.stdout is not None  # noqa: S101 - made with both pipes
        return process.returncode is not None or (
            await _unread(process.stdout) is not None
        )

    async def _exchange(
        self, process: asyncio.subprocess.Process, request: dict[str, object]
    ) -> tuple[dict[str, Any], bytes]:
        assert process.stdin is not None  # noqa: S101 - made with both pipes
        assert process.stdout is not None  # noqa: S101
        message = json.dumps(request).encode()
        try:
            process.stdin.write(_LENGTHS.pack(len(message), 0) + message)
            await process.stdin.drain()
            head = await process.stdout.readexactly(_LENGTHS.size)
            size, body_size = _LENGTHS.unpack(head)
            if size + body_size > self._max_answer:
                raise _flooded()
            data = json.loads(await process.stdout.readexactly(size))
            body = await process.stdout.readexactly(body_size)
        except (asyncio.IncompleteReadError, ConnectionError):
            raise await self._ended(process) from None
        except (ValueError, RecursionError):
            raise _flooded() from None
        # More than the answer is in the pipe: nothing from it can be trusted to
        # be the next one.
        if not _is_answer(data, cast("int", request["id"])) or await _unread(
            process.stdout
        ):
            raise _flooded()
        return cast("dict[str, Any]", data), body

    async def _ended(self, process: asyncio.subprocess.Process) -> DocumentProcessError:
        """What to say of a process whose pipes closed in mid-request."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(process.wait(), 1)
        status = process.returncode
        if status == -signal.SIGXCPU:
            return DocumentProcessError(
                "timed_out", "the document process reached its cap on CPU time"
            )
        how = "closed its pipe" if status is None else f"ended with status {status}"
        return DocumentProcessError("crashed", f"the document process {how}")

    async def _end(self) -> None:
        """Kill the process and whatever is left of its group."""
        process, self._process = self._process, None
        if process is None:
            return
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
        assert process.stdin is not None  # noqa: S101
        assert process.stdout is not None  # noqa: S101
        process.stdin.close()
        with contextlib.suppress(TimeoutError, ConnectionError):
            async with asyncio.timeout(_END):
                # What it wrote is read away: asyncio does not see a process as
                # ended while its pipe is full and paused.
                while await process.stdout.read(65536):
                    pass
                await process.wait()


# --- The process's end ---


def _end_with(server: int) -> None:
    """End this process when the server is gone, also while it works and reads
    no request. The module's docstring says what differs between Linux and
    macOS."""
    if sys.platform == "linux":
        prctl(_PR_SET_PDEATHSIG, signal.SIGKILL)
    # A server that ended before the kernel was asked is not noticed by it.
    if os.getppid() != server:
        os._exit(1)

    def watch() -> None:
        while os.getppid() == server:
            time.sleep(0.2)
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()


def _answer(answers: BinaryIO, data: Mapping[str, object], body: bytes) -> None:
    message = json.dumps(data).encode()
    answers.write(_LENGTHS.pack(len(message), len(body)) + message)
    answers.write(body)
    answers.flush()


def serve(
    handle: Callable[[dict[str, Any]], tuple[Mapping[str, object], bytes]],
    *,
    requests: BinaryIO | None = None,
    answers: BinaryIO | None = None,
    arguments: Sequence[str] | None = None,
) -> None:
    """Answer each request with what ``handle`` returns for it, until the server
    closes the pipe. An error it raises is answered by its type alone.

    Standard output is the server's: whatever else writes to it, a native
    library included, is discarded.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--cpu-seconds", type=int)
    parser.add_argument("--address-space", type=int)
    parser.add_argument("--server-pid", type=int)
    options = parser.parse_args(arguments)
    source: BinaryIO = sys.stdin.buffer if requests is None else requests
    if answers is None:
        answers = os.fdopen(os.dup(1), "wb")
        nowhere = os.open(os.devnull, os.O_WRONLY)
        os.dup2(nowhere, 1)
        os.close(nowhere)
    # Before anything of a document is read.
    if options.cpu_seconds is not None:
        cap(options.cpu_seconds, options.address_space)
    if options.server_pid is not None:
        _end_with(options.server_pid)
    while len(head := source.read(_LENGTHS.size)) == _LENGTHS.size:
        size, _ = _LENGTHS.unpack(head)
        request = cast("dict[str, Any]", json.loads(source.read(size)))
        number = request.pop("id")
        body = b""
        try:
            ok, body = handle(request)
            data: dict[str, object] = {"ok": ok}
        except Exception as error:
            data = {"error": type(error).__name__}
        _answer(
            answers,
            {"id": number, **data, "cpu": time.process_time()},
            body,
        )
