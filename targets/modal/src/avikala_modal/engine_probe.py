"""Requests to an **engine** served on Modal, sent by hand: what the session of
tasks 4.5 to 4.7 observes that the pipeline's client does not report, such as a
streamed answer's first token (C60), the prompt tokens of one image, and what a
stopping engine answers.

Each request is the pipeline's own where it says so: the image prepared as the
recogniser profile does it, its prompt and its sampling. A 303 to the same
origin, which is how Modal answers a request still running after 150 s, is
followed with a ``GET``, as the pipeline's client does (C61). Nothing here logs,
and an engine's address is in no error that is raised.
"""

import base64
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BytesIO
from typing import Any, cast

import httpx
from PIL import Image

from avikala.pipeline.profiles import RecogniserProfile

COMPLETIONS = "/v1/chat/completions"
HEALTH = "/health"

# The longest one request is silent for: more than the 150 s after which Modal
# answers with a redirect.
READ_TIMEOUT = 200.0
_MAX_REDIRECTS = 20
# What a proxy or an engine that is still starting answers.
_NOT_YET = frozenset({502, 503, 504})
_RETRY_SECONDS = 2.0


class ProbeError(Exception):
    """An engine that did not answer as the session needs. Its message holds no
    address."""


ALLOW_THE_PROXY = (
    "On a workspace with RBAC a new proxy token is allowed into no environment: "
    "run `modal workspace proxy-tokens allow <token ID> <environment>`, and check "
    "with `modal workspace proxy-tokens list -e <environment>`."
)
"""What to do about a 401 to a request with a token's headers."""


def refused_credentials() -> str:
    return f"the proxy answered 401 to the token's headers. {ALLOW_THE_PROXY}"


def now() -> datetime:
    return datetime.now(UTC)


def encoded(image: Image.Image, profile: RecogniserProfile) -> bytes:
    """``image`` at the profile's size and in its encoding, as the pipeline sends
    it."""
    size = profile.geometry.resized(*image.size)
    buffer = BytesIO()
    cast("Any", image).resize(size, Image.Resampling.BICUBIC).save(
        buffer, format=profile.image_format, quality=95
    )
    return buffer.getvalue()


def sampling(profile: RecogniserProfile, **extra: object) -> dict[str, object]:
    """The sampling fields the pipeline sends for ``profile``, and ``extra``."""
    return (
        profile.sampling.model_dump(exclude_none=True)
        | {"max_tokens": profile.max_tokens}
        | extra
    )


def body(
    model: str,
    prompt: str,
    fields: Mapping[str, object],
    image: bytes | None = None,
    image_format: str = "png",
) -> dict[str, object]:
    """A chat completion with ``prompt``, about ``image`` if there is one, laid
    out as the pipeline's client lays it out."""
    content: list[dict[str, object]] = []
    if image is not None:
        url = f"data:image/{image_format};base64,{base64.b64encode(image).decode()}"
        content.append({"type": "image_url", "image_url": {"url": url}})
    content.append({"type": "text", "text": prompt})
    return dict(fields) | {
        "model": model,
        "messages": [{"role": "user", "content": content}],
    }


@dataclass(frozen=True)
class Answer:
    """What one request was answered."""

    status: int | None
    """``None``: no answer, as ``error`` says."""

    finish_reason: str | None = None
    content: str | None = None
    reasoning: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    error: str | None = None
    """The message of an error body, or the type of what the request failed
    with."""

    closes_connection: bool = False
    """The answer's ``Connection`` header asks for the connection to be closed."""

    redirects: int = 0
    seconds: float = 0.0
    logprobs: tuple[float, ...] = field(default=())


@dataclass(frozen=True)
class Streamed:
    """A streamed completion, with the client's points of C60."""

    request_sent: datetime
    first_token_received: datetime
    last_token_received: datetime
    text: str
    resends: int
    """Requests sent again because nothing was serving yet."""


def _message(response: httpx.Response) -> str:
    try:
        found = response.json()
        error = found.get("error", found)
        return str(error.get("message", error))[:500]
    except (ValueError, AttributeError):
        return response.text[:500]


def _same_origin(response: httpx.Response) -> httpx.URL | None:
    """Where a 303 to the origin that was asked points, or ``None``."""
    target = response.next_request
    if response.status_code != 303 or target is None:
        return None
    asked = response.request.url
    if (target.url.scheme, target.url.host, target.url.port) != (
        asked.scheme,
        asked.host,
        asked.port,
    ):
        raise ProbeError("the engine redirected to another origin")
    return target.url


class Engine:
    """One served engine, at ``url`` with the proxy's ``headers``."""

    def __init__(
        self,
        url: str,
        headers: Mapping[str, str],
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], datetime] = now,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.url = url
        self._headers = dict(headers)
        self._transport = transport
        self.clock = clock
        self._sleep = sleep
        self._monotonic = monotonic

    def client(self, *, authenticated: bool = True) -> httpx.Client:
        return httpx.Client(
            base_url=self.url,
            headers=self._headers if authenticated else {},
            transport=self._transport,
            timeout=httpx.Timeout(READ_TIMEOUT, connect=60.0),
            trust_env=False,
        )

    def _exchange(
        self,
        client: httpx.Client,
        method: str,
        path: str,
        content: object = None,
        timeout: float | None = None,
    ) -> tuple[httpx.Response, int]:
        deadline = None if timeout is None else self._monotonic() + timeout
        response = client.request(method, path, json=content)
        redirects = 0
        while (target := _same_origin(response)) is not None:
            redirects += 1
            if redirects > _MAX_REDIRECTS:
                raise ProbeError("the engine redirected too many times")
            if deadline is not None and self._monotonic() >= deadline:
                raise ProbeError(f"no answer within {timeout:g} s: still redirected")
            response = client.get(target)
        return response, redirects

    def unauthenticated(self, content: Mapping[str, object]) -> Answer:
        """The answer to a request with no proxy credentials."""
        with self.client(authenticated=False) as client:
            try:
                response = client.post(COMPLETIONS, json=content)
            except httpx.HTTPError as error:
                return Answer(None, error=type(error).__name__)
        return Answer(response.status_code)

    def get(self, path: str, *, timeout: float | None = None) -> tuple[int, object]:
        """The status of ``GET path``, and its JSON, or ``None`` if it is none.
        Redirects are followed for ``timeout`` seconds at most, where one is
        given."""
        with self.client() as client:
            response, _ = self._exchange(client, "GET", path, timeout=timeout)
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, None

    def complete(
        self,
        content: Mapping[str, object],
        *,
        client: httpx.Client | None = None,
    ) -> Answer:
        """The answer to one completion, sent once. A request that gets no
        answer is one with no status: that is what a stopping engine can give."""
        started = time.monotonic()
        own = client is None
        client = client or self.client()
        try:
            response, redirects = self._exchange(client, "POST", COMPLETIONS, content)
        except (httpx.HTTPError, ProbeError) as error:
            return Answer(
                None,
                error=type(error).__name__,
                seconds=time.monotonic() - started,
            )
        finally:
            if own:
                client.close()
        seconds = time.monotonic() - started
        closes = response.headers.get("connection", "").lower() == "close"
        if response.status_code != 200:
            return Answer(
                response.status_code,
                error=_message(response),
                closes_connection=closes,
                redirects=redirects,
                seconds=seconds,
            )
        try:
            found = cast("dict[str, Any]", response.json())
            choice = cast("dict[str, Any]", found["choices"][0])
            message = cast("dict[str, Any]", choice["message"])
            usage = cast("dict[str, Any]", found.get("usage") or {})
            given = cast("dict[str, Any]", choice.get("logprobs") or {})
            tokens = cast("list[dict[str, Any]]", given.get("content") or [])
            return Answer(
                200,
                finish_reason=choice.get("finish_reason"),
                content=message.get("content"),
                reasoning=message.get("reasoning_content") or message.get("reasoning"),
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                closes_connection=closes,
                redirects=redirects,
                seconds=seconds,
                logprobs=tuple(float(token["logprob"]) for token in tokens),
            )
        except (ValueError, LookupError, TypeError, AttributeError):
            return Answer(
                200,
                error="a 200 that is no completion",
                closes_connection=closes,
                redirects=redirects,
                seconds=seconds,
            )

    def stream(self, content: Mapping[str, object], *, timeout: float) -> Streamed:
        """A streamed completion, with when it was sent and when its first and
        last token arrived. While nothing serves yet, it is sent again, and
        ``request_sent`` stays the first sending's."""
        content = dict(content) | {"stream": True}
        sent = self.clock()
        deadline = self._monotonic() + timeout
        resends = 0
        while True:
            try:
                with self.client() as client:
                    found = self._read_stream(
                        client, content, sent, resends, deadline, timeout
                    )
            except (httpx.NetworkError, httpx.RemoteProtocolError) as error:
                last = type(error).__name__
            except httpx.HTTPError as error:
                raise ProbeError(
                    f"the streamed request failed: {type(error).__name__}"
                ) from None
            else:
                if found is not None:
                    return found
                last = "the engine was not serving yet"
            if self._monotonic() >= deadline:
                raise ProbeError(f"no streamed answer within {timeout:g} s: {last}")
            resends += 1
            self._sleep(_RETRY_SECONDS)

    def _read_stream(
        self,
        client: httpx.Client,
        content: Mapping[str, object],
        sent: datetime,
        resends: int,
        deadline: float,
        timeout: float,
    ) -> Streamed | None:
        request = client.build_request("POST", COMPLETIONS, json=content)
        for _ in range(_MAX_REDIRECTS + 1):
            response = client.send(request, stream=True)
            try:
                if (target := _same_origin(response)) is not None:
                    # Each redirect is some 150 s of an engine that may never
                    # answer.
                    if self._monotonic() >= deadline:
                        raise ProbeError(
                            f"no streamed answer within {timeout:g} s: still redirected"
                        )
                    request = client.build_request("GET", target)
                    continue
                if response.status_code == 401:
                    raise ProbeError(refused_credentials())
                if response.status_code in _NOT_YET:
                    return None
                if response.status_code != 200:
                    response.read()
                    raise ProbeError(
                        f"the streamed request was answered {response.status_code}: "
                        f"{_message(response)}"
                    )
                return self._tokens(response, sent, resends)
            finally:
                response.close()
        raise ProbeError("the engine redirected too many times")

    def _tokens(
        self, response: httpx.Response, sent: datetime, resends: int
    ) -> Streamed:
        first: datetime | None = None
        last: datetime | None = None
        text: list[str] = []
        for line in response.iter_lines():
            data = line.removeprefix("data:").strip()
            if not line.startswith("data:") or data == "[DONE]":
                continue
            try:
                delta = json.loads(data)["choices"][0]["delta"]
                piece = delta.get("content") or delta.get("reasoning_content")
            except (ValueError, LookupError, TypeError, AttributeError):
                raise ProbeError("the stream holds what is no chunk") from None
            if piece:
                last = self.clock()
                first = first or last
                text.append(str(piece))
        if first is None or last is None:
            raise ProbeError("the stream ended with no token")
        return Streamed(sent, first, last, "".join(text), resends)
