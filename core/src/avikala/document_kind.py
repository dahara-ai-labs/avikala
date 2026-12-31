"""What kind of document a result is of: one question about the start of its
Markdown, put to a small **decision model** on this computer.

The model is Kev-4B, served by the local **engine**; ``avikala setup --kind``
fetches it, and nothing here downloads anything. The question, the options with
their descriptions, the two orders they are asked in, the number of characters
asked about and the limit below which the answer is ``not_known`` are the ones
the model was tested with. A change of any of them needs a new test, and changes
``kind_version``.

The text of a document is sent to that engine alone, on the loopback address. It
stands apart from the question in the request, and only the probabilities of the
options are read back, so whatever it says, it can sway no more than its own
document's label.
"""

import hashlib
import json
import threading
from collections.abc import Callable, Iterable, Sequence
from http import HTTPStatus
from typing import Literal, cast

import httpx
from pydantic import BaseModel, ConfigDict

from avikala.local import engine
from avikala.local.engine import Local, LocalEngineError, RunningEngine
from avikala.local.pins import PINS, Pins
from avikala.result import Result

Kind = Literal[
    "invoice",
    "statement",
    "legal",
    "letter",
    "form",
    "certificate",
    "report",
    "paper",
    "slides",
    "manual",
    "other",
    "not_known",
]

QUESTION = "What kind of document is the page in `text` from?"

OPTIONS = {
    "invoice": "an invoice, a bill, a cash memo or a payment receipt",
    "statement": "a statement of a bank or card account, with movements and balances",
    "legal": "a contract, agreement, deed, insurance policy, affidavit, law, "
    "regulation or court order",
    "letter": "a letter or a notice, such as a circular, a memo or a public notice",
    "form": "a form, blank or filled in, made of named fields to fill in",
    "certificate": "a certificate or an identity paper",
    "report": "a report of findings or of a period's work, such as an annual, "
    "research, inspection or lab report",
    "paper": "a scientific article",
    "slides": "a presentation slide",
    "manual": "instructions for use, a user guide or a handbook of procedures",
    "other": "anything else, such as a quotation, a purchase order, a payslip, an "
    "exam paper, a textbook, a newspaper, a brochure, a timetable, minutes, or a "
    "page with almost nothing on it",
}
"""The kinds the model chooses from, each with what it is told the kind is."""

CHARACTERS = 3000
"""How much of the Markdown is asked about, from its start."""

LIMIT = 0.60
"""The least probability, the average of the two orders, at which a kind is
given."""

ENGINE_MEMORY = "about 5.5 GB"
"""What the engine takes with the model, to tell the person who starts it."""

# The statuses of a question the engine will not read, such as one too long.
_REFUSED = frozenset({HTTPStatus.BAD_REQUEST})

_ANSWER_SECONDS = 300.0

# An engine takes gigabytes of memory: one at a time.
_ONE_AT_A_TIME = threading.Lock()


class DocumentKind(BaseModel):
    """The answer for one document, which can be kept as JSON."""

    model_config = ConfigDict(frozen=True)

    document_kind: Kind
    probability: float | None
    """That of the likeliest kind, also where it is too low to name it; ``None``
    where the model gave none, as for a document with no text."""

    by: str
    """Who says so: ``model``."""

    version: str
    """``kind_version`` when it was asked."""


def kind_version(pins: Pins = PINS) -> str:
    """A stamp that changes when the model, the question, the options, their
    order, the text asked about or the limit does, so that a kept answer can be
    told from one of today."""
    if pins.decider is None:
        raise LocalEngineError("there is no model for the kind of a document")
    asked = [
        pins.decider.weights.sha256,
        QUESTION,
        list(OPTIONS.items()),
        _orders(),
        CHARACTERS,
        LIMIT,
    ]
    written = json.dumps(asked, ensure_ascii=False).encode()
    return f"kind-{hashlib.sha256(written).hexdigest()[:12]}"


def document_kinds(
    results: Iterable[Result],
    *,
    local: Local | None = None,
    wait_ready: float = engine.START_SECONDS,
) -> list[DocumentKind]:
    """What kind of document each of ``results`` is of, in their order, with one
    start of the engine for all of them.

    Raises ``LocalEngineError`` where the engine cannot be used, as where the
    model is not set up; no result then has an answer.
    """
    texts = [result.markdown for result in results]
    return kinds_of_texts(texts, local=local, wait_ready=wait_ready)


def kinds_of_texts(
    markdowns: Sequence[str],
    *,
    local: Local | None = None,
    wait_ready: float = engine.START_SECONDS,
    starting: Callable[[], None] | None = None,
    told: Callable[[DocumentKind], None] | None = None,
) -> list[DocumentKind]:
    """``document_kinds``, of the Markdown of each result alone. ``starting`` is
    called before the engine is started, and ``told`` with each answer."""
    if not markdowns:
        return []
    local = local or Local()
    _check_set_up(local)
    version = kind_version(local.pins)
    answers: list[DocumentKind] = []

    def add(kind: str, probability: float | None) -> None:
        answer = DocumentKind(
            document_kind=cast("Kind", kind),
            probability=probability,
            by="model",
            version=version,
        )
        answers.append(answer)
        if told is not None:
            told(answer)

    # A lone surrogate, which no request can hold, is replaced.
    texts = [
        markdown[:CHARACTERS].encode("utf-8", "replace").decode()
        for markdown in markdowns
    ]
    if not any(text.strip() for text in texts):
        for _ in texts:
            add("not_known", None)
        return answers
    with _ONE_AT_A_TIME:
        if starting is not None:
            starting()
        with (
            engine.running_decider(local, timeout=wait_ready) as running,
            httpx.Client(trust_env=False, timeout=_ANSWER_SECONDS) as client,
        ):
            for text in texts:
                add(*_judged(client, running, text))
    return answers


def _check_set_up(local: Local) -> None:
    if (reason := engine.unsupported_decider(local)) is not None:
        raise LocalEngineError(reason)
    try:
        engine.check_decider_installed(local)
    except (LocalEngineError, OSError) as error:
        raise LocalEngineError(f"{error}. Run `avikala setup --kind`") from None


def _orders() -> list[list[str]]:
    """The options as they are listed, and reversed."""
    names = list(OPTIONS)
    return [names, names[::-1]]


def _judged(
    client: httpx.Client, running: RunningEngine, text: str
) -> tuple[str, float | None]:
    """The kind of the document whose Markdown starts with ``text``, and the
    probability of the likeliest one."""
    if not text.strip():
        return "not_known", None
    asked: list[dict[str, float]] = []
    for order in _orders():
        if (given := _ask(client, running, text, order)) is None:
            return "not_known", None
        asked.append(given)
    mean = {name: sum(each[name] for each in asked) / len(asked) for name in OPTIONS}
    likeliest = max(mean, key=mean.__getitem__)
    probability = mean[likeliest]
    return likeliest if probability >= LIMIT else "not_known", probability


def _ask(
    client: httpx.Client, running: RunningEngine, text: str, order: list[str]
) -> dict[str, float] | None:
    """The probability of each kind, with the options in ``order``, or ``None``
    where the engine refuses this text. No message quotes the engine, which can
    quote the document."""
    question = {
        "type": "choice",
        "instructions": QUESTION,
        "criteria": {name: OPTIONS[name] for name in order},
    }
    try:
        response = client.post(
            f"{running.url}/v1/systemone",
            json={"state": {"text": text}, "questions": {"q": question}},
            headers={"Authorization": f"Bearer {running.key}"},
        )
    except httpx.HTTPError:
        raise _failed(running, "did not answer") from None
    if response.status_code in _REFUSED:
        return None
    if response.status_code != HTTPStatus.OK:
        raise _failed(running, f"answered HTTP {response.status_code}")
    try:
        answered = response.json()["answers"]["q"]["probabilities"]
        given = {name: float(answered[name]) for name in OPTIONS}
    except (ValueError, KeyError, TypeError):
        raise _failed(running, "gave an answer that cannot be read") from None
    if not all(0 <= value <= 1 for value in given.values()):
        raise _failed(running, "gave an answer that cannot be read")
    return given


def _failed(running: RunningEngine, how: str) -> LocalEngineError:
    # Raised inside the engine's block, so what the engine wrote is kept.
    return LocalEngineError(
        f"the local engine {how}; what it wrote is in {running.log}"
    )
