"""The local engine's life, with a stand-in ``llama-server``: started, ready,
asked, and ended, however the block is left."""

import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Generator
from contextlib import AbstractContextManager
from pathlib import Path

import httpx
import pytest

from local_engine_support import (
    FileServer,
    dumped,
    file_server,
    stand_in_installed,
)
from slm_ocr.local import engine, supervise
from slm_ocr.local.engine import Local, LocalEngineError
from slm_ocr.local.pins import Pins

TESTS = Path(__file__).resolve().parent

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="there is no local engine for Windows"
)


@pytest.fixture
def served() -> Generator[FileServer]:
    with file_server() as server:
        yield server


@pytest.fixture
def local(served: FileServer, tmp_path: Path) -> Local:
    cache = tmp_path / "cache"
    return Local(pins=stand_in_installed(served, cache), cache=cache)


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
    pid = int(pid_file.read_text())
    deadline = time.monotonic() + 15
    while alive(pid):
        assert time.monotonic() < deadline, f"the engine {pid} is still running"
        time.sleep(0.05)


def left_in(cache: Path) -> list[str]:
    return sorted(path.name for path in cache.glob("*-*") if path.suffix != ".gz")


def ask(running: engine.RunningEngine, key: str) -> int:
    return httpx.post(
        f"{running.url}/v1/chat/completions",
        json={},
        headers={"Authorization": f"Bearer {key}"},
        trust_env=False,
    ).status_code


def started(
    local: Local, *, timeout: float = 30
) -> AbstractContextManager[engine.RunningEngine]:
    return engine.running(local, "glm-ocr", port=engine.free_port(), timeout=timeout)


def test_the_engine_answers_only_with_its_key_and_is_ended_after(
    local: Local, pid_file: Path
) -> None:
    with started(local) as running:
        assert not running.stopped()
        assert ask(running, running.key) == 200
        assert ask(running, "another") == 401
        assert running.log.is_file()

    assert_ended(pid_file)
    # Nothing is left of the run: neither the unpacked engine nor its log.
    assert left_in(local.directory) == ["GLM-OCR-GGUF"]


def test_the_engine_is_started_with_the_settings_of_its_profile(
    local: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    arguments = tmp_path / "arguments"
    monkeypatch.setenv("STANDIN_ARGS", str(arguments))
    port = engine.free_port()

    with engine.running(local, "glm-ocr", port=port, timeout=30, max_tokens=10_240):
        pass

    given = json.loads(arguments.read_text())
    assert given[given.index("--port") + 1] == str(port)
    assert given[given.index("--host") + 1] == "127.0.0.1"
    # Two slots of 20,480: the longer answer the parse asked for is held too.
    assert given[given.index("--ctx-size") + 1] == "40960"


@pytest.mark.parametrize("raised", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_the_engine_is_ended_when_the_block_raises_and_its_log_is_kept(
    local: Local, pid_file: Path, raised: type[BaseException]
) -> None:
    with pytest.raises(raised), started(local) as running:
        raise raised

    assert_ended(pid_file)
    assert "the stand-in engine started" in running.log.read_text()


def test_an_engine_that_stops_while_it_starts_is_reported_with_its_log(
    local: Local, pid_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "exit")

    with (
        pytest.raises(LocalEngineError, match="stopped while it started") as error,
        started(local),
    ):
        pass  # pragma: no cover - it never starts

    log = Path(str(error.value).rsplit(" ", 1)[-1])
    assert "out of memory" in log.read_text()


def test_an_engine_that_is_never_ready_is_ended(
    local: Local, pid_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "never-ready")

    with (
        pytest.raises(LocalEngineError, match="not ready within"),
        started(local, timeout=5),
    ):
        pass  # pragma: no cover - it is never ready

    assert_ended(pid_file)


def test_an_engine_that_ignores_the_request_to_end_is_killed(
    local: Local, pid_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "ignore-term")

    with started(local):
        pass

    assert_ended(pid_file)


def test_no_engine_is_left_when_the_process_that_started_it_is_killed(
    local: Local, pid_file: Path
) -> None:
    program = textwrap.dedent(
        """
        import sys, time
        sys.path.insert(0, sys.argv[1])
        from local_engine_support import load
        from slm_ocr.local import engine

        local = load(sys.argv[2])
        with engine.running(local, "glm-ocr", port=engine.free_port(), timeout=30):
            print("ready", flush=True)
            time.sleep(60)
        """
    )
    parent = subprocess.Popen(  # noqa: S603 - this interpreter
        [sys.executable, "-c", program, str(TESTS), dumped(local)],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert parent.stdout is not None
    assert parent.stdout.readline() == "ready\n"

    parent.send_signal(signal.SIGKILL)
    parent.wait()
    parent.stdout.close()

    assert_ended(pid_file)


def test_what_a_run_leaves_is_removed_when_the_archive_has_no_engine(
    served: FileServer, tmp_path: Path
) -> None:
    cache = tmp_path / "cache"
    pins = stand_in_installed(served, cache)
    local = Local(
        cache=cache,
        pins=Pins(engine=pins.engine, server="not-there", recognisers=pins.recognisers),
    )

    with (
        pytest.raises(LocalEngineError, match="not-there is not in"),
        started(local),
    ):
        pass  # pragma: no cover - there is no engine

    assert left_in(cache) == ["GLM-OCR-GGUF"]


def test_the_supervisor_ends_the_command_when_what_it_watches_ends(
    tmp_path: Path,
) -> None:
    read, write = os.pipe()
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    os.write(write, b"not the end")
    closing = threading.Timer(0.3, os.close, [write])
    closing.start()
    before = signal.getsignal(signal.SIGTERM)

    code = supervise.main(
        [str(tmp_path / "log"), str(run_directory),
         sys.executable, "-c", "import time; print('up', flush=True); time.sleep(60)"],
        watched=read,
    )  # fmt: skip

    closing.join()
    os.close(read)
    assert code == -signal.SIGTERM
    assert not run_directory.exists()
    assert (tmp_path / "log").read_text() == "up\n"
    assert signal.getsignal(signal.SIGTERM) == before


def test_the_supervisor_ends_the_command_when_it_is_asked_to_stop(
    tmp_path: Path,
) -> None:
    read, write = os.pipe()
    asking = threading.Timer(0.3, os.kill, [os.getpid(), signal.SIGTERM])
    asking.start()

    code = supervise.main(
        [str(tmp_path / "log"), str(tmp_path / "run"),
         sys.executable, "-c", "import time; time.sleep(60)"],
        watched=read,
    )  # fmt: skip

    asking.join()
    os.close(write)
    os.close(read)
    assert code == -signal.SIGTERM


def test_the_supervisor_kills_a_command_that_does_not_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(supervise, "GRACE_SECONDS", 0.3)
    read, write = os.pipe()
    closing = threading.Timer(1.0, os.close, [write])
    closing.start()
    program = (
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "time.sleep(60)"
    )

    code = supervise.main(
        [str(tmp_path / "log"), str(tmp_path / "run"), sys.executable, "-c", program],
        watched=read,
    )

    closing.join()
    os.close(read)
    assert code == -signal.SIGKILL


def test_each_reason_there_is_no_local_engine_here(
    local: Local, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert engine.unsupported(local, "glm-ocr") is None

    mac = Local(cache=local.cache)
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("platform.machine", lambda: "x86_64")
    reason = engine.unsupported(mac, "glm-ocr")
    assert reason is not None
    assert "an Apple-silicon Mac" in reason
    assert "Linux on x86_64" in reason
    reason = engine.unsupported(local, "glm-ocr")
    assert reason is not None
    assert "Linux on x86_64" in reason

    monkeypatch.setattr("platform.system", lambda: "Darwin")
    monkeypatch.setattr("platform.machine", lambda: "arm64")
    monkeypatch.setattr(engine, "physical_memory", lambda: 8 * 2**30)
    assert engine.unsupported(mac, "glm-ocr") is None
    reason = engine.unsupported(mac, "qwen3.5-4b")
    assert reason is not None
    assert "at least 24 GiB" in reason
    assert "8 GiB" in reason


def test_the_memory_of_this_computer_is_told() -> None:
    assert engine.physical_memory() > 2**30


def test_a_file_that_is_missing_or_wrong_names_itself(local: Local) -> None:
    engine.check_installed(local, "glm-ocr")

    weights = next(local.directory.rglob("model.gguf"))
    weights.write_bytes(b"the WEIGHTS")
    with pytest.raises(LocalEngineError, match=r"model\.gguf does not have"):
        engine.check_installed(local, "glm-ocr")

    weights.unlink()
    with pytest.raises(LocalEngineError, match=r"model\.gguf is missing"):
        engine.check_installed(local, "glm-ocr")


def test_the_engine_is_kept_under_the_home_directory() -> None:
    assert Local().directory == Path.home() / ".cache/slm-ocr/mac-engine"


def test_a_command_names_the_profile_only_where_it_is_not_the_default() -> None:
    assert engine.with_profile("slm-ocr setup", "glm-ocr") == "slm-ocr setup"
    assert engine.with_profile("slm-ocr setup", "qwen3.5-4b") == (
        "slm-ocr setup --profile qwen3.5-4b"
    )


def test_a_supervisor_that_does_not_end_is_killed_with_the_engine(
    local: Local, pid_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "ignore-term")
    monkeypatch.setattr(engine, "_STOP_SECONDS", 0.3)

    with started(local):
        pass

    assert_ended(pid_file)


def test_the_supervisor_returns_what_a_command_that_ended_returned(
    tmp_path: Path,
) -> None:
    read, write = os.pipe()

    code = supervise.main(
        [str(tmp_path / "log"), str(tmp_path / "run"),
         sys.executable, "-c", "raise SystemExit(3)"],
        watched=read,
    )  # fmt: skip

    os.close(write)
    assert code == 3
