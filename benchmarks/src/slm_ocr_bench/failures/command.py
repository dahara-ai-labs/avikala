"""``slm-ocr-bench failures``: make the failure set's pages, and score a folder
of a reader's outputs of them. Neither runs a reader.

A folder of outputs holds one file for each case, by the case's name:
``<case>.json``, a ``result.v1``; ``<case>.md``, Markdown from any reader; or
``<case>.failed``, for a document the reader said it could not read.
"""

from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from slm_ocr.result import Result
from slm_ocr_bench.failures.cases import CASES
from slm_ocr_bench.failures.reading import Reading, from_markdown, from_result
from slm_ocr_bench.failures.scoring import Outcome, Scored, score

_SUFFIXES = (".json", ".md", ".failed")


class OutputsError(Exception):
    """A folder of outputs that cannot be scored."""


def make(directory: Path, say: Callable[[str], None]) -> int:
    """Write each case's document and, beside it, its answer into
    ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, case in CASES.items():
        (directory / case.document_name).write_bytes(case.document())
        answer = case.answer().model_dump_json(indent=1) + "\n"
        (directory / f"{name}.answer.json").write_bytes(answer.encode())
    say(f"wrote {len(CASES)} cases, each a document and its answer, into {directory}")
    return 0


def _reading(path: Path) -> Reading:
    if path.suffix == ".failed":
        return Reading(refused=True)
    try:
        text = path.read_bytes().decode("utf-8-sig")
        if path.suffix == ".md":
            return from_markdown(text)
        return from_result(Result.model_validate_json(text))
    except (UnicodeDecodeError, ValidationError) as error:
        raise OutputsError(f"{path.name} cannot be read: {error}") from error


def _outputs(directory: Path) -> dict[str, Path]:
    """The one output of each case. Every case needs one, so that no case can be
    left out of a score without saying so."""
    if not directory.is_dir():
        raise OutputsError(f"{directory} is not a folder")
    found: dict[str, Path] = {}
    missing: list[str] = []
    for name in CASES:
        paths = [
            path
            for suffix in _SUFFIXES
            if (path := directory / f"{name}{suffix}").is_file()
        ]
        if len(paths) > 1:
            names = " and ".join(path.name for path in paths)
            raise OutputsError(f"one output for each case, not both {names}")
        if paths:
            found[name] = paths[0]
        else:
            missing.append(name)
    if missing:
        raise OutputsError(
            f"no output for {len(missing)} of {len(CASES)} cases: "
            f"{', '.join(missing)}. Each needs <case>.json, <case>.md or, if the "
            "reader could not read it, <case>.failed"
        )
    return found


def score_directory(directory: Path) -> list[Scored]:
    """Every case of the set, scored on its output in ``directory``."""
    return [
        score(CASES[name].answer(), _reading(path))
        for name, path in _outputs(directory).items()
    ]


def report(scores: list[Scored], *, everything: bool = False) -> list[str]:
    """What ``scores`` say, a line at a time: by case, then each expectation that
    is not right (with ``everything``, the right ones too), then the totals.

    The last line holds what has to be read together: what is wrong and not
    marked means little without the share that is right, the number of marks
    and the documents that were not read.
    """
    lines: list[str] = []
    totals = dict.fromkeys(Outcome, 0)
    for scored in scores:
        right = sum(judged.outcome is Outcome.RIGHT for judged in scored.judged)
        for judged in scored.judged:
            totals[judged.outcome] += 1
        marks = (
            f", marks: {scored.marks} ({scored.idle_marks} excuse nothing)"
            if scored.marks
            else ""
        )
        unread = ", not read" if scored.not_read else ""
        lines.append(
            f"{scored.case}: {right} of {len(scored.judged)} right{unread}{marks}"
        )
        for judged in scored.judged:
            if everything or judged.outcome is not Outcome.RIGHT:
                why = f": {judged.why}" if judged.why else ""
                lines.append(
                    f"  {judged.outcome.value}  [{judged.expectation.id}]{why}"
                )
    count = sum(totals.values())
    marks = sum(scored.marks for scored in scores)
    idle = sum(scored.idle_marks for scored in scores)
    unread = sum(scored.not_read for scored in scores)
    right = totals[Outcome.RIGHT]
    lines += [
        "",
        f"expectations: {count}",
        *(f"{outcome.value}: {totals[outcome]}" for outcome in Outcome),
        f"marks: {marks}, of which excuse nothing: {idle}",
        f"documents refused or with nothing read: {unread} of {len(scores)}",
        # Rounded down, so that 100 % means every one.
        f"WRONG AND NOT MARKED: {totals[Outcome.UNMARKED]} of {count} | "
        f"right: {right} of {count} ({100 * right // count} %) | marks: {marks} | "
        f"documents not read: {unread} of {len(scores)}",
    ]
    return lines


def score_command(
    directory: Path, say: Callable[[str], None], *, everything: bool
) -> int:
    """Print the score of the outputs in ``directory``. The exit code is 0
    whatever the score, and 1 if there is none."""
    try:
        scores = score_directory(directory)
    except (OutputsError, OSError) as error:
        say(f"error: {error}")
        return 1
    for line in report(scores, everything=everything):
        print(line)
    return 0
