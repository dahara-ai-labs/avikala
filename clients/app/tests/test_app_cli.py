"""``avikala app``: how it starts, what it says and opens, and how it ends. The
key of a start is in no log, address bar or process list (C313)."""

import contextlib
import hashlib
import json
import os
import shutil
import signal
import socket
import stat
import subprocess
import threading
import time
import webbrowser
from collections.abc import Mapping, Sequence
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import httpx
import pytest

pytest.importorskip(
    "termios", reason="the command is run and stopped here by POSIX means"
)


from avikala_app import cli
from opened_support import element, files, pdf, plain_pages, result_of
from webapp_support import (
    BIN,
    SERVED,
    environment_of,
    get,
    listening,
    nothing_listens,
    opened_with,
    private_file,
    started,
    token_in,
)


def test_it_serves_the_page_without_node(tmp_path: Path) -> None:
    assert shutil.which("node", path=str(BIN)) is None

    with started(tmp_path, "--no-open") as app:
        page = get(app.port, "/")
        token = token_in(private_file(app.said))
        state = get(app.port, "/api/state", token)

    assert "<title>Avikala</title>" in page.text
    assert state.json()["engine"]["host"] == "127.0.0.1:18080"
    assert not (tmp_path / "opened").exists()


def test_the_browser_isopened_with_through_a_file_only_the_user_can_read(
    tmp_path: Path,
) -> None:
    with started(tmp_path) as app:
        [address] = opened_with(tmp_path)
        assert urlsplit(address).scheme == "file"
        file = Path(url2pathname(urlsplit(address).path))
        mode = stat.S_IMODE(file.stat().st_mode)
        folder = stat.S_IMODE(file.parent.stat().st_mode)
        token = token_in(file)
        answer = get(app.port, "/api/state", token)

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
        opened_with(tmp_path)
        token = token_in(private_file(app.said))
        listed = subprocess.run(  # noqa: S603 - ps, on fixed arguments
            [ps, "-A", "-ww", "-o", "args="], capture_output=True, check=True
        ).stdout.decode(errors="replace")

    assert "avikala app" in listed
    assert token not in listed


def test_each_start_has_a_key_of_its_own(tmp_path: Path) -> None:
    tokens: list[str] = []
    for _ in range(2):
        with started(tmp_path, "--no-open") as app:
            tokens.append(token_in(private_file(app.said)))

    assert tokens[0] != tokens[1]


def test_what_is_written_where_no_person_reads_it_holds_no_key(
    tmp_path: Path,
) -> None:
    """Through calls that are answered, refused and not found."""
    secret = {"AVIKALA_ENGINE_HEADERS": "Modal-Secret: canary-engine-header"}
    with started(tmp_path, "--no-open", environment=secret) as app:
        file = private_file(app.said)
        token = token_in(file)
        get(app.port, "/")
        get(app.port, "/api/state", token)
        get(app.port, "/api/state", token + "x")
        get(app.port, "/api/nothing", token)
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
        served = SERVED.search(app.said)
        assert served
        answer = get(app.port, "/api/state", served[3])

    assert answer.status_code == 200


@pytest.mark.parametrize("by", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_it_ends_cleanly(tmp_path: Path, by: int) -> None:
    with started(tmp_path, "--no-open") as app:
        file = private_file(app.said)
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


@pytest.mark.parametrize("by", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_it_ends_quietly_while_a_request_waits(tmp_path: Path, by: int) -> None:
    def ask(port: int, token: str) -> None:
        with contextlib.suppress(httpx.HTTPError):
            get(port, "/api/state", token)

    with (
        listening(200, delay=30) as engine,
        started(tmp_path, "--no-open", "--engine-url", engine.url) as app,
    ):
        token = token_in(private_file(app.said))
        asking = threading.Thread(target=ask, args=(app.port, token))
        asking.start()
        until = time.monotonic() + 10
        while not engine.asked:
            assert time.monotonic() < until, "the engine was not asked"
            time.sleep(0.01)
        status = app.end(by)
        written = app.rest()
        asking.join()

    assert status == 0, written
    assert "Traceback" not in written


def test_a_hang_up_that_is_ignored_stays_ignored(tmp_path: Path) -> None:
    """As under ``nohup``."""
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        with started(tmp_path, "--no-open") as app:
            app.process.send_signal(signal.SIGHUP)
            time.sleep(0.5)

            assert app.process.poll() is None
            assert get(app.port, "/").status_code == 200
    finally:
        signal.signal(signal.SIGHUP, before)


def test_it_listens_at_the_port_given(tmp_path: Path) -> None:
    port = urlsplit(nothing_listens()).port
    assert port

    with started(tmp_path, "--no-open", "--port", str(port)) as app:
        assert app.port == port
        assert get(port, "/").status_code == 200


def _run(
    tmp_path: Path, *arguments: str, environment: Mapping[str, str] = {}
) -> "subprocess.CompletedProcess[str]":
    """A command that does not start a server, run to its end."""
    return subprocess.run(  # noqa: S603 - the command under test
        [str(BIN / "avikala"), "app", "--no-open", *arguments],
        capture_output=True,
        encoding="utf-8",
        env=environment_of(tmp_path, environment),
        timeout=60,
        check=False,
    )


def test_a_port_that_is_taken_is_said(tmp_path: Path) -> None:
    with listening() as other:
        ran = _run(tmp_path, "--port", str(other.port))

    assert ran.returncode == 1
    assert ran.stderr.startswith(f"avikala app: port {other.port} cannot be used: ")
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
        else _run(tmp_path, environment={"AVIKALA_ENGINE_URL": url})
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
        token = token_in(private_file(app.said))
        engine = json.loads(get(app.port, "/api/state", token).content)["engine"]

    assert engine["on_this_computer"] is False
    assert engine["host"] == "engine.invalid:8000"


def test_the_engine_is_named_by_the_variable_too(tmp_path: Path) -> None:
    with listening(200) as engine:
        environment = {
            "AVIKALA_ENGINE_URL": engine.url,
            "AVIKALA_ENGINE_HEADERS": "Modal-Key: a-key",
        }
        with started(tmp_path, "--no-open", environment=environment) as app:
            token = token_in(private_file(app.said))
            found = get(app.port, "/api/state", token).json()["engine"]

    assert found["state"] == "ready"
    assert engine.asked[0][1]["modal-key"] == "a-key"


def test_a_flag_wins_over_the_variable(tmp_path: Path) -> None:
    environment = {"AVIKALA_ENGINE_URL": "http://elsewhere.invalid"}
    with started(
        tmp_path,
        "--no-open",
        "--engine-url",
        "http://127.0.0.1:9",
        environment=environment,
    ) as app:
        token = token_in(private_file(app.said))
        found = get(app.port, "/api/state", token).json()["engine"]

    assert found["host"] == "127.0.0.1:9"


@pytest.mark.parametrize(
    ("arguments", "environment"),
    [
        (["--engine-url", "canary-not-a-url"], {}),
        ([], {"AVIKALA_ENGINE_URL": "ftp://canary"}),
        ([], {"AVIKALA_ENGINE_HEADERS": "canary-without-a-colon"}),
        (["--engine-header", "Authorization: canary"], {}),
        (["--no-open=canary"], {}),
        ([], {"AVIKALA_CONCURRENCY": "canary"}),
        (["--concurrency", "canary"], {}),
        (["--profile", "canary"], {}),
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
    assert ran.stdout.startswith("usage: avikala app")
    assert "AVIKALA_ENGINE_URL" in ran.stdout
    assert "{" + "ENGINE" not in ran.stdout
    for option in ("--forget", "--profile", "--model", "--concurrency"):
        assert option in ran.stdout
    # The engine's headers are no option: a command line can be read by others.
    assert "--engine-header" not in ran.stdout


def test_it_runs_with_onnx_runtime_s_telemetry_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
    with pytest.raises(SystemExit):
        cli.main(["--help"])

    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"


# The same in this process, where coverage is measured.


def _opening(
    monkeypatch: pytest.MonkeyPatch, opened: list[str], statuses: list[int]
) -> None:
    """Have ``cli.main`` stop by itself, once the browser it opens has asked."""

    def open_(address: str) -> bool:
        """Call the server as the opened browser would, then stop it."""
        opened.append(address)
        file = Path(url2pathname(urlsplit(address).path))
        served = SERVED.search(file.read_text(encoding="utf-8"))
        assert served
        statuses.append(get(int(served[1]), "/api/state", served[3]).status_code)
        os.kill(os.getpid(), signal.SIGINT)
        return True

    monkeypatch.setattr(webbrowser, "open", open_)


def test_the_command_serves_opens_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened: list[str] = []
    statuses: list[int] = []
    _opening(monkeypatch, opened, statuses)
    monkeypatch.delenv("AVIKALA_ENGINE_URL", raising=False)
    monkeypatch.delenv("AVIKALA_ENGINE_HEADERS", raising=False)
    before = signal.getsignal(signal.SIGINT)

    assert cli.main([]) == 0

    assert statuses == [200]
    assert not Path(url2pathname(urlsplit(opened[0]).path)).exists()
    assert signal.getsignal(signal.SIGINT) is before
    assert "#token=" not in capsys.readouterr().out


def test_the_headers_go_only_to_an_engine_that_was_named(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """At the default address is whatever happens to listen there."""
    statuses: list[int] = []
    _opening(monkeypatch, [], statuses)
    monkeypatch.delenv("AVIKALA_ENGINE_URL", raising=False)
    monkeypatch.setenv("AVIKALA_ENGINE_HEADERS", "Modal-Secret: canary-header")

    with listening(200) as engine:
        monkeypatch.setattr("avikala_app.engine.DEFAULT_URL", engine.url)
        assert cli.main([]) == 0

    assert statuses == [200]
    assert engine.asked
    for _, headers in engine.asked:
        assert "modal-secret" not in headers
    said = capsys.readouterr()
    [notice] = [
        line for line in said.err.splitlines() if "AVIKALA_ENGINE_HEADERS" in line
    ]
    assert "--engine-url" in notice
    assert "AVIKALA_ENGINE_URL" in notice
    everything = (said.out + said.err).lower()
    assert "canary" not in everything
    assert "modal-secret" not in everything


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
    monkeypatch.delenv("AVIKALA_ENGINE_HEADERS", raising=False)

    with pytest.raises(SystemExit) as exited:
        cli.main(arguments)

    assert exited.value.code == 2
    assert "canary" not in capsys.readouterr().err


def test_a_port_that_is_taken_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    with listening() as other:
        assert cli.main(["--port", str(other.port)]) == 1

    assert "cannot be used" in capsys.readouterr().err


# --- A document with its result ---


def _waited_for(port: int, token: str) -> dict[str, object]:
    until = time.monotonic() + 30
    while True:
        found = get(port, "/api/documents/opened", token).json()
        if found["state"] != "opening":
            return found
        assert time.monotonic() < until, "still opening"
        time.sleep(0.05)


def _document_processes() -> str:
    ps = shutil.which("ps")
    assert ps
    return subprocess.run(  # noqa: S603 - ps, on fixed arguments
        [ps, "-A", "-ww", "-o", "args="], capture_output=True, check=True
    ).stdout.decode(errors="replace")


@pytest.mark.parametrize("by", [signal.SIGINT, signal.SIGHUP])
def test_a_document_and_its_result_open_at_once(tmp_path: Path, by: int) -> None:
    document, result = files(tmp_path, plain_pages(2), [element(1)])
    with started(tmp_path, str(document), "--result", str(result), "--no-open") as app:
        private = private_file(app.said).read_text(encoding="utf-8")
        token = token_in(private_file(app.said))
        found = _waited_for(app.port, token)
        picture = get(app.port, "/api/documents/opened/pages/1/image", token)
        server = f"--server-pid={app.process.pid}"
        assert server in _document_processes()
        status = app.end(by)
        written = app.rest()

    # The page it opens at is the document's.
    assert f"#token={token}&amp;doc=opened" in private
    assert found["state"] == "finished"
    assert picture.status_code == 200
    assert status == 0, written
    assert "Traceback" not in written
    # The process that drew the page ends with the app.
    until = time.monotonic() + 10
    while server in _document_processes():
        assert time.monotonic() < until, "the document process is still running"
        time.sleep(0.05)


def _ask_for_picture(port: int, token: str, number: int) -> socket.socket:
    """Ask for a page's picture, and hand back the connection to read it from."""
    asking = socket.create_connection(("127.0.0.1", port), timeout=30)
    asking.sendall(
        f"GET /api/documents/opened/pages/{number}/image HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\n"
        "Connection: close\r\n\r\n".encode()
    )
    return asking


def _status(asking: socket.socket) -> int | None:
    """The status of the answer, or ``None`` where there is none."""
    with asking, contextlib.suppress(OSError):
        said = b""
        while chunk := asking.recv(65536):
            said += chunk
        if said.startswith(b"HTTP/1.1 "):
            return int(said[9:12])
    return None


def _large_pages(folder: Path) -> tuple[Path, Path]:
    """Sixty pages that each take a while to draw."""
    page = "/MediaBox [0 0 3000 4000]\n%%\n0.6 g 90 90 2000 900 re f"
    return files(folder, pdf([page] * 60), [])


@pytest.mark.parametrize("by", [signal.SIGINT, signal.SIGHUP])
def test_it_ends_quietly_while_pictures_wait(tmp_path: Path, by: int) -> None:
    """Asked for many large pages at once, and stopped with most still to draw."""
    document, result = _large_pages(tmp_path)
    with started(tmp_path, str(document), "--result", str(result), "--no-open") as app:
        token = token_in(private_file(app.said))
        _waited_for(app.port, token)
        asking = [_ask_for_picture(app.port, token, n) for n in range(1, 61)]
        time.sleep(0.3)
        status = app.end(by)
        written = app.rest()
        answered = [_status(one) for one in asking]

    assert status == 0, written
    assert "Traceback" not in written, written[-3000:]
    assert "Error" not in written, written[-3000:]
    # What had its turn was drawn; what was waiting was not.
    assert 200 in answered
    assert answered.count(200) < 30, answered


def test_a_picture_nobody_waits_for_any_more_is_not_drawn(tmp_path: Path) -> None:
    """Asked for and given up, as a fast scroll does: the page asked for next
    does not wait behind them."""
    document, result = _large_pages(tmp_path)
    with started(tmp_path, str(document), "--result", str(result), "--no-open") as app:
        token = token_in(private_file(app.said))
        _waited_for(app.port, token)

        def timed(number: int) -> float:
            began = time.monotonic()
            assert _status(_ask_for_picture(app.port, token, number)) == 200
            return time.monotonic() - began

        one = timed(1)
        for number in range(2, 59):
            _ask_for_picture(app.port, token, number).close()
        took = timed(60)
        app.end(signal.SIGINT)
        written = app.rest()

    assert "Traceback" not in written, written[-3000:]
    # Behind all of them it would take nearly sixty times one.
    assert took < 8 * one + 0.5, (took, one)


def test_why_a_document_is_not_opened_is_said_in_the_terminal(tmp_path: Path) -> None:
    document, result = files(tmp_path, plain_pages(1), [])
    result.write_bytes(result_of(plain_pages(2), []))
    with started(tmp_path, str(document), "--result", str(result), "--no-open") as app:
        _waited_for(app.port, token_in(private_file(app.said)))
        app.end()
        written = app.rest()

    assert "avikala app: not opened: The result describes 2 pages" in written


def test_a_result_needs_the_document_it_was_read_from(tmp_path: Path) -> None:
    ran = _run(tmp_path, "--result", "result.json")

    assert ran.returncode == 2
    assert "DOCUMENT" in ran.stderr


def test_a_document_to_read_that_is_not_there_stops_it(tmp_path: Path) -> None:
    ran = _run(tmp_path, str(tmp_path / "canary.pdf"))

    assert ran.returncode == 1
    assert ran.stderr.startswith("avikala app: the document cannot be opened: ")
    assert "canary" not in ran.stdout + ran.stderr


def test_a_document_given_is_opened_at_once_in_the_browser(tmp_path: Path) -> None:
    document = tmp_path / "given.pdf"
    document.write_bytes(plain_pages(1))
    hashed = hashlib.sha256(document.read_bytes()).hexdigest()
    kept = tmp_path / "kept"

    environment = {"AVIKALA_APP_DIR": str(kept)}
    with started(tmp_path, str(document), environment=environment) as app:
        [address] = opened_with(tmp_path)
        text = Path(url2pathname(urlsplit(address).path)).read_text(encoding="utf-8")
        token = token_in(Path(url2pathname(urlsplit(address).path)))
        until = time.monotonic() + 30
        found = get(app.port, f"/api/documents/{hashed}", token)
        while found.json()["state"] == "opening":
            assert time.monotonic() < until, found.json()
            time.sleep(0.05)
            found = get(app.port, f"/api/documents/{hashed}", token)
        app.end()

    assert f"&amp;doc={hashed}" in text
    assert found.status_code == 200
    assert found.json()["name"] == "given.pdf"
    assert (kept / hashed / "document").read_bytes() == document.read_bytes()


@pytest.mark.parametrize("missing", ["document", "result"])
def test_a_file_that_is_not_there_stops_it_before_it_starts(
    tmp_path: Path, missing: str
) -> None:
    document, result = files(tmp_path, plain_pages(1), [])
    {"document": document, "result": result}[missing].unlink()

    ran = _run(tmp_path, str(document), "--result", str(result))

    assert ran.returncode == 1
    assert ran.stderr.startswith(f"avikala app: the {missing} cannot be opened: ")
    assert "Traceback" not in ran.stderr
    assert ran.stdout == ""


def test_the_command_takes_a_document_in_this_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document, result = files(tmp_path, plain_pages(1), [])
    found: list[str] = []

    def open_(address: str) -> bool:
        file = Path(url2pathname(urlsplit(address).path))
        text = file.read_text(encoding="utf-8")
        served = SERVED.search(text)
        assert served
        found.append(_waited_for(int(served[1]), served[3])["name"])  # type: ignore[arg-type]
        os.kill(os.getpid(), signal.SIGINT)
        return True

    monkeypatch.setattr(webbrowser, "open", open_)
    monkeypatch.delenv("AVIKALA_ENGINE_HEADERS", raising=False)

    assert cli.main([str(document), "--result", str(result)]) == 0

    assert found == ["statement.pdf"]
    assert cli.main([str(tmp_path / "none.pdf"), "--result", str(result)]) == 1
