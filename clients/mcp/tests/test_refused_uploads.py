"""A submission that the perimeter answers while its document is still being sent
(#217): the answer is read, and what it says is done, whatever the size. The
stand-in answers once the headers are in, reads no more and closes, which resets
the connection, as the gateway of the Kubernetes target does."""

import socket
import ssl
import threading
from collections.abc import AsyncIterator, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest

from mcp_authority import authority_and_server
from mcp_calls import DOCUMENTS, FAST, Called, call, texts
from mcp_perimeter import Perimeter, Rule, perimeter
from mcp_targets import Memory, environment, memory
from slm_ocr_mcp.early_answer import read_while_sending
from slm_ocr_mcp.target import Limits

KEY = "canary-gateway-key"
# The sizes of the documents sent: a PNG, followed by zeros up to the size.
SIZES = {
    "3 KiB": 0,
    "64 KiB": 1 << 16,
    "1 MiB": 1 << 20,
    "5 MiB": 5 << 20,
    "10 MiB": 10 << 20,
}
# How long the stand-in waits after its answer before it closes, as Envoy does.
_CLOSES_AFTER = 0.3
_REFUSED = (
    "The target's perimeter refused the credentials (401). Check "
    "SLM_OCR_MCP_AUTH and the credential it sends. No job was made."
)


def _write_document(workspace: Path, size: int) -> None:
    image = (DOCUMENTS / "image.png").read_bytes()
    (workspace / "document.png").write_bytes(image.ljust(size, b"\0"))


@pytest.fixture(params=["http", "https"])
def scheme(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture
def target() -> Generator[Memory]:
    with memory() as served:
        yield served


@contextmanager
def _refusing(
    target: Memory, folder: Path, scheme: str, *rules: Rule
) -> Generator[tuple[Perimeter, dict[str, str]]]:
    """A perimeter of ``scheme`` with ``rules``, and the tool's settings for it."""
    context, settings = None, {"AUTH": "gateway", "API_KEY": KEY}
    if scheme == "https":
        authority, context = authority_and_server(folder)
        settings["CA_FILE"] = str(authority)
    with perimeter(
        target.url, {"Authorization": f"Bearer {KEY}"}, tls=context
    ) as stand_in:
        stand_in.rules.extend(rules)
        yield stand_in, dict(environment(str(folder), stand_in.url, **settings))


def _parse(env: dict[str, str], **server: Any) -> Called:
    return call(env, {"file_path": "document.png"}, **server)


@pytest.mark.parametrize("size", SIZES)
def test_a_429_is_read_and_the_document_sent_again(
    tmp_path: Path, target: Memory, scheme: str, size: str
) -> None:
    _write_document(tmp_path, SIZES[size])
    refusal = Rule(
        "POST", status=429, headers={"retry-after": "0"}, early=_CLOSES_AFTER
    )
    with _refusing(target, tmp_path, scheme, refusal) as (stand_in, env):
        called = _parse(env)

        assert len(stand_in.made("POST")) == 2
    [result] = called.results
    assert not result.is_error, texts(result)
    assert target.jobs == 1
    said = [message for _, message in called.progress]
    assert "the perimeter limits the rate of requests (429); submitting again" in said


@pytest.mark.parametrize("size", SIZES)
def test_a_401_is_told_as_a_key_problem(
    tmp_path: Path, target: Memory, scheme: str, size: str
) -> None:
    _write_document(tmp_path, SIZES[size])
    refusal = Rule("POST", status=401, early=_CLOSES_AFTER)
    with _refusing(target, tmp_path, scheme, refusal) as (stand_in, env):
        [result] = _parse(env).results

        assert len(stand_in.requests) == 1
    assert texts(result) == [_REFUSED]
    assert target.jobs == 0


def test_a_503_that_made_no_job_is_read_too(
    tmp_path: Path, target: Memory, scheme: str
) -> None:
    _write_document(tmp_path, SIZES["10 MiB"])
    body = {"code": "service_unavailable"}
    refusal = Rule("POST", status=503, body=body, early=_CLOSES_AFTER)
    with _refusing(target, tmp_path, scheme, refusal) as (stand_in, env):
        [result] = _parse(env).results

        assert len(stand_in.made("POST")) == 2
    assert not result.is_error, texts(result)
    assert target.jobs == 1


@pytest.mark.parametrize("size", ["3 KiB", "10 MiB"])
def test_a_connection_closed_with_no_answer_leaves_the_outcome_unknown(
    tmp_path: Path, target: Memory, scheme: str, size: str
) -> None:
    _write_document(tmp_path, SIZES[size])
    closed = Rule("POST", early=_CLOSES_AFTER)
    with _refusing(target, tmp_path, scheme, closed) as (stand_in, env):
        [result] = _parse(env).results

        # Not sent again: a job may exist.
        assert len(stand_in.requests) == 1
    [message] = texts(result)
    assert message.startswith("The submission's outcome is unknown (")
    assert "a job may exist" in message


def test_an_answer_from_a_server_that_reads_on_is_used(
    tmp_path: Path, target: Memory, scheme: str
) -> None:
    """It answers, ends its sending side and reads the rest of the document,
    so the send ends as usual, or as a connection that the answer closed."""
    _write_document(tmp_path, SIZES["10 MiB"])
    refusal = Rule("POST", status=401, early=0.0, lingers=True)
    with _refusing(target, tmp_path, scheme, refusal) as (stand_in, env):
        [result] = _parse(env).results

        assert len(stand_in.requests) == 1
    assert texts(result) == [_REFUSED]


@pytest.mark.parametrize("answer", [429, None])
def test_an_answer_is_used_when_the_send_ends_by_its_time_limit(
    tmp_path: Path, target: Memory, scheme: str, answer: int | None
) -> None:
    """A server that answers, reads no more and does not close: the send stops
    at its time limit between bytes, and the answer is still the one acted on.
    With no answer, the outcome is unknown."""
    _write_document(tmp_path, SIZES["10 MiB"])
    silent = Rule("POST", status=answer, headers={"retry-after": "0"}, early=3.0)
    with _refusing(target, tmp_path, scheme, silent) as (stand_in, env):
        [result] = _parse(env, limits=Limits(write=0.5), pacing=FAST).results

        attempts = len(stand_in.made("POST"))
    if answer is None:
        assert attempts == 1
        [message] = texts(result)
        assert message.startswith("The submission's outcome is unknown (WriteTimeout)")
    else:
        assert attempts == 2
        assert not result.is_error, texts(result)


@pytest.mark.parametrize("answer", [401, None])
def test_a_send_that_fails_once_the_stream_has_ended_is_a_failed_send(
    tmp_path: Path, target: Memory, scheme: str, answer: int | None
) -> None:
    """The server ends its side while the first part of a body is being sent.
    Under TLS the write of the next part then fails with an error that httpcore
    does not know, which has to reach the client as a send that failed."""
    authority, context = None, None
    if scheme == "https":
        authority, context = authority_and_server(tmp_path)
    ended = Rule("POST", status=answer, early=0.5, lingers=True)

    async def parts() -> AsyncIterator[bytes]:
        yield bytes(SIZES["10 MiB"])
        yield b"and more"

    async def post(url: str) -> object:
        trusted = ssl.create_default_context(cafile=authority)
        async with httpx.AsyncClient(verify=trusted, trust_env=False) as client:
            try:
                response = await client.post(
                    f"{url}/v1/jobs",
                    content=parts(),
                    extensions={"trace": read_while_sending},
                )
            except httpx.TransportError as error:
                return error
        return response.status_code

    with perimeter(target.url, tls=context) as stand_in:
        stand_in.rules.append(ended)
        found = anyio.run(post, stand_in.url)

    if answer is None:
        assert isinstance(found, httpx.TransportError), found
    else:
        assert found == answer


@contextmanager
def _connect_proxy() -> Generator[str]:
    """An HTTP proxy that only tunnels, as a ``CONNECT`` asks."""
    listener = socket.create_server(("127.0.0.1", 0))

    def relay(source: socket.socket, sink: socket.socket) -> None:
        try:
            while data := source.recv(65536):
                sink.sendall(data)
        except OSError:
            pass
        finally:
            sink.close()

    def serve() -> None:
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            asked = b""
            while b"\r\n\r\n" not in asked:
                asked += client.recv(65536)
            host, port = asked.split()[1].decode().split(":")
            server = socket.create_connection((host, int(port)))
            client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            for ends in ((client, server), (server, client)):
                threading.Thread(target=relay, args=ends, daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        listener.close()


def test_an_early_answer_is_read_through_a_proxy(
    tmp_path: Path, target: Memory
) -> None:
    """The tool uses a proxy of the environment for a target off this machine, so
    the connection it reads is then the one inside the proxy's tunnel."""
    authority, context = authority_and_server(tmp_path)
    refusal = Rule("POST", status=401, early=_CLOSES_AFTER)

    async def post(url: str, proxy: str) -> int:
        trusted = ssl.create_default_context(cafile=authority)
        async with httpx.AsyncClient(verify=trusted, proxy=proxy) as client:
            response = await client.post(
                f"{url}/v1/jobs",
                content=bytes(SIZES["10 MiB"]),
                extensions={"trace": read_while_sending},
            )
        return response.status_code

    with perimeter(target.url, tls=context) as stand_in, _connect_proxy() as proxy:
        stand_in.rules.append(refusal)

        assert anyio.run(post, stand_in.url, proxy) == 401
