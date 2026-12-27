"""What the tests of the decisions bench share: a question, and a stand-in for
an engine's typed questions, on this machine. Its build and its answers are made
up."""

import functools
import json
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from typing import Any

import httpx
import pytest

from engine_server_support import Answer, Asked, EngineServer, engine_server
from slm_ocr_bench.decisions.interface import Option, Question

BUILD = "b0000-0000000"
MODEL_FILE = "made-up-decision.gguf"
MODEL_PATH = f"/somewhere/models/{MODEL_FILE}"
# What a stand-in tells of itself at /props, beside its build.
SETTINGS: dict[str, Any] = {
    "model_ftype": "made-up",
    "total_slots": 1,
    "modalities": {"vision": True},
    "chat_template": "",
    "default_generation_settings": {"n_ctx": 4096},
}

QUESTION = Question(
    name="title-or-header",
    options=(
        Option(name="title", description="A heading of the text"),
        Option(name="running header"),
    ),
    wordings={"plain": "What is this line?", "other": "What kind of line is this?"},
    target=0.05,
)

# What the stand-in does with a request: the probability of each option.
Model = Callable[[Any], Mapping[str, object]]


def answers(model: Model) -> Callable[[int, Asked], Answer]:
    """Answers each question of a request with what ``model`` gives it."""

    def answer(number: int, asked: Asked) -> Answer:
        request = asked.json()
        (name,) = request["questions"]
        found = {name: {"probabilities": dict(model(request))}}
        return (200, {}, json.dumps({"answers": found}))

    return answer


def props(build: str = BUILD, **settings: Any) -> Callable[[Asked], Answer]:
    told = {"build_info": build, "model_path": MODEL_PATH, **SETTINGS, **settings}
    body = json.dumps(told)

    def get(asked: Asked) -> Answer:
        return (200, {}, body) if asked.path == "/props" else (404, {}, "")

    return get


@contextmanager
def decision_server(
    model: Model, *, build: str = BUILD, **settings: Any
) -> Generator[EngineServer]:
    with engine_server(answers(model), get=props(build, **settings)) as server:
        yield server


def in_process(monkeypatch: pytest.MonkeyPatch, model: Model) -> EngineServer:
    """A stand-in that answers within this process, for the tests that ask
    thousands of questions: over a socket each costs tens of milliseconds on
    some systems. The adapter itself is tested against ``decision_server``."""
    answer, get = answers(model), props()

    def handle(request: httpx.Request) -> httpx.Response:
        asked = Asked(request.method, request.url.path, {}, request.content)
        status, _, body = get(asked) if request.method == "GET" else answer(0, asked)
        return httpx.Response(status, text=body)

    client = functools.partial(httpx.Client, transport=httpx.MockTransport(handle))
    monkeypatch.setattr(httpx, "Client", client)
    # The adapter asks only an engine on this machine; nothing listens here.
    return EngineServer(base_url="http://127.0.0.1:1")
