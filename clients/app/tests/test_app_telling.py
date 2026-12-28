"""A process that reads a document tells what it does as it goes. The server
holds it to a silence limit, a limit for each step and a size, and ends it
whatever it does (C305)."""

import asyncio
import json
import os
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("termios", reason="processes are started and ended by POSIX means")

from slm_ocr_app.processes import DocumentProcessError, TellingProcess

_STANDIN = [sys.executable, str(Path(__file__).with_name("standin_events.py"))]

# Long enough for the stand-in to start on a busy machine.
_SILENCE = 10.0


def _listening[T](
    steps: list[dict[str, Any]],
    heard: Callable[[TellingProcess], Awaitable[T]],
    *,
    silence: float = _SILENCE,
    max_frame: int = 1024**2,
    max_total: int = 4 * 1024**2,
) -> T:
    async def run() -> T:
        async with TellingProcess(
            _STANDIN, silence=silence, max_frame=max_frame, max_total=max_total
        ) as process:
            await process.start(json.dumps({"do": steps}).encode())
            return await heard(process)

    return asyncio.run(run())


async def _all(process: TellingProcess, within: float = 30.0) -> list[bytes]:
    said: list[bytes] = []
    while (frame := await process.next(within)) is not None:
        said.append(frame)
    return said


def _reason(steps: list[dict[str, Any]], within: float = 30.0, **kept: Any) -> str:
    async def heard(process: TellingProcess) -> None:
        await _all(process, within)

    with pytest.raises(DocumentProcessError) as raised:
        _listening(steps, heard, **kept)
    return raised.value.reason


def test_what_it_tells_comes_in_order_and_ends_with_the_process() -> None:
    steps = [{"say": "one"}, {"say_bytes": 500_000}, {"say": "three"}]

    said = _listening(steps, _all)

    assert said == [b"one", bytes(500_000), b"three"]


def test_it_tells_each_thing_before_the_next_is_done(tmp_path: Path) -> None:
    gate = tmp_path / "go"

    async def heard(process: TellingProcess) -> list[bytes]:
        first = await process.next(30)
        gate.touch()
        return [first or b"", *await _all(process)]

    said = _listening([{"say": "first"}, {"gate": str(gate)}, {"say": "second"}], heard)

    assert said == [b"first", b"second"]


@pytest.mark.parametrize(
    ("steps", "reason"),
    [
        ([{"crash": True}], "crashed"),
        ([{"exit": 3}], "crashed"),
        ([{"raise": "canary"}], "crashed"),
        ([{"claim": 2 * 1024**2}], "flooded"),
        ([{"say_bytes": 1024**2 + 1}], "flooded"),
        ([{"flood": True}], "flooded"),
    ],
    ids=["crash", "exit", "error", "a frame too long", "too long", "too much"],
)
def test_a_process_that_goes_wrong_ends_the_telling(
    steps: list[dict[str, Any]], reason: str
) -> None:
    assert _reason(steps) == reason


def test_a_process_that_is_alive_and_tells_nothing_new_is_ended() -> None:
    started = time.monotonic()

    assert _reason([{"say": "one"}, {"hang": True}], within=0.5) == "timed_out"
    assert time.monotonic() - started < 30


def test_a_process_that_is_frozen_is_ended_long_before_its_step_is_over() -> None:
    started = time.monotonic()

    assert _reason([{"freeze": True}], within=600, silence=2) == "timed_out"
    assert time.monotonic() - started < 60


def test_a_process_that_is_slow_and_says_so_is_left_to_it() -> None:
    steps = [{"sleep": 1.5}, {"say": "done"}]

    assert _listening(steps, _all, silence=1) == [b"done"]


def test_closing_ends_the_process_at_once(tmp_path: Path) -> None:
    report = tmp_path / "report.json"

    async def heard(process: TellingProcess) -> int:
        await process.next(30)
        await process.close()
        return json.loads(report.read_text())["pid"]

    pid = _listening([{"report": str(report)}, {"say": "here"}, {"hang": True}], heard)

    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_cancelling_the_wait_ends_the_process(tmp_path: Path) -> None:
    report = tmp_path / "report.json"

    async def heard(process: TellingProcess) -> int:
        await process.next(30)
        waiting = asyncio.ensure_future(process.next(30))
        await asyncio.sleep(0.1)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        pid = json.loads(report.read_text())["pid"]
        until = time.monotonic() + 5
        while True:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return pid
            assert time.monotonic() < until, "the process is still there"
            await asyncio.sleep(0.01)

    _listening([{"report": str(report)}, {"say": "here"}, {"hang": True}], heard)


def test_the_request_is_in_no_command_line_and_no_secret_in_its_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SLM_OCR_ENGINE_HEADERS", "Modal-Secret: canary-in-env")
    report = tmp_path / "report.json"
    steps = [{"report": str(report)}, {"say": "canary-in-request"}]

    _listening(steps, _all)

    told = report.read_text()
    assert "canary" not in told
    assert json.loads(told)["environment"]["ORT_DISABLE_TELEMETRY"] == "1"


def test_what_a_library_prints_is_not_taken_for_what_is_told() -> None:
    steps = [{"print": "noise of a native library\n"}, {"say": "told"}]

    assert _listening(steps, _all) == [b"told"]


def test_a_program_that_is_not_there_is_said() -> None:
    async def run() -> None:
        async with TellingProcess(["/no/such/program"], silence=1) as process:
            await process.start(b"{}")

    with pytest.raises(DocumentProcessError) as raised:
        asyncio.run(run())
    assert raised.value.reason == "not_started"
