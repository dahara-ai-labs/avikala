"""The local engine's life, with a stand-in ``llama-server``: started, ready,
asked, and ended, however the block is left."""

import io
import json
import os
import signal
import subprocess
import sys
import tarfile
import textwrap
import threading
import time
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from avikala.local import engine, files, supervise
from avikala.local.engine import Local, LocalEngineError
from avikala.local.pins import Pins
from local_engine_support import (
    SERVER,
    FileServer,
    dumped,
    engine_archive,
    file_server,
    stand_in_installed,
    stranger,
)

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


def assert_gone(pid: int) -> None:
    deadline = time.monotonic() + 15
    while alive(pid):
        assert time.monotonic() < deadline, f"the process {pid} is still running"
        time.sleep(0.05)


def assert_ended(pid_file: Path) -> None:
    assert_gone(int(pid_file.read_text()))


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
    return engine.running(local, "glm-ocr", timeout=timeout)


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

    with engine.running(local, "glm-ocr", timeout=30, max_tokens=10_240) as running:
        pass

    given = json.loads(arguments.read_text())
    assert running.url == f"http://127.0.0.1:{given[given.index('--port') + 1]}"
    assert given[given.index("--host") + 1] == "127.0.0.1"
    # Two slots of 20,480: the longer answer the parse asked for is held too.
    assert given[given.index("--ctx-size") + 1] == "40960"
    # Its names are in a variable, which another user cannot read.
    assert "--alias" not in given


def test_the_engine_is_served_under_its_name_and_one_nobody_else_knows(
    local: Local,
) -> None:
    answered: list[list[str]] = []
    for _ in range(2):
        with started(local) as running:
            models = httpx.get(
                f"{running.url}/v1/models",
                headers={"Authorization": f"Bearer {running.key}"},
                trust_env=False,
            ).json()
        answered.append(models["data"][0]["aliases"])

    assert all("zai-org/GLM-OCR" in names and len(names) == 2 for names in answered)
    assert answered[0] != answered[1]


@pytest.mark.parametrize("mode", ["", "slow-bind"], ids=["at once", "slow to bind"])
def test_another_server_on_the_port_is_not_taken_for_the_engine(
    local: Local, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setenv("STANDIN_MODE", mode)

    with stranger() as other:
        monkeypatch.setattr(engine, "free_port", lambda: other.port)
        with (
            pytest.raises(LocalEngineError, match="another program answers"),
            started(local),
        ):
            pass  # pragma: no cover - our engine never answers

    assert other.documents == []


def test_the_engine_is_ended_at_once_when_its_supervisor_is_killed(
    local: Local, pid_file: Path
) -> None:
    with started(local) as running:
        running.process.kill()
        assert_ended(pid_file)
        assert running.stopped()

    assert running.log.is_file()
    assert not list(local.directory.glob("run-*"))


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="only Linux ends a process with its parent",
)
def test_on_linux_the_engine_dies_with_its_supervisor_whoever_else_is_gone(
    tmp_path: Path,
) -> None:
    written = tmp_path / "pid"
    command = (
        "import os, pathlib, sys, time; "
        "pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(60)"
    )
    supervisor = subprocess.Popen(  # noqa: S603 - this interpreter
        [sys.executable, "-m", "avikala.local.supervise", str(tmp_path / "log"),
         str(tmp_path / "run"), sys.executable, "-c", command, str(written)],
        stdin=subprocess.PIPE,
    )  # fmt: skip
    deadline = time.monotonic() + 30
    while not (written.exists() and written.read_text()):
        assert time.monotonic() < deadline
        time.sleep(0.05)

    supervisor.kill()
    supervisor.wait()
    assert supervisor.stdin is not None
    supervisor.stdin.close()

    assert_ended(written)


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


def test_a_start_that_is_cancelled_ends_the_engine_at_once_and_keeps_no_log(
    local: Local, pid_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STANDIN_MODE", "never-ready")
    cancelled = threading.Event()

    def cancel_once_started() -> None:
        while not (pid_file.exists() and pid_file.read_text()):
            time.sleep(0.05)
        cancelled.set()

    threading.Thread(target=cancel_once_started, daemon=True).start()
    began = time.monotonic()

    with (
        pytest.raises(engine.StartCancelledError),
        engine.running(local, "glm-ocr", timeout=600, cancelled=cancelled),
    ):
        pass  # pragma: no cover - it is never ready

    assert time.monotonic() - began < 30
    assert_ended(pid_file)
    assert not list(local.directory.glob("engine-*.log"))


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
        from avikala.local import engine

        local = load(sys.argv[2])
        with engine.running(local, "glm-ocr", timeout=30):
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


# A program that takes one item of a generator which holds the engine, and ends
# with the generator still suspended. Its last argument names how it ends, or what
# it does first.
ENDS_SUSPENDED = textwrap.dedent(
    """
    import gc, os, signal, sys, threading, time
    sys.path.insert(0, sys.argv[1])
    import httpx
    from local_engine_support import load
    from avikala.local import engine

    local, how = load(sys.argv[2]), sys.argv[3]

    def held():
        with engine.running(local, "glm-ocr", timeout=60) as running:
            try:
                yield running
            finally:
                if how == "its supervisor is killed":
                    os.kill(running.process.pid, signal.SIGKILL)

    kept = held()
    running = next(kept)
    print(running.process.pid, flush=True)

    if how == "raises":
        raise RuntimeError("not caught")
    if how == "exits":
        sys.exit(3)
    if how == "a thread is reading":
        # A function of another module, so that the thread does not keep this
        # one's names, and the generator among them, from being finalised.
        key = {"Authorization": "Bearer " + running.key}
        threading.Thread(
            target=httpx.post,
            args=(running.url + "/v1/chat/completions",),
            kwargs={"headers": key, "json": {}, "timeout": 120},
            daemon=True,
        ).start()
        deadline = time.monotonic() + 60
        while "asked" not in running.log.read_text():
            assert time.monotonic() < deadline
            time.sleep(0.02)
    if how == "in a reference cycle":
        gc.disable()  # So that only the interpreter's end collects it.
        cycle = [kept]
        cycle.append(cycle)
        del kept, cycle
    if how == "its supervisor is stuck":
        os.kill(running.process.pid, signal.SIGSTOP)
        engine._STOP_SECONDS = 1
    if how == "its supervisor was killed before":
        os.kill(running.process.pid, signal.SIGKILL)
        # Until the thread that waits for it has seen that, and ended.
        while any("_end_group_after" in t.name for t in threading.enumerate()):
            time.sleep(0.02)
        assert running.process.returncode is not None
        engine._kill_group = lambda *_: os.write(2, b"killed a group\\n")
    if how == "its supervisor cannot be ended":
        os.kill(running.process.pid, signal.SIGSTOP)
        engine._STOP_SECONDS = 1
        engine._kill_group = lambda *_: None
        kept.close()  # While the program runs: the ordinary way out.
    if how.startswith("a fork"):
        read, write = os.pipe()
        if os.fork() == 0:
            if how == "a fork ends":
                sys.exit()
            try:
                kept.throw(SystemExit())  # sys.exit inside the block.
            except SystemExit:
                os.write(write, b"left")
            time.sleep(60)  # It lives on.
            os._exit(0)
        os.close(write)
        if how == "a fork ends":
            assert os.wait()[1] == 0
        else:
            assert os.read(read, 4) == b"left"
        # The engine, its folder and its log are this process's still.
        assert list(local.directory.glob("run-*")), "the folder is gone"
        assert running.log.is_file(), "the log is gone"
        assert httpx.get(running.url + "/health", trust_env=False).is_success
    """
)


@contextmanager
def ended_suspended(local: Local, how: str) -> Generator[tuple[int, str, int]]:
    """Run ``ENDS_SUSPENDED``, and give its exit status, what it wrote to standard
    error, and the process ID of its supervisor. Nothing it started is left after
    the block, whatever the block found."""
    # A file, and `wait` rather than `communicate`: the supervisor holds what it
    # inherits, and a pipe read to its end would wait for the supervisor too.
    errors = local.directory / "program.err"
    with errors.open("w") as written:
        program = subprocess.Popen(  # noqa: S603 - this interpreter
            [sys.executable, "-c", ENDS_SUSPENDED, str(TESTS), dumped(local), how],
            stdout=subprocess.PIPE,
            stderr=written,
            text=True,
            start_new_session=True,  # So that what it forks can be ended with it.
        )
    assert program.stdout is not None
    supervisor = 0
    try:
        supervisor = int(program.stdout.readline() or 0)
        try:
            # Less than the time a supervisor is given, so that a program which
            # waits that out fails here too.
            status = program.wait(timeout=25)
        except subprocess.TimeoutExpired:
            pytest.fail(f"the program did not exit: {errors.read_text()}")
        said = errors.read_text()
        assert supervisor, said
        assert "Exception ignored" not in said
        yield status, said, supervisor
    finally:
        # The program's group, with its forks, and the supervisor's, with the
        # engine.
        for group in (program.pid, supervisor):
            if group:
                with suppress(OSError):  # Nothing is left of it.
                    os.killpg(group, signal.SIGKILL)
        program.wait()
        program.stdout.close()


@pytest.mark.parametrize(
    ("how", "status"),
    [
        ("runs off its end", 0),
        ("raises", 1),
        ("exits", 3),
        ("a thread is reading", 0),
        ("in a reference cycle", 0),
        # The supervisor then takes its time to kill the engine.
        ("the engine ignores the request to end", 0),
    ],
)
def test_a_program_that_ends_inside_a_suspended_engine_exits_and_leaves_nothing(
    local: Local,
    pid_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    how: str,
    status: int,
) -> None:
    modes = {
        "a thread is reading": "slow",
        "the engine ignores the request to end": "ignore-term",
    }
    monkeypatch.setenv("STANDIN_MODE", modes.get(how, ""))

    with ended_suspended(local, how) as (code, errors, supervisor):
        assert code == status, errors
        # Both are gone by the time the program is: it has waited for them.
        assert not alive(supervisor)
        assert not alive(int(pid_file.read_text()))
        assert not list(local.directory.glob("run-*"))


@pytest.mark.parametrize("how", ["its supervisor is stuck", "its supervisor is killed"])
def test_a_program_that_ends_inside_a_suspended_engine_ends_it_without_its_supervisor(
    local: Local, pid_file: Path, how: str
) -> None:
    with ended_suspended(local, how) as (code, errors, supervisor):
        assert code == 0, errors
        assert_ended(pid_file)
        assert_gone(supervisor)


def test_a_supervisor_seen_to_end_has_no_group_killed_as_the_program_ends(
    local: Local, pid_file: Path
) -> None:
    # Its number may be another's by then.
    with ended_suspended(local, "its supervisor was killed before") as (code, said, _):
        assert code == 0, said
        assert "killed a group" not in said
        assert_ended(pid_file)


def test_the_block_is_left_even_if_its_supervisor_cannot_be_ended(
    local: Local,
) -> None:
    with ended_suspended(local, "its supervisor cannot be ended") as (code, said, _):
        assert code == 0, said


@pytest.mark.parametrize("how", ["a fork ends", "a fork leaves the block"])
def test_a_fork_leaves_the_engine_to_the_process_that_started_it(
    local: Local, pid_file: Path, how: str
) -> None:
    with ended_suspended(local, how) as (code, errors, _):
        assert code == 0, errors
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


def once_up(log: Path, then: Callable[[], None]) -> threading.Thread:
    """Call ``then`` once the command has written ``up`` to ``log``, however long
    a loaded machine takes to start it. A fixed wait was not always enough."""

    def wait() -> None:
        deadline = time.monotonic() + 60
        while not (log.exists() and "up" in log.read_text()):
            if time.monotonic() > deadline:
                break  # So that the test fails and does not hang.
            time.sleep(0.02)
        then()

    waiting = threading.Thread(target=wait)
    waiting.start()
    return waiting


def command_that_is_up(first: str = "") -> list[str]:
    """A command that does ``first``, says ``up`` and then stays."""
    program = f"{first}import time; print('up', flush=True); time.sleep(60)"
    return [sys.executable, "-c", program]


def test_the_supervisor_ends_the_command_when_what_it_watches_ends(
    tmp_path: Path,
) -> None:
    read, write = os.pipe()
    run_directory = tmp_path / "run"
    run_directory.mkdir()
    os.write(write, b"not the end")
    closing = once_up(tmp_path / "log", lambda: os.close(write))
    before = signal.getsignal(signal.SIGTERM)

    code = supervise.main(
        [str(tmp_path / "log"), str(run_directory), *command_that_is_up()],
        watched=read,
    )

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
    asking = once_up(tmp_path / "log", lambda: os.kill(os.getpid(), signal.SIGTERM))

    code = supervise.main(
        [str(tmp_path / "log"), str(tmp_path / "run"), *command_that_is_up()],
        watched=read,
    )

    asking.join()
    os.close(write)
    os.close(read)
    assert code == -signal.SIGTERM


def test_the_supervisor_kills_a_command_that_does_not_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(supervise, "GRACE_SECONDS", 0.3)
    read, write = os.pipe()
    closing = once_up(tmp_path / "log", lambda: os.close(write))
    deaf = "import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); "

    code = supervise.main(
        [str(tmp_path / "log"), str(tmp_path / "run"), *command_that_is_up(deaf)],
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
    # Files made for a computer that this is not, whatever this one is.
    elsewhere = Local(
        cache=local.cache, pins=replace(local.pins, platform=("Plan9", "vax"))
    )
    reason = engine.unsupported(elsewhere, "glm-ocr")
    assert reason is not None
    assert "for Plan9 on vax only" in reason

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


def test_the_engine_is_kept_under_the_home_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert Local().directory == Path.home() / ".cache/avikala/mac-engine"


def test_a_command_names_the_profile_only_where_it_is_not_the_default() -> None:
    default = engine.with_options("avikala setup", "paddleocr-vl-1.8")
    assert default == "avikala setup"
    assert engine.with_options("avikala setup", "glm-ocr") == (
        "avikala setup --profile glm-ocr"
    )


def test_a_folder_is_quoted_as_the_systems_shell_reads_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = Path("/a folder")

    default = engine.DEFAULT_PROFILE
    assert engine.with_options("x", default, folder) == ("x --models-dir '/a folder'")
    monkeypatch.setattr("sys.platform", "win32")
    assert engine.with_options("x", default, folder) == (f'x --models-dir "{folder}"')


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


def test_no_stand_in_looks_up_the_name_of_this_computer_as_it_binds(
    served: FileServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `http.server` does, and on a macOS CI runner that takes half a minute,
    # during which nothing listens.
    def looked_up(name: str = "") -> str:
        raise AssertionError("the computer's name was looked up")

    monkeypatch.setattr("socket.getfqdn", looked_up)
    with file_server(), stranger():
        pass

    program = tmp_path / "llama-server"
    with tarfile.open(fileobj=io.BytesIO(engine_archive()), mode="r:gz") as packed:
        member = packed.extractfile(SERVER)
        assert member is not None
        program.write_bytes(member.read())
    port = engine.free_port()
    wrapper = (
        "import runpy, socket, sys\n"
        "def looked_up(name=''): raise SystemExit('looked up')\n"
        "socket.getfqdn = looked_up\n"
        "sys.argv = sys.argv[1:]\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n"
    )
    running = subprocess.Popen(  # noqa: S603 - this interpreter
        [sys.executable, "-c", wrapper, str(program), "--port", str(port)],
        stdout=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            assert running.poll() is None, "the stand-in stopped"
            with suppress(httpx.HTTPError):
                if httpx.get(
                    f"http://127.0.0.1:{port}/health", trust_env=False
                ).is_success:
                    break
            assert time.monotonic() < deadline
            time.sleep(0.05)
    finally:
        running.kill()
        running.wait()


def writable_by_others(top: Path) -> list[str]:
    """What of ``top``, itself included, another user could write to."""
    return [
        str(each)
        for each in (top, *top.rglob("*"))
        if not each.is_symlink() and each.stat().st_mode & 0o022
    ]


@pytest.mark.parametrize("umask", [0o000, 0o002, 0o022, 0o077])
def test_nobody_else_can_write_into_what_is_unpacked_whatever_the_umask(
    tmp_path: Path, umask: int
) -> None:
    packed = tmp_path / "engine.tar.gz"
    with tarfile.open(packed, "w:gz") as tar:
        folder = tarfile.TarInfo("llama-b1")
        folder.type = tarfile.DIRTYPE
        folder.mode = 0o777
        tar.addfile(folder)
        for name in ("llama-b1/llama-server", "llama-b1/lib/one.so", "loose"):
            member = tarfile.TarInfo(name)
            member.mode = 0o777
            member.size = 1
            tar.addfile(member, io.BytesIO(b"x"))
        link = tarfile.TarInfo("llama-b1/lib/two.so")
        link.type = tarfile.SYMTYPE
        link.linkname = "one.so"
        tar.addfile(link)
    # As `mkdtemp` leaves it, and as `just mac-engine` finds none.
    unpacked = tmp_path / "run"
    before = os.umask(umask)
    try:
        files.unpack(packed, unpacked)
    finally:
        os.umask(before)

    assert writable_by_others(unpacked) == []
    assert (unpacked / "llama-b1" / "llama-server").stat().st_mode & 0o100


def test_the_engine_that_runs_is_not_writable_by_others_under_a_loose_umask(
    local: Local,
) -> None:
    before = os.umask(0o002)
    try:
        with started(local):
            (run,) = local.directory.glob("run-*")
            assert (run / SERVER).is_file()
            assert writable_by_others(run) == []
    finally:
        os.umask(before)


def test_the_engine_runs_in_its_own_folder_whatever_folder_it_is_asked_from(
    local: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked_from = tmp_path / "asked-from"
    asked_from.mkdir()
    monkeypatch.chdir(asked_from)
    told = tmp_path / "folder"
    monkeypatch.setenv("STANDIN_FOLDER", str(told))

    with started(local):
        (run,) = local.directory.glob("run-*")
        assert Path(told.read_text()) == (run / SERVER).parent.resolve()


def test_a_folder_of_the_engine_named_from_here_still_holds_it(
    local: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(local.directory.parent)

    with engine.running(
        replace(local, cache=Path(local.directory.name)), "glm-ocr", timeout=30
    ) as running:
        assert ask(running, running.key) == 200


def test_the_supervisor_is_the_installed_one_whatever_it_is_asked_with(
    local: Local, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "other"
    (other / "avikala").mkdir(parents=True)
    ran = tmp_path / "ran"
    (other / "avikala" / "__init__.py").write_text(f"open({str(ran)!r}, 'w')")
    monkeypatch.chdir(other)
    monkeypatch.setenv("PYTHONPATH", str(other))

    with started(local) as running:
        assert ask(running, running.key) == 200

    assert not ran.exists()


def test_the_supervisor_is_started_with_the_user_s_own_packages() -> None:
    # `pip install --user` puts avikala there.
    flags = (
        "import sys; f = sys.flags; "
        "print(f.no_user_site, f.ignore_environment, f.safe_path)"
    )
    said = subprocess.run(  # noqa: S603 - this interpreter
        [*engine.SUPERVISOR[:-2], "-c", flags],
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert said.split() == ["0", "1", "True"]
