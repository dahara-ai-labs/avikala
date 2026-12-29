"""``AvikalaLoader`` reading through a server (C404, C413 to C417), against the
in-memory implementation of the contract and the MCP tool's stand-in for a
target's perimeter."""

import asyncio
import contextlib
import logging
import os
import pickle
import signal
import socket
import sys
import threading
import time
import traceback
from collections.abc import Awaitable, Callable, Generator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest
from langchain_core.documents import Document
from mcp import Client

from avikala.local.engine import Local
from avikala.pipeline.parsing import ParseOutcome, Pipeline
from avikala.result import SCHEMA_VERSION
from avikala_contract.outcomes import Outcome
from avikala_mcp.server import build_server
from avikala_mcp.settings import load_settings
from avikala_mcp.target import Pacing
from langchain_avikala import (
    AvikalaLoader,
    DocumentNotReadError,
    LoaderSetupError,
    _server,
)
from langchain_support import (
    MODES,
    Engines,
    broken_pdf,
    eventually,
    pdf,
    result_of,
)
from mcp_calls import call
from mcp_perimeter import Perimeter, Rule, authority_in, perimeter
from mcp_targets import Memory, environment, memory
from test_langchain_package import run

KEY = "canary-gateway-key"
MODAL_KEY = "canary-modal-id"
MODAL_SECRET = "canary-modal-secret"  # noqa: S105 - not a secret
UNAVAILABLE = {"title": "x", "status": 503, "code": "service_unavailable"}
FAST = _server.Pacing(first=0.05, growth=1.5, longest=0.2)


@pytest.fixture(autouse=True)
def process(monkeypatch: pytest.MonkeyPatch) -> None:
    """A process that has asked no server yet, with the gateway's key and fast
    polls, whatever the environment the tests run in holds."""
    for name in list(os.environ):
        if name.startswith("AVIKALA_LANGCHAIN_") or name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("AVIKALA_LANGCHAIN_API_KEY", KEY)
    monkeypatch.setattr(_server, "jobs", _server.Jobs())
    monkeypatch.setattr(_server, "PACING", FAST)


@pytest.fixture
def target() -> Generator[Memory]:
    with memory() as served:
        yield served


@pytest.fixture
def gateway(target: Memory) -> Generator[Perimeter]:
    with perimeter(target.url, {"Authorization": f"Bearer {KEY}"}) as stand_in:
        yield stand_in


@pytest.fixture
def document(tmp_path: Path) -> str:
    return pdf(tmp_path, "a.pdf")


@dataclass
class Sent:
    """What the clients of the loads and calls of a test have sent."""

    refuse: int = 0
    """The submissions still to fail for want of a connection."""

    submissions: int = 0
    """Attempts to submit, those that reached nobody too."""

    open: int = 0
    """Transports that have not been closed."""

    timeouts: list[tuple[str, object]] = field(default_factory=list[tuple[str, object]])


class _Counted(httpx.AsyncHTTPTransport):
    def __init__(self, sent: Sent) -> None:
        super().__init__(trust_env=False)
        self._sent = sent
        self._counted = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not self._counted:
            self._counted = True
            self._sent.open += 1
        self._sent.timeouts.append((request.method, request.extensions["timeout"]))
        if request.method == "POST":
            self._sent.submissions += 1
            if self._sent.refuse:
                self._sent.refuse -= 1
                raise httpx.ConnectError("refused")
        return await super().handle_async_request(request)

    async def __aexit__(self, *raised: Any) -> None:
        # How a client that is used as a context closes its transport.
        self._closed()
        await super().__aexit__(*raised)

    async def aclose(self) -> None:
        self._closed()
        await super().aclose()

    def _closed(self) -> None:
        if self._counted:
            self._counted = False
            self._sent.open -= 1


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Sent:
    counted = Sent()
    monkeypatch.setattr(_server, "transport", lambda: _Counted(counted))
    return counted


def loader(stand_in: Perimeter | Memory, sources: Any, **named: Any) -> AvikalaLoader:
    named.setdefault("auth", "gateway")
    return AvikalaLoader(sources, server=stand_in.url, **named)


def load(how: str, found: AvikalaLoader) -> list[Document]:
    return found.load() if how == "load" else asyncio.run(found.aload())


def assert_nothing_left() -> None:
    names = [thread.name for thread in threading.enumerate()]
    assert not [name for name in names if name.startswith("langchain-avikala-server")]


# What a server reads is given as what is read here.


@pytest.mark.skipif(sys.platform == "win32", reason="there is no local engine")
@pytest.mark.parametrize("how", ["load", "aload"])
@pytest.mark.parametrize("mode", MODES)
def test_a_server_s_reading_gives_the_pieces_that_one_here_gives(
    engines: Engines,
    local: Local,
    target: Memory,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    how: str,
) -> None:
    path = pdf(tmp_path, "report.pdf", pages=2)
    outcomes: list[ParseOutcome] = []
    parse = Pipeline.parse

    async def kept(self: Pipeline, data: bytes) -> ParseOutcome:
        outcomes.append(await parse(self, data))
        return outcomes[-1]

    monkeypatch.setattr(Pipeline, "parse", kept)
    here = load(how, AvikalaLoader(path, mode=mode))  # pyright: ignore[reportArgumentType]
    result = outcomes[0].result
    assert result is not None
    # The in-memory implementation answers with that very reading.
    target.app.state.results["succeeded"] = result.model_dump_json().encode()

    there = load(how, loader(target, path, mode=mode, auth="none"))

    assert there == here
    assert [piece.id for piece in there] == [piece.id for piece in here]
    assert len(engines.started) == 1


@pytest.mark.parametrize("how", ["load", "aload"])
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("outcome", ["succeeded", "partial"])
def test_each_mode_reads_through_a_server(
    tmp_path: Path, mode: str, how: str, outcome: Outcome, sent: Sent
) -> None:
    paths = [pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")]
    with memory(outcome) as served:
        found = load(how, loader(served, paths, mode=mode, auth="none"))
        assert served.jobs == 2

    assert found[0].metadata["source"] == paths[0]
    assert {piece.metadata["source"] for piece in found} == set(paths)
    assert {piece.metadata["mode"] for piece in found} == {mode}
    assert any(piece.metadata["status"] == "partial" for piece in found) == (
        outcome == "partial"
    )
    for piece in found:
        assert piece.page_content.strip()
        assert all(isinstance(v, str | int | float) for v in piece.metadata.values())
    assert sent.open == 0
    assert_nothing_left()


@pytest.mark.parametrize("mode", ["gateway", "modal", "none"])
@pytest.mark.parametrize("files", [False, True], ids=["variables", "files"])
def test_each_mode_of_authentication_sends_exactly_its_headers(
    target: Memory,
    document: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    files: bool,
) -> None:
    held, headers = {
        "gateway": ({"API_KEY": KEY}, {"authorization": f"Bearer {KEY}"}),
        "modal": (
            {"MODAL_KEY": MODAL_KEY, "MODAL_SECRET": MODAL_SECRET},
            {"modal-key": MODAL_KEY, "modal-secret": MODAL_SECRET},
        ),
        "none": ({}, {}),
    }[mode]
    monkeypatch.delenv("AVIKALA_LANGCHAIN_API_KEY")
    for name, value in held.items():
        if files:
            (tmp_path / name).write_text(value + "\n", encoding="utf-8")
            monkeypatch.setenv(f"AVIKALA_LANGCHAIN_{name}_FILE", str(tmp_path / name))
        else:
            monkeypatch.setenv(f"AVIKALA_LANGCHAIN_{name}", value)

    with perimeter(target.url, headers) as stand_in:
        loader(stand_in, document, auth=mode).load()

        assert len(stand_in.requests) >= 3
        for request in stand_in.requests:
            assert request.credentials == headers


def test_each_request_has_its_time_limits(
    gateway: Perimeter, document: str, sent: Sent
) -> None:
    loader(gateway, document).load()

    limits = {"connect": 10.0, "pool": 10.0, "write": 30.0}
    assert sent.timeouts[0] == ("POST", {**limits, "read": 75.0})
    assert sent.timeouts[1:]
    for timeout in sent.timeouts[1:]:
        assert timeout == ("GET", {**limits, "read": 30.0})
    assert _server.Limits().submission_total == 180.0
    assert _server.Pacing() == _server.Pacing(first=1.0, growth=1.5, longest=10.0)
    assert _server.TIMEOUT == 900.0


# What is sent again, and what is not: the loader and the MCP tool, the same
# (C414, C415).


@dataclass(frozen=True)
class Case:
    submissions: tuple[int, int]
    """The attempts to submit after a first load, and after a second."""

    jobs: int
    """The jobs made after both."""

    rules: Callable[[], list[Rule]] = list
    refuse: int = 0
    before_end: float = 0.0
    timeout: float = 30.0


def _rules(*rules: Rule) -> Callable[[], list[Rule]]:
    return lambda: [Rule(**vars(rule)) for rule in rules]


CASES = {
    "429 with Retry-After": Case(
        (2, 3), 2, _rules(Rule("POST", status=429, headers={"retry-after": "0"}))
    ),
    "503": Case((3, 4), 2, _rules(Rule("POST", status=503, body=UNAVAILABLE, times=2))),
    "no connection": Case((3, 4), 2, refuse=2),
    "lost answer": Case((1, 2), 2, _rules(Rule("POST", lose=True))),
    "500": Case((1, 2), 1, _rules(Rule("POST", status=500))),
    "502": Case((1, 2), 1, _rules(Rule("POST", status=502))),
    "a proxy's 503": Case((1, 2), 1, _rules(Rule("POST", status=503))),
    "303": Case((1, 2), 1, _rules(Rule("POST", status=303))),
    "no job ID": Case((1, 2), 1, _rules(Rule("POST", status=202, body={}))),
    "422": Case((1, 2), 1, _rules(Rule("POST", status=422))),
    "401": Case((1, 2), 1, _rules(Rule("POST", status=401))),
    "404": Case((1, 2), 1, _rules(Rule("POST", status=404))),
    "the timeout, and the load after it": Case((1, 1), 1, before_end=1.5, timeout=1.0),
    "a job that has expired": Case(
        (1, 2),
        2,
        _rules(Rule("GET", status=404, body={"code": "job_not_found"})),
    ),
    "a job that failed": Case(
        (1, 2), 2, _rules(Rule("GET", status=200, body={"status": "failed"}))
    ),
    "a result that is not to be had": Case(
        (1, 2),
        2,
        _rules(Rule("GET", suffix="/result", status=409, body={"code": "job_failed"})),
    ),
    "a read answered 500": Case((1, 1), 1, _rules(Rule("GET", status=500))),
    "a read refused": Case((1, 1), 1, _rules(Rule("GET", status=401))),
    "an unknown job status": Case(
        (1, 1), 1, _rules(Rule("GET", status=200, body={"status": "paused"}))
    ),
    "reads that fail to the end": Case(
        (1, 1), 1, _rules(Rule("GET", status=503, times=1000)), timeout=0.5
    ),
    "a result that cannot be read": Case(
        (1, 1),
        1,
        _rules(Rule("GET", suffix="/result", status=200, body=b"no", times=2)),
    ),
}


def _loads(case: Case, stand_in: Perimeter, document: str, sent: Sent) -> list[int]:
    after: list[int] = []
    for _ in range(2):
        with contextlib.suppress(LoaderSetupError):
            loader(stand_in, document, on_error="mark", timeout=case.timeout).load()
        after.append(sent.submissions)
    return after


def _calls(case: Case, stand_in: Perimeter, document: str, sent: Sent) -> list[int]:
    folder, name = os.path.split(document)
    env = environment(
        folder, stand_in.url, AUTH="gateway", API_KEY=KEY, TIMEOUT=str(case.timeout)
    )
    after: list[int] = []

    def counted(number: int) -> None:
        if number:
            after.append(sent.submissions)

    call(
        env,
        {"file_path": name},
        {"file_path": name},
        before=counted,
        transport=_Counted(sent),
    )
    return [*after, sent.submissions]


@pytest.mark.parametrize("case", CASES.values(), ids=CASES)
def test_the_loader_and_the_mcp_tool_submit_alike(
    case: Case, document: str, sent: Sent
) -> None:
    for attempts in (_loads, _calls):
        sent.submissions, sent.refuse = 0, case.refuse
        with memory(delay_before_end=case.before_end) as served:
            with perimeter(served.url) as stand_in:
                stand_in.rules += case.rules()

                after = attempts(case, stand_in, document, sent)

            assert (tuple(after), served.jobs) == (case.submissions, case.jobs), (
                attempts.__name__
            )


@pytest.mark.parametrize("tool", ["loader", "mcp"])
def test_a_submission_that_is_cancelled_is_not_made_again(
    document: str, tool: str
) -> None:
    folder, name = os.path.split(document)

    async def run(stand_in: Perimeter) -> None:
        if tool == "loader":

            async def once() -> None:
                assert await loader(stand_in, document).aload()

            await _cancelled_and_again(once, stand_in)
            return
        env = environment(folder, stand_in.url, AUTH="gateway", API_KEY=KEY)
        async with Client(build_server(load_settings(env), pacing=Pacing())) as client:

            async def called() -> None:
                result = await client.call_tool("parse_document", {"file_path": name})
                assert not result.is_error

            await _cancelled_and_again(called, stand_in)

    with memory(delay_before_end=1.0) as served:
        with perimeter(served.url) as stand_in:
            stand_in.rules.append(Rule("POST", delay=1.0))

            anyio.run(run, stand_in)

            assert len(stand_in.made("POST")) == 1
        assert served.jobs == 1


async def _cancelled_and_again(
    once: Callable[[], Awaitable[None]], stand_in: Perimeter
) -> None:
    """``once`` cancelled while the answer to its submission is on its way, and
    then run again."""
    waiting = anyio.CancelScope()

    async def cancelled() -> None:
        with waiting:
            await once()

    async with anyio.create_task_group() as group:
        group.start_soon(cancelled)
        with anyio.fail_after(10):
            while not stand_in.made("POST"):
                await anyio.sleep(0.01)
        waiting.cancel()
    await once()


# What the loader says of each case.


def marked(stand_in: Perimeter | Memory, path: str, **named: Any) -> Document:
    (piece,) = loader(stand_in, path, on_error="mark", **named).load()
    return piece


@pytest.mark.parametrize(
    ("rule", "code", "says"),
    [
        (
            Rule("POST", status=500, body={"code": "internal_error"}),
            "outcome_unknown",
            "a job may exist",
        ),
        (Rule("POST", lose=True), "outcome_unknown", "a job may exist"),
        (
            Rule("POST", status=422, body={"code": "unreadable_document"}),
            "unreadable_document",
            "no job was made",
        ),
        (
            Rule("POST", status=422, body={"code": "too_many_pages"}),
            "too_many_pages",
            "no job was made",
        ),
        (Rule("POST", status=413), "document_too_large", "no job was made"),
        (Rule("POST", status=400), "answer_not_understood", "no job was made"),
        (
            Rule("GET", status=404, body={"code": "job_not_found"}),
            "job_gone",
            "no longer has the job",
        ),
        (
            Rule("GET", status=200, body={"status": "failed"}),
            "processing_failed",
            "job for the document failed",
        ),
        (
            Rule("GET", status=200, body={"status": "paused"}),
            "answer_not_understood",
            "newer than the package",
        ),
        (
            Rule("GET", status=500),
            "outcome_unknown",
            "loading the same file from the same server again",
        ),
    ],
    ids=[
        "500",
        "lost",
        "unreadable",
        "too many pages",
        "a proxy s 413",
        "400",
        "gone",
        "failed",
        "status",
        "read 500",
    ],
)
def test_a_document_that_was_not_read_says_why(
    gateway: Perimeter, document: str, rule: Rule, code: str, says: str
) -> None:
    gateway.rules.append(Rule(**vars(rule)))

    piece = marked(gateway, document)

    assert piece.page_content == f"[This document was not read: {code}]"
    assert piece.metadata["error"] == code
    assert says in str(piece.metadata["remarks"])


@pytest.mark.parametrize(
    ("rule", "code"),
    [
        (Rule("POST", status=429, times=1000), "service_unavailable"),
        (
            Rule("POST", status=503, body=UNAVAILABLE, times=1000),
            "service_unavailable",
        ),
    ],
    ids=["429", "503"],
)
def test_a_submission_that_is_never_taken_says_that_no_job_was_made(
    gateway: Perimeter, target: Memory, document: str, rule: Rule, code: str
) -> None:
    gateway.rules.append(Rule(**vars(rule)))

    piece = marked(gateway, document, timeout=0.4)

    assert piece.metadata["error"] == code
    assert "no job was made" in str(piece.metadata["remarks"])
    assert target.jobs == 0


def test_a_server_that_cannot_be_reached_is_said(document: str) -> None:
    with socket.create_server(("127.0.0.1", 0)) as free:
        url = f"http://127.0.0.1:{free.getsockname()[1]}"

    (piece,) = AvikalaLoader(
        document, server=url, auth="none", on_error="mark", timeout=0.3
    ).load()

    assert piece.metadata["error"] == "unreachable"
    assert "no job was made" in str(piece.metadata["remarks"])


def test_a_submission_waits_the_time_a_429_asks_for(
    gateway: Perimeter, document: str
) -> None:
    gateway.rules.append(Rule("POST", status=429, headers={"retry-after": "1"}))
    started = time.monotonic()

    loader(gateway, document).load()

    assert time.monotonic() - started >= 1


@pytest.mark.parametrize(
    "limits",
    [
        {"submission_read": 0.2},
        {"submission_read": 1.0, "submission_total": 0.4},
    ],
    ids=["no answer", "no whole answer"],
)
def test_a_submission_answered_too_late_is_not_sent_again(
    gateway: Perimeter,
    target: Memory,
    document: str,
    monkeypatch: pytest.MonkeyPatch,
    limits: dict[str, float],
) -> None:
    monkeypatch.setattr(_server, "LIMITS", _server.Limits(**limits))
    gateway.rules.append(Rule("POST", delay=0.8))

    piece = marked(gateway, document)

    assert piece.metadata["error"] == "outcome_unknown"
    assert len(gateway.made("POST")) == 1
    assert target.jobs == 1


@pytest.mark.parametrize(
    "rule",
    [
        Rule("GET", status=429, headers={"retry-after": "0"}, times=2),
        Rule("GET", status=502, times=2),
        Rule("GET", suffix="/result", status=504, times=2),
        Rule("GET", suffix="/result", status=409, body={"code": "job_not_finished"}),
        Rule("GET", lose=True),
    ],
    ids=["429", "502", "504", "not ready", "lost"],
)
def test_a_read_is_repeated_on_what_may_pass(
    gateway: Perimeter, target: Memory, document: str, rule: Rule
) -> None:
    rule = Rule(**vars(rule))
    gateway.rules.append(rule)

    (piece,) = loader(gateway, document, mode="document").load()

    assert piece.metadata["status"] == "succeeded"
    assert rule.times == 0
    assert target.jobs == 1


def test_a_job_that_outlasts_the_timeout_is_continued_and_named_in_no_piece(
    document: str, caplog: pytest.LogCaptureFixture, sent: Sent
) -> None:
    caplog.set_level(logging.INFO, "langchain_avikala")
    with memory(delay_before_end=1.5) as served:
        with pytest.raises(DocumentNotReadError) as raised:
            loader(served, document, auth="none", timeout=0.8).load()
        (job_id,) = served.app.state.jobs
        piece = marked(served, document, auth="none", timeout=0.1)
        (read,) = loader(served, document, auth="none", mode="document").load()
        assert served.jobs == 1
        # The job gave its answer and is forgotten: a later load submits anew.
        loader(served, document, auth="none").load()
        assert served.jobs == 2

    assert raised.value.code == "timed_out"
    assert f"job {job_id}" in raised.value.reason
    assert "it runs on, and loading the same file" in str(piece.metadata["remarks"])
    assert f"(job {job_id})" in caplog.text
    for found in (piece, read):
        assert job_id not in str(found.metadata) + found.page_content + str(found.id)


@pytest.mark.parametrize(
    ("rule", "says"),
    [
        (Rule("POST", status=401), "refused the credentials (401)"),
        (Rule("POST", status=403), "refused the credentials (403)"),
        (Rule("POST", status=404), "may not be the address"),
        (Rule("POST", status=405), "may not be the address"),
        (Rule("GET", status=401), "refused the credentials (401)"),
    ],
    ids=["401", "403", "404", "405", "a read"],
)
@pytest.mark.parametrize("on_error", ["raise", "mark"])
def test_what_would_fail_every_document_raises(
    gateway: Perimeter,
    tmp_path: Path,
    rule: Rule,
    says: str,
    on_error: str,
) -> None:
    gateway.rules.append(Rule(**vars(rule)))
    paths = [pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")]

    with pytest.raises(LoaderSetupError) as raised:
        loader(gateway, paths, on_error=on_error).load()

    assert says in str(raised.value)
    assert len(gateway.made("POST")) == 1


@pytest.mark.parametrize("how", ["load", "aload"])
def test_with_mark_the_others_are_read_and_by_default_the_load_stops(
    gateway: Perimeter, target: Memory, tmp_path: Path, how: str
) -> None:
    first, third = pdf(tmp_path, "a.pdf"), pdf(tmp_path, "c.pdf", pages=2)
    second = broken_pdf(tmp_path, "b.pdf")
    paths = [first, second, third]

    found = load(how, loader(gateway, paths, on_error="mark"))
    with pytest.raises(DocumentNotReadError) as raised:
        load(how, loader(gateway, paths))

    failed = [piece for piece in found if piece.metadata["status"] == "failed"]
    assert [piece.metadata["source"] for piece in failed] == [second]
    assert failed[0].metadata["error"] == "unreadable_document"
    assert {piece.metadata["source"] for piece in found} == set(paths)
    assert (raised.value.source, raised.value.code) == (second, "unreadable_document")
    assert raised.value.not_read == (third,)
    # The server's own words are for the exception, and not for a piece.
    assert "parse" in raised.value.reason
    assert "parse" not in str(failed[0].metadata)


def test_the_same_bytes_under_another_name_are_not_sent_after_a_lost_answer(
    gateway: Perimeter, target: Memory, tmp_path: Path, document: str
) -> None:
    again = tmp_path / "copy.pdf"
    again.write_bytes(Path(document).read_bytes())
    gateway.rules.append(Rule("POST", lose=True))

    found = loader(gateway, [document, str(again)], on_error="mark").load()

    assert [piece.metadata["error"] for piece in found] == ["outcome_unknown"] * 2
    assert len(gateway.made("POST")) == 1
    assert target.jobs == 1


@pytest.mark.parametrize("lost", [False, True], ids=["accepted", "lost"])
def test_loads_at_once_submit_one_document_once(document: str, lost: bool) -> None:
    async def both(stand_in: Perimeter) -> list[list[Document]]:
        return await asyncio.gather(
            *(loader(stand_in, document, on_error="mark").aload() for _ in range(2))
        )

    with memory(delay_before_end=0.5) as served:
        with perimeter(served.url) as stand_in:
            stand_in.rules.append(Rule("POST", delay=0.5, lose=lost))

            first, second = asyncio.run(both(stand_in))

            assert len(stand_in.made("POST")) == 1
        assert served.jobs == 1
    wanted = "failed" if lost else "succeeded"
    assert [first[0].metadata["status"], second[0].metadata["status"]] == [wanted] * 2


# Nothing is left of a load.


def test_a_load_that_is_left_half_way_holds_nothing(
    gateway: Perimeter, tmp_path: Path, sent: Sent
) -> None:
    paths = [pdf(tmp_path, "a.pdf"), pdf(tmp_path, "b.pdf")]
    before = set(threading.enumerate())

    found = loader(gateway, paths).lazy_load()
    next(found)

    # Kept, and not finished.
    assert sent.open == 0
    assert_nothing_left()
    found.close()
    assert set(threading.enumerate()) - before <= _serving()
    assert len(gateway.made("POST")) == 1


def _serving() -> set[threading.Thread]:
    """The threads of the stand-ins, which answer a request each."""
    return {
        thread
        for thread in threading.enumerate()
        if "process_request_thread" in thread.name or thread.name.startswith("asyncio")
    }


def test_load_works_inside_a_running_loop(gateway: Perimeter, document: str) -> None:
    async def run() -> list[Document]:
        return loader(gateway, document).load()

    assert asyncio.run(run())
    assert_nothing_left()


def test_a_cancelled_load_stops_asking(document: str, sent: Sent) -> None:
    async def run(stand_in: Perimeter) -> None:
        task = asyncio.ensure_future(loader(stand_in, document).aload())
        while not stand_in.made("GET"):
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        seen = len(stand_in.requests)
        await asyncio.sleep(0.4)
        assert len(stand_in.requests) == seen

    with memory(delay_before_end=30) as served, perimeter(served.url) as stand_in:
        asyncio.run(run(stand_in))

    assert sent.open == 0


@pytest.mark.skipif(sys.platform == "win32", reason="no signal to a thread")
def test_ctrl_c_ends_a_load_and_its_thread(document: str, sent: Sent) -> None:
    def interrupt(stand_in: Perimeter) -> None:
        eventually(lambda: bool(stand_in.made("GET")))
        main = threading.main_thread().ident
        assert main is not None
        signal.pthread_kill(main, signal.SIGINT)

    with memory(delay_before_end=30) as served, perimeter(served.url) as stand_in:
        threading.Thread(target=interrupt, args=(stand_in,), daemon=True).start()
        with pytest.raises(KeyboardInterrupt):
            loader(stand_in, document).load()
        seen = len(stand_in.requests)
        time.sleep(0.4)
        assert len(stand_in.requests) == seen

    assert sent.open == 0
    assert_nothing_left()


# An answer that is newer than the package.


def _answer(**changed: object) -> dict[str, object]:
    made = result_of([]).model_dump(mode="json")
    made.update({"markdown": "Read.\n", **changed})
    return made


@pytest.mark.parametrize(
    "body",
    [
        _answer(checks=[{"id": "lost_column", "state": "of_a_later_kind"}]),
        _answer(
            schema_version="1.9.0",
            checks=[{"id": "a", "state": "skipped", "why": "x"}],
        ),
        _answer(schema_version="2.0.0"),
    ],
    ids=["a check state", "a later minor", "a later major"],
)
@pytest.mark.parametrize("mode", MODES)
def test_an_answer_newer_than_the_package_never_looks_read(
    gateway: Perimeter,
    target: Memory,
    document: str,
    body: dict[str, object],
    mode: str,
) -> None:
    gateway.rules.append(Rule("GET", suffix="/result", status=200, body=body, times=2))

    piece = marked(gateway, document, mode=mode)
    with pytest.raises(DocumentNotReadError, match="newer than this package"):
        loader(gateway, document, mode=mode).load()

    assert piece.page_content == "[This document was not read: answer_not_understood]"
    assert "upgrade langchain-avikala" in str(piece.metadata["remarks"])
    assert "checks" not in piece.metadata
    assert "Read." not in piece.page_content
    # The job is kept: the second load made no other.
    assert target.jobs == 1


@pytest.mark.parametrize(
    "body",
    [
        b"not JSON",
        {},
        {"markdown": "Read."},
        _answer(pages=[]),
        # Deeper than a program can go through it.
        b'{"a":' * 3000 + b"1" + b"}" * 3000,
    ],
    ids=["not JSON", "empty", "half", "no page", "too deep"],
)
def test_an_answer_that_is_no_result_is_refused_whole(
    gateway: Perimeter, document: str, body: object
) -> None:
    gateway.rules.append(Rule("GET", suffix="/result", status=200, body=body))

    piece = marked(gateway, document)

    assert piece.metadata["error"] == "answer_not_understood"
    assert "newer" not in str(piece.metadata["remarks"])


def test_a_later_minor_version_that_can_be_read_is_read(
    gateway: Perimeter, document: str
) -> None:
    body = _answer(
        schema_version="1.9.0",
        of_a_later_version=True,
        checks=[{"id": "a_new_check", "state": "done"}],
    )
    gateway.rules.append(Rule("GET", suffix="/result", status=200, body=body))

    (piece,) = loader(gateway, document, mode="document").load()

    assert piece.metadata["schema_version"] == "1.9.0"
    assert piece.metadata["checks_named"] == "a_new_check"
    assert SCHEMA_VERSION < "1.9.0"


# No credential comes back.


def everything_said(raised: BaseException) -> str:
    return "".join(
        (
            str(raised),
            repr(raised),
            "".join(traceback.format_exception(raised)),
            repr(pickle.dumps(raised)),
        )
    )


def repeating(where: str, mode: str) -> list[Rule]:
    """A server that writes the credentials back, ``where`` it can."""
    echoed = f"Bearer {KEY} {MODAL_KEY} {MODAL_SECRET}"
    if where == "refusal":
        body = {"code": echoed, "detail": "d" * 480 + echoed}
        return [Rule("POST", status=422, body=body)]
    if where == "failed job":
        failed = {"status": "failed", "error": {"code": echoed, "message": echoed}}
        return [Rule("GET", status=200, body=failed)]
    if where == "job ID":
        sent = KEY if mode == "gateway" else MODAL_SECRET
        return [
            Rule("POST", status=202, body={"job_id": sent}),
            Rule("GET", status=500),
        ]
    if where == "headers":
        said = {"x-echo": echoed, "retry-after": echoed}
        return [Rule("POST", status=503, body=UNAVAILABLE, headers=said)]
    paragraph = {
        "id": "p1-1",
        "type": "paragraph",
        "page": 1,
        "bounding_box": [0, 0, 1, 1],
        "reading_order": 0,
        "status": "succeeded",
        "layout_label": echoed,
        "text": echoed,
    }
    body = _answer(
        markdown=echoed,
        elements=[paragraph],
        findings=[
            {
                "check": "made",
                "rule": "made",
                "kind": "doubtful",
                "page": 1,
                "element": "p1-1",
                "reason": echoed,
            }
        ],
        checks=[{"id": "made", "state": "incomplete", "why": echoed}],
    )
    return [Rule("GET", suffix="/result", status=200, body=body)]


@pytest.mark.parametrize("mode", ["gateway", "modal"])
@pytest.mark.parametrize(
    "where", ["refusal", "failed job", "job ID", "headers", "result"]
)
def test_no_credential_is_said_however_a_server_repeats_it(
    target: Memory,
    document: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mode: str,
    where: str,
) -> None:
    monkeypatch.setenv("AVIKALA_LANGCHAIN_MODAL_KEY", MODAL_KEY)
    monkeypatch.setenv("AVIKALA_LANGCHAIN_MODAL_SECRET", MODAL_SECRET)
    caplog.set_level(logging.DEBUG)
    said: list[str] = []

    for how in MODES:
        with perimeter(target.url) as stand_in:
            stand_in.rules += repeating(where, mode)
            found = loader(stand_in, document, auth=mode, mode=how)
            said += [repr(found), repr(vars(found)), repr(pickle.dumps(found))]
            try:
                said += [repr(piece) + str(piece) for piece in found.load()]
            except DocumentNotReadError as error:
                said.append(everything_said(error))
        monkeypatch.setattr(_server, "jobs", _server.Jobs())

    said.append(caplog.text)
    said += [record.getMessage() for record in caplog.records]
    written = "\n".join(said)
    # Of this mode: what is not sent is no secret of this load.
    secrets = [KEY] if mode == "gateway" else [MODAL_KEY, MODAL_SECRET]
    for secret in secrets:
        assert secret not in written
    assert "[red" in written


def test_a_refused_credential_is_not_in_the_error_or_the_log(
    gateway: Perimeter,
    document: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("AVIKALA_LANGCHAIN_API_KEY", "canary-wrong-key")

    with pytest.raises(LoaderSetupError) as raised:
        loader(gateway, document).load()

    assert "canary" not in everything_said(raised.value) + caplog.text


def test_the_log_of_the_http_client_is_left_as_it_was(
    gateway: Perimeter, document: str
) -> None:
    before = [list(logging.getLogger(n).filters) for n in ("httpx", "httpcore.http11")]

    loader(gateway, document).load()

    after = [list(logging.getLogger(n).filters) for n in ("httpx", "httpcore.http11")]
    assert after == before


@pytest.mark.parametrize(
    ("variables", "says"),
    [
        ({"API_KEY": ""}, "AVIKALA_LANGCHAIN_API_KEY"),
        ({"API_KEY": "canary two words"}, "printable ASCII"),
        ({"API_KEY": "canary", "API_KEY_FILE": "x"}, "both set"),
        ({"API_KEY": "", "API_KEY_FILE": "/nowhere/key"}, "cannot be read"),
        ({"CA_FILE": "/nowhere/ca.pem"}, "AVIKALA_LANGCHAIN_CA_FILE"),
    ],
    ids=["not set", "two words", "both", "no file", "no certificate"],
)
def test_a_wrong_setting_of_the_environment_raises_before_a_file_is_opened(
    gateway: Perimeter,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    variables: dict[str, str],
    says: str,
) -> None:
    for name, value in variables.items():
        monkeypatch.setenv(f"AVIKALA_LANGCHAIN_{name}", value)
    absent = str(tmp_path / "absent.pdf")

    with pytest.raises(LoaderSetupError, match=says) as raised:
        loader(gateway, absent, on_error="mark").load()

    assert "canary" not in everything_said(raised.value)
    assert not gateway.requests


def test_the_credentials_are_read_when_a_load_starts(
    gateway: Perimeter, document: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AVIKALA_LANGCHAIN_API_KEY")
    found = loader(gateway, document)
    monkeypatch.setenv("AVIKALA_LANGCHAIN_API_KEY", KEY)

    assert found.load()
    assert KEY not in repr(vars(found))


# What is refused as the loader is made.


@pytest.mark.parametrize(
    ("server", "auth", "says"),
    [
        ("http://ocr.example.org", "gateway", "https"),
        ("https://ocr.example.org", None, "auth"),
        ("https://ocr.example.org", "basic", "auth"),
        ("https://ocr.example.org", "none", "only for a server on this computer"),
        ("https://SECRET:SECRET@ocr.example.org", "gateway", "password"),
        ("https://SECRET@ocr.example.org", "gateway", "password"),
        ("https://u:SE/CRET@ocr.example.org", "gateway", "server"),
        ("https://ocr.example.org/?key=SECRET", "gateway", "query"),
        ("https://ocr.example.org/#SECRET", "gateway", "fragment"),
        ("https://ocr.example.org:99999", "gateway", "port"),
        ("ftp://ocr.example.org", "gateway", "http"),
        ("ocr.example.org", "gateway", "http"),
        (" https://ocr.example.org", "gateway", "http"),
        ("", "gateway", "http"),
    ],
)
def test_a_wrong_server_is_refused_at_once(
    server: str, auth: str | None, says: str
) -> None:
    with pytest.raises(ValueError, match=says) as raised:
        AvikalaLoader("a.pdf", server=server, auth=auth)  # pyright: ignore[reportArgumentType]

    assert "SECRET" not in everything_said(raised.value)


def test_auth_without_a_server_is_refused() -> None:
    with pytest.raises(ValueError, match="server="):
        AvikalaLoader("a.pdf", auth="gateway")


def test_a_server_that_is_no_text_is_refused() -> None:
    with pytest.raises(TypeError, match="server"):
        AvikalaLoader("a.pdf", server=httpx.URL("https://x.org"), auth="gateway")  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    "server",
    [
        "https://ocr.example.org",
        "https://ocr.example.org:8443/avikala/",
        "http://localhost:18010",
        "http://127.0.0.1:18010",
        "http://[::1]:18010",
    ],
)
def test_a_server_s_address_is_taken(server: str) -> None:
    AvikalaLoader("a.pdf", server=server, auth="gateway")


def test_a_server_takes_the_contract_s_ten_mib_and_no_more(
    gateway: Perimeter, tmp_path: Path
) -> None:
    large = tmp_path / "large.pdf"
    large.write_bytes(b"%PDF-".ljust(10 * 1024 * 1024 + 1))

    piece = marked(gateway, str(large))

    assert piece.metadata["error"] == "document_too_large"
    assert piece.metadata["remarks"] == "the document is more than 10 MiB"
    assert gateway.requests == []


# Where requests go.


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_a_server_on_this_computer_is_never_asked_through_a_proxy(
    target: Memory,
    document: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scheme: str,
) -> None:
    authority, context = authority_in(tmp_path)
    tls = context if scheme == "https" else None
    if tls:
        monkeypatch.setenv("AVIKALA_LANGCHAIN_CA_FILE", str(authority))
    # A proxy that only listens: a connection to it waits to be accepted.
    with socket.create_server(("127.0.0.1", 0)) as proxy:
        address = f"http://127.0.0.1:{proxy.getsockname()[1]}"
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(name, address)
            monkeypatch.setenv(name.lower(), address)
        with perimeter(target.url, tls=tls) as stand_in:
            assert loader(stand_in, document, timeout=5).load()

        proxy.settimeout(0)
        with pytest.raises(BlockingIOError):
            proxy.accept()


def test_a_private_certificate_authority_is_trusted_only_when_named(
    target: Memory,
    document: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority, context = authority_in(tmp_path)
    with perimeter(target.url, tls=context) as stand_in:
        with pytest.raises(LoaderSetupError, match="LANGCHAIN_CA_FILE") as raised:
            loader(stand_in, document, on_error="mark").load()
        assert stand_in.requests == []
        monkeypatch.setenv("AVIKALA_LANGCHAIN_CA_FILE", str(authority))
        assert loader(stand_in, document).load()
        monkeypatch.delenv("AVIKALA_LANGCHAIN_CA_FILE")
        # For the loader alone, and only while it is named.
        with pytest.raises(LoaderSetupError):
            loader(stand_in, document).load()

    assert KEY not in everything_said(raised.value)


@pytest.mark.skipif(sys.platform == "win32", reason="there is no local engine")
def test_nothing_is_sent_to_a_server_that_the_environment_names(
    engines: Engines,
    gateway: Perimeter,
    document: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("SERVER", "URL", "AUTH"):
        monkeypatch.setenv(f"AVIKALA_LANGCHAIN_{name}", gateway.url)

    assert AvikalaLoader(document).load()

    assert gateway.requests == []
    assert len(engines.started) == 1


def test_a_load_through_a_server_loads_no_reader(target: Memory, document: str) -> None:
    done = run(
        "import sys\n"
        "from langchain_avikala import AvikalaLoader\n"
        "found = AvikalaLoader(sys.argv[2], server=sys.argv[1], auth='none').load()\n"
        "print(len(found), [name for name in ('onnxruntime', 'avikala.local')"
        " if name in sys.modules])",
        target.url,
        document,
    )

    assert done.stdout.split(maxsplit=1)[1].strip() == "[]", done.stderr


_OUTLIVED = """
import sys, threading, time
from langchain_avikala import AvikalaLoader, LoaderSetupError

def work():
    while threading.main_thread().is_alive():
        time.sleep(0.02)
    try:
        AvikalaLoader(sys.argv[2], server=sys.argv[1], auth="none").load()
    except LoaderSetupError as error:
        print(error)
    else:
        print("loaded")

threading.Thread(target=work).start()
"""


def test_a_load_in_a_thread_that_outlives_the_main_thread_says_why_it_cannot(
    target: Memory, document: str
) -> None:
    done = run(_OUTLIVED, target.url, document)

    assert "after the program's main thread has ended" in done.stdout, done.stderr
    assert "Traceback" not in done.stderr
    assert target.jobs == 0
