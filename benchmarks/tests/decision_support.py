"""What the tests of the decisions bench share: a question, and a stand-in for
an engine's typed questions, on this machine. Its build and its answers are made
up."""

import json
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from typing import Any

from engine_server_support import Answer, Asked, EngineServer, engine_server
from slm_ocr_bench.decisions.interface import Option, Question

BUILD = "b0000-0000000"
MODEL_PATH = "/somewhere/models/made-up-decision.gguf"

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


def props(build: str = BUILD) -> Callable[[Asked], Answer]:
    body = json.dumps({"build_info": build, "model_path": MODEL_PATH})

    def get(asked: Asked) -> Answer:
        return (200, {}, body) if asked.path == "/props" else (404, {}, "")

    return get


@contextmanager
def decision_server(model: Model, *, build: str = BUILD) -> Generator[EngineServer]:
    with engine_server(answers(model), get=props(build)) as server:
        yield server
