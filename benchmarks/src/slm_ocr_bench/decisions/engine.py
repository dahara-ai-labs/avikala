"""A **decider** that is an **engine**'s typed questions: llama-server's
``POST /v1/systemone``.

Only an engine on this machine is asked, so that no evidence leaves it. Anything
but a probability for each option is an error: no answer, another status, an
option missing or unknown, a probability outside 0 to 1, a sum off 1 by more
than 0.01, or no answer in time.
"""

import base64
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Self, cast
from urllib.parse import urlsplit

import httpx

from slm_ocr_bench.decisions.interface import (
    Answer,
    DeciderError,
    Evidence,
    Question,
    checked_probabilities,
    likeliest,
    picture_type,
)

TIMEOUT_SECONDS = 180.0
_LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
# A build as llama-server writes it, such as b1234-abc1234. Nothing with a path
# in it goes into an output file.
_BUILD = re.compile(r"[\w.+() -]{1,100}")


@dataclass(frozen=True)
class EngineFacts:
    build: str
    model_file: str | None
    """The name of the file the engine says it serves, without its directory."""


def _loopback(url: str) -> str:
    """``url`` rebuilt from its host and port, if it is this machine's."""
    refused = DeciderError(
        "the engine must be on this machine: an address such as "
        "http://127.0.0.1:8080, with no path and no user"
    )
    try:
        split = urlsplit(url)
        host, port = split.hostname, split.port
    except ValueError:
        raise refused from None
    if (
        split.scheme != "http"
        or host not in _LOOPBACK
        or "@" in split.netloc
        or split.path not in ("", "/")
        or split.query
        or split.fragment
    ):
        raise refused
    bracketed = f"[{host}]" if ":" in host else host
    return f"http://{bracketed}" + (f":{port}" if port else "")


def _member(value: object, key: str) -> object:
    """``value[key]``, or nothing where ``value`` is no object."""
    if not isinstance(value, Mapping):
        return None
    return cast("Mapping[str, object]", value).get(key)


class SystemOneDecider:
    def __init__(
        self, url: str, name: str, *, timeout: float = TIMEOUT_SECONDS
    ) -> None:
        self.name = name
        # No proxy of the environment stands between this process and the engine.
        self._client = httpx.Client(
            base_url=_loopback(url), timeout=timeout, trust_env=False
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._client.close()

    def _ask(self, method: str, path: str, body: object = None) -> object:
        try:
            response = self._client.request(method, path, json=body)
        except httpx.HTTPError as failed:
            raise DeciderError(
                f"no answer from the engine to {path}: {type(failed).__name__}"
            ) from failed
        if response.status_code != 200:
            raise DeciderError(
                f"the engine answered {path} with status {response.status_code}: "
                f"{response.text[:200]}"
            )
        try:
            return response.json()
        except ValueError:
            raise DeciderError(f"the engine's answer to {path} is not JSON") from None

    def facts(self) -> EngineFacts:
        props = self._ask("GET", "/props")
        build = _member(props, "build_info")
        if not isinstance(build, str) or not _BUILD.fullmatch(build):
            raise DeciderError("the engine does not say its build at /props")
        path = _member(props, "model_path")
        file = re.split(r"[\\/]", path)[-1] if isinstance(path, str) else ""
        return EngineFacts(build, file or None)

    def _data_url(self, evidence: Evidence) -> list[str]:
        urls: list[str] = []
        for picture in evidence.pictures:
            data = picture.read_bytes()
            kind = picture_type(data)
            if kind is None:
                raise DeciderError(f"{picture.name} is not a PNG or JPEG picture")
            urls.append(f"data:{kind};base64,{base64.b64encode(data).decode()}")
        return urls

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        started = time.perf_counter()
        asked: dict[str, object] = {"type": "choice"}
        if (instructions := question.wordings[wording]) is not None:
            asked["instructions"] = instructions
        # The engine takes the options in the order of these keys.
        asked["criteria"] = {name: question.description_of(name) for name in order}
        body: dict[str, object] = {"state": dict(evidence.state)}
        if files := self._data_url(evidence):
            body["files"] = files
        body["questions"] = {question.name: asked}
        response = self._ask("POST", "/v1/systemone", body)
        seconds = time.perf_counter() - started
        given = _member(
            _member(_member(response, "answers"), question.name), "probabilities"
        )
        try:
            probabilities = checked_probabilities(given, question, order=order)
        except ValueError as failed:
            raise DeciderError(f"the engine's answer: {failed}") from None
        return Answer(
            likeliest(probabilities, order), probabilities, self.name, seconds
        )
