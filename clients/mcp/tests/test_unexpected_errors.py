"""What the tool says and logs when a submission or a read of its job fails in a
way that HTTPX does not name: that a job may exist, or which job it is, and where
the error was raised, but never what the error holds. A transport of the test's
own raises them, so that nothing connects anywhere."""

import asyncio
import ssl
from pathlib import Path

import anyio
import httpx
import pytest

from mcp_calls import DOCUMENTS, FAST, call, texts
from mcp_targets import environment
from slm_ocr_mcp.target import Call, Deadline, Limits

_URL = "http://127.0.0.1:9"
_KEY = "canary-gateway-key"


def _write_document(workspace: Path) -> None:
    image = (DOCUMENTS / "image.png").read_bytes()
    (workspace / "document.png").write_bytes(image)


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
    _write_document(tmp_path)
    env = environment(str(tmp_path), _URL, AUTH="gateway", API_KEY=_KEY)
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.method)
        raise _raised(kind, f"{_KEY} {request.url} %PDF-")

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


@pytest.mark.parametrize("reading", [False, True], ids=["submission", "job read"])
def test_the_log_says_where_an_error_that_is_not_httpx_s_was_raised(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, reading: bool
) -> None:
    """A fault of a program can be found by its type, module and line. Its
    message, which can hold a part of the request, is not written."""
    _write_document(tmp_path)
    env = environment(str(tmp_path), _URL, AUTH="gateway", API_KEY=_KEY)

    def handler(request: httpx.Request) -> httpx.Response:
        if reading and request.method == "POST":
            return httpx.Response(202, json={"job_id": "made"})
        raise TypeError(f"{_KEY} {request.url} %PDF-")

    call(env, {"file_path": "document.png"}, transport=httpx.MockTransport(handler))

    line = handler.__code__.co_firstlineno + 3
    assert f"TypeError raised in {__name__}, line {line}" in caplog.messages
    logged = caplog.text
    assert _KEY not in logged
    assert "%PDF-" not in logged


def test_an_accepted_answer_too_deep_to_read_says_that_a_job_may_exist(
    tmp_path: Path,
) -> None:
    _write_document(tmp_path)
    env = environment(str(tmp_path), _URL, AUTH="none")
    deep = httpx.MockTransport(lambda _: httpx.Response(202, content=b"[" * 100_000))

    [result] = call(env, {"file_path": "document.png"}, transport=deep).results

    [message] = texts(result)
    assert message.startswith("The submission's outcome is unknown (")


def test_whatever_a_read_of_a_job_raises_names_the_job(tmp_path: Path) -> None:
    _write_document(tmp_path)
    env = environment(str(tmp_path), _URL, AUTH="gateway", API_KEY=_KEY)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(202, json={"job_id": "made"})
        raise ssl.SSLError(f"{_KEY} {request.url}")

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
