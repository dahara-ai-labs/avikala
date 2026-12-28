"""The frozen decider that opens the calibration and the test part (C353), and
the record of what has been read.

What was chosen on the choosing part is written to a file before either other
part is read. The record, ``opened.jsonl``, stands in the labels' directory and
holds the names of the units each step read. A later step of the same question
that would read any of them again opens nothing new, under whatever file name:
a cut-off worked out after a look at the calibration part by another pair has no
guarantee, and a second comparison on the test part decides nothing. The record
cannot know of labels copied to another directory.
"""

import json
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from slm_ocr_bench.decisions.interface import DecisionError
from slm_ocr_modal.published import Part, Text, optional

Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_Share = Annotated[float, Field(gt=0, lt=1)]
Opened = Literal["calibrate", "test"]


class FrozenError(DecisionError):
    """A frozen file that does not open a part."""


class RuleFacts(Part):
    name: Text
    source_sha256: Sha256
    """Of the file the rule is written in."""


class ModelFile(Part):
    name: Text
    sha256: Sha256


class ModelFacts(Part):
    """The model and how it is served: all that its answers depend on, as far as
    it can be told."""

    name: Text
    files: Annotated[tuple[ModelFile, ...], Field(min_length=1)]
    engine_build: Text
    engine_model: Text
    """The file the engine says it serves, which is one of ``files``."""
    engine_settings_sha256: Sha256
    engine_args: Text | None = optional()
    """What the engine was started with that it does not tell, as it was
    given."""


class CutOffs(Part):
    """Absent where none passed, or the decider states no probability."""

    rule: _Share | None = optional()
    model: _Share | None = optional()


class UnitsPerPart(Part):
    choose: Annotated[int, Field(ge=0)]
    calibrate: Annotated[int, Field(ge=0)]
    test: Annotated[int, Field(ge=0)]


class Frozen(Part):
    question: Text
    question_sha256: Sha256
    labels_sha256: Sha256
    pictures_sha256: Sha256
    parts_sha256: Sha256
    units_per_part: UnitsPerPart
    chosen_on_read_units: bool
    """Whether the pair was chosen on units that a calibration or a comparison
    had read, which makes its comparison exploratory."""
    rule: RuleFacts
    model: ModelFacts
    model_revision: Text | None = optional()
    """Where the model's files were taken from, as it was given: the engine
    cannot tell."""
    wording: Text
    orders: Annotated[tuple[tuple[str, ...], ...], Field(min_length=1)]
    target: _Share
    failure_chance: _Share
    stress_passed: bool
    despite_stress: bool


class _Opening(Part):
    part: Opened
    question: Text
    frozen_sha256: Sha256
    state: Literal["opened", "done"]
    units: tuple[str, ...]


RECORD = "opened.jsonl"


@dataclass(frozen=True)
class Opening:
    compared_before: int
    """The comparisons of any of these units that were finished before."""
    by_another: bool
    """Whether another frozen pair was the first to read any of them."""


def _openings(labels: Path) -> list[_Opening]:
    record = labels.parent / RECORD
    try:
        lines = record.read_text("utf-8").splitlines() if record.exists() else []
        return [_Opening.model_validate_json(line) for line in lines]
    except (OSError, ValidationError) as failed:
        # A record that cannot be read says nothing, and is taken for no leave.
        raise FrozenError(f"{record.name} cannot be read") from failed


def _having_read(labels: Path, question: str, units: Collection[str]) -> list[_Opening]:
    """The openings for ``question`` that read any of ``units``, oldest first."""
    ours = set(units)
    return [
        o
        for o in _openings(labels)
        if o.question == question and ours.intersection(o.units)
    ]


def was_read(labels: Path, question: str, units: Collection[str]) -> bool:
    """Whether a calibration or a comparison read any of ``units``."""
    return bool(_having_read(labels, question, units))


def check_opening(
    labels: Path,
    question: str,
    part: Opened,
    frozen_sha256: str,
    units: Collection[str],
    *,
    again: bool,
) -> Opening:
    """What has been read before of ``units``, the units of ``part``. Raise
    ``FrozenError``, unless ``again``, if any was compared already and ``part``
    is the test part, or if another frozen pair has read any and this one none.
    A pair that has read them may go on, and may work a calibration out again,
    which gives the same cut-offs."""
    before = _having_read(labels, question, units)
    compared = sum((o.part, o.state) == ("test", "done") for o in before)
    if not again:
        if part == "test" and compared:
            raise FrozenError(
                f"the test part of {labels.name} was already compared for "
                f"{question}; --again compares it once more, and the output says so"
            )
        if before and all(o.frozen_sha256 != frozen_sha256 for o in before):
            raise FrozenError(
                f"the {part} part of {labels.name} was opened for {question} with "
                "another frozen file; --again opens it with this one, and the "
                "output says so"
            )
    return Opening(
        compared_before=compared,
        by_another=bool(before) and before[0].frozen_sha256 != frozen_sha256,
    )


def record(
    labels: Path,
    question: str,
    part: Opened,
    frozen_sha256: str,
    units: Collection[str],
    state: Literal["opened", "done"],
) -> None:
    line = json.dumps(
        {
            "part": part,
            "question": question,
            "frozen_sha256": frozen_sha256,
            "state": state,
            "units": sorted(set(units)),
        }
    )
    with (labels.parent / RECORD).open("a", encoding="utf-8") as file:
        file.write(line + "\n")
