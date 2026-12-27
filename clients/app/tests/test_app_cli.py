"""``slm-ocr app``: how it starts, what it says and opens, and how it ends. The
key of a start is in no log, address bar or process list (C313)."""

import json
import os
import pty
import re
import select
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
import webbrowser
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import httpx
import pytest

from slm_ocr_app import cli
from webapp_support import listening, nothing_listens

BIN = Path(sys.executable).parent
SLM_OCR = str(BIN / "slm-ocr")
_SERVED = re.compile(r"http://127\.0\.0\.1:(\d+)/(#token=([A-Za-z0-9_-]+))?")


def _environment(tmp_path: Path, extra: Mapping[str, str] = {}) -> dict[str, str]:
    """What the command is given: no Node on the path, and no browser of this
    computer to open."""
    record = tmp_path / "browser.py"
    record.write_text(
        "import pathlib, sys\n"
        f"opened = pathlib.Path({str(tmp_path / 'opened')!r})\n"
        "opened.write_text(chr(10).join(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    return {
        "PATH": str(BIN),
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "BROWSER": f"{sys.executable} {record} %s",
        **extra,
    }


@dataclass
class Started:
    process: "subprocess.Popen[bytes]"
    said: str
    port: int
    # The end of a pipe or of a terminal that the command writes to.
    output: int

    def rest(self) -> str:
        """What it writes from now until it ends."""
        chunks = [self.said.encode()]
        while select.select([self.output], [], [], 10)[0]:
            try:
                chunk = os.read(self.output, 65536)
            except OSError:  # A terminal whose program has ended.
                break
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks).decode()

    def end(self, by: int = signal.SIGINT) -> int:
        self.process.send_signal(by)
        return self.process.wait(10)


def _read_until(end: int, mark: str) -> str:
    said = b""
    until = time.monotonic() + 30
    while mark.encode() not in said:
        ready = select.select([end], [], [], max(0.0, until - time.monotonic()))[0]
        assert ready, f"the command said only {said.decode()!r}"
        chunk = os.read(end, 65536)
        assert chunk, f"the command ended, having said {said.decode()!r}"
        said += chunk
    return said.decode()


@contextmanager
def started(
    tmp_path: Path,
    *arguments: str,
    environment: Mapping[str, str] = {},
    terminal: bool = False,
) -> Generator[Started]:
    read, write = pty.openpty() if terminal else os.pipe()
    process = subprocess.Popen(  # noqa: S603 - the command under test
        [SLM_OCR, "app", *arguments],
        stdin=subprocess.DEVNULL,
        stdout=write,
        stderr=write,
        env=_environment(tmp_path, environment),
    )
    os.close(write)
    try:
        said = _read_until(read, "Ctrl-C")
        served = _SERVED.search(said)
        assert served, said
        yield Started(process, said, int(served[1]), read)
    finally:
        process.kill()
        process.wait()
        os.close(read)


def _private_file(said: str) -> Path:
    named = re.search(r"(\S+open\.html)", said)
    assert named, said
    return Path(named[1])


def _token(file: Path) -> str:
    found = re.search(r"#token=([A-Za-z0-9_-]+)", file.read_text(encoding="utf-8"))
    assert found
    return found[1]


def _get(port: int, path: str, token: str | None = None) -> httpx.Response:
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}
    return httpx.get(f"http://127.0.0.1:{port}{path}", headers=headers, trust_env=False)


def _opened(tmp_path: Path) -> list[str]:
    until = time.monotonic() + 10
    while not (tmp_path / "opened").exists():
        assert time.monotonic() < until, "no browser was opened"
        time.sleep(0.02)
    time.sleep(0.1)
    return (tmp_path / "opened").read_text(encoding="utf-8").splitlines()


def test_it_serves_the_page_without_node(tmp_path: Path) -> None:
    assert shutil.which("node", path=str(BIN)) is None

    with started(tmp_path, "--no-open") as app:
        page = _get(app.port, "/")
        token = _token(_private_file(app.said))
        state = _get(app.port, "/api/state", token)

    assert "<title>slm-ocr</title>" in page.text
    assert state.json()["engine"]["host"] == "127.0.0.1:18080"
    assert not (tmp_path / "opened").exists()


def test_the_browser_is_opened_through_a_file_only_the_user_can_read(
    tmp_path: Path,
) -> None:
    with started(tmp_path) as app:
        [address] = _opened(tmp_path)
        assert urlsplit(address).scheme == "file"
        file = Path(url2pathname(urlsplit(address).path))
        mode = stat.S_IMODE(file.stat().st_mode)
        folder = stat.S_IMODE(file.parent.stat().st_mode)
        token = _token(file)
        answer = _get(app.port, "/api/state", token)

    assert (mode, folder) == (0o600, 0o700)
    assert answer.status_code == 200
    # 256 bits of it.
    assert len(token) == 43
    # So the key is in no process list: not the browser's, not the command's.
    assert token not in address


def test_the_key_is_in_no_argument_of_a_process(tmp_path: Path) -> None:
    ps = shutil.which("ps")
    assert ps
    with started(tmp_path) as app:
        _opened(tmp_path)
        token = _token(_private_file(app.said))
        listed = subprocess.run(  # noqa: S603 - ps, on fixed arguments
            [ps, "-A", "-ww", "-o", "args="], capture_output=True, check=True
        ).stdout.decode(errors="replace")

    assert "slm-ocr app" in listed
    assert token not in listed


def test_each_start_has_a_key_of_its_own(tmp_path: Path) -> None:
    tokens: list[str] = []
    for _ in range(2):
        with started(tmp_path, "--no-open") as app:
            tokens.append(_token(_private_file(app.said)))

    assert tokens[0] != tokens[1]


def test_what_is_written_where_no_person_reads_it_holds_no_key(
    tmp_path: Path,
) -> None:
    """Through calls that are answered, refused and not found."""
    secret = {"SLM_OCR_ENGINE_HEADERS": "Modal-Secret: canary-engine-header"}
    with started(tmp_path, "--no-open", environment=secret) as app:
        file = _private_file(app.said)
        token = _token(file)
        _get(app.port, "/")
        _get(app.port, "/api/state", token)
        _get(app.port, "/api/state", token + "x")
        _get(app.port, "/api/nothing", token)
        httpx.post(
            f"http://127.0.0.1:{app.port}/api/state",
            headers={"Authorization": f"Bearer {token}"},
            trust_env=False,
        )
        with socket.create_connection(("127.0.0.1", app.port)) as wrong:
            wrong.sendall(f"NOT HTTP {token}\r\n\r\n".encode())
            wrong.recv(1000)
        app.end()
        written = app.rest()

    assert token not in written
    assert "canary" not in written
    assert "Traceback" not in written


def test_a_person_at_a_terminal_is_given_the_address_with_its_key(
    tmp_path: Path,
) -> None:
    with started(tmp_path, "--no-open", terminal=True) as app:
        served = _SERVED.search(app.said)
        assert served
        answer = _get(app.port, "/api/state", served[3])

    assert answer.status_code == 200


@pytest.mark.parametrize("by", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_it_ends_cleanly(tmp_path: Path, by: int) -> None:
    with started(tmp_path, "--no-open") as app:
        file = _private_file(app.said)
        assert file.exists()
        # With a connection still open, as a browser keeps one.
        with httpx.Client(trust_env=False) as browser:
            browser.get(f"http://127.0.0.1:{app.port}/")
            status = app.end(by)
        written = app.rest()

    assert status == 0, written
    assert "Traceback" not in written
    assert not file.exists()
    assert not file.parent.exists()


def test_it_listens_at_the_port_given(tmp_path: Path) -> None:
    port = urlsplit(nothing_listens()).port
    assert port

    with started(tmp_path, "--no-open", "--port", str(port)) as app:
        assert app.port == port
        assert _get(port, "/").status_code == 200


def _run(
    tmp_path: Path, *arguments: str, environment: Mapping[str, str] = {}
) -> "subprocess.CompletedProcess[str]":
    """A command that does not start a server, run to its end."""
    return subprocess.run(  # noqa: S603 - the command under test
        [SLM_OCR, "app", "--no-open", *arguments],
        capture_output=True,
        encoding="utf-8",
        env=_environment(tmp_path, environment),
        timeout=60,
        check=False,
    )


def test_a_port_that_is_taken_is_said(tmp_path: Path) -> None:
    with listening() as other:
        ran = _run(tmp_path, "--port", str(other.port))

    assert ran.returncode == 1
    assert ran.stderr.startswith(f"slm-ocr app: port {other.port} cannot be used: ")
    assert "Traceback" not in ran.stderr


@pytest.mark.parametrize("port", ["-1", "65536", "http"])
def test_a_port_that_is_none_is_refused(tmp_path: Path, port: str) -> None:
    ran = _run(tmp_path, f"--port={port}")

    assert ran.returncode == 2
    assert "Traceback" not in ran.stderr


@pytest.mark.parametrize("given", ["flag", "variable"])
def test_an_engine_elsewhere_is_refused_without_the_flag(
    tmp_path: Path, given: str
) -> None:
    url = "https://user:canary-password@engine.example:444/canary-path"
    ran = (
        _run(tmp_path, "--engine-url", url)
        if given == "flag"
        else _run(tmp_path, environment={"SLM_OCR_ENGINE_URL": url})
    )

    assert ran.returncode == 2
    assert "engine.example:444" in ran.stderr
    assert "--remote-engine" in ran.stderr
    assert "canary" not in ran.stdout + ran.stderr


def test_an_engine_elsewhere_is_taken_with_the_flag(tmp_path: Path) -> None:
    with started(
        tmp_path,
        "--no-open",
        "--remote-engine",
        "--engine-url",
        "http://engine.invalid:8000",
    ) as app:
        token = _token(_private_file(app.said))
        engine = json.loads(_get(app.port, "/api/state", token).content)["engine"]

    assert engine["on_this_computer"] is False
    assert engine["host"] == "engine.invalid:8000"


def test_the_engine_is_named_by_the_variable_too(tmp_path: Path) -> None:
    with listening(200) as engine:
        environment = {
            "SLM_OCR_ENGINE_URL": engine.url,
            "SLM_OCR_ENGINE_HEADERS": "Modal-Key: a-key",
        }
        with started(tmp_path, "--no-open", environment=environment) as app:
            token = _token(_private_file(app.said))
            found = _get(app.port, "/api/state", token).json()["engine"]

    assert found["state"] == "ready"
    assert engine.asked[0][1]["modal-key"] == "a-key"


def test_a_flag_wins_over_the_variable(tmp_path: Path) -> None:
    environment = {"SLM_OCR_ENGINE_URL": "http://elsewhere.invalid"}
    with started(
        tmp_path,
        "--no-open",
        "--engine-url",
        "http://127.0.0.1:9",
        environment=environment,
    ) as app:
        token = _token(_private_file(app.said))
        found = _get(app.port, "/api/state", token).json()["engine"]

    assert found["host"] == "127.0.0.1:9"


@pytest.mark.parametrize(
    ("arguments", "environment"),
    [
        (["--engine-url", "canary-not-a-url"], {}),
        ([], {"SLM_OCR_ENGINE_URL": "ftp://canary"}),
        ([], {"SLM_OCR_ENGINE_HEADERS": "canary-without-a-colon"}),
        (["--engine-header", "Authorization: canary"], {}),
        (["--no-open=canary"], {}),
        (["canary"], {}),
    ],
)
def test_a_wrong_setting_is_said_and_nothing_typed_is_repeated(
    tmp_path: Path, arguments: Sequence[str], environment: Mapping[str, str]
) -> None:
    ran = _run(tmp_path, *arguments, environment=environment)

    assert ran.returncode == 2
    assert "canary" not in ran.stdout + ran.stderr
    assert "Traceback" not in ran.stderr


def test_the_help_is_the_app_s(tmp_path: Path) -> None:
    ran = _run(tmp_path, "--help")

    assert ran.returncode == 0
    assert "--remote-engine" in ran.stdout
    assert ran.stdout.startswith("usage: slm-ocr app")


def test_it_runs_with_onnx_runtime_s_telemetry_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
    with pytest.raises(SystemExit):
        cli.main(["--help"])

    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"


# The same in this process, where coverage is measured.


def test_the_command_serves_opens_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened: list[str] = []
    statuses: list[int] = []

    def open_(address: str) -> bool:
        """Call the server as the opened browser would, then stop it."""
        opened.append(address)
        file = Path(url2pathname(urlsplit(address).path))
        served = _SERVED.search(file.read_text(encoding="utf-8"))
        assert served
        statuses.append(_get(int(served[1]), "/api/state", served[3]).status_code)
        os.kill(os.getpid(), signal.SIGINT)
        return True

    monkeypatch.setattr(webbrowser, "open", open_)
    monkeypatch.delenv("SLM_OCR_ENGINE_URL", raising=False)
    monkeypatch.delenv("SLM_OCR_ENGINE_HEADERS", raising=False)
    before = signal.getsignal(signal.SIGINT)

    assert cli.main([]) == 0

    assert statuses == [200]
    assert not Path(url2pathname(urlsplit(opened[0]).path)).exists()
    assert signal.getsignal(signal.SIGINT) is before
    assert "#token=" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "arguments",
    [
        ["--port", "http"],
        ["--unknown=canary"],
        ["--engine-url", "canary"],
        ["--engine-url", "http://elsewhere.invalid"],
    ],
)
def test_a_wrong_command_line_exits_2(
    arguments: list[str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SLM_OCR_ENGINE_HEADERS", raising=False)

    with pytest.raises(SystemExit) as exited:
        cli.main(arguments)

    assert exited.value.code == 2
    assert "canary" not in capsys.readouterr().err


def test_a_port_that_is_taken_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    with listening() as other:
        assert cli.main(["--port", str(other.port)]) == 1

    assert "cannot be used" in capsys.readouterr().err
