"""The answers of a run, written as they come, so that a stopped run goes on
where it was and never asks twice.

A JSON Lines file, one answer a line, under a key made from all that the answer
depends on: the decider, the question's wording, the options in their order and
the evidence, pictures by their SHA-256. A last line that a stopped run left
unfinished is dropped. The latest line of a key counts.

A refusal is written down like an answer and **not reused**: an engine also
answers 500 when a request merely failed, so the next run asks the item again.
One that really is too long is refused again.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from avikala_bench.decisions.interface import (
    Answer,
    Decider,
    DecisionError,
    Evidence,
    Question,
)


class _Kept(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    key: str
    answer: str | None
    probabilities: dict[str, float] | None
    score: float | None
    decider: str
    seconds: float
    refusal: str | None


class AnswerStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._kept: dict[str, Answer] = {}
        data = path.read_bytes() if path.exists() else b""
        whole = data[: data.rfind(b"\n") + 1]
        if whole != data:
            with path.open("r+b") as file:
                file.truncate(len(whole))
        for number, line in enumerate(whole.splitlines(), 1):
            try:
                kept = _Kept.model_validate_json(line)
            except ValidationError:
                raise DecisionError(
                    f"{path.name} line {number} is no answer; delete the file to "
                    "ask everything again"
                ) from None
            if kept.answer is None:
                self._kept.pop(kept.key, None)
                continue
            self._kept[kept.key] = Answer(
                kept.answer,
                kept.probabilities,
                kept.decider,
                kept.seconds,
                kept.score,
                kept.refusal,
            )
        path.parent.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> Answer | None:
        return self._kept.get(key)

    def put(self, key: str, answer: Answer) -> None:
        line = _Kept(
            key=key,
            answer=answer.answer,
            probabilities=(
                None if answer.probabilities is None else dict(answer.probabilities)
            ),
            score=answer.score,
            decider=answer.decider,
            seconds=answer.seconds,
            refusal=answer.refusal,
        ).model_dump_json()
        with self._path.open("a", encoding="utf-8") as file:
            file.write(line + "\n")
        self._kept[key] = answer


class Kept:
    """A decider whose answers are kept in a store. One that is costly to ask is
    not asked again. A rule, which is cheap and may have been changed, is asked
    every time, and keeps the time of its first answer if it answers the
    same."""

    def __init__(
        self,
        decider: Decider,
        identity: Mapping[str, object],
        store: AnswerStore,
        *,
        ask_again: bool = False,
    ) -> None:
        self.name = decider.name
        self._decider = decider
        self._identity = dict(identity)
        self._store = store
        self._ask_again = ask_again

    def _key(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> str:
        asked = {
            "decider": self._identity,
            "question": question.name,
            "instructions": question.wordings[wording],
            "options": [[name, question.description_of(name)] for name in order],
            # Its keys in their order, which the engine is sent.
            "state": evidence.state,
            "pictures": [
                hashlib.sha256(picture.read_bytes()).hexdigest()
                for picture in evidence.pictures
            ],
        }
        return hashlib.sha256(json.dumps(asked).encode()).hexdigest()

    def decide(
        self,
        question: Question,
        wording: str,
        order: Sequence[str],
        evidence: Evidence,
    ) -> Answer:
        key = self._key(question, wording, order, evidence)
        kept = self._store.get(key)
        if kept is not None and not self._ask_again:
            return kept
        answer = self._decider.decide(question, wording, order, evidence)
        if kept is not None and (kept.answer, kept.probabilities, kept.score) == (
            answer.answer,
            answer.probabilities,
            answer.score,
        ):
            return kept
        self._store.put(key, answer)
        return answer
