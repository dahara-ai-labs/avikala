"""The frozen decider that opens the calibration and the test part (C353), and
the record beside the labels that a part has been opened.

What was chosen on the choosing part is written to a file before either other
part is read. The record, ``<label file>.opened.jsonl``, stands beside the
labels, so that neither another output path nor another frozen file makes a
second look pass for a first: a cut-off worked out after a look at the
calibration part has no guarantee, and the test part is compared once.
"""

import json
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
    name: Text
    files: tuple[ModelFile, ...]
    engine_build: Text
    engine_model: Text | None = optional()


class CutOffs(Part):
    """Absent where none passed, or the decider states no probability."""

    rule: _Share | None = optional()
    model: _Share | None = optional()


class Frozen(Part):
    question: Text
    question_sha256: Sha256
    labels_sha256: Sha256
    pictures_sha256: Sha256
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


def _record_of(labels: Path) -> Path:
    return labels.with_name(f"{labels.name}.opened.jsonl")


def check_opening(
    labels: Path, question: str, part: Opened, frozen_sha256: str, *, again: bool
) -> int:
    """How often ``part`` of ``labels`` was read to its end for ``question``
    before. Raise ``FrozenError`` if it was opened with another frozen decider,
    or if it is the test part and was compared already, unless ``again``. A run
    that stopped partway may go on, and a calibration may be worked out again
    for the same decider, which gives the same cut-offs."""
    record = _record_of(labels)
    try:
        lines = record.read_text("utf-8").splitlines() if record.exists() else []
        openings = [_Opening.model_validate_json(line) for line in lines]
    except (OSError, ValidationError) as failed:
        # A record that cannot be read says nothing, and is taken for no leave.
        raise FrozenError(f"{record.name} cannot be read") from failed
    ours = [o for o in openings if (o.question, o.part) == (question, part)]
    done = sum(o.state == "done" for o in ours)
    if not again:
        if part == "test" and done:
            raise FrozenError(
                f"the test part of {labels.name} was already compared for "
                f"{question}; --again compares it once more, and the output says so"
            )
        if any(o.frozen_sha256 != frozen_sha256 for o in ours):
            raise FrozenError(
                f"the {part} part of {labels.name} was opened for {question} with "
                "another frozen file; --again opens it with this one, and the "
                "output says so"
            )
    return done


def record(
    labels: Path,
    question: str,
    part: Opened,
    frozen_sha256: str,
    state: Literal["opened", "done"],
) -> None:
    line = json.dumps(
        {
            "part": part,
            "question": question,
            "frozen_sha256": frozen_sha256,
            "state": state,
        }
    )
    with _record_of(labels).open("a", encoding="utf-8") as file:
        file.write(line + "\n")
