"""The statement check on sets of made-up statements, sound and with a planted
fault: the bar that the rules must go on meeting.

Each set was written apart from the rules, and the rules were changed after its
failures were read, so that they show nothing about statements not met.

- ``statement_sets/first.json``, ``second.json`` and ``review.json``.
- ``statement_sets/lookalikes.json``: documents that look like a statement and
  are none, such as invoices and price lists.

A fault is kept as the block it changes, the characters it replaces, the block it
is at and the rows it is in. Faults that no sum can show are left out.
"""

import json
from pathlib import Path
from typing import TypedDict

import pytest

from slm_ocr.pipeline.financial import check_statement_result
from statement_support import Written, result

SETS = Path(__file__).resolve().parent / "statement_sets"

Fault = tuple[str, int, int, int, str, int, list[int]]
"""Kind, block, from, to, replacement, block it is at, rows."""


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
def test_no_sound_statement_is_marked_and_most_faults_are_found(name: str) -> None:
    statements = written(name)
    marked: list[str] = []
    planted = found = 0
    for statement in statements:
        report = check_statement_result(result(*statement["blocks"]))
        marked += [statement["id"]] if report.findings else []
        for _, changed, start, end, new, _, _ in statement["faults"]:
            blocks = list(statement["blocks"])
            blocks[changed] = _changed(blocks[changed], start, end, new)
            planted += 1
            found += bool(check_statement_result(result(*blocks)).findings)

    assert marked == []
    # The bar is seven faults in ten of those that sums can show.
    assert 10 * found >= 7 * planted


def test_nothing_is_said_of_a_document_that_only_looks_like_a_statement() -> None:
    others = written("lookalikes")

    marked = [
        other["id"]
        for other in others
        if check_statement_result(result(*other["blocks"])).findings
    ]

    assert len(others) == 25
    assert marked == []
