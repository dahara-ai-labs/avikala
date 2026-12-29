"""Reading through a server: a **target**, which serves the contract (C404,
C407, C413 to C416).

A document is submitted, its job is read until it has finished, and then its
result. What is sent again, what is repeated and what is given up are the MCP
tool's rules (docs/mcp.md), written anew here (C415), and a test holds the two
to the same decisions: a submission is sent again only where it certainly made
no job.

Credentials come from the environment when a load starts, and are kept out of
every error, log line, result and piece, whoever wrote them there.
"""

import asyncio
import concurrent.futures
import email.utils
import hashlib
import ipaddress
import json
import logging
import os
import re
import socket
import ssl
import threading
from collections import Counter
from collections.abc import Callable, Generator, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Literal, cast, get_args

import httpx
from pydantic import ValidationError

from avikala.result import (
    SCHEMA_VERSION,
    CheckState,
    Finding,
    FindingKind,
    Result,
)
from langchain_avikala._errors import LoaderSetupError, LoadStoppedError, NotRead

Auth = Literal["gateway", "modal", "none"]

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
"""The contract's limit on a document."""

TIMEOUT = 900.0
"""The seconds one document may take, unless the loader is told: long enough for
a target scaled to zero to start."""

CONNECTING = 120.0
"""The seconds that are given to trying to connect, to a server that does not
let itself be reached, or the document's time if that is shorter."""

# What one try to connect has at least, however little time is left.
_LEAST_TO_CONNECT = 1.0

# The fewest characters of a credential. It is taken out wherever the server's
# answer holds it, and a shorter one could be a word of the document.
_LEAST_CREDENTIAL = 8

# Said of the whole document where a credential was taken out of its result, as
# the words around that place are then not the document's.
_TAKEN_OUT = Finding(
    check="credential",
    rule="taken_out",
    kind=FindingKind.DOUBTFUL,
    reason=(
        "The server's answer held a credential of yours, which was replaced by "
        "[redacted]: compare this reading with the document."
    ),
)

_PREFIX = "AVIKALA_LANGCHAIN_"

# Nothing was sent: no connection was made. A `ProxyError` is raised only while
# the way through a proxy is being made, before the request is written.
_NOT_CONNECTED = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
)
# A read answered so may succeed later.
_PASSING = (429, 502, 503, 504)
# The contract's characters, and no more of them than an ID needs.
_JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,256}")
# The contract's codes for a document that is refused.
_REFUSALS = frozenset(
    {
        "missing_document",
        "multiple_documents",
        "document_too_large",
        "unsupported_document_type",
        "unreadable_document",
        "too_many_pages",
    }
)
# After these a job gives nothing more, and another load submits anew.
_OVER = frozenset({"processing_failed", "job_gone"})
# The loggers of the HTTP client, which write the headers and status lines that
# a server sends.
_CLIENT_LOGGERS = (
    "httpx",
    "httpcore.connection",
    "httpcore.http11",
    "httpcore.http2",
    "httpcore.proxy",
    "httpcore.socks",
)

_log = logging.getLogger("langchain_avikala")


@dataclass(frozen=True)
class Limits:
    """The time limits of one request, in seconds."""

    connect: float = 10.0
    pool: float = 10.0
    # Between bytes written.
    write: float = 30.0
    # Above what a target may take after the last byte of a document.
    submission_read: float = 75.0
    read: float = 30.0
    # One submission, from its first byte to the last of its answer.
    submission_total: float = 180.0


@dataclass(frozen=True)
class Pacing:
    """The pauses between polls, and between attempts: the first, each next one
    ``growth`` times the last, up to ``longest``."""

    first: float = 1.0
    growth: float = 1.5
    longest: float = 10.0

    def pauses(self) -> Iterator[float]:
        pause = self.first
        while True:
            yield pause
            pause = min(pause * self.growth, self.longest)


LIMITS = Limits()
PACING = Pacing()


def transport() -> httpx.AsyncBaseTransport | None:
    """What requests are sent over: HTTPX's own. Tests put another in its
    place, as they change ``LIMITS`` and ``PACING``."""
    return None


# What the loader is given, which is checked at once.


def address(server: object, auth: object) -> tuple[str, Auth]:
    """``server`` without a slash at its end, and ``auth``. Raises ``TypeError``
    or ``ValueError``, whose message repeats neither: an address can hold a
    password, and so can what was taken for one."""
    if not isinstance(server, str):
        raise TypeError(f"server is an address in text, not {type(server).__name__}")
    if auth not in get_args(Auth):
        raise ValueError('with a server, auth is "gateway", "modal" or "none"')
    try:
        # Parsed as the client that sends the requests parses it.
        url = httpx.URL(server)
    except httpx.InvalidURL:
        url = None
    if url is None or url.scheme not in ("http", "https") or not url.host:
        raise ValueError("server is not an http or https address")
    if url.port is not None and not 1 <= url.port <= 65535:
        raise ValueError("server has a port outside 1 to 65535")
    # An "@" anywhere: a password with a "/" in it is read as a path.
    if any(mark in server for mark in "@?#"):
        raise ValueError(
            "server must have no user name, password, query or fragment; a "
            "credential goes in the environment"
        )
    loopback = _is_loopback(url.host)
    if url.scheme == "http" and not loopback:
        raise ValueError("server must be https for a host that is not this computer")
    if auth == "none" and not loopback:
        raise ValueError('auth="none" is only for a server on this computer')
    return server.rstrip("/"), cast("Auth", auth)


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# What a load reads from the environment when it starts.


@dataclass(frozen=True)
class Access:
    """How one load asks a server."""

    url: str
    headers: Mapping[str, str] = field(repr=False)
    # The credentials, to keep them out of everything that is written.
    secrets: tuple[str, ...] = field(repr=False)
    # The private certificate authority, if one is given.
    ssl_context: ssl.SSLContext | None
    # Whether a proxy the environment names is used: never for this computer.
    trust_env: bool


def access(env: Mapping[str, str], url: str, auth: Auth) -> Access:
    """What ``env`` gives for ``url``. Raises ``LoaderSetupError``, which names
    the variable that is wrong and repeats no value."""
    headers: dict[str, str] = {}
    secrets: tuple[str, ...] = ()
    if auth == "gateway":
        key = _credential(env, "API_KEY")
        headers, secrets = {"Authorization": f"Bearer {key}"}, (key,)
    elif auth == "modal":
        key = _credential(env, "MODAL_KEY")
        secret = _credential(env, "MODAL_SECRET")
        headers = {"Modal-Key": key, "Modal-Secret": secret}
        secrets = (key, secret)
    context = None
    if file := env.get(_PREFIX + "CA_FILE"):
        try:
            context = ssl.create_default_context(cafile=file)
        except (OSError, ValueError):
            raise LoaderSetupError(
                f"{_PREFIX}CA_FILE does not hold a certificate that can be read"
            ) from None
    loopback = _is_loopback(httpx.URL(url).host)
    return Access(url, headers, secrets, context, trust_env=not loopback)


def _credential(env: Mapping[str, str], name: str) -> str:
    """The credential in the variable ``name``, or in the file its ``_FILE``
    variable names."""
    variable, file_variable = _PREFIX + name, f"{_PREFIX}{name}_FILE"
    value, file = env.get(variable), env.get(file_variable)
    if value and file:
        raise LoaderSetupError(f"{variable} and {file_variable} are both set")
    if file:
        variable = file_variable
        try:
            value = Path(file).read_text(encoding="utf-8").rstrip("\r\n")
        except (OSError, UnicodeError):
            value = None
        if value is None:
            raise LoaderSetupError(f"{variable} cannot be read")
    elif not value:
        raise LoaderSetupError(f"{variable} or {file_variable} must be set")
    # A header holds nothing else, and the HTTP client's error for another
    # character quotes the header.
    if not value or not all("!" <= character <= "~" for character in value):
        raise LoaderSetupError(f"{variable} is not one word of printable ASCII")
    if len(value) < _LEAST_CREDENTIAL:
        raise LoaderSetupError(
            f"{variable} holds fewer than {_LEAST_CREDENTIAL} characters: a "
            "credential is taken out wherever the server's answer holds it, and "
            "one this short could be a word of your document"
        )
    return value


# Keeping credentials out. A credential is matched exactly, so text is redacted
# before it is cut.


def _redact(text: str, secrets: Sequence[str]) -> str:
    for secret in secrets:
        text = text.replace(secret, "[redacted]")
    return text


def _redacted(value: object, secrets: Sequence[str]) -> object:
    """``value``, as read from JSON, with each of ``secrets`` replaced in every
    string it holds, the names of its members included."""
    if isinstance(value, str):
        return _redact(value, secrets)
    if isinstance(value, list):
        return [_redacted(item, secrets) for item in cast("list[object]", value)]
    if isinstance(value, dict):
        members = cast("dict[str, object]", value)
        return {
            _redact(name, secrets): _redacted(member, secrets)
            for name, member in members.items()
        }
    return value


class _Redacting(logging.Filter):
    """The one filter of the loads that run, which stays on the HTTP client's
    loggers until the last of them has ended: a filter that is taken off a
    logger while a record passes can make it skip another."""

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._loads = 0
        # Each secret, and how many loads have it.
        self._users: Counter[str] = Counter()
        # The longest first, as one may be a part of another.
        self._secrets: tuple[str, ...] = ()

    def filter(self, record: logging.LogRecord) -> bool:
        said = record.getMessage()
        if (shown := _redact(said, self._secrets)) != said:
            record.msg, record.args = shown, None
        return True

    @contextmanager
    def keeping_out(self, secrets: Sequence[str]) -> Generator[None]:
        # Also as a log of bytes writes them.
        forms = [*secrets, *(repr(s.encode())[2:-1] for s in secrets)]
        with self._lock:
            self._loads += 1
            self._count(Counter(forms))
            if self._loads == 1:
                for name in _CLIENT_LOGGERS:
                    logging.getLogger(name).addFilter(self)
        try:
            yield
        finally:
            with self._lock:
                self._loads -= 1
                self._count(Counter({form: -n for form, n in Counter(forms).items()}))
                if not self._loads:
                    self.take_off()

    def take_off(self) -> None:
        for name in _CLIENT_LOGGERS:
            logging.getLogger(name).removeFilter(self)

    def _count(self, change: Counter[str]) -> None:
        self._users.update(change)
        self._users = +self._users
        self._secrets = tuple(sorted(self._users, key=len, reverse=True))


_redacting = _Redacting()
"""No line that the HTTP client logs holds a secret of a load that runs,
whatever a server sends back."""


# The jobs of this process.

type _Key = tuple[str, str]  # The server's address and the document's SHA-256.
# What became of a submission: the ID of the job it made; or why a job may exist
# that nobody has the ID of; or nothing, and no job was made.
type _Became = str | NotRead | None


@dataclass(frozen=True)
class _Submission:
    """A submission that a load is making."""

    over: concurrent.futures.Future[_Became]
    loop: asyncio.AbstractEventLoop
    """The loop it is made on: while that is held up, it cannot end."""


class Jobs:
    """The job of each document that has not had its answer, so that another load
    continues it and does not submit the document again (C414), and who may
    submit one, among loads that run at once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[_Key, str] = {}
        self._submitting: dict[_Key, _Submission] = {}

    def claim(self, key: _Key) -> "str | _Submission | None":
        """The job of ``key``; or else the submission that another load is making
        of it; or else ``None``: it is then the caller's to submit, and to end
        with ``submitted``."""
        with self._lock:
            if (held := self._jobs.get(key) or self._submitting.get(key)) is not None:
                return held
            over: concurrent.futures.Future[_Became] = concurrent.futures.Future()
            over.set_running_or_notify_cancel()  # Nobody can cancel it.
            self._submitting[key] = _Submission(over, asyncio.get_running_loop())
            return None

    def accepted(self, key: _Key, job_id: str) -> None:
        with self._lock:
            self._jobs[key] = job_id

    def submitted(self, key: _Key, became: _Became) -> None:
        with self._lock:
            mine = self._submitting.pop(key)
        # Those that wait are told the ID itself: the job may be forgotten by
        # the time they look.
        mine.over.set_result(became)

    def forget(self, key: _Key, job_id: str) -> None:
        with self._lock:
            if self._jobs.get(key) == job_id:
                del self._jobs[key]


jobs = Jobs()


def _forget_in_child() -> None:
    # A forked process submits its own: a lock or a submission of its parent's
    # would never be let go.
    global jobs, _redacting
    jobs = Jobs()
    _redacting.take_off()
    _redacting = _Redacting()


if hasattr(os, "register_at_fork"):  # pragma: no branch - not on Windows
    os.register_at_fork(after_in_child=_forget_in_child)


# One load.


class Server:
    """One load's dealings with a server."""

    max_document_bytes = MAX_DOCUMENT_BYTES

    def __init__(self, url: str, auth: Auth, timeout: float | None) -> None:
        self._url = url
        self._auth: Auth = auth
        self._timeout = TIMEOUT if timeout is None else timeout
        self._access: Access | None = None
        # Whether the server has answered anything in this load: until it has,
        # one that cannot be reached would fail every document.
        self.heard = False
        # The event loop that the caller of a blocking load holds up.
        self.holds_up: asyncio.AbstractEventLoop | None = None
        # The documents of this load of which a job may exist that nobody has the
        # ID of: the same bytes under another name are not sent again.
        self._lost: dict[str, NotRead] = {}

    async def prepare(self) -> None:
        """Read what the environment gives. Raises ``LoaderSetupError``."""
        self._access = await asyncio.to_thread(
            access, os.environ, self._url, self._auth
        )
        # A proxy that cannot be used is found before a file is opened.
        async with _client(self._access):
            pass

    async def read(self, data: bytes, source: str) -> Result | NotRead:
        """The result of the document in ``data``, which the log calls
        ``source``. Nothing is left open when this returns. Raises
        ``LoaderSetupError``, or ``LoadStoppedError`` for what would fail every document
        and is met when this one is under way."""
        assert self._access is not None  # noqa: S101 - a load prepares first
        sha = hashlib.sha256(data).hexdigest()
        if (lost := self._lost.get(sha)) is not None:
            return lost
        key = (self._url, sha)
        with _redacting.keeping_out(self._access.secrets):
            async with _client(self._access) as client:
                call = _Call(self, client, self._access, self._timeout)
                job = await self._job(call, key, data, source)
                if isinstance(job, NotRead):
                    if job.code == "outcome_unknown":
                        self._lost[sha] = job
                    return job
                job_id, continued = job
                outcome = await call.outcome(job_id, continued=continued)
        # A job whose answer cannot be had now, or understood, is kept.
        if not isinstance(outcome, NotRead) or outcome.code in _OVER:
            jobs.forget(key, job_id)
        return outcome

    async def _job(
        self, call: "_Call", key: _Key, data: bytes, source: str
    ) -> tuple[str, bool] | NotRead:
        """The job of the document, and whether another load made it."""
        while (held := jobs.claim(key)) is not None:
            if isinstance(held, str):
                return held, True
            # Another load is submitting the same document.
            if held.loop is self.holds_up and not held.over.done():
                return NotRead(
                    "timed_out",
                    "another load of this process was submitting the same document "
                    "on the event loop that this blocking load() holds up, so it "
                    "could not be waited for, and the document was not sent again; "
                    "inside a running loop, use aload()",
                )
            try:
                async with asyncio.timeout(max(call.remaining(), 0)):
                    became = await asyncio.shield(asyncio.wrap_future(held.over))
            except TimeoutError:
                return NotRead(
                    "timed_out",
                    "another load of this process was still submitting the same "
                    "document, which was not sent again",
                )
            if isinstance(became, str):
                return became, True
            if became is not None:
                return became
        try:
            submitted = await call.submit(data, partial(jobs.accepted, key))
            if isinstance(submitted, NotRead) and submitted.code == "outcome_unknown":
                call.lost = submitted
        except asyncio.CancelledError:
            if call.lost is not None:  # Nobody else is told.
                _log.warning(
                    "%r: the load was cancelled while the document was being "
                    "submitted: a job may exist on the server, and its ID is not "
                    "known",
                    source,
                )
            raise
        finally:
            jobs.submitted(key, call.job_id or call.lost)
        return submitted if isinstance(submitted, NotRead) else (submitted, False)


def _client(access: Access) -> httpx.AsyncClient:
    """A client for the requests of one document. It follows no redirect, which
    would take the credentials along."""
    try:
        return httpx.AsyncClient(
            headers={
                "User-Agent": f"langchain-avikala/{version('langchain-avikala')}",
                **access.headers,
            },
            verify=access.ssl_context or True,
            trust_env=access.trust_env,
            transport=transport(),
        )
    except (ImportError, ValueError, httpx.InvalidURL):
        pass
    # Raised out here: the client's error may hold the proxy's address, and
    # with it a password.
    raise LoaderSetupError(
        "the proxy that the environment names cannot be used: check HTTP_PROXY, "
        "HTTPS_PROXY, ALL_PROXY and NO_PROXY; a proxy is an http or https address, "
        "or a socks5 one where the package socksio is installed"
    )


@dataclass(frozen=True)
class _Again:
    """A submission that made no job, and may be sent again."""

    code: str
    problem: str
    asked: float | None = None
    """The seconds the answer asks to wait."""


@dataclass(frozen=True)
class _Accepted:
    job_id: str


class _Call:
    """One document: its submission and the reading of its job."""

    def __init__(
        self,
        load: Server,
        client: httpx.AsyncClient,
        access: Access,
        timeout: float,
    ) -> None:
        self._load = load
        self._client = client
        self._secrets = access.secrets
        self._url = access.url + "/v1/jobs"
        self._server = _redact(access.url, access.secrets)
        self._timeout = timeout
        # The job that this call's submission made.
        self.job_id: str | None = None
        self._deadline = asyncio.get_running_loop().time() + timeout
        # What a submission that leaves it unknown whether a job was made tells
        # the loads that wait for it, a cancelled one among them.
        self.lost: NotRead | None = None

    def remaining(self) -> float:
        return self._deadline - asyncio.get_running_loop().time()

    def _said(self, value: object) -> str:
        """A string a server wrote, short and on one line, or nothing."""
        if not isinstance(value, str):
            return ""
        # Redacted before it is cut: a cut credential would not be found.
        shown = _redact(value, self._secrets)[:500]
        return "".join(c if c.isprintable() else " " for c in shown)

    def _shown(self, job_id: str) -> str:
        return _redact(job_id, self._secrets)

    def _left_to_connect(self, since: float) -> float:
        """What is left to the tries to connect that began at ``since``."""
        until = min(self._deadline, since + CONNECTING)
        return until - asyncio.get_running_loop().time()

    def _timeouts(self, read: float, since: float | None) -> httpx.Timeout:
        """A request's limits: with ``since``, its try to connect ends with the
        time that the tries have."""
        connect, pool = LIMITS.connect, LIMITS.pool
        if since is not None:
            left = max(self._left_to_connect(since), _LEAST_TO_CONNECT)
            connect, pool = min(connect, left), min(pool, left)
        return httpx.Timeout(connect=connect, pool=pool, write=LIMITS.write, read=read)

    async def _pause_to_retry(
        self,
        pauses: Iterator[float],
        asked: float | None,
        to_connect: float | None = None,
    ) -> bool:
        """Pause before another attempt: as long as was ``asked``, or with
        back-off. ``False``, at once, if the deadline leaves no time for one,
        or ``to_connect``, what is left to the tries to connect."""
        remaining = self.remaining()
        if remaining <= 0 or (asked or 0) > remaining:
            return False
        pause = next(pauses)
        if asked is not None:
            pause = max(asked, PACING.first)
        if to_connect is not None and pause >= to_connect:
            return False
        await asyncio.sleep(min(pause, remaining))
        return True

    # The submission.

    async def submit(
        self, document: bytes, accepted: Callable[[str], None]
    ) -> str | NotRead:
        """The ID of the job made for ``document``, which ``accepted`` is told at
        once, or why there is none."""
        pauses = PACING.pauses()
        # When the first of the tries that did not connect began.
        since: float | None = None
        while True:
            started = asyncio.get_running_loop().time()
            timeout = self._timeouts(
                LIMITS.submission_read, started if since is None else since
            )
            # Its limits are each on one read or write, so the whole of it has a
            # bound of its own.
            until = asyncio.get_running_loop().time() + LIMITS.submission_total
            post = asyncio.create_task(
                self._client.post(
                    self._url,
                    files={"document": ("document", document)},
                    timeout=timeout,
                )
            )
            try:
                await asyncio.wait([post], timeout=LIMITS.submission_total)
            except asyncio.CancelledError:
                await self._settle(post, until, accepted)
                raise
            if not post.done():
                # Kept before the next wait, at which the load may be cancelled.
                self.lost = _unknown(
                    f"no whole answer within {LIMITS.submission_total:g} s"
                )
                post.cancel()
                await asyncio.wait([post])
                return self.lost
            answer = self._answered(post)
            if isinstance(answer, _Accepted):
                self._accept(answer.job_id, accepted)
                return answer.job_id
            if isinstance(answer, NotRead):
                return answer
            unreached = answer.code == "unreachable"
            since = (since or started) if unreached else None
            left = None if since is None else self._left_to_connect(since)
            if await self._pause_to_retry(pauses, answer.asked, left):
                continue
            if unreached and not self._load.heard:
                raise LoadStoppedError(
                    f"{self._unreached(answer.problem)}; no job was made"
                )
            given = (
                f"the {CONNECTING:g} s given to connecting leave"
                if unreached and self._timeout > CONNECTING
                else f"the deadline of {self._timeout:g} s leaves"
            )
            return NotRead(
                answer.code,
                "the document was not submitted, and no job was made: "
                f"{answer.problem}, and {given} no time to try again",
            )

    def _accept(self, job_id: str, accepted: Callable[[str], None]) -> None:
        self.job_id = job_id
        accepted(job_id)
        _log.info("job %s: submitted", self._shown(job_id))

    def _unreached(self, problem: str) -> str:
        """``problem`` with the server's address, for the load that ends."""
        within = min(self._timeout, CONNECTING)
        return (
            problem.replace("the server", f"the server at {self._server}", 1)
            + f", after trying for at most {within:g} s"
        )

    async def _settle(
        self,
        post: "asyncio.Task[httpx.Response]",
        until: float,
        accepted: Callable[[str], None],
    ) -> None:
        """A load that is cancelled while it submits still learns of the job it
        made, within the bound of the submission."""
        loop = asyncio.get_running_loop()
        while not post.done() and (left := until - loop.time()) > 0:
            with suppress(asyncio.CancelledError):  # It is raised afterwards.
                await asyncio.wait([post], timeout=left)
        if not post.done():
            post.cancel()
            self.lost = _unknown("the load was cancelled before an answer came")
            return
        # What would fail every document made no job, and is of no use now.
        with suppress(LoaderSetupError):
            answer = self._answered(post)
            if isinstance(answer, _Accepted):
                self._accept(answer.job_id, accepted)
            elif isinstance(answer, NotRead) and answer.code == "outcome_unknown":
                self.lost = answer

    def _answered(
        self, post: "asyncio.Task[httpx.Response]"
    ) -> _Accepted | _Again | NotRead:
        """What a submission that is over made: a job; no job, and it may be sent
        again; or no job to be had. Raises ``LoaderSetupError``."""
        if post.cancelled():
            return _unknown("it was cancelled")
        # Taken from the task, so that no error raised here carries the client's,
        # which holds the request and its credentials.
        error = post.exception()
        if isinstance(error, _NOT_CONNECTED):
            if _is_certificate_refused(error):
                raise _certificate_refused()
            if _is_proxy_credentials_refused(error):
                raise LoaderSetupError(f"{_PROXY_REFUSED}; no job was made")
            why = _why_not_connected(error)
            return _Again("unreachable", f"the server could not be reached ({why})")
        if error is not None:
            # Whatever fails once sending may have begun.
            return _unknown(type(error).__name__)
        response = post.result()
        self._load.heard = True
        status = response.status_code
        body = _json_object(response)
        if status == 202:
            job_id = body.get("job_id")
            # It becomes a segment of the paths that are read.
            if not isinstance(job_id, str) or not _JOB_ID.fullmatch(job_id):
                return _unknown("an accepted answer without a job ID that is one")
            return _Accepted(job_id)
        code = body.get("code")
        # The perimeter refuses before the target, so a 429 made no job. A target
        # answers 503 `service_unavailable` only when it made none either, and
        # 500 when it does not know.
        if status == 429:
            return _Again(
                "service_unavailable",
                "the server limits the rate of requests (429)",
                _retry_after(response),
            )
        if status == 503 and code == "service_unavailable":
            return _Again(
                "service_unavailable",
                "the server cannot take a document now (503)",
                _retry_after(response),
            )
        if status in (401, 403):
            raise LoaderSetupError(f"{_refused_credentials(status)}; no job was made")
        if status in (404, 405):
            raise LoaderSetupError(
                f"the submission was answered {status}: server= may not be the "
                "address of the server's API"
            )
        if 400 <= status < 500:
            if isinstance(code, str) and code in _REFUSALS:
                named = code
            elif status == 413:  # A proxy's own refusal of a large body.
                named = "document_too_large"
            else:
                named = "answer_not_understood"
            said = (self._said(code), self._said(body.get("detail")))
            return NotRead(
                named,
                f"the server refused the document ({status}); no job was made",
                detail=": ".join(filter(None, said)),
            )
        return _unknown(f"answered {status}")

    # The job and its result.

    async def outcome(self, job_id: str, *, continued: bool) -> Result | NotRead:
        """The result of the job, or why there is none. A ``continued`` job is
        read at once."""
        pauses = PACING.pauses()
        if not continued:
            await asyncio.sleep(min(next(pauses), max(self.remaining(), 0)))
        while True:
            job = await self._answer(job_id, "")
            if isinstance(job, NotRead):
                return job
            status = job.get("status")
            if status in ("succeeded", "partial"):
                break
            if status == "failed":
                error = job.get("error")
                why = (
                    cast("dict[str, object]", error) if isinstance(error, dict) else {}
                )
                said = (self._said(why.get("code")), self._said(why.get("message")))
                return self._no_result(
                    job_id,
                    "processing_failed",
                    "the server's job for the document failed",
                    detail=": ".join(filter(None, said)),
                )
            if not isinstance(status, str):
                return self._no_result(
                    job_id,
                    "answer_not_understood",
                    "the answer to a read of the job is not a job: server= may not "
                    "be the address of the server's API, or something before it, "
                    "such as a sign-in page, answered",
                )
            if status not in ("queued", "running"):
                return self._no_result(
                    job_id,
                    "answer_not_understood",
                    "the server's job has a status that this package does not "
                    "know: the server may be newer than the package",
                )
            if (remaining := self.remaining()) <= 0:
                return self._out_of_time(job_id, f"it is {status}")
            await asyncio.sleep(min(next(pauses), remaining))
        body = await self._answer(job_id, "/result")
        if isinstance(body, NotRead):
            return body
        return self._result(job_id, body)

    def _result(self, job_id: str, body: dict[str, object]) -> Result | NotRead:
        # What this version cannot read is refused whole, never read in part.
        with suppress(ValidationError, ValueError, RecursionError):
            redacted = _redacted(body, self._secrets)
            result = Result.model_validate_json(json.dumps(redacted))
            if redacted == body:
                return result
            findings = (*result.findings, _TAKEN_OUT)
            return result.model_copy(update={"findings": findings})
        if _is_newer(body):
            reason = (
                "the server's answer is newer than this package reads: upgrade "
                "langchain-avikala"
            )
        else:
            reason = "the server's answer is not a result that this package reads"
        return self._no_result(job_id, "answer_not_understood", reason)

    async def _answer(self, job_id: str, what: str) -> dict[str, object] | NotRead:
        """The body of a read of the job, repeated on what may pass."""
        pauses = PACING.pauses()
        since: float | None = None
        while True:
            asked, refused, unreached = None, None, False
            started = asyncio.get_running_loop().time()
            # A job of an earlier load, at a server that has not answered in
            # this one: the tries to connect have their own time.
            first = None if self._load.heard else (since or started)
            timeout = self._timeouts(LIMITS.read, first)
            # Past the deadline, one last read is given a moment.
            allowed = max(self.remaining(), PACING.first)
            if first is not None and timeout.connect is not None:
                # So that a try to connect ends before the read is given up.
                allowed = max(allowed, timeout.connect + PACING.first)
            try:
                async with asyncio.timeout(allowed):
                    response = await self._client.get(
                        f"{self._url}/{job_id}{what}", timeout=timeout
                    )
            except TimeoutError:
                problem = "a read of it had no answer"
            except httpx.TransportError as error:
                if _is_certificate_refused(error):
                    refused = str(_certificate_refused())
                elif _is_proxy_credentials_refused(error):
                    refused = _PROXY_REFUSED
                unreached = first is not None and isinstance(error, _NOT_CONNECTED)
                problem = (
                    f"the server could not be reached ({_why_not_connected(error)})"
                )
            except Exception as error:
                return self._no_result(
                    job_id,
                    "outcome_unknown",
                    f"a read of the job failed ({type(error).__name__})",
                )
            else:
                self._load.heard = True
                if response.status_code == 200:
                    return _json_object(response)
                failed = self._not_read(job_id, response)
                if isinstance(failed, NotRead):
                    return failed
                problem = failed
                asked = _retry_after(response)
            # Raised out here, where it carries none of the client's errors.
            if refused is not None:
                raise LoadStoppedError(refused, job=self._shown(job_id))
            since = (since or started) if unreached else None
            left = None if since is None else self._left_to_connect(since)
            if not await self._pause_to_retry(pauses, asked, left):
                if unreached:
                    raise LoadStoppedError(
                        self._unreached(problem), job=self._shown(job_id)
                    )
                return self._out_of_time(job_id, problem)

    def _not_read(self, job_id: str, response: httpx.Response) -> str | NotRead:
        """Why a read that can be repeated failed, or what became of the job."""
        status = response.status_code
        code = _json_object(response).get("code")
        if status in _PASSING:
            return f"a read of it was answered {status}"
        if status == 409 and code == "job_not_finished":
            return "its result is not ready"
        if status == 409 and code == "job_failed":
            return self._no_result(
                job_id, "processing_failed", "the server's job for the document failed"
            )
        if status == 404 and code == "job_not_found":
            return self._no_result(
                job_id,
                "job_gone",
                "the server no longer has the job; loading the file again submits "
                "it anew",
            )
        if status in (401, 403):
            raise LoadStoppedError(
                _refused_credentials(status), job=self._shown(job_id)
            )
        return self._no_result(
            job_id, "outcome_unknown", f"a read of the job was answered {status}"
        )

    def _out_of_time(self, job_id: str, state: str) -> NotRead:
        return self._no_result(
            job_id,
            "timed_out",
            f"the server's job had not finished after {self._timeout:g} s: {state}",
        )

    def _no_result(
        self, job_id: str, code: str, reason: str, *, detail: str = ""
    ) -> NotRead:
        if code not in _OVER:
            kept = "it runs on" if code == "timed_out" else "the job was kept"
            reason += (
                f"; {kept}, and loading the same file from the same server again in "
                "this process continues it"
            )
        return NotRead(code, reason, detail=detail, job=self._shown(job_id))


def _unknown(why: str) -> NotRead:
    return NotRead(
        "outcome_unknown",
        f"the submission's outcome is unknown ({why}): a job may exist on the "
        "server, so the document was not sent again; loading it again submits it "
        "anew",
    )


def _refused_credentials(status: int) -> str:
    return (
        f"the server's perimeter refused the credentials ({status}): check auth= "
        f"and the {_PREFIX} variables"
    )


def _causes(error: BaseException) -> Iterator[BaseException]:
    """``error``, and what it was raised for, a group's members included."""
    waiting, seen = [error], set[int]()
    while waiting:
        cause = waiting.pop(0)
        if id(cause) in seen:
            continue
        seen.add(id(cause))
        yield cause
        if isinstance(cause, BaseExceptionGroup):
            waiting += cast("BaseExceptionGroup[BaseException]", cause).exceptions
        if (under := cause.__cause__ or cause.__context__) is not None:
            waiting.append(under)


_FAILURES = (
    (socket.gaierror, "DNS: its name was not found"),
    (ssl.SSLError, "TLS failed"),
    (ConnectionRefusedError, "the connection was refused"),
    (httpx.TimeoutException, "no connection in time"),
)


def _why_not_connected(error: BaseException) -> str:
    """The type of a failure to connect, in words that quote nothing of it."""
    if isinstance(error, httpx.ProxyError):
        return "the proxy did not connect to it"
    causes = list(_causes(error))
    for kind, words in _FAILURES:
        if any(isinstance(cause, kind) for cause in causes):
            return words
    return type(error).__name__


def _is_certificate_refused(error: BaseException) -> bool:
    return any(
        isinstance(cause, ssl.SSLCertVerificationError) for cause in _causes(error)
    )


_PROXY_REFUSED = (
    "the proxy that the environment names refused the credentials (407): check "
    "HTTPS_PROXY and ALL_PROXY"
)


def _is_proxy_credentials_refused(error: BaseException) -> bool:
    return isinstance(error, httpx.ProxyError) and str(error).startswith("407")


def _certificate_refused() -> LoaderSetupError:
    """What gives up on every document: a later one meets the same certificate."""
    return LoaderSetupError(
        "the server's certificate could not be verified; for a private "
        f"certificate authority, set {_PREFIX}CA_FILE"
    )


def _json_object(response: httpx.Response) -> dict[str, object]:
    """The answer's body, if it is a JSON object, or an empty one."""
    try:
        body: object = response.json()
    except (ValueError, RecursionError):
        return {}
    return cast("dict[str, object]", body) if isinstance(body, dict) else {}


def _retry_after(response: httpx.Response) -> float | None:
    """The seconds a ``Retry-After`` header asks for, if it says."""
    value = response.headers.get("retry-after", "").strip()
    if value.isdecimal():
        return float(value)
    try:
        at = email.utils.parsedate_to_datetime(value)
        return max(0.0, (at - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return None


def _minor(value: object) -> tuple[int, int] | None:
    """The major and minor of a version ``value``."""
    if isinstance(value, str) and (found := re.match(r"(\d{1,9})\.(\d{1,9})\.", value)):
        return int(found[1]), int(found[2])
    return None


def _is_newer(body: Mapping[str, object]) -> bool:
    """Whether ``body`` says that it is of a later version than this package
    reads: by its version, or by a state of a check that it does not know."""
    said, ours = _minor(body.get("schema_version")), _minor(SCHEMA_VERSION)
    if said is not None and ours is not None and said > ours:
        return True
    checks = body.get("checks")
    if not isinstance(checks, list):
        return False
    states = (
        cast("dict[str, object]", check).get("state")
        for check in cast("list[object]", checks)
        if isinstance(check, dict)
    )
    return any(isinstance(state, str) and state not in CheckState for state in states)
