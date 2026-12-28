"""The server closes each connection whose client has gone, whatever it was doing
with it, and holds none when it ends. An app that runs all day must not gather
them."""

import socket
import time
from collections.abc import Callable

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from uvicorn.protocols.http.h11_impl import H11Protocol

from document_support import text_pages
from webapp_support import TOKEN, Running, running

_DOCUMENT = text_pages(1)


def _request(
    app: Running, length: int | None, body: bytes = b"", *, token: str = TOKEN
) -> bytes:
    """An upload that says it holds ``length`` bytes, of which ``body`` are sent."""
    head = [
        "POST /api/documents HTTP/1.1",
        f"Host: 127.0.0.1:{app.port}",
        f"Authorization: Bearer {token}",
    ]
    if length is None:
        head.append("Transfer-Encoding: chunked")
    else:
        head.append(f"Content-Length: {length}")
    return "\r\n".join([*head, "", ""]).encode() + body


def _until(holds: Callable[[], bool]) -> bool:
    stops = time.monotonic() + 30
    while not holds():
        if time.monotonic() > stops:
            return False
        time.sleep(0.02)
    return True


def _connected(app: Running) -> socket.socket:
    return socket.create_connection(("127.0.0.1", app.port), timeout=30)


def _chunk(content: bytes) -> bytes:
    return f"{len(content):x}\r\n".encode() + content + b"\r\n"


# What each client has sent when it goes: the request's head and part of its body.
_GONE: dict[str, Callable[[Running], bytes]] = {
    "nothing was sent": lambda app: b"",
    "half of the head": lambda app: _request(app, 10)[:20],
    "in the middle of an upload": lambda app: _request(
        app, len(_DOCUMENT), _DOCUMENT[:100]
    ),
    "before the answer": lambda app: _request(app, len(_DOCUMENT), _DOCUMENT),
    # Refused before its body is read, of which some still arrives.
    "refused for its length": lambda app: _request(app, 10**9),
    "refused for its length, with part of it": lambda app: _request(
        app, 10**9, b"x" * 1_000_000
    ),
    "refused for its key, with all of it": lambda app: _request(
        app,
        1_000_000,
        b"x" * 1_000_000,
        token="wrong",  # noqa: S106
    ),
    "refused for its key, with part of it": lambda app: _request(
        app,
        10**7,
        b"x" * 1_000_000,
        token="wrong",  # noqa: S106
    ),
    "in the middle of a chunked upload": lambda app: _request(
        app, None, _chunk(b"x" * 100_000)
    ),
}


@pytest.mark.parametrize("when", _GONE)
def test_a_connection_is_closed_once_its_client_has_gone(when: str) -> None:
    with running() as app:
        client = _connected(app)
        client.sendall(_GONE[when](app))
        held = _until(lambda: app.connections() == 1)
        client.close()

        assert held or when == "before the answer"
        assert _until(lambda: app.connections() == 0), app.connections()


def test_a_server_that_ends_holds_no_connection() -> None:
    with running() as app:
        idle = _connected(app)
        uploading = _connected(app)
        uploading.sendall(_request(app, len(_DOCUMENT), _DOCUMENT[:100]))
        refused = _connected(app)
        refused.sendall(_request(app, 10**9, b"x" * 1000))
        assert _until(lambda: app.connections() == 3)
    # ``running`` holds that none is left.
    for client in (idle, uploading, refused):
        client.close()


# What is refused before its body is read may get more of it afterwards, which
# nothing reads. The server must not keep such a connection for good: a client may
# go quiet, and its going may never reach the server.
@pytest.mark.parametrize(
    ("length", "token"), [(10**7, "wrong"), (10**9, TOKEN)], ids=["key", "length"]
)
def test_a_refused_client_that_stops_sending_is_let_go(length: int, token: str) -> None:
    with running() as app:
        client = _connected(app)
        client.sendall(_request(app, length, b"x" * 1000, token=token))
        assert client.recv(65536).startswith(b"HTTP/1.1 4")
        client.sendall(b"x" * 1000)

        assert _until(lambda: app.connections() == 0), app.connections()
        client.close()


def test_a_connection_that_the_ending_server_passed_over_is_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # As one that was accepted while the server went through those it holds.
    real, passed = H11Protocol.shutdown, set[H11Protocol]()

    def passes_over(self: H11Protocol) -> None:
        if self in passed:
            real(self)
        passed.add(self)

    monkeypatch.setattr(H11Protocol, "shutdown", passes_over)
    with running() as app:
        idle = _connected(app)
        assert _until(lambda: app.connections() == 1)
    # ``running`` holds that none is left.
    idle.close()
