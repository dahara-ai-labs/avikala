"""The life of the local engine (C405, C406): one in a process, shared by loads
that overlap, started at the first document that needs it, and none left however
a load ends. Every wait has a limit, so that a deadlock fails and does not hang.
"""

import asyncio
import contextlib
import gc
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from langchain_core.documents import Document

from avikala.local.engine import Local, StartCancelledError
from avikala.pipeline.parsing import Pipeline
from langchain_avikala import (
    AvikalaLoader,
    DocumentNotReadError,
    LoaderSetupError,
    _engine,
    _host,
)
from langchain_support import (
    Engines,
    broken_pdf,
    eventually,
    pdf,
    processes,
    within,
)
from local_engine_support import dumped

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="there is no local engine for Windows"
)

TESTS = Path(__file__).resolve().parent


@pytest.fixture
def engine_may_go(monkeypatch: pytest.MonkeyPatch) -> None:
    """For a test in which the engine stops while it is being read with.

    asyncio sets TCP_NODELAY as it builds a connection. On macOS that fails if
    the other side has reset it by then, and asyncio leaves what it had built
    unclosed, which Python warns of when it is collected, in this test or a later
    one. Without the failure the connection is built, found dead and closed."""
    set_nodelay = getattr(asyncio.base_events, "_set_nodelay")  # noqa: B009 - private

    def lenient(sock: socket.socket) -> None:
        with contextlib.suppress(OSError):
            set_nodelay(sock)

    monkeypatch.setattr(asyncio.base_events, "_set_nodelay", lenient)


@pytest.fixture
def documents(tmp_path: Path) -> list[str]:
    return [pdf(tmp_path, f"{name}.pdf", pages=2) for name in "abc"]


@pytest.fixture
def reading(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """Set once a document is being read."""
    started = threading.Event()
    parse = Pipeline.parse

    async def watched(self: Pipeline, data: bytes) -> object:
        started.set()
        return await parse(self, data)

    monkeypatch.setattr(Pipeline, "parse", watched)
    return started


@pytest.fixture
def cancelled(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Whether each parse that was started ended cancelled."""
    ended: list[bool] = []
    parse = Pipeline.parse

    async def watched(self: Pipeline, data: bytes) -> object:
        try:
            outcome = await parse(self, data)
        except asyncio.CancelledError:
            ended.append(True)
            raise
        ended.append(False)
        return outcome

    monkeypatch.setattr(Pipeline, "parse", watched)
    return ended


def mode(monkeypatch: pytest.MonkeyPatch, standin: str) -> None:
    """Make the engines that start from now on the stand-in's ``standin``."""
    monkeypatch.setenv("STANDIN_MODE", standin)


def sources(found: list[Document]) -> list[str]:
    return [str(piece.metadata["source"]) for piece in found]


def test_one_engine_reads_every_document_of_a_load(
    engines: Engines, documents: list[str]
) -> None:
    found = within(60, AvikalaLoader(documents).load)

    assert len(found) == 6
    assert len(engines.started) == 1
    assert engines.running_now() == 0


def test_no_engine_is_started_where_no_document_needs_one(
    engines: Engines, tmp_path: Path
) -> None:
    absent = [str(tmp_path / "absent.pdf"), str(tmp_path / "gone.pdf")]

    found = within(60, AvikalaLoader(absent, on_error="mark").load)

    assert len(found) == 2
    assert not engines.started


def test_an_error_ends_the_engine(
    engines: Engines, documents: list[str], tmp_path: Path
) -> None:
    loader = AvikalaLoader([documents[0], broken_pdf(tmp_path, "broken.pdf")])

    with pytest.raises(DocumentNotReadError):
        within(60, loader.load)

    assert engines.running_now() == 0


def test_an_iterator_closed_half_way_ends_the_engine(
    engines: Engines, documents: list[str]
) -> None:
    def half() -> None:
        with contextlib.closing(AvikalaLoader(documents).lazy_load()) as found:
            next(found)
            # An iterator that is kept and not finished keeps the engine.
            assert engines.running_now() == 1

    within(60, half)

    assert engines.running_now() == 0


def test_an_iterator_that_is_dropped_ends_the_engine(
    engines: Engines, documents: list[str]
) -> None:
    def drop() -> None:
        for _ in AvikalaLoader(documents).lazy_load():
            break
        gc.collect()

    within(60, drop)

    assert engines.running_now() == 0


def test_the_engine_ends_once_the_last_document_is_read(
    engines: Engines, documents: list[str]
) -> None:
    found = AvikalaLoader(documents).lazy_load()

    within(60, lambda: [next(found) for _ in range(5)])

    # The last document's pieces are in hand, and nothing is left to read.
    assert engines.running_now() == 0
    assert len(within(60, lambda: list(found))) == 1


def test_two_half_read_iterators_in_one_thread_share_one_engine(
    engines: Engines, documents: list[str]
) -> None:
    def both() -> tuple[list[str], list[str]]:
        one = AvikalaLoader(documents).lazy_load()
        other = AvikalaLoader(documents[::-1]).lazy_load()
        ones: list[Document] = []
        others: list[Document] = []
        for _ in range(3):
            ones.append(next(one))
            others.append(next(other))
        one.close()
        # The other still has it.
        assert engines.running_now() == 1
        others += list(other)
        return sources(ones), sources(others)

    ones, others = within(90, both)

    assert ones == [documents[0], documents[0], documents[1]]
    assert others == [d for d in documents[::-1] for _ in range(2)]
    assert len(engines.started) == 1


def test_two_loads_at_once_in_two_threads_share_one_engine(
    engines: Engines, documents: list[str]
) -> None:
    together = threading.Barrier(2, timeout=30)
    found: list[list[str]] = []

    def load() -> None:
        pieces = AvikalaLoader(documents).lazy_load()
        first = next(pieces)
        # Both have read a document and hold the engine.
        together.wait()
        found.append(sources([first, *pieces]))

    def both() -> None:
        threads = [threading.Thread(target=load, daemon=True) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    within(90, both)

    assert len(found) == 2
    assert found[0] == found[1]
    assert len(engines.started) == 1
    assert engines.most == 1


def test_two_aloads_at_once_share_one_engine(
    engines: Engines, documents: list[str]
) -> None:
    async def both() -> list[list[Document]]:
        loads = (AvikalaLoader(documents).aload(), AvikalaLoader(documents).aload())
        return list(await asyncio.wait_for(asyncio.gather(*loads), 90))

    one, other = asyncio.run(both())

    assert one == other
    assert len(one) == 6
    assert len(engines.started) == 1
    assert engines.most == 1


def test_loads_one_after_another_start_an_engine_each(
    engines: Engines, documents: list[str]
) -> None:
    loader = AvikalaLoader(documents[:1])

    within(60, loader.load)
    within(60, loader.load)

    assert len(engines.started) == 2
    assert engines.most == 1


def test_load_works_inside_a_running_loop(
    engines: Engines, documents: list[str]
) -> None:
    async def inside() -> list[Document]:
        return AvikalaLoader(documents).load()

    assert len(within(60, lambda: asyncio.run(inside()))) == 6
    assert engines.running_now() == 0


def test_load_in_a_loop_that_is_also_reading_does_not_wait_for_ever(
    engines: Engines, documents: list[str]
) -> None:
    async def both() -> tuple[int, int]:
        task = asyncio.create_task(AvikalaLoader(documents).aload())
        await asyncio.sleep(0.2)  # It has its turn at the engine, or will.
        # This stops the loop, while the task's reading goes on.
        found = AvikalaLoader(documents).load()
        return len(found), len(await task)

    assert within(90, lambda: asyncio.run(both())) == (6, 6)


def test_an_async_for_that_is_left_ends_the_engine(
    engines: Engines, documents: list[str]
) -> None:
    async def left() -> None:
        async for _ in AvikalaLoader(documents).alazy_load():
            break

    within(60, lambda: asyncio.run(left()))

    eventually(lambda: engines.running_now() == 0)


def test_an_async_iterator_closed_half_way_ends_the_engine_before_it_returns(
    engines: Engines, documents: list[str]
) -> None:
    async def half() -> int:
        found = AvikalaLoader(documents).alazy_load()
        async with contextlib.aclosing(found):  # pyright: ignore[reportArgumentType]
            await anext(found)
        return engines.running_now()

    assert within(60, lambda: asyncio.run(half())) == 0


@pytest.mark.parametrize(
    "standin", ["slow", "never-ready"], ids=["during a read", "during the start"]
)
def test_a_cancelled_aload_ends_the_engine(
    engines: Engines,
    documents: list[str],
    local: Local,
    monkeypatch: pytest.MonkeyPatch,
    reading: threading.Event,
    standin: str,
) -> None:
    mode(monkeypatch, standin)

    async def cancel() -> float:
        task = asyncio.create_task(AvikalaLoader(documents).aload())
        while not (
            reading.is_set() if standin == "slow" else processes(str(local.directory))
        ):
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        asked = time.monotonic()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # Nothing is left by the time the task is done.
        assert not processes(str(local.directory))
        return time.monotonic() - asked

    assert within(60, lambda: asyncio.run(cancel())) < 20


def test_a_cancelled_aload_cancels_the_parse(
    engines: Engines,
    documents: list[str],
    monkeypatch: pytest.MonkeyPatch,
    cancelled: list[bool],
) -> None:
    mode(monkeypatch, "slow")

    async def cancel() -> list[bool]:
        task = asyncio.create_task(AvikalaLoader(documents).aload())
        while not engines.started:
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return list(cancelled)

    assert within(60, lambda: asyncio.run(cancel())) == [True]


def test_a_cancelled_aload_leaves_another_to_go_on(
    engines: Engines,
    documents: list[str],
    monkeypatch: pytest.MonkeyPatch,
    reading: threading.Event,
) -> None:
    mode(monkeypatch, "slow")

    async def cancel_one() -> list[Document]:
        first = asyncio.create_task(AvikalaLoader(documents[:1]).aload())
        while not reading.is_set():
            await asyncio.sleep(0.05)
        second = asyncio.create_task(
            AvikalaLoader(documents[1:2], timeout=1, on_error="mark").aload()
        )
        await asyncio.sleep(0.2)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        return await second

    (piece,) = within(60, lambda: asyncio.run(cancel_one()))

    assert piece.metadata["error"] == "timed_out"
    assert len(engines.started) == 1


@pytest.mark.skipif(
    not hasattr(signal, "pthread_kill"), reason="needs a signal to one thread"
)
def test_ctrl_c_during_a_load_ends_the_engine(
    engines: Engines,
    documents: list[str],
    monkeypatch: pytest.MonkeyPatch,
    reading: threading.Event,
) -> None:
    mode(monkeypatch, "slow")
    main = threading.main_thread().ident
    assert main is not None

    def interrupt() -> None:
        reading.wait(30)
        time.sleep(0.2)
        signal.pthread_kill(main, signal.SIGINT)

    thread = threading.Thread(target=interrupt, daemon=True)
    thread.start()
    started = time.monotonic()

    # Without a thread of `within`: the signal is this thread's.
    with pytest.raises(KeyboardInterrupt):
        AvikalaLoader(documents, timeout=40).load()

    assert time.monotonic() - started < 30
    assert engines.running_now() == 0


def test_an_iterator_closed_on_the_reader_s_own_thread_does_not_wait_there(
    engines: Engines, documents: list[str]
) -> None:
    """A dropped iterator is closed by whichever thread collects it, which can be
    the thread that would have to end the engine."""
    found = AvikalaLoader(documents).lazy_load()
    within(60, lambda: next(found))
    closed = threading.Event()

    def close() -> None:
        found.close()
        closed.set()

    _host.host().loop.call_soon_threadsafe(close)

    assert closed.wait(30)
    eventually(lambda: engines.running_now() == 0)


@pytest.mark.usefixtures("engine_may_go")
def test_the_log_of_a_stopped_engine_is_named_outside_the_metadata(
    engines: Engines,
    documents: list[str],
    local: Local,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mode(monkeypatch, "die")

    first = within(60, AvikalaLoader(documents[:1], on_error="mark").load)
    again = within(60, AvikalaLoader(documents[:1], on_error="mark").load)
    with pytest.raises(DocumentNotReadError) as raised:
        within(60, AvikalaLoader(documents[:1]).load)

    # The same for the same, and no folder of this computer's.
    assert first == again
    assert str(local.directory) not in str(first[0].metadata)
    logs = [str(path) for path in local.directory.glob("engine-*.log")]
    assert len(logs) == 3
    assert any(log in str(raised.value) for log in logs)
    assert all(log in caplog.text for log in logs)


@pytest.mark.usefixtures("engine_may_go")
@pytest.mark.parametrize("on_error", ["raise", "mark"])
def test_an_engine_that_stops_during_a_document_fails_it(
    engines: Engines,
    documents: list[str],
    local: Local,
    monkeypatch: pytest.MonkeyPatch,
    on_error: str,
) -> None:
    mode(monkeypatch, "die")
    loader = AvikalaLoader(documents[:2], on_error=on_error)  # pyright: ignore[reportArgumentType]

    if on_error == "raise":
        with pytest.raises(DocumentNotReadError) as raised:
            within(60, loader.load)
        assert raised.value.code == "engine_stopped"
        assert raised.value.not_read == (documents[1],)
        assert len(engines.started) == 1
    else:
        found = within(60, loader.load)
        assert [piece.metadata["error"] for piece in found] == ["engine_stopped"] * 2
        # The next document had an engine of its own.
        assert len(engines.started) == 2
    # What the engine wrote is kept.
    assert list(local.directory.glob("engine-*.log"))


@pytest.mark.usefixtures("engine_may_go")
@pytest.mark.parametrize("when", ["during a document", "between documents"])
def test_after_an_engine_stops_the_next_document_is_read_by_another(
    engines: Engines,
    documents: list[str],
    monkeypatch: pytest.MonkeyPatch,
    when: str,
) -> None:
    if when == "during a document":
        mode(monkeypatch, "die")
    found = AvikalaLoader(documents[:2], on_error="mark").lazy_load()
    first = within(60, lambda: next(found))
    if when == "during a document":
        assert first.metadata["error"] == "engine_stopped"
        monkeypatch.delenv("STANDIN_MODE")
    else:
        assert first.metadata["status"] == "succeeded"
        os.killpg(engines.started[0].process.pid, signal.SIGKILL)
        eventually(engines.started[0].stopped)

    rest = within(60, lambda: list(found))

    assert rest[-1].metadata["status"] == "succeeded"
    assert rest[-1].metadata["source"] == documents[1]
    assert len(engines.started) == 2


def test_a_document_that_takes_too_long_is_not_read(
    engines: Engines,
    documents: list[str],
    monkeypatch: pytest.MonkeyPatch,
    cancelled: list[bool],
) -> None:
    mode(monkeypatch, "slow")
    loader = AvikalaLoader(documents[:2], timeout=1, on_error="mark")

    found = within(60, loader.load)

    # Each parse was stopped, not only no longer waited for.
    assert cancelled == [True, True]

    assert [piece.metadata["error"] for piece in found] == ["timed_out"] * 2
    assert "1 seconds" in str(found[0].metadata["remarks"])
    # The engine is sound, and reads on.
    assert len(engines.started) == 1


def program(local: Local, documents: list[str], last: str) -> str:
    return f"""
import sys
from avikala.local import engine
from langchain_avikala import AvikalaLoader, _engine
from langchain_support import everywhere
from local_engine_support import load

local = load(sys.argv[1])
_engine.installed = lambda: (local, everywhere())
found = AvikalaLoader(sys.argv[2:]).lazy_load()
next(found)
{last}
"""


def run_program(
    local: Local, documents: list[str], last: str
) -> "subprocess.CompletedProcess[str]":
    """A program that reads the first piece of ``documents`` and then does
    ``last``."""
    paths = os.pathsep.join(
        str(path) for path in (TESTS, TESTS.parents[2] / "core" / "tests")
    )
    return subprocess.run(  # noqa: S603 - this interpreter, on this program
        [
            sys.executable,
            "-c",
            program(local, documents, last),
            dumped(local),
            *documents,
        ],
        env={**os.environ, "PYTHONPATH": paths},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.mark.parametrize(
    "last",
    [
        "print('done')",
        "del found",
        "raise SystemExit(0)",
        # A reference that the interpreter drops only as it shuts down.
        "sys.kept = found; del found",
    ],
)
def test_a_program_that_ends_with_a_half_read_iterator_leaves_no_engine(
    local: Local, documents: list[str], last: str
) -> None:
    done = run_program(local, documents, last)

    assert done.returncode == 0, done.stderr
    assert "Traceback" not in done.stderr
    # Ended by the program itself before it ended, and not only by the
    # supervisor, which would leave the engine's log: an engine that is left to
    # the interpreter's shutdown can keep the program from ending at all.
    assert not list(local.directory.glob("engine-*.log"))
    assert not list(local.directory.glob("run-*"))
    eventually(lambda: not processes(str(local.directory)))


_OUTLIVED = """
import threading, time
found = None
read, go_on = threading.Event(), threading.Event()

def work():
    global found
    if sys.argv[-1] == "during":
        found = AvikalaLoader(sys.argv[2:-1], on_error="mark").lazy_load()
        next(found)
        read.set()
    while threading.main_thread().is_alive():
        time.sleep(0.02)
    try:
        if found is None:
            AvikalaLoader(sys.argv[2:-1], on_error="mark").load()
        else:
            list(found)
    except LoaderSetupError as error:
        print(error)
    else:
        print("loaded")

threading.Thread(target=work).start()
if sys.argv[-1] == "during":
    read.wait(30)
"""


@pytest.mark.parametrize("when", ["before", "during"])
def test_a_load_in_a_thread_that_outlives_the_main_thread_says_why_it_cannot(
    local: Local, documents: list[str], when: str
) -> None:
    paths = os.pathsep.join(
        str(path) for path in (TESTS, TESTS.parents[2] / "core" / "tests")
    )
    setup = program(local, documents, "").split("found = AvikalaLoader")[0]
    setup = setup.replace(
        "import AvikalaLoader,", "import AvikalaLoader, LoaderSetupError,"
    )

    done = subprocess.run(  # noqa: S603 - this interpreter, on this program
        [sys.executable, "-c", setup + _OUTLIVED, dumped(local), *documents, when],
        env={**os.environ, "PYTHONPATH": paths},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert "after the program's main thread has ended" in done.stdout, done.stderr
    assert "Traceback" not in done.stderr
    eventually(lambda: not processes(str(local.directory)))


@pytest.mark.skipif(not hasattr(os, "fork"), reason="needs fork")
def test_a_forked_process_reads_with_an_engine_of_its_own(
    local: Local, documents: list[str]
) -> None:
    last = """
import os
child = os.fork()
if not child:
    ok = len(AvikalaLoader(sys.argv[2]).load()) == 2
    os._exit(0 if ok else 1)
assert os.waitpid(child, 0)[1] == 0
# The parent's engine is still there, and reads on.
assert len(list(found)) == 5
print('done')
"""
    done = run_program(local, documents, last)

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "done"
    eventually(lambda: not processes(str(local.directory)))


def test_a_reader_that_cannot_be_built_leaves_no_engine(
    engines: Engines, documents: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*arguments: object, **named: object) -> None:
        raise OSError("no room")

    monkeypatch.setattr(_engine, "Pipeline", fail)

    with pytest.raises(LoaderSetupError, match="could not be started: no room"):
        within(60, AvikalaLoader(documents, on_error="mark").load)

    assert len(engines.started) == 1
    assert engines.running_now() == 0


def test_an_engine_ends_though_the_pipeline_does_not_close(
    engines: Engines,
    documents: list[str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def fail(self: Pipeline) -> None:
        raise OSError("no")

    monkeypatch.setattr(Pipeline, "aclose", fail)

    found = within(60, AvikalaLoader(documents).load)

    assert len(found) == 6
    assert engines.running_now() == 0
    assert "could not be ended" in caplog.text


def test_a_start_that_is_given_up_after_the_files_are_checked_starts_no_engine(
    engines: Engines, documents: list[str]
) -> None:
    given_up = threading.Event()
    given_up.set()

    with pytest.raises(StartCancelledError):
        _engine.open_engine(given_up)

    assert not engines.started
