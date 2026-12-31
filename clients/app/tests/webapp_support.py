"""What the app's tests share: the server in a thread of the test, and calls to it
with any headers, a browser's or not."""

import asyncio
import http.client
import json
import os
import re
import select
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import uvicorn
from starlette.types import Message, Receive, Scope, Send

from avikala.local.engine import Local
from avikala_app import downloads, files, findings, language, reading, server
from avikala_app.engine import EngineAddress, read_settings
from avikala_app.sources.library import Limits
from avikala_app.sources.opened import Files
from avikala_app.sources.recording import SAMPLES
from standin_engine import MODEL

_LIMITS = Limits()

# Stands for the key of one start of the app.
TOKEN = "test-token-that-is-in-no-real-run-0123456789"  # noqa: S105


@dataclass(frozen=True)
class Answer:
    status: int
    # By name in lower case; every header of that name.
    headers: dict[str, list[str]]
    body: bytes


@dataclass(frozen=True)
class Running:
    port: int
    # The method, path and status of each request answered, in order.
    answered: list[tuple[str, str, int]]
    # Each request's path, query and headers, as the server received them.
    received: list[tuple[str, str, dict[str, str]]]
    # How many connections the server holds open.
    connections: Callable[[], int] = lambda: 0

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def call(
        self,
        path: str = "/api/state",
        *,
        method: str = "GET",
        host: str | None = None,
        token: str | None = TOKEN,
        headers: Sequence[tuple[str, str]] = (),
        body: bytes | None = None,
    ) -> Answer:
        """One request with exactly these headers: ``Host`` as a browser sends it
        unless ``host`` says otherwise, and the token unless it is ``None``. A
        ``body`` is sent with its length."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.putrequest(
                method, path, skip_host=True, skip_accept_encoding=True
            )
            connection.putheader("Host", host or f"127.0.0.1:{self.port}")
            if token is not None:
                connection.putheader("Authorization", f"Bearer {token}")
            for name, value in headers:
                connection.putheader(name, value)
            if body is not None:
                connection.putheader("Content-Length", str(len(body)))
            connection.endheaders(body)
            response = connection.getresponse()
            found: dict[str, list[str]] = {}
            for name, value in response.getheaders():
                found.setdefault(name.lower(), []).append(value)
            return Answer(response.status, found, response.read())
        finally:
            connection.close()


def nothing_listens() -> str:
    """The address of a port of this computer at which nothing listens."""
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{taken.getsockname()[1]}"


async def _serve(serving: uvicorn.Server, listening: socket.socket) -> None:
    """Serve until told to end, and close what that ending passed over.

    uvicorn goes through the connections it holds once, and one that was accepted
    just then is not among them: a browser may open one at any moment, and nothing
    would close it. It is closed here as the others were, so that what is left
    after this is what the server itself does not let go of.
    """
    await serving.serve(sockets=[listening])
    held = serving.server_state.connections
    for _ in range(40):
        await asyncio.sleep(0.05)  # What was just accepted is made meanwhile.
        for one in list(held):
            if not one.transport.is_closing():
                one.shutdown()
        if not held:
            break


# So many of the last requests are told of a test that fails.
_TOLD = 60


def _told(
    answered: list[tuple[str, str, int]],
    received: list[tuple[str, str, dict[str, str]]],
) -> list[str]:
    """The paths that the server received and what it answered, without their
    headers, which hold the key."""
    return [
        f"the server received {len(received)} requests and answered {len(answered)}",
        *(
            f"received: {path}{'?' if query else ''}{query}"
            for path, query, _ in received[-_TOLD:]
        ),
        *(
            f"answered: {method} {path} {status}"
            for method, path, status in answered[-_TOLD:]
        ),
    ]


@contextmanager
def running(
    engine: EngineAddress | None = None,
    *,
    web: Path = server.WEB,
    opened: tuple[Path, Path] | None = None,
    at_port: int = 0,
    token: str = TOKEN,
    folder: Path | None = None,
    flags: Mapping[str, str] = {},
    given: Path | None = None,
    forget: bool = False,
    command: Sequence[str] = reading.COMMAND,
    limits: Limits = _LIMITS,
    say: Callable[[str], None] = lambda line: None,
    local: Local | None = None,
    checks: findings.Checks | None = None,
    check_time_limit: float = findings.TIME_LIMIT,
    language_command: tuple[str, ...] = language.COMMAND,
    language_time_limit: float = language.TIME_LIMIT,
    # A test waits for the letters, however loaded the machine, unless it is
    # about their coming late.
    language_wait: float = 60.0,
    how_sure: bool | None = None,
    files_command: tuple[str, ...] = files.COMMAND,
    files_time_limit: float = downloads.TIME_LIMIT,
    samples: Path | None = None,
) -> Generator[Running]:
    """The app's server, as ``avikala app`` runs it, on a free port unless one is
    given. It keeps what it takes in under ``folder``, or in a folder that is
    removed afterwards, and reads with the settings of ``flags``."""
    address = engine or EngineAddress(nothing_listens())
    # Before the socket, which a wrong setting would leave open.
    settings = read_settings(address, {}, flags, local)
    listening = server.listen(at_port)
    port: int = listening.getsockname()[1]
    removed = None
    if folder is None:
        removed = tempfile.TemporaryDirectory(prefix="avikala-app-test-")
        folder = Path(removed.name) / "kept"
    made = server.create_app(
        port=port,
        token=token,
        engine=address,
        folder=folder,
        settings=settings,
        given=given,
        forget=forget,
        reading_command=command,
        limits=limits,
        web=web,
        opened=None if opened is None else Files(*opened),
        say=say,
        local=local,
        checks=checks,
        check_time_limit=check_time_limit,
        language_command=language_command,
        language_time_limit=language_time_limit,
        language_wait=language_wait,
        how_sure=how_sure,
        files_command=files_command,
        files_time_limit=files_time_limit,
        samples=samples or SAMPLES,
    )
    answered: list[tuple[str, str, int]] = []
    received: list[tuple[str, str, dict[str, str]]] = []

    async def recording(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await made(scope, receive, send)
            return
        sent = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        received.append((scope["path"], scope["query_string"].decode(), sent))

        async def noted(message: Message) -> None:
            if message["type"] == "http.response.start":
                answered.append((scope["method"], scope["path"], message["status"]))
            await send(message)

        await made(scope, receive, noted)

    serving = uvicorn.Server(server.config(recording))
    thread = threading.Thread(
        target=asyncio.run,
        args=(_serve(serving, listening),),
        kwargs={"loop_factory": serving.config.get_loop_factory()},
    )
    thread.start()
    try:
        until = time.monotonic() + 10
        while not serving.started:
            assert thread.is_alive(), "the server ended as it started"
            assert time.monotonic() < until, "the server did not start"
            time.sleep(0.005)
        connections = serving.server_state.connections
        yield Running(port, answered, received, lambda: len(connections))
    except BaseException:
        # What a failed test's server had: of a page that did not load, whether
        # it was asked for and what was answered.
        print(*_told(answered, received), sep="\n")
        raise
    finally:
        serving.should_exit = True
        thread.join(30)
        listening.close()
        if removed is not None:
            removed.cleanup()
    # Not in ``finally``: a test that failed says why it did.
    assert not serving.server_state.connections, "the server left connections open"


@dataclass(frozen=True)
class Listener:
    """A server of the test's own that answers as it is told and keeps what it
    was asked: an engine, or a host that nothing may reach."""

    url: str
    port: int
    # Each request's path and its headers, by name in lower case.
    asked: list[tuple[str, dict[str, str]]]


@contextmanager
def listening(
    status: int = 200,
    *,
    headers: Sequence[tuple[str, str]] = (),
    delay: float = 0.0,
    pages: dict[str, tuple[str, str]] | None = None,
    port: int = 0,
    models: Sequence[str] = (MODEL,),
) -> Generator[Listener]:
    """A server on this computer. Each path of ``pages`` answers with its type and
    content; every other with ``status``, ``headers`` and no body. One that
    answers 200 lists ``models``, as an engine does."""
    listed = json.dumps({"data": [{"id": name} for name in models]})
    if status == 200:
        pages = {"/v1/models": ("application/json", listed), **(pages or {})}
    asked: list[tuple[str, dict[str, str]]] = []
    stopped = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
            stopped.wait(delay)
            page = (pages or {}).get(self.path)
            self.send_response(200 if page else status)
            if page:
                self.send_header("Content-Type", page[0])
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(page[1]) if page else 0))
            self.end_headers()
            if page:
                self.wfile.write(page[1].encode())

        do_POST = do_GET  # noqa: N815 - the names the server calls
        do_OPTIONS = do_GET  # noqa: N815

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass

    server_ = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server_.serve_forever, args=(0.01,))
    thread.start()
    try:
        port = server_.server_port
        yield Listener(f"http://127.0.0.1:{port}", port, asked)
    finally:
        stopped.set()
        server_.shutdown()
        thread.join()
        server_.server_close()


# --- The command, as a person runs it ---

BIN = Path(sys.executable).parent
AVIKALA = str(BIN / "avikala")
SERVED = re.compile(r"http://127\.0\.0\.1:(\d+)/(#token=([A-Za-z0-9_-]+))?")


def environment_of(tmp_path: Path, extra: Mapping[str, str] = {}) -> dict[str, str]:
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
    if terminal:
        # Not at the top: Windows has no terminals of this kind, and what else is
        # here is for every system.
        import pty

        read, write = pty.openpty()
    else:
        read, write = os.pipe()
    process = subprocess.Popen(  # noqa: S603 - the command under test
        [AVIKALA, "app", *arguments],
        stdin=subprocess.DEVNULL,
        stdout=write,
        stderr=write,
        env=environment_of(tmp_path, environment),
    )
    os.close(write)
    try:
        said = _read_until(read, "Ctrl-C")
        served = SERVED.search(said)
        assert served, said
        yield Started(process, said, int(served[1]), read)
    finally:
        process.kill()
        process.wait()
        os.close(read)


def private_file(said: str) -> Path:
    named = re.search(r"(\S+open\.html)", said)
    assert named, said
    return Path(named[1])


def token_in(file: Path) -> str:
    found = re.search(r"#token=([A-Za-z0-9_-]+)", file.read_text(encoding="utf-8"))
    assert found
    return found[1]


def get(port: int, path: str, token: str | None = None) -> httpx.Response:
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}
    return httpx.get(f"http://127.0.0.1:{port}{path}", headers=headers, trust_env=False)


def opened_with(tmp_path: Path) -> list[str]:
    until = time.monotonic() + 10
    while not (tmp_path / "opened").exists():
        assert time.monotonic() < until, "no browser was opened"
        time.sleep(0.02)
    time.sleep(0.1)
    return (tmp_path / "opened").read_text(encoding="utf-8").splitlines()
