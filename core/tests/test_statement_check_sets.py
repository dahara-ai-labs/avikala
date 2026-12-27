"""The statement check on sets of made-up statements, sound and with a planted
fault. The figures of ``docs/statement-check.md`` are those asserted here.

Each set was written apart from the rules, and the rules were changed after its
failures were read: the figures say how the check does on statements it has been
worked on, and nothing about others.

- ``statement_sets/first.json``, ``second.json`` and ``review.json``.
- ``statement_sets/lookalikes.json``: documents that look like a statement and
  are none, such as invoices and price lists.

A fault is kept as the block it changes, the characters it replaces, the block it
is at and the rows it is in. A faulty statement counts as found if it has a
finding, and as named if a finding is at the fault. Faults that no sum can show
are left out.
"""

import json
from pathlib import Path
from typing import TypedDict

import pytest

from slm_ocr.pipeline.financial import Answer, check_statement_result
from statement_support import Written, result

SETS = Path(__file__).resolve().parent / "statement_sets"

Fault = tuple[str, int, int, int, str, int, list[int]]
"""Kind, block, from, to, replacement, block it is at, rows."""


class Statement(TypedDict):
    id: str
    blocks: list[Written]
    faults: list[Fault]


class Figures(TypedDict):
    sound: int
    marked: list[str]
    silent: int
    """Sound statements of which nothing was judged to hold."""

    in_part: int
    """Sound statements judged to hold in part, with something not judged."""

    planted: int
    found: int
    named: int


def _changed(block: Written, start: int, end: int, new: str) -> Written:
    words = block[1]
    words = words[:start] + new + words[end:]
    if len(block) == 4:
        return (block[0], words, block[2], block[3])
    return (block[0], words, block[2])


def written(name: str) -> list[Statement]:
    return json.loads((SETS / f"{name}.json").read_text("utf-8"))


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("first", (60, 2, 16, 310, 263, 222)),
        ("second", (65, 9, 17, 327, 248, 210)),
        ("review", (164, 8, 8, 819, 702, 606)),
    ],
)
def test_the_figures_of_a_set(
    name: str, expected: tuple[int, int, int, int, int, int]
) -> None:
    statements = written(name)
    marked: list[str] = []
    silent = in_part = planted = found = named = 0
    for statement in statements:
        report = check_statement_result(result(*statement["blocks"]))
        marked += [statement["id"]] if report.findings else []
        answers = {made.answer for made in report.checks}
        silent += Answer.HOLDS not in answers
        in_part += {Answer.HOLDS, Answer.NOT_JUDGED} <= answers
        for _, changed, start, end, new, at, rows in statement["faults"]:
            blocks = list(statement["blocks"])
            blocks[changed] = _changed(blocks[changed], start, end, new)
            report = check_statement_result(result(*blocks))
            element = f"p{blocks[at][2]}-{at + 1}"
            planted += 1
            found += bool(report.findings)
            named += any(
                finding.element_id == element
                and (not rows or bool({*rows} & {*finding.rows}))
                for finding in report.findings
            )

    sound, unheld, partly, faults, seen, placed = expected
    figures: Figures = {
        "sound": len(statements),
        "marked": marked,
        "silent": silent,
        "in_part": in_part,
        "planted": planted,
        "found": found,
        "named": named,
    }
    assert figures == {
        "sound": sound,
        "marked": [],
        "silent": unheld,
        "in_part": partly,
        "planted": faults,
        "found": seen,
        "named": placed,
    }


def test_nothing_is_said_of_a_document_that_only_looks_like_a_statement() -> None:
    others = written("lookalikes")

    marked = [
        other["id"]
        for other in others
        if check_statement_result(result(*other["blocks"])).findings
    ]

    assert len(others) == 25
    assert marked == []
