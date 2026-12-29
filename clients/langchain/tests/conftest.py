"""The loader with the stand-in for the local engine that the pipeline's own
tests have, and a stand-in for layout detection: no model is loaded."""

import sys
from collections.abc import Generator
from pathlib import Path

import pytest

from avikala.local import engine
from avikala.local.engine import Local
from langchain_avikala import _engine
from langchain_support import Engines, end_all, everywhere, within
from local_engine_support import FileServer, file_server, stand_in_installed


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
def engines(local: Local, monkeypatch: pytest.MonkeyPatch) -> Generator[Engines]:
    """The engines that are started, of which a test may leave none."""
    watched = Engines(local)
    monkeypatch.setattr(_engine, "installed", lambda: (local, everywhere()))
    monkeypatch.setattr(engine, "running", watched.running)
    for name in ("STANDIN_MODE", "STANDIN_PID", "STANDIN_ARGS", "STANDIN_FOLDER"):
        monkeypatch.delenv(name, raising=False)
    yield watched
    within(30, watched.assert_none_left)
