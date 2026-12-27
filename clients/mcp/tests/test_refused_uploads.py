"""A submission that the perimeter answers while its document is still being sent
(#217): the answer is read, and what it says is done, whatever the size. The
stand-in answers once the headers are in, reads no more and closes, which resets
the connection, as the gateway of the Kubernetes target does."""

import asyncio
import ssl
from collections.abc import Generator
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
from slm_ocr_mcp.target import Call, Deadline, Limits

KEY = "canary-gateway-key"
# The sizes of the documents sent: a PNG, followed by zeros up to the size.
SIZES = {"3 KiB": 0, "10 MiB": 10 << 20}
# How long the stand-in waits after its answer before it closes, as Envoy does.
_CLOSES_AFTER = 0.3
# For a transport that answers by itself, so that nothing connects to it.
_URL = "http://127.0.0.1:9"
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


def test_a_429_for_a_small_document_is_read_and_it_is_sent_again(
    tmp_path: Path, target: Memory, scheme: str
) -> None:
    _write_document(tmp_path, SIZES["3 KiB"])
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


def test_a_401_for_a_small_document_is_told_as_a_key_problem(
    tmp_path: Path, target: Memory, scheme: str
) -> None:
    _write_document(tmp_path, SIZES["3 KiB"])
    refusal = Rule("POST", status=401, early=_CLOSES_AFTER)
    with _refusing(target, tmp_path, scheme, refusal) as (stand_in, env):
        [result] = _parse(env).results

        assert len(stand_in.requests) == 1
    assert texts(result) == [_REFUSED]
    assert target.jobs == 0


def test_a_503_for_a_small_document_that_made_no_job_is_read(
    tmp_path: Path, target: Memory, scheme: str
) -> None:
    _write_document(tmp_path, SIZES["3 KiB"])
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


@pytest.mark.parametrize("size", ["3 KiB", "10 MiB"])
def test_a_server_that_ends_its_side_with_no_answer_leaves_the_outcome_unknown(
    tmp_path: Path, target: Memory, scheme: str, size: str
) -> None:
    _write_document(tmp_path, SIZES[size])
    ended = Rule("POST", early=_CLOSES_AFTER, lingers=True)
    with _refusing(target, tmp_path, scheme, ended) as (stand_in, env):
        [result] = _parse(env).results

        assert len(stand_in.requests) == 1
    [message] = texts(result)
    assert message.startswith("The submission's outcome is unknown (")


@pytest.mark.parametrize("size", ["3 KiB", "10 MiB"])
def test_bytes_that_are_not_tls_leave_the_outcome_unknown(
    tmp_path: Path, target: Memory, size: str
) -> None:
    """The TLS layer's own error is one that the client lets through as it is."""
    _write_document(tmp_path, SIZES[size])
    garbled = Rule("POST", garbled=True)
    with _refusing(target, tmp_path, "https", garbled) as (stand_in, env):
        [result] = _parse(env).results

        assert len(stand_in.requests) == 1
    [message] = texts(result)
    assert message.startswith("The submission's outcome is unknown (")


# What a transport, or anything under it, may raise that HTTPX does not map.
_UNMAPPED = [ssl.SSLError, anyio.EndOfStream, RuntimeError, ExceptionGroup]


def _raised(kind: type[BaseException], said: str) -> BaseException:
    if kind is ExceptionGroup:
        return ExceptionGroup(said, [RuntimeError(said)])
    return kind(said)


@pytest.mark.parametrize("kind", _UNMAPPED)
def test_whatever_a_submission_raises_says_that_a_job_may_exist(
    tmp_path: Path, kind: type[BaseException]
) -> None:
    """The message names the type of the error and nothing that it holds, which
    can be a part of the request."""
    _write_document(tmp_path, SIZES["3 KiB"])
    env = environment(str(tmp_path), _URL, AUTH="gateway", API_KEY=KEY)
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.method)
        raise _raised(kind, f"{KEY} {request.url} %PDF-")

    [result] = call(
        env, {"file_path": "document.png"}, transport=httpx.MockTransport(handler)
    ).results

    assert result.is_error
    assert texts(result) == [
        f"The submission's outcome is unknown ({kind.__name__}): a job may exist on "
        "the target, so the document was not sent again. Calling parse_document "
        "again submits it anew."
    ]
    assert sent == ["POST"]


def test_an_accepted_answer_too_deep_to_read_says_that_a_job_may_exist(
    tmp_path: Path,
) -> None:
    _write_document(tmp_path, SIZES["3 KiB"])
    env = environment(str(tmp_path), _URL, AUTH="none")
    deep = httpx.MockTransport(lambda _: httpx.Response(202, content=b"[" * 100_000))

    [result] = call(env, {"file_path": "document.png"}, transport=deep).results

    [message] = texts(result)
    assert message.startswith("The submission's outcome is unknown (")


def test_whatever_a_read_of_a_job_raises_names_the_job(tmp_path: Path) -> None:
    _write_document(tmp_path, SIZES["3 KiB"])
    env = environment(str(tmp_path), _URL, AUTH="gateway", API_KEY=KEY)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(202, json={"job_id": "made"})
        raise ssl.SSLError(f"{KEY} {request.url}")

    [result] = call(
        env, {"file_path": "document.png"}, transport=httpx.MockTransport(handler)
    ).results

    assert texts(result) == ["A read of job made failed: SSLError."]


def test_a_cancellation_is_not_told_as_an_outcome() -> None:
    cancellation = asyncio.CancelledError

    def handler(request: httpx.Request) -> httpx.Response:
        raise cancellation

    async def submit() -> None:
        async def report(message: str) -> None: ...

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            made = Call(
                client,
                _URL,
                limits=Limits(),
                pacing=FAST,
                deadline=Deadline(5),
                report=report,
                secrets=(),
            )
            await made.submit(b"%PDF-")

    with pytest.raises(cancellation):
        anyio.run(submit)
