"""A document is opened only in a process of its own, with caps and a time limit,
which is replaced when it fails, so that a document can fail but cannot stop the
app (C305)."""

import asyncio
import io
import json
import math
import os
import signal
import struct
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

pytest.importorskip(
    "termios", reason="document processes are started and ended by POSIX means"
)

from avikala_app import files, findings, pictures, processes, reading
from avikala_app.processes import DocumentProcess, DocumentProcessError, serve

_STANDIN = [sys.executable, str(Path(__file__).with_name("standin_process.py"))]
_RAW = [sys.executable, str(Path(__file__).with_name("standin_raw.py"))]

# Long enough for the stand-in to start on a busy machine.
_LIMIT = 5.0


def _using[T](
    test: Callable[[DocumentProcess], Awaitable[T]],
    *,
    time_limit: float = _LIMIT,
    max_answer: int = 4 * 1024**2,
    command: list[str] = _STANDIN,
) -> T:
    async def run() -> T:
        async with DocumentProcess(
            command, time_limit=time_limit, max_answer=max_answer
        ) as process:
            return await test(process)

    return asyncio.run(run())


async def _pid(process: DocumentProcess) -> int:
    return (await process.ask({"do": "echo"}, document="one")).data["pid"]


async def _gone(pid: int) -> None:
    """Wait for the process ``pid`` to be gone."""
    until = time.monotonic() + 5
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        assert time.monotonic() < until, f"the process {pid} is still there"
        await asyncio.sleep(0.01)


def test_a_request_is_answered_with_data_and_bytes() -> None:
    async def test(process: DocumentProcess) -> None:
        first = await process.ask({"do": "echo", "said": "héllo"}, document="one")
        second = await process.ask({"do": "bytes", "count": 3_000_000}, document="one")

        assert first.data["said"] == "héllo"
        assert first.body == "héllo".encode()
        assert second.body == bytes(3_000_000)
        assert first.data["pid"] != os.getpid()

    _using(test)


def test_one_process_serves_one_request_after_another() -> None:
    async def test(process: DocumentProcess) -> None:
        assert await _pid(process) == await _pid(process)

    _using(test)


def test_requests_made_at_once_are_each_answered_with_their_own() -> None:
    async def test(process: DocumentProcess) -> None:
        answers = await asyncio.gather(
            *(
                process.ask({"do": "echo", "said": str(n)}, document="one")
                for n in range(20)
            )
        )

        assert [a.data["said"] for a in answers] == [str(n) for n in range(20)]

    _using(test)


@pytest.mark.parametrize(
    ("do", "reason"),
    [
        ("hang", "timed_out"),
        ("spin", "timed_out"),
        ("print_flood", "timed_out"),
        ("stderr_flood", "timed_out"),
        ("crash", "crashed"),
        ("exit", "crashed"),
        ("flood", "flooded"),
        ("no_memory", "no_memory"),
    ],
)
def test_a_process_that_fails_is_ended_and_the_next_request_is_served(
    do: str, reason: str
) -> None:
    async def test(process: DocumentProcess) -> None:
        first = await _pid(process)
        began = time.monotonic()
        with pytest.raises(DocumentProcessError) as failed:
            await process.ask({"do": do}, document="one")
        took = time.monotonic() - began

        assert failed.value.reason == reason
        assert took < _LIMIT + 3
        await _gone(first)
        assert await _pid(process) != first

    _using(test)


def test_an_answer_over_the_bound_ends_the_process() -> None:
    async def test(process: DocumentProcess) -> None:
        first = await _pid(process)
        with pytest.raises(DocumentProcessError) as failed:
            await process.ask({"do": "bytes", "count": 2 * 1024**2}, document="one")

        assert failed.value.reason == "flooded"
        await _gone(first)

    _using(test, max_answer=1024**2)


def test_what_a_library_prints_does_not_disturb_the_answers() -> None:
    async def test(process: DocumentProcess) -> None:
        assert (await process.ask({"do": "noisy"}, document="one")).data[
            "said"
        ] == "after the noise"
        assert (await process.ask({"do": "echo", "said": "on"}, document="one")).data[
            "said"
        ] == "on"

    _using(test)


def test_an_error_is_told_by_its_type_alone_and_the_process_goes_on() -> None:
    """Its message can hold what the document holds."""

    async def test(process: DocumentProcess) -> None:
        first = await _pid(process)
        with pytest.raises(DocumentProcessError) as failed:
            await process.ask({"do": "raise"}, document="one")

        assert failed.value.reason == "failed"
        assert "ValueError" in str(failed.value)
        assert "canary" not in str(failed.value)
        assert await _pid(process) == first

    _using(test)


def test_a_child_of_the_process_is_ended_with_it(tmp_path: Path) -> None:
    pid_file = tmp_path / "child"

    async def test(process: DocumentProcess) -> None:
        with pytest.raises(DocumentProcessError):
            await process.ask(
                {"do": "child", "pid_file": str(pid_file)}, document="one"
            )

        await _gone(int(pid_file.read_text()))
        assert await _pid(process)

    _using(test)


def test_a_request_that_is_given_up_ends_its_process() -> None:
    """Else the next request would be answered with this one's answer."""

    async def test(process: DocumentProcess) -> None:
        first = await _pid(process)
        asked = asyncio.create_task(process.ask({"do": "hang"}, document="one"))
        await asyncio.sleep(0.3)
        asked.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asked

        await _gone(first)
        assert (await process.ask({"do": "echo", "said": "on"}, document="one")).data[
            "said"
        ] == "on"

    _using(test, time_limit=60)


def test_closing_ends_the_process() -> None:
    async def run() -> int:
        process = DocumentProcess(_STANDIN, time_limit=_LIMIT)
        pid = await _pid(process)
        await process.close()
        await _gone(pid)
        return pid

    assert asyncio.run(run())


def test_a_process_that_ended_between_requests_is_replaced_before_it_is_asked() -> None:
    async def test(process: DocumentProcess) -> None:
        first = await _pid(process)
        os.kill(first, signal.SIGKILL)
        await asyncio.sleep(0.3)

        assert await _pid(process) != first

    _using(test)


def test_a_process_serves_one_document_only() -> None:
    async def test(process: DocumentProcess) -> None:
        async def pid(document: str) -> int:
            answer = await process.ask({"do": "echo"}, document=document)
            return answer.data["pid"]

        first = await pid("one")
        assert await pid("one") == first
        second = await pid("two")

        assert second != first
        await _gone(first)
        assert await pid("one") not in (first, second)

    _using(test)


def test_a_request_with_a_key_of_the_protocol_s_own_is_refused() -> None:
    async def test(process: DocumentProcess) -> None:
        first = await _pid(process)

        with pytest.raises(ValueError, match="'id'"):
            await process.ask({"do": "echo", "id": 7}, document="one")

        assert await _pid(process) == first

    _using(test)


async def _raw_pid(process: DocumentProcess) -> int:
    return (await process.ask({}, document="one")).data["pid"]


@pytest.mark.parametrize(
    "said",
    [
        {"message": '{"id": $id, "cpu": 0.1}'},
        {"message": '{"id": $id, "ok": 3, "cpu": 0.1}'},
        {"message": '{"id": $id, "ok": {}}'},
        {"message": '{"id": $id, "ok": {}, "cpu": "much"}'},
        {"message": '{"id": $id, "ok": {}, "cpu": true}'},
        {"message": '{"id": $id, "ok": {}, "cpu": NaN}'},
        {"message": '{"id": $id, "ok": {}, "error": "ValueError", "cpu": 0.1}'},
        {"message": '{"id": $id, "error": 5, "cpu": 0.1}'},
        {"message": '{"id": $id, "error": "a line of text", "cpu": 0.1}'},
        {"message": '{"id": 999, "ok": {}, "cpu": 0.1}'},
        {"message": '{"id": $id.0, "ok": {}, "cpu": 0.1}'},
        {"message": '{"ok": {}, "cpu": 0.1}'},
        {"message": "[1]"},
        {"message": "not JSON"},
        {"message": "[" * 100_000},
        {"after": "y"},
    ],
    ids=[
        "no ok",
        "ok that is no object",
        "no cpu",
        "cpu that is a text",
        "cpu that is a truth",
        "cpu that is no number",
        "ok and error",
        "error that is a number",
        "error that is no type's name",
        "another number",
        "a number with a point",
        "no number",
        "no object",
        "no JSON",
        "nested too deeply",
        "more than the answer",
    ],
)
def test_what_is_not_an_answer_ends_the_process(said: dict[str, str]) -> None:
    async def test(process: DocumentProcess) -> None:
        first = await _raw_pid(process)

        with pytest.raises(DocumentProcessError) as failed:
            await process.ask(said, document="one")

        assert failed.value.reason == "flooded"
        await _gone(first)
        assert await _raw_pid(process) != first

    _using(test, command=_RAW)


def test_what_a_process_sends_after_its_answer_reaches_no_other_request() -> None:
    async def test(process: DocumentProcess) -> None:
        said = {"later": "y" * 64}
        first = (await process.ask(said, document="one")).data["pid"]
        await asyncio.sleep(0.4)

        assert await _raw_pid(process) != first
        await _gone(first)

    _using(test, command=_RAW)


def test_a_program_that_cannot_be_started_is_said() -> None:
    async def run() -> None:
        process = DocumentProcess(["/no/such/program"], time_limit=_LIMIT)
        with pytest.raises(DocumentProcessError) as failed:
            await process.ask({}, document="one")

        assert failed.value.reason == "not_started"

    asyncio.run(run())


def test_the_process_caps_itself() -> None:
    async def test(process: DocumentProcess) -> dict[str, Any]:
        return (await process.ask({"do": "limits"}, document="one")).data

    limits = _using(test, time_limit=30)
    cpus = (
        len(os.sched_getaffinity(0)) if sys.platform == "linux" else os.cpu_count() or 1
    )

    assert limits["core"][0] == 0
    # Twice what one request could use of every CPU within the time limit.
    assert limits["cpu"][0] == math.ceil(2 * 30 * cpus)
    if sys.platform == "linux":
        assert limits["address_space"][0] == 6 * 1024**3


def test_a_process_that_has_used_half_its_cpu_time_is_replaced() -> None:
    """A long-lived process would else reach its cap in the middle of a request."""

    async def run() -> None:
        async with DocumentProcess(_STANDIN, time_limit=30, cpu_seconds=3) as process:
            first = await _pid(process)
            burn = {"do": "burn", "seconds": 1.0}
            assert (await process.ask(burn, document="one")).data["pid"] == first
            # The second takes it past half of its three seconds.
            assert (await process.ask(burn, document="one")).data["pid"] == first
            await _gone(first)
            assert await _pid(process) != first

    asyncio.run(run())


def test_the_process_is_given_no_secret_and_no_telemetry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AVIKALA_ENGINE_HEADERS", "Modal-Secret: canary")
    monkeypatch.setenv("SOME_API_KEY", "canary")
    monkeypatch.setenv("HTTPS_PROXY", "http://canary:canary@proxy:1")
    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)

    async def test(process: DocumentProcess) -> dict[str, str]:
        return (await process.ask({"do": "environment"}, document="one")).data[
            "environment"
        ]

    environment = _using(test)

    assert "canary" not in json.dumps(environment)
    assert environment["ORT_DISABLE_TELEMETRY"] == "1"


@pytest.mark.parametrize(
    "do",
    [
        "hang",
        pytest.param(
            "hold_the_interpreter",
            marks=pytest.mark.skipif(
                sys.platform != "linux", reason="only Linux ends such a process"
            ),
        ),
    ],
)
def test_the_process_ends_when_the_server_is_killed(do: str) -> None:
    server = subprocess.Popen(  # noqa: S603 - this Python, on fixed code
        [
            sys.executable,
            "-c",
            f"import asyncio, sys\ndo = {do!r}\n"
            "from avikala_app.processes import DocumentProcess\n"
            "async def main():\n"
            f"    process = DocumentProcess({_STANDIN!r}, time_limit=600)\n"
            "    first = await process.ask({'do': 'echo'}, document='one')\n"
            "    print(first.data['pid'], flush=True)\n"
            "    await process.ask({'do': do}, document='one')\n"
            "asyncio.run(main())\n",
        ],
        stdout=subprocess.PIPE,
    )
    assert server.stdout
    try:
        pid = int(server.stdout.readline())
        time.sleep(0.2)
    finally:
        server.kill()
        server.wait()
        server.stdout.close()

    asyncio.run(_gone(pid))


def _frame(message: dict[str, Any]) -> bytes:
    data = json.dumps(message).encode()
    return struct.pack(">II", len(data), 0) + data


def test_serve_answers_each_request_until_the_server_is_done() -> None:
    requests = io.BytesIO(_frame({"id": 1, "n": 2}) + _frame({"id": 2, "n": 0}))
    answers = io.BytesIO()

    def handle(request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
        return {"half": 1 / request["n"]}, b"after"

    serve(handle, requests=requests, answers=answers, arguments=[])

    written = io.BytesIO(answers.getvalue())
    read: list[tuple[dict[str, Any], bytes]] = []
    while head := written.read(8):
        data, body = struct.unpack(">II", head)
        read.append((json.loads(written.read(data)), written.read(body)))
    assert [(a["id"], a.get("ok"), a.get("error"), b) for a, b in read] == [
        (1, {"half": 0.5}, None, b"after"),
        (2, None, "ZeroDivisionError", b""),
    ]


def _served(arguments: list[str]) -> None:
    """``serve`` with no request to answer."""
    serve(
        lambda request: ({}, b""),
        requests=io.BytesIO(),
        answers=io.BytesIO(),
        arguments=arguments,
    )


class _ExitError(Exception):
    pass


def _end(status: int) -> None:
    raise _ExitError


@pytest.mark.parametrize("parent_is_the_server", [True, False])
def test_on_linux_the_kernel_is_asked_to_end_the_process_with_its_server(
    parent_is_the_server: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[int, int]] = []

    def prctl(option: int, value: int) -> None:
        asked.append((option, value))

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(processes, "prctl", prctl)
    monkeypatch.setattr(os, "getppid", lambda: 4321 if parent_is_the_server else 1)
    monkeypatch.setattr(os, "_exit", _end)
    # A real thread would outlive the patches, and end this interpreter.
    watching: list[object] = []

    class Thread:
        def __init__(self, **of: object) -> None:
            pass

        def start(self) -> None:
            watching.append(True)

    monkeypatch.setattr(processes, "threading", SimpleNamespace(Thread=Thread))

    if parent_is_the_server:
        _served(["--server-pid=4321"])
    else:
        # The server ended before the kernel was asked, which then ends nothing.
        with pytest.raises(_ExitError):
            _served(["--server-pid=4321"])

    # PR_SET_PDEATHSIG of <linux/prctl.h>.
    assert asked == [(1, signal.SIGKILL)]
    assert watching == ([True] if parent_is_the_server else [])


@pytest.mark.parametrize("of", [pictures, findings, reading, files])
def test_a_process_takes_its_modules_from_where_the_app_has_them(
    of: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    current, taken = tmp_path / "current", tmp_path / "taken"
    current.mkdir()
    taken.mkdir()

    def ended() -> int | None:
        async def run() -> int | None:
            process = await processes._spawned(  # pyright: ignore[reportPrivateUsage]
                of.COMMAND, 20
            )
            await asyncio.wait_for(process.communicate(b""), 60)
            return process.returncode

        return asyncio.run(run())

    monkeypatch.chdir(current)
    as_always = ended()
    for name in ("json", "logging", "pydantic", "numpy", "avikala", "avikala_app"):
        (current / f"{name}.py").write_text(
            f"open({str(taken / name)!r}, 'w').close()\n"
        )

    assert ended() == as_always
    assert [file.name for file in taken.iterdir()] == []
