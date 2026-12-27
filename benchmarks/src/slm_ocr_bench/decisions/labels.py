"""Question files and label files, and the split of the labels (C353).

A question file is the JSON of one ``Question``. A label file is JSON Lines, one
item a line::

    {"id": "a-1", "group": "a", "question": "title-or-header",
     "options": ["title", "running header"],
     "evidence": {"state": {"text": "Results"}, "pictures": ["a-1.png"]},
     "answer": "title", "source": "two readers of the picture"}

Both stay outside the repository (C357). A picture's path is read from the label
file's directory.

``group`` names the **unit**: the document, or the page where each page is a
document of its own. It is the unit of the split, of every interval and of every
draw. Units are dealt 20, 30 and 50 in a hundred to the **choose**, **calibrate**
and **test** parts, within strata so that a rare answer is in every part: a unit
is in the stratum of the rarest right answer among its items, and a stratum's
units are dealt in the order of a seeded hash of their names. The split is so
made from names and right answers alone, and adding labels can move a unit.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Annotated

from pydantic import Field, JsonValue, ValidationError

from slm_ocr_bench.decisions.frozen import Frozen, FrozenError
from slm_ocr_bench.decisions.interface import (
    DecisionError,
    Evidence,
    Question,
    picture_type,
)
from slm_ocr_bench.decisions.limits import CALIBRATE_PERCENT, CHOOSE_PERCENT, SEED
from slm_ocr_bench.decisions.limits import Part as LabelPart
from slm_ocr_modal.published import Part, optional

_Name = Annotated[str, Field(pattern=r"\S")]


class LabelError(DecisionError):
    """A question file or a label file that is wrong."""


class _Evidence(Part):
    state: dict[str, JsonValue]
    pictures: tuple[_Name, ...] | None = optional()


class _Line(Part):
    id: _Name
    group: _Name
    question: _Name
    options: tuple[str, ...]
    evidence: _Evidence
    answer: str
    source: _Name


@dataclass(frozen=True)
class Item:
    id: str
    unit: str
    evidence: Evidence
    answer: str
    source: str


def deal(items: Sequence[tuple[str, str]]) -> dict[str, LabelPart]:
    """The part of each unit, of ``items`` given as (unit, right answer)."""
    counts = Counter(answer for _, answer in items)

    def rarity(answer: str) -> tuple[int, str]:
        return counts[answer], answer

    rarest: dict[str, str] = {}
    for unit, answer in items:
        rarest[unit] = min(rarest.get(unit, answer), answer, key=rarity)

    def place(unit: str) -> bytes:
        return hashlib.sha256(f"{SEED}\0{unit}".encode()).digest()

    dealt: dict[str, LabelPart] = {}
    for stratum in sorted(counts):
        units = sorted((u for u, a in rarest.items() if a == stratum), key=place)
        # Rounded to the nearest, a half upwards, in whole numbers.
        chosen = (len(units) * CHOOSE_PERCENT + 50) // 100
        calibrated = (len(units) * (CHOOSE_PERCENT + CALIBRATE_PERCENT) + 50) // 100
        dealt.update(dict.fromkeys(units[:chosen], "choose"))
        dealt.update(dict.fromkeys(units[chosen:calibrated], "calibrate"))
        dealt.update(dict.fromkeys(units[calibrated:], "test"))
    return dealt


class Labels:
    """A label file that has been read and checked. Its items are given a part
    at a time: the calibration and the test part only for a frozen decider."""

    def __init__(
        self,
        name: str,
        items: tuple[Item, ...],
        *,
        sha256: str,
        pictures_sha256: str,
    ) -> None:
        self._name = name
        self._items = items
        self._parts = deal([(item.unit, item.answer) for item in items])
        self.sha256 = sha256
        self.pictures_sha256 = pictures_sha256
        self.labels = len(items)
        self.units = len(self._parts)
        self.answers = dict(Counter(item.answer for item in items))
        """How many items each right answer has."""

    def units_in(self, part: LabelPart) -> int:
        return sum(to == part for to in self._parts.values())

    def _part(self, part: LabelPart) -> tuple[Item, ...]:
        found = tuple(i for i in self._items if self._parts[i.unit] == part)
        if not found:
            raise LabelError(f"{self._name} has no label in the {part} part")
        return found

    def _opened_by(self, frozen: Frozen) -> None:
        if (frozen.labels_sha256, frozen.pictures_sha256) != (
            self.sha256,
            self.pictures_sha256,
        ):
            raise FrozenError(
                f"the decider was frozen on other labels than {self._name}, "
                "or other pictures"
            )

    def choose(self) -> tuple[Item, ...]:
        return self._part("choose")

    def calibrate(self, frozen: Frozen) -> tuple[Item, ...]:
        self._opened_by(frozen)
        return self._part("calibrate")

    def test_part(self, frozen: Frozen) -> tuple[Item, ...]:
        self._opened_by(frozen)
        return self._part("test")


def _first_error(failed: ValidationError) -> str:
    error = failed.errors()[0]
    where = ".".join(str(part) for part in error["loc"])
    return f"{where}: {error['msg']}" if where else error["msg"]


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as failed:
        raise LabelError(f"{path.name} cannot be read: {failed.strerror}") from failed


def load_question(path: Path) -> tuple[Question, str]:
    """The question of ``path``, and the file's SHA-256."""
    data = _read(path)
    try:
        question = Question.model_validate_json(data)
    except ValidationError as failed:
        raise LabelError(f"{path.name}: {_first_error(failed)}") from None
    return question, hashlib.sha256(data).hexdigest()


class _LineError(Exception):
    """What is wrong with a line."""


def _picture(directory: Path, given: str) -> tuple[Path, str]:
    relative = PurePosixPath(given)
    if relative.is_absolute() or ".." in relative.parts:
        raise _LineError(
            f"the picture {given} is not within the label file's directory"
        )
    path = directory / relative
    try:
        data = path.read_bytes()
    except OSError as failed:
        raise _LineError(f"the picture {given} cannot be read") from failed
    if picture_type(data) is None:
        raise _LineError(f"the picture {given} is not a PNG or JPEG picture")
    return path, hashlib.sha256(data).hexdigest()


def _item(
    text: str, directory: Path, question: Question, pictures: dict[Path, str]
) -> Item:
    try:
        line = _Line.model_validate_json(text)
    except ValidationError as failed:
        raise _LineError(_first_error(failed)) from None
    if line.question != question.name:
        raise _LineError(f"its question is {line.question!r}, not {question.name!r}")
    if sorted(line.options) != sorted(question.names):
        raise _LineError("its options are not the question's options")
    if line.answer not in question.names:
        raise _LineError(f"its answer {line.answer!r} is no option")
    try:
        # JSON has no NaN and no Infinity, and a JsonValue lets them in.
        json.dumps(line.evidence.state, allow_nan=False)
    except ValueError:
        raise _LineError("evidence.state holds a number that is not finite") from None
    if not (line.evidence.state or line.evidence.pictures):
        raise _LineError("it has no evidence")
    found = [_picture(directory, given) for given in line.evidence.pictures or ()]
    pictures.update(found)
    evidence = Evidence(line.evidence.state, tuple(path for path, _ in found))
    return Item(line.id, line.group, evidence, line.answer, line.source)


def load(path: Path, question: Question) -> Labels:
    """Read and check every line of ``path``; an error names the line."""
    data = _read(path)
    pictures: dict[Path, str] = {}
    items: list[Item] = []
    seen: set[str] = set()
    for number, raw in enumerate(data.split(b"\n"), 1):
        # The last line ends the file; an empty one before it is wrong.
        if not raw and number == data.count(b"\n") + 1:
            break
        try:
            item = _item(
                raw.decode("utf-8", errors="strict"), path.parent, question, pictures
            )
            if item.id in seen:
                raise _LineError(f"the id {item.id!r} is given twice")
        except UnicodeDecodeError:
            raise LabelError(f"{path.name} line {number}: not UTF-8") from None
        except _LineError as wrong:
            raise LabelError(f"{path.name} line {number}: {wrong}") from None
        seen.add(item.id)
        items.append(item)
    if not items:
        raise LabelError(f"{path.name} has no labels")
    named = sorted(
        (path_of.relative_to(path.parent).as_posix(), digest)
        for path_of, digest in pictures.items()
    )
    return Labels(
        path.name,
        tuple(items),
        sha256=hashlib.sha256(data).hexdigest(),
        pictures_sha256=hashlib.sha256(json.dumps(named).encode()).hexdigest(),
    )
