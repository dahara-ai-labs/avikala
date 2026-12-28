"""Other web sites, and other users of the computer, cannot reach the server
(C313), and every answer carries the policy of C312."""

import asyncio
import socket
from collections.abc import Generator

import pytest
from starlette.types import Message, Receive, Scope, Send

from avikala_app import server
from avikala_app.guards import Guard
from webapp_support import TOKEN, Running, running


@pytest.fixture(scope="module")
def app() -> Generator[Running]:
    with running() as serving:
        yield serving


def test_a_call_with_the_token_is_answered(app: Running) -> None:
    assert app.call().status == 200


def test_a_call_without_the_token_is_refused(app: Running) -> None:
    assert app.call(token=None).status == 401


@pytest.mark.parametrize(
    "token", ["", "wrong", TOKEN[:-1], TOKEN + "x", TOKEN.upper(), "é"]
)
def test_a_call_with_a_wrong_token_is_refused(app: Running, token: str) -> None:
    assert app.call(token=token).status == 401


@pytest.mark.parametrize(
    "authorization", [f"Basic {TOKEN}", TOKEN, f"bearer {TOKEN}", f"Bearer  {TOKEN}"]
)
def test_the_token_counts_only_as_a_bearer_s(app: Running, authorization: str) -> None:
    answer = app.call(token=None, headers=[("Authorization", authorization)])

    assert answer.status == 401


def test_two_authorization_headers_are_refused(app: Running) -> None:
    answer = app.call(headers=[("Authorization", "Bearer wrong")])

    assert answer.status == 401


@pytest.mark.parametrize("path", ["/api/state", "/api", "/api/nothing", "/nothing"])
def test_every_call_but_the_page_s_own_files_needs_the_token(
    app: Running, path: str
) -> None:
    assert app.call(path, token=None).status == 401


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "OPTIONS", "PATCH"])
def test_the_page_s_files_are_only_read(app: Running, method: str) -> None:
    assert app.call("/", method=method, token=None).status == 401
    assert app.call("/", method=method).status == 405


def test_the_page_s_own_files_need_no_token(app: Running) -> None:
    assert app.call("/", token=None).status == 200
    assert app.call("/shell.js", token=None).status == 200


@pytest.mark.parametrize(
    "host",
    [
        "localhost:{port}",
        "evil.example:{port}",
        "127.0.0.1.evil.example:{port}",
        "127.0.0.1",
        "127.0.0.1:{other}",
        "[::1]:{port}",
    ],
)
@pytest.mark.parametrize("path", ["/", "/api/state"])
def test_a_foreign_host_is_refused(app: Running, host: str, path: str) -> None:
    """A web site that points its own name at this computer keeps its own name in
    ``Host``."""
    answer = app.call(path, host=host.format(port=app.port, other=app.port + 1))

    assert answer.status == 421


@pytest.mark.parametrize(
    "origin",
    [
        "http://evil.example",
        "http://127.0.0.1:1",
        "https://127.0.0.1:{port}",
        "http://localhost:{port}",
        "null",
    ],
)
def test_a_call_from_a_foreign_origin_is_refused(app: Running, origin: str) -> None:
    answer = app.call(headers=[("Origin", origin.format(port=app.port))])

    assert answer.status == 403


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none"])
def test_a_call_that_is_not_same_origin_is_refused(app: Running, site: str) -> None:
    """``same-site`` is how a browser counts a page on another port of this
    computer."""
    answer = app.call(headers=[("Sec-Fetch-Site", site)])

    assert answer.status == 403


def test_a_browser_s_call_from_the_app_s_own_page_is_answered(app: Running) -> None:
    answer = app.call(
        headers=[("Origin", app.origin), ("Sec-Fetch-Site", "same-origin")]
    )

    assert answer.status == 200


def test_a_foreign_origin_beside_our_own_is_refused(app: Running) -> None:
    answer = app.call(
        headers=[("Origin", app.origin), ("Origin", "http://evil.example")]
    )

    assert answer.status == 403


POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
    "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'; require-trusted-types-for 'script'; "
    "trusted-types lit-html"
)

HEADERS = {
    "content-security-policy": POLICY,
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "cache-control": "no-store",
}


@pytest.mark.parametrize(
    ("path", "method", "token", "host", "status"),
    [
        ("/", "GET", TOKEN, None, 200),
        ("/", "HEAD", None, None, 200),
        ("/shell.js", "GET", None, None, 200),
        ("/api/state", "GET", TOKEN, None, 200),
        ("/api/state", "GET", None, None, 401),
        ("/api/state", "OPTIONS", None, None, 401),
        ("/api/state", "GET", TOKEN, "evil.example", 421),
        ("/api/nothing", "GET", TOKEN, None, 404),
        ("/api/state", "POST", TOKEN, None, 405),
    ],
)
def test_every_answer_has_the_policy_and_no_cors_header(
    app: Running,
    path: str,
    method: str,
    token: str | None,
    host: str | None,
    status: int,
) -> None:
    answer = app.call(
        path,
        method=method,
        token=token,
        host=host,
        headers=[("Access-Control-Request-Method", "GET")],
    )

    assert answer.status == status
    for name, value in HEADERS.items():
        assert answer.headers[name] == [value], name
    assert not [n for n in answer.headers if n.startswith("access-control-")]
    assert "server" not in answer.headers


@pytest.mark.parametrize(
    ("path", "content_type"),
    [
        ("/", "text/html; charset=utf-8"),
        ("/index.html", "text/html; charset=utf-8"),
        ("/shell.js", "text/javascript; charset=utf-8"),
        ("/vendor/lit-html/lit-html.js", "text/javascript; charset=utf-8"),
        ("/tokens.css", "text/css; charset=utf-8"),
        ("/fonts/redaction-latin-400-normal.woff2", "font/woff2"),
        ("/favicon.svg", "image/svg+xml"),
        ("/logo/logo-on-white.svg", "image/svg+xml"),
    ],
)
def test_a_file_of_the_page_has_its_type(
    app: Running, path: str, content_type: str
) -> None:
    """With ``nosniff`` a script or a style of another type is not run."""
    answer = app.call(path, token=None)

    assert answer.status == 200
    assert answer.headers["content-type"] == [content_type]


@pytest.mark.parametrize(
    "path",
    [
        "/../pyproject.toml",
        "/%2e%2e/pyproject.toml",
        "/..%2fpyproject.toml",
        "/fonts/../../server.py",
        "//etc/hosts",
        "/fonts",
        "/fonts/",
        "/server.py",
    ],
)
def test_nothing_but_the_page_s_files_is_served(app: Running, path: str) -> None:
    assert app.call(path, token=None).status == 401
    assert app.call(path).status == 404


def test_the_server_listens_on_127_0_0_1_alone() -> None:
    with server.listen(0) as listening:
        assert listening.getsockname()[0] == "127.0.0.1"
        assert listening.family == socket.AF_INET


def _other_address() -> str | None:
    """An IPv4 address of this computer that is not its loopback's. Connecting a
    datagram socket sends nothing; it only picks the address it would send from."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return None
        address: str = probe.getsockname()[0]
    return None if address.startswith("127.") else address


def test_the_server_cannot_be_reached_at_this_computer_s_other_addresses(
    app: Running,
) -> None:
    other = _other_address()
    if other is None:
        pytest.skip("this computer has no address but its loopback's")
    with pytest.raises(OSError, match=r"refused|timed out|unreachable"):
        socket.create_connection((other, app.port), timeout=2).close()
    with pytest.raises(OSError, match=r"refused|unreachable|assign"):
        socket.create_connection(("::1", app.port), timeout=2).close()


def test_a_web_socket_is_not_answered_and_reaches_nothing() -> None:
    reached: list[Scope] = []
    said: list[Message] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        reached.append(scope)

    async def receive() -> Message:
        return {"type": "websocket.connect"}

    async def send(message: Message) -> None:
        said.append(message)

    guard = Guard(inner, port=1, token=TOKEN, public=["/"])
    scope: Scope = {"type": "websocket", "path": "/", "headers": []}
    asyncio.run(guard(scope, receive, send))

    assert (reached, said) == ([], [])
