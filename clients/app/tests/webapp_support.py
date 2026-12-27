"""What the app's tests share: the server in a thread of the test, and calls to it
with any headers, a browser's or not."""

import http.client
import socket
import threading
import time
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import uvicorn
from starlette.types import Message, Receive, Scope, Send

from slm_ocr_app import server
from slm_ocr_app.engine import EngineAddress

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
    ) -> Answer:
        """One request with exactly these headers: ``Host`` as a browser sends it
        unless ``host`` says otherwise, and the token unless it is ``None``."""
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
            connection.endheaders()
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


@contextmanager
def running(
    engine: EngineAddress | None = None, *, web: Path = server.WEB
) -> Generator[Running]:
    """The app's server, as ``slm-ocr app`` runs it, on a free port."""
    listening = server.listen(0)
    port: int = listening.getsockname()[1]
    made = server.create_app(
        port=port,
        token=TOKEN,
        engine=engine or EngineAddress(nothing_listens()),
        web=web,
    )
    answered: list[tuple[str, str, int]] = []

    async def recording(scope: Scope, receive: Receive, send: Send) -> None:
        async def noted(message: Message) -> None:
            if message["type"] == "http.response.start":
                answered.append((scope["method"], scope["path"], message["status"]))
            await send(message)

        await made(scope, receive, noted)

    serving = uvicorn.Server(server.config(recording))
    thread = threading.Thread(target=serving.run, kwargs={"sockets": [listening]})
    thread.start()
    try:
        until = time.monotonic() + 10
        while not serving.started:
            assert thread.is_alive(), "the server ended as it started"
            assert time.monotonic() < until, "the server did not start"
            time.sleep(0.005)
        yield Running(port, answered)
    finally:
        serving.should_exit = True
        thread.join(10)
        listening.close()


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
) -> Generator[Listener]:
    """A server on this computer. Each path of ``pages`` answers with its type and
    content; every other with ``status``, ``headers`` and no body."""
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

    server_ = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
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
