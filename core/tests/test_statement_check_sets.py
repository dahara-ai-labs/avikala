"""The statement check on sets of made-up statements, sound and with a planted
fault: the bars that it must go on meeting.

Each set was written apart from the code, which was changed after its failures
were read, so that they show nothing about statements not met.

- ``statement_sets/first.json``, ``second.json`` and ``review.json``.
- ``statement_sets/lookalikes.json``: documents that look like a statement and
  are none, such as invoices and price lists.

A fault is kept as the block it changes, the characters it replaces, the block it
is at and the rows it is in.
"""

import json
from pathlib import Path
from typing import TypedDict

import pytest

from slm_ocr.pipeline.financial import Answer, NoteKind, check_statement_result
from statement_support import Written, result

SETS = Path(__file__).resolve().parent / "statement_sets"

Fault = tuple[str, int, int, int, str, int, list[int]]
"""Kind, block, from, to, replacement, block it is at, rows."""

# Faults of one line, which a running balance can show. A line printed twice is
# said in a note, as it may be two payments alike.
ONE_LINE = {"wrong_digit", "lost_sign", "lost_line", "double_line", "swapped_cols"}


class Statement(TypedDict):
    id: str
    blocks: list[Written]
    faults: list[Fault]


def _changed(block: Written, start: int, end: int, new: str) -> Written:
    words = block[1]
    words = words[:start] + new + words[end:]
    if len(block) == 4:
        return (block[0], words, block[2], block[3])
    return (block[0], words, block[2])


def written(name: str) -> list[Statement]:
    return json.loads((SETS / f"{name}.json").read_text("utf-8"))


@pytest.mark.parametrize("name", ["first", "second", "review"])
def test_no_sound_statement_is_marked_and_faults_of_a_line_are_found(
    name: str,
) -> None:
    statements = written(name)
    marked: list[str] = []
    noted = planted = found = 0
    for statement in statements:
        report = check_statement_result(result(*statement["blocks"]))
        marked += [statement["id"]] if report.findings else []
        noted += bool(report.notes)
        holding = [made for made in report.checks if made.answer is Answer.HOLDS]
        if len(holding) < 2 or report.lines < 8:  # Too little to show a fault.
            continue
        for kind, changed, start, end, new, at, rows in statement["faults"]:
            if kind not in ONE_LINE:
                continue
            blocks = list(statement["blocks"])
            blocks[changed] = _changed(blocks[changed], start, end, new)
            planted += 1
            report = check_statement_result(result(*blocks))
            said = report.findings
            if kind == "double_line":
                said += tuple(
                    n for n in report.notes if n.kind is NoteKind.REPEATED_ROW
                )
            element = f"p{blocks[at][2]}-{at + 1}"
            found += any(
                each.element_id == element
                and (not rows or bool({*rows} & {*each.rows}))
                for each in said
            )

    assert marked == []
    # At most one sound statement in ten with a note. Of the faults of a line in
    # statements of eight lines or more, at least four in ten said at their row:
    # none of the first or last lines can be, which is the price of the rule.
    assert 10 * noted <= len(statements)
    assert 10 * found >= 4 * planted


def test_nothing_is_marked_in_a_document_that_only_looks_like_a_statement() -> None:
    others = written("lookalikes")

    said = [
        other["id"]
        for other in others
        if (report := check_statement_result(result(*other["blocks"]))).findings
        or report.notes
    ]

    assert len(others) == 25
    assert said == []
