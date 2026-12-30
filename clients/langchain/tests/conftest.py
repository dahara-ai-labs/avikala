"""The loader with the stand-in for the local engine that the pipeline's own
tests have, and a stand-in for layout detection: no model is loaded."""

import sys
from collections.abc import Generator
from pathlib import Path

import pytest

from avikala.local import engine
from avikala.local.engine import Local
from langchain_avikala import _engine, _host
from langchain_support import Engines, end_all, everywhere, within
from local_engine_support import FileServer, file_server, stand_in_installed


@pytest.fixture(scope="module", autouse=True)
def no_thread_is_left() -> Generator[None]:
    """End the thread that the loader keeps between loads. With coverage it has a
    tracer, and from Python 3.12 on one thread with a tracer, though it waits,
    slows every thread of the process, a later test that takes a time among them."""
    yield
    kept = _host._host  # pyright: ignore[reportPrivateUsage]
    if kept is None:
        return
    kept.wait(kept.loop.shutdown_default_executor())
    kept.loop.call_soon_threadsafe(kept.loop.stop)
    kept.thread.join(30)
    assert not kept.thread.is_alive()
    kept.loop.close()
    _host._host = None  # pyright: ignore[reportPrivateUsage]


@pytest.fixture
def served() -> Generator[FileServer]:
    with file_server() as server:
        yield server


@pytest.fixture
def local(served: FileServer, tmp_path: Path) -> Generator[Local]:
    cache = tmp_path / "cache"
    yield Local(pins=stand_in_installed(served, cache), cache=cache)
    # However the test went, nothing that it started is left running: every
    # process of it, a program of its own among them, names this folder.
    if sys.platform != "win32":  # There is no local engine, and no `ps`.
        end_all(str(cache))


@pytest.fixture
def stand_ins(local: Local, monkeypatch: pytest.MonkeyPatch) -> Generator[Engines]:
    """The stand-ins in place of this computer's engine and layout model, and the
    engines that are started, of which a test may leave none. A test that starts
    none can ask for these on Windows too."""
    watched = Engines(local)
    monkeypatch.setattr(_engine, "installed", lambda: (local, everywhere()))
    monkeypatch.setattr(engine, "running", watched.running)
    for name in ("STANDIN_MODE", "STANDIN_PID", "STANDIN_ARGS", "STANDIN_FOLDER"):
        monkeypatch.delenv(name, raising=False)
    yield watched
    within(30, watched.assert_none_left)


@pytest.fixture
def engines(stand_ins: Engines) -> Engines:
    """``stand_ins``, for a test that starts the stand-in engine or has the loader
    take this computer for one that could."""
    if sys.platform == "win32":
        # The pipeline asks such a computer for its memory as POSIX tells it.
        pytest.skip("there is no local engine for Windows, nor a stand-in for it")
    return stand_ins
