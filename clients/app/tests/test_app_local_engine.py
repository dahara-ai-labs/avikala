"""The local engine that ``slm-ocr setup`` installed, which the app starts for a
document where no engine listens (C314). The engine is core's stand-in for its
files, and the layout model is the real one."""

import json
import os
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from document_support import text_pages
from engine_support import standin_engine
from library_support import answered, document, page, post, read, taken, until
from local_engine_support import file_server, stand_in_installed
from slm_ocr.local.engine import Local
from slm_ocr_app.engine import EngineAddress
from webapp_support import Running, nothing_listens, running

pytestmark = pytest.mark.usefixtures("layout_weights")

# The stand-in's files are those of this profile, whichever is the default.
_PROFILE = {"--profile": "glm-ocr"}


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Local]:
    """The local engine as ``slm-ocr setup`` leaves it, made of stand-in files."""
    cache = tmp_path / "engine"
    cache.mkdir()
    monkeypatch.setenv("STANDIN_PID", str(tmp_path / "engine.pid"))
    with file_server() as served:
        yield Local(pins=stand_in_installed(served, cache), cache=cache)


def _engine_state(app: Running) -> dict[str, Any]:
    return answered(app.call("/api/state"))["engine"]


def _started(tmp_path: Path) -> int | None:
    """The process of the stand-in engine that was started last."""
    written = tmp_path / "engine.pid"
    return int(written.read_text()) if written.is_file() else None


def _gone(process: int) -> bool:
    stops = time.monotonic() + 30
    while time.monotonic() < stops:
        try:
            os.kill(process, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_the_app_starts_the_engine_that_was_set_up_and_ends_it_with_itself(
    installed: Local, tmp_path: Path
) -> None:
    with running(
        EngineAddress(nothing_listens()),
        folder=tmp_path / "kept",
        flags=_PROFILE,
        local=installed,
    ) as app:
        before = _engine_state(app)
        not_yet = _started(tmp_path)
        first = taken(app, text_pages(1))
        found = read(app, first)
        process = _started(tmp_path)
        during = _engine_state(app)
        read(app, taken(app, text_pages(2)))
        same = _started(tmp_path)
        elements = page(app, first, 1)["elements"]

    assert before["state"] == "none"
    assert before["starts_itself"] is True
    assert "command" not in before
    assert not_yet is None
    assert found["state"] == "finished", found
    assert "what the stand-in engine read" in json.dumps(elements)
    assert during["state"] == "ready"
    assert "starts_itself" not in during
    assert process is not None
    assert same == process  # One serves every document.
    assert _gone(process)


@pytest.mark.parametrize("named", [False, True], ids=["listening", "named"])
def test_an_engine_that_is_there_is_read_with_instead(
    named: bool, installed: Local, tmp_path: Path
) -> None:
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url, named=named), flags=_PROFILE, local=installed
        ) as app,
    ):
        found = read(app, taken(app, text_pages(1)))
        sent = len(engine.completions())

    assert found["state"] == "finished"
    assert sent > 0
    assert _started(tmp_path) is None


def test_files_that_are_not_what_setup_leaves_are_said_so(
    installed: Local, tmp_path: Path
) -> None:
    [_, (pinned, weights), _] = installed.installed("glm-ocr")
    weights.write_bytes(b"x" * pinned.size)

    with running(
        EngineAddress(nothing_listens()), flags=_PROFILE, local=installed
    ) as app:
        found = read(app, taken(app, text_pages(1)))

    assert found["error"]["code"] == "no_engine"
    assert "does not have the size and SHA-256" in found["error"]["message"]
    assert found["error"]["command"].startswith("uv run slm-ocr setup")
    assert _started(tmp_path) is None


def test_an_engine_that_does_not_start_fails_the_reading_alone(
    installed: Local, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "exit")

    with running(
        EngineAddress(nothing_listens()), flags=_PROFILE, local=installed
    ) as app:
        id_ = taken(app, text_pages(1))
        failed = read(app, id_)
        monkeypatch.delenv("STANDIN_MODE")
        post(app, f"/api/documents/{id_}/read")
        again = read(app, id_)

    assert failed["error"]["code"] == "engine_not_answering"
    assert "local engine could not be started" in failed["error"]["message"]
    assert again["state"] == "finished", again


def test_an_engine_that_dies_is_started_again_for_the_next_reading(
    installed: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "die")

    with running(
        EngineAddress(nothing_listens()), flags=_PROFILE, local=installed
    ) as app:
        id_ = taken(app, text_pages(1))
        failed = read(app, id_)
        first = _started(tmp_path)
        monkeypatch.delenv("STANDIN_MODE")
        post(app, f"/api/documents/{id_}/read")
        again = read(app, id_)
        second = _started(tmp_path)

    assert failed["error"]["code"] == "engine_stopped", failed
    assert "Read the document again" in failed["error"]["message"]
    assert "command" not in failed["error"]
    assert again["state"] == "finished", again
    assert second != first


def test_a_reading_stopped_while_the_engine_starts_leaves_it_for_the_next(
    installed: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "slow-bind")

    with running(
        EngineAddress(nothing_listens()), flags=_PROFILE, local=installed
    ) as app:
        id_ = taken(app, text_pages(1))
        until(app, id_, lambda found: found["state"] == "reading")
        stops = time.monotonic() + 30
        while _engine_state(app)["state"] != "starting":
            assert time.monotonic() < stops
            time.sleep(0.02)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        stopped = document(app, id_)["state"]
        process = _started(tmp_path)
        post(app, f"/api/documents/{id_}/read")
        ended = read(app, id_)

    assert stopped == "stopped"
    assert ended["state"] == "finished", ended
    assert process is None or process == _started(tmp_path)
