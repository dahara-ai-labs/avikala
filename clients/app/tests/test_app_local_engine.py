"""The local engine that ``avikala setup`` installed, which the app starts for a
document where no engine listens (C314). The engine is core's stand-in for its
files, and the layout model is the real one."""

import contextlib
import json
import os
import threading
import time
from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from avikala.local import engine as local_engine
from avikala.local.engine import Local
from avikala.local.pins import PINS
from avikala_app.engine import EngineAddress
from document_support import text_pages
from engine_support import local_engine_set_up, standin_engine
from library_support import answered, document, page, post, read, taken, until
from standin_engine import MODEL
from webapp_support import Running, nothing_listens, running

pytestmark = pytest.mark.usefixtures("layout_weights")

# No recogniser has files here: there is no local engine to set up.
NO_PINS = replace(PINS, recognisers={})


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Local]:
    """The local engine as ``avikala setup`` leaves it, made of stand-in files."""
    cache = tmp_path / "engine"
    cache.mkdir()
    monkeypatch.setenv("STANDIN_PID", str(tmp_path / "engine.pid"))
    with local_engine_set_up(cache) as local:
        yield local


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
    assert "engine_at" not in found["read_by"]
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
        running(EngineAddress(engine.url, named=named), local=installed) as app,
    ):
        found = read(app, taken(app, text_pages(1)))
        sent = len(engine.completions())

    assert found["state"] == "finished"
    assert sent > 0
    assert _started(tmp_path) is None
    assert found["read_by"]["engine_at"] == engine.url.removeprefix("http://")


@pytest.mark.parametrize(
    "other",
    [("--served", "another/model"), ("--lists-no-model",)],
    ids=["another model", "no model"],
)
def test_what_else_listens_is_sent_nothing_and_the_app_starts_its_own(
    other: tuple[str, ...], installed: Local, tmp_path: Path
) -> None:
    with (
        standin_engine(*other) as engine,
        running(EngineAddress(engine.url), local=installed) as app,
    ):
        before = _engine_state(app)
        found = read(app, taken(app, text_pages(1)))
        sent = engine.completions()

    assert before["state"] == "none"
    assert before["starts_itself"] is True
    assert found["state"] == "finished", found
    assert sent == []
    assert _started(tmp_path) is not None
    assert "engine_at" not in found["read_by"]


@pytest.mark.parametrize("set_up", [True, False], ids=["to set up", "none to set up"])
def test_with_none_installed_it_says_that_something_else_listens(
    set_up: bool, installed: Local, tmp_path: Path
) -> None:
    [_, (_, weights), _] = installed.installed(local_engine.DEFAULT_PROFILE)
    weights.unlink()
    local = installed if set_up else replace(installed, pins=NO_PINS)

    # Where there is no recogniser to set up, none names its model either.
    flags = {"--model": MODEL}
    with (
        standin_engine("--served", "another/model") as engine,
        running(EngineAddress(engine.url), local=local, flags=flags) as app,
    ):
        state = _engine_state(app)
        found = read(app, taken(app, text_pages(1)))
        sent = engine.completions()

    host = engine.url.removeprefix("http://")
    assert state["state"] == "other"
    assert sent == []
    assert found["error"]["code"] == "no_engine"
    said = found["error"]["message"]
    assert f"Something else listens at {host}" in said
    assert "another/model" in said
    assert "nothing was sent to it" in said
    assert ("command" in found["error"]) is set_up


def test_files_that_are_not_what_setup_leaves_are_said_so(
    installed: Local, tmp_path: Path
) -> None:
    [_, (pinned, weights), _] = installed.installed(local_engine.DEFAULT_PROFILE)
    weights.write_bytes(b"x" * pinned.size)

    with running(EngineAddress(nothing_listens()), local=installed) as app:
        found = read(app, taken(app, text_pages(1)))

    assert found["error"]["code"] == "engine_not_started"
    assert "does not have the size and SHA-256" in found["error"]["message"]
    assert found["error"]["command"].startswith("uv run avikala setup")
    assert _started(tmp_path) is None


def test_an_engine_that_does_not_start_fails_the_reading_alone(
    installed: Local, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "exit")

    with running(EngineAddress(nothing_listens()), local=installed) as app:
        id_ = taken(app, text_pages(1))
        failed = read(app, id_)
        monkeypatch.delenv("STANDIN_MODE")
        post(app, f"/api/documents/{id_}/read")
        again = read(app, id_)

    assert failed["error"]["code"] == "engine_not_started"
    assert "local engine stopped while it started" in failed["error"]["message"]
    assert "Read the document again" in failed["error"]["message"]
    assert again["state"] == "finished", again


def test_an_engine_that_dies_is_started_again_for_the_next_reading(
    installed: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "die")

    with running(EngineAddress(nothing_listens()), local=installed) as app:
        id_ = taken(app, text_pages(1))
        failed = read(app, id_)
        first = _started(tmp_path)
        monkeypatch.delenv("STANDIN_MODE")
        post(app, f"/api/documents/{id_}/read")
        again = read(app, id_)
        second = _started(tmp_path)

    assert failed["error"]["code"] == "engine_stopped", failed
    assert "Read the document again" in failed["error"]["message"]
    # What it wrote is kept, and the message says where, as a failed start does.
    logs = list((tmp_path / "engine").rglob("engine-*.log"))
    assert [log for log in logs if str(log) in failed["error"]["message"]]
    assert "command" not in failed["error"]
    assert again["state"] == "finished", again
    assert second != first


def test_a_reading_stopped_while_the_engine_starts_leaves_it_for_the_next(
    installed: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "slow-bind")

    with running(EngineAddress(nothing_listens()), local=installed) as app:
        id_ = taken(app, text_pages(1))
        until(app, id_, lambda found: found["state"] == "reading")
        stops = time.monotonic() + 30
        while _engine_state(app)["state"] != "starting":
            assert time.monotonic() < stops
            time.sleep(0.02)
        while (process := _started(tmp_path)) is None:
            assert time.monotonic() < stops
            time.sleep(0.02)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        stopped = document(app, id_)["state"]
        post(app, f"/api/documents/{id_}/read")
        ended = read(app, id_)

    assert stopped == "stopped"
    assert ended["state"] == "finished", ended
    assert process == _started(tmp_path)


def test_the_document_says_that_the_engine_is_starting(
    installed: Local, monkeypatch: pytest.MonkeyPatch
) -> None:
    go = threading.Event()
    run = local_engine.running

    @contextlib.contextmanager
    def held(*args: Any, **kwargs: Any) -> Generator[Any]:
        go.wait(60)
        with run(*args, **kwargs) as engine:
            yield engine

    monkeypatch.setattr(local_engine, "running", held)
    with running(EngineAddress(nothing_listens()), local=installed) as app:
        id_ = taken(app, text_pages(1))
        starting = until(app, id_, lambda found: "engine_starting" in found)
        go.set()
        ended = read(app, id_)
        post(app, f"/api/documents/{id_}/read")
        again = document(app, id_)
        read(app, id_)

    assert starting["state"] == "reading"
    assert starting["engine_starting"] is True
    assert ended["state"] == "finished"
    assert "engine_starting" not in ended
    assert ended["revision"] > starting["revision"]
    # It runs: the next reading has nothing to say of it.
    assert "engine_starting" not in again
