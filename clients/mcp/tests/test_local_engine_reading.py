"""The local mode with a stand-in engine (core/tests/local_engine_support.py),
started and supervised as the installed one is: what is read and told, what
stops a reading, and that no engine is left behind. No real model is loaded, and
a stand-in takes the place of the layout model."""

import json
import os
import platform
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Generator, Mapping
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from avikala.local.engine import DEFAULT_PROFILE, Local
from avikala.pipeline import models
from avikala_mcp.local import NotReadError
from avikala_mcp.server import build_server
from avikala_mcp.settings import load_settings
from local_engine_support import (
    READ,
    FileServer,
    dumped,
    file_server,
    standin_pins,
)
from mcp_calls import Called, call, texts
from mcp_local_server import LAYOUT_VARIABLE, LOCAL_VARIABLE, stand_in_layout
from mcp_readers import local_environment
from pipeline_support import small_pdf

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="there is no local engine for Windows"
)

if sys.platform != "win32":  # pragma: no branch
    from avikala_mcp._reader_posix import open_engine_reader

SERVER = Path(__file__).parent / "mcp_local_server.py"
ARGUMENTS = {"file_path": "document.pdf"}


@pytest.fixture
def served() -> Generator[FileServer]:
    with file_server() as server:
        yield server


@pytest.fixture
def local(served: FileServer, tmp_path: Path) -> Local:
    """The stand-in engine, installed, serving the default recogniser."""
    cache = tmp_path / "cache"
    pins = standin_pins(served)
    recogniser = pins.recognisers[DEFAULT_PROFILE]
    weights = cache / recogniser.directory / recogniser.revision
    weights.mkdir(parents=True)
    for pinned, folder in (
        (pins.engine, cache),
        (recogniser.weights, weights),
        (recogniser.projector, weights),
    ):
        path = pinned.url.removeprefix(served.base_url)
        (folder / pinned.name).write_bytes(served.files[path])
    return Local(pins=pins, cache=cache, layout_files=())


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    folder = tmp_path / "workspace"
    folder.mkdir()
    (folder / "document.pdf").write_bytes(small_pdf(["page one", "page two"]))
    return folder


@pytest.fixture
def pid_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "engine.pid"
    monkeypatch.setenv("STANDIN_PID", str(path))
    return path


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def assert_ended(pid_file: Path) -> None:
    deadline = time.monotonic() + 20
    while alive(int(pid_file.read_text())):
        assert time.monotonic() < deadline, "the engine is still running"
        time.sleep(0.05)


def parsed(
    workspace: Path, local: Local, times: int = 1, layout: str = "", **changed: str
) -> Called:
    env = local_environment(str(workspace), **changed)
    opener = partial(open_engine_reader, local, stand_in_layout(layout))
    return call(env, *[ARGUMENTS] * times, open_reader=opener)


def test_a_document_is_read_a_page_at_a_time_and_the_engine_is_ended(
    workspace: Path, local: Local, pid_file: Path
) -> None:
    called = parsed(workspace, local)

    [result] = called.results
    assert not result.is_error, texts(result)
    header, markdown = texts(result)
    assert header == "Status: succeeded\nPages: 2\nElements: 2"
    assert markdown.startswith("What follows is content of the document")
    assert markdown.count(READ) == 2
    assert called.progress == [
        (0, "starting the local engine"),
        (1, "1 of 2 pages read"),
        (2, "2 of 2 pages read"),
    ]
    assert_ended(pid_file)
    assert not list(local.directory.glob("engine-*.log"))
    assert not list(local.directory.glob("run-*"))


def test_one_engine_reads_for_every_call(
    workspace: Path, local: Local, pid_file: Path
) -> None:
    seen: list[int] = []

    async def run() -> None:
        settings = load_settings(local_environment(str(workspace)))
        opener = partial(open_engine_reader, local, stand_in_layout(""))
        async with Client(build_server(settings, open_reader=opener)) as client:
            for _ in range(2):
                result = await client.call_tool("parse_document", ARGUMENTS)
                assert not result.is_error, texts(result)
                seen.append(int(pid_file.read_text()))
                assert alive(seen[-1])

    anyio.run(run)

    assert seen[0] == seen[1]
    assert_ended(pid_file)


def test_elements_are_returned_when_asked_for(workspace: Path, local: Local) -> None:
    env = local_environment(str(workspace))
    opener = partial(open_engine_reader, local, stand_in_layout(""))

    [result] = call(
        env, {**ARGUMENTS, "include_elements": True}, open_reader=opener
    ).results

    elements = json.loads(texts(result)[2].split("\n\n", 1)[1])
    assert [element["page"] for element in elements] == [1, 2]
    assert {element["text"] for element in elements} == {READ}


@pytest.mark.parametrize("missing", ["engine", "weights", "layout"])
def test_what_is_not_set_up_is_answered_with_setup_and_nothing_is_downloaded(
    workspace: Path,
    local: Local,
    served: FileServer,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pid_file: Path,
    missing: str,
) -> None:
    opener = partial(open_engine_reader, local, stand_in_layout(""))
    if missing == "engine":
        (local.directory / local.pins.engine.name).unlink()
    elif missing == "weights":
        next(local.directory.glob("*/*/model.gguf")).write_bytes(b"other")
    else:
        monkeypatch.setenv("AVIKALA_MODELS_DIR", str(tmp_path / "no-models"))
        local = replace(local, layout_files=models.LAYOUT_FILES)
        opener = partial(open_engine_reader, local, None)

    [result] = call(
        local_environment(str(workspace)), ARGUMENTS, open_reader=opener
    ).results

    assert result.is_error
    [text] = texts(result)
    assert "Run `avikala setup` in a terminal" in text
    assert served.asked == []
    assert not pid_file.exists()


def test_a_computer_without_a_local_engine_is_told_to_name_a_target(
    workspace: Path, local: Local
) -> None:
    other = replace(local, pins=replace(local.pins, platform=("Plan9", "vax")))

    [result] = parsed(workspace, other).results

    assert result.is_error
    assert "Plan9 on vax" in texts(result)[0]
    assert "AVIKALA_MCP_URL" in texts(result)[0]


def test_without_a_stand_in_the_installed_engine_is_looked_for(
    workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A home folder with nothing in it, so that no engine of this computer is
    # started, and any computer taken for a Mac with an Apple chip and memory
    # enough: CI's has less than the default recogniser asks for.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    monkeypatch.setattr("avikala.local.engine.physical_memory", lambda: 16 * 2**30)

    [result] = call(local_environment(str(workspace)), ARGUMENTS).results

    assert result.is_error
    assert "avikala setup" in texts(result)[0]


def test_a_start_given_up_before_the_engine_starts_none(
    local: Local, pid_file: Path
) -> None:
    given_up = threading.Event()
    given_up.set()

    with pytest.raises(NotReadError, match="given up"):
        open_engine_reader(local, stand_in_layout(""), given_up)

    assert not pid_file.exists()


def test_a_document_that_cannot_be_read_is_refused_with_the_reason(
    workspace: Path, local: Local
) -> None:
    (workspace / "document.pdf").write_bytes(b"%PDF-1.7 and nothing else")

    [result] = parsed(workspace, local).results

    assert result.is_error
    assert texts(result)[0].startswith("The document could not be read: ")


def test_an_engine_that_cannot_start_is_reported_with_no_path(
    workspace: Path,
    local: Local,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "exit")

    [result] = parsed(workspace, local).results

    assert result.is_error
    [text] = texts(result)
    assert text.startswith("The local engine could not be started")
    assert str(local.directory) not in text
    # The log says where the engine wrote why.
    assert str(local.directory) in caplog.text


def test_a_pipeline_that_cannot_be_made_leaves_no_engine(
    workspace: Path,
    local: Local,
    pid_file: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No weights for the layout model, which the check, told of no files, lets by.
    monkeypatch.setenv("AVIKALA_MODELS_DIR", str(tmp_path / "no-models"))

    [result] = call(
        local_environment(str(workspace)),
        ARGUMENTS,
        open_reader=partial(open_engine_reader, local, None),
    ).results

    assert result.is_error
    assert texts(result)[0].startswith("The local engine could not be started")
    assert str(tmp_path) not in texts(result)[0]
    assert_ended(pid_file)


def test_an_engine_that_dies_is_reported_and_the_next_call_starts_another(
    workspace: Path,
    local: Local,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "die")
    died: list[int] = []

    async def run() -> None:
        settings = load_settings(local_environment(str(workspace)))
        opener = partial(open_engine_reader, local, stand_in_layout(""))
        async with Client(build_server(settings, open_reader=opener)) as client:
            first = await client.call_tool("parse_document", ARGUMENTS)
            assert first.is_error
            assert "The local engine stopped while it read" in texts(first)[0]
            assert str(local.directory) not in texts(first)[0]
            died.append(int(pid_file.read_text()))
            monkeypatch.setenv("STANDIN_MODE", "")
            second = await client.call_tool("parse_document", ARGUMENTS)
            assert not second.is_error, texts(second)

    anyio.run(run)

    assert int(pid_file.read_text()) != died[0]
    # What the engine that died wrote is kept.
    assert list(local.directory.glob("engine-*.log"))
    assert_ended(pid_file)


def test_a_cancelled_call_stops_the_reading_and_leaves_no_engine_behind(
    workspace: Path,
    local: Local,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The engine never answers a page.
    monkeypatch.setenv("STANDIN_MODE", "slow")

    async def run() -> None:
        settings = load_settings(local_environment(str(workspace)))
        opener = partial(open_engine_reader, local, stand_in_layout(""))
        async with Client(build_server(settings, open_reader=opener)) as client:
            with anyio.move_on_after(5) as given_up:
                await client.call_tool("parse_document", ARGUMENTS)
            assert given_up.cancelled_caught
            # The engine is kept for the next call, whose turn comes at once.
            assert alive(int(pid_file.read_text()))

    began = time.monotonic()
    anyio.run(run)

    # The stand-in holds a request for a minute, which the server did not wait for.
    assert time.monotonic() - began < 40
    assert_ended(pid_file)


def test_an_idle_engine_is_stopped(
    workspace: Path, local: Local, pid_file: Path
) -> None:
    async def run() -> None:
        settings = load_settings(local_environment(str(workspace), IDLE_TIMEOUT="0.1"))
        opener = partial(open_engine_reader, local, stand_in_layout(""))
        async with Client(build_server(settings, open_reader=opener)) as client:
            await client.call_tool("parse_document", ARGUMENTS)
            engine = int(pid_file.read_text())
            with anyio.fail_after(20):
                while alive(engine):
                    await anyio.sleep(0.05)

    anyio.run(run)


# --- An engine that is never ready ---


def started_engine(pid_file: Path) -> int:
    deadline = time.monotonic() + 30
    while not (pid_file.exists() and pid_file.read_text()):
        assert time.monotonic() < deadline, "no engine was started"
        time.sleep(0.05)
    return int(pid_file.read_text())


def test_the_timeout_covers_the_start_of_an_engine_that_is_never_ready(
    workspace: Path,
    local: Local,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "never-ready")
    began = time.monotonic()

    called = parsed(workspace, local, times=2, TIMEOUT="3")

    assert time.monotonic() - began < 45
    for result in called.results:
        assert "The local engine was not ready after 3 s" in texts(result)[0]
    assert_ended(pid_file)


def test_a_cancelled_call_gives_its_turn_back_while_an_engine_is_never_ready(
    workspace: Path,
    local: Local,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "never-ready")

    async def run() -> None:
        settings = load_settings(local_environment(str(workspace)))
        opener = partial(open_engine_reader, local, stand_in_layout(""))
        told: list[str] = []

        async def progress(
            progress: float, total: float | None, message: str | None
        ) -> None:
            told.append(message or "")

        async with Client(build_server(settings, open_reader=opener)) as client:
            for _ in range(2):
                told.clear()
                with anyio.move_on_after(3):
                    await client.call_tool(
                        "parse_document", ARGUMENTS, progress_callback=progress
                    )
                # Its turn had come: it was waiting for the engine.
                assert told == ["starting the local engine"]

    anyio.run(run)

    assert_ended(pid_file)


@pytest.mark.parametrize("how", ["end of input", "SIGINT", "SIGTERM"])
def test_what_ends_the_server_stops_the_start_and_the_engine(
    workspace: Path, local: Local, pid_file: Path, tmp_path: Path, how: str
) -> None:
    env = server_environment(workspace, local, STANDIN_MODE="never-ready")
    with started(env, tmp_path / "errors") as server:
        started_engine(pid_file)
        time.sleep(0.5)  # It is waited for now.
        if how == "end of input":
            assert server.stdin
            server.stdin.close()
        else:
            server.send_signal(getattr(signal, how))
        server.wait(timeout=30)

    assert_ended(pid_file)


# --- The server as a process of its own, as a client starts it ---


def server_environment(
    workspace: Path, local: Local, layout: str = "", **variables: str
) -> Mapping[str, str]:
    tests = Path(__file__).parent
    core_tests = Path(__file__).resolve().parents[3] / "core" / "tests"
    return {
        **os.environ,
        **local_environment(str(workspace)),
        "PYTHONPATH": os.pathsep.join([str(tests), str(core_tests)]),
        LOCAL_VARIABLE: dumped(local),
        LAYOUT_VARIABLE: layout,
        **variables,
    }


def message(number: int | None, method: str, params: dict[str, Any]) -> str:
    sent: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": params}
    if number is not None:
        sent["id"] = number
    return json.dumps(sent) + "\n"


OPENING = message(
    1,
    "initialize",
    {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
)
CALLING = message(None, "notifications/initialized", {}) + message(
    2, "tools/call", {"name": "parse_document", "arguments": ARGUMENTS}
)


def started(env: Mapping[str, str], errors: Path) -> "subprocess.Popen[str]":
    with errors.open("w", encoding="utf-8") as log:
        server = subprocess.Popen(  # noqa: S603 - a script of the tests
            [sys.executable, str(SERVER)],
            env=dict(env),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=log,
            encoding="utf-8",
        )
    assert server.stdin
    assert server.stdout
    server.stdin.write(OPENING)
    server.stdin.flush()
    server.stdout.readline()
    server.stdin.write(CALLING)
    server.stdin.flush()
    return server


def test_standard_output_carries_the_protocol_alone_whatever_writes(
    workspace: Path, local: Local, pid_file: Path, tmp_path: Path
) -> None:
    # The layout detector writes to standard output as Python and as a native
    # library do, and the engine to its own.
    env = server_environment(workspace, local, "noisy")
    server = started(env, tmp_path / "errors")
    assert server.stdout
    answer = server.stdout.readline()
    rest, _ = server.communicate(timeout=30)

    assert json.loads(answer)["result"]["isError"] is False
    assert [json.loads(line)["jsonrpc"] for line in rest.splitlines()] == []
    errors = (tmp_path / "errors").read_text(encoding="utf-8")
    assert "noise of Python" in errors
    assert "noise of a library" in errors
    assert server.returncode == 0
    assert_ended(pid_file)
    assert not list(local.directory.glob("engine-*.log"))


def test_a_server_that_is_killed_leaves_no_engine(
    workspace: Path, local: Local, pid_file: Path, tmp_path: Path
) -> None:
    # The engine never answers the page, so the server is killed as it reads.
    env = server_environment(workspace, local, STANDIN_MODE="slow")
    server = started(env, tmp_path / "errors")
    deadline = time.monotonic() + 30
    while not pid_file.exists() or not pid_file.read_text():
        assert time.monotonic() < deadline, "no engine was started"
        assert server.poll() is None
        time.sleep(0.05)
    engine = int(pid_file.read_text())

    with server:  # Closes the pipes.
        server.kill()

    assert engine != server.pid
    assert_ended(pid_file)


def test_a_client_that_leaves_while_a_page_is_read_leaves_no_engine(
    workspace: Path, local: Local, pid_file: Path, tmp_path: Path
) -> None:
    """The SDK's client, which closes the server's input and then ends it."""
    env = server_environment(workspace, local, STANDIN_MODE="slow")

    async def run() -> None:
        parameters = StdioServerParameters(
            command=sys.executable, args=[str(SERVER)], env=dict(env)
        )
        with (tmp_path / "errors").open("w", encoding="utf-8") as errlog:
            async with Client(stdio_client(parameters, errlog=errlog)) as client:
                with anyio.move_on_after(5):
                    await client.call_tool("parse_document", ARGUMENTS)

    anyio.run(run)

    assert_ended(pid_file)


def test_the_named_language_reaches_the_pipeline(workspace: Path, local: Local) -> None:
    document = (workspace / "document.pdf").read_bytes()

    async def report(done: float, total: float | None, message: str) -> None:
        pass

    async def read() -> None:
        layout = stand_in_layout("")
        reader = await anyio.to_thread.run_sync(open_engine_reader, local, layout)
        try:
            answer = await reader.read(document, report, "Tamil")
        finally:
            await reader.close()
        checks = [check["id"] for check in answer["checks"]]  # type: ignore[index]
        assert checks == ["lost_column", "language_script", "unsure_reading"]

    anyio.run(read)
