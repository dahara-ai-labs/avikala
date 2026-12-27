"""The statement check on sets of made-up statements, sound and with a planted
fault. The figures of ``docs/statement-check.md`` are those asserted here.

- ``statement_generator``: statements drawn by rule in five number formats. The
  check was tuned on the first half of the seeds.
- ``statement_sets/first.json`` and ``second.json``: written separately from the
  rules, each run once on the rules as they then were. The rules were changed
  after the failures of the first were read, and after those of the second.

A faulty statement counts as found if it has a finding, and as named if a
finding is at the planted fault's row. Faults that no sum can show are left out.
"""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

import pytest

from slm_ocr.pipeline.financial import StatementReport, check_statement_result
from statement_generator import cases
from statement_support import result

SETS = Path(__file__).resolve().parent / "statement_sets"


class Fault(TypedDict):
    kind: str
    block: int
    text: str
    rows: list[int]
    shows: bool


class Written(TypedDict):
    id: str
    blocks: list[tuple[str, str, int]]
    faults: list[Fault]


class Figures(TypedDict):
    sound: int
    marked: list[str]
    not_judged: int
    planted: int
    found: int
    named: int


def at_the_place(
    report: StatementReport, places: Iterable[tuple[str, int | None]]
) -> bool:
    wanted = set(places)
    return any(
        (finding.element_id, row) in wanted
        for finding in report.findings
        for row in (*finding.rows, None)
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "first",
            {
                "sound": 60,
                "marked": [],
                "not_judged": 2,
                "planted": 310,
                "found": 287,
                "named": 242,
            },
        ),
        (
            "second",
            {
                "sound": 65,
                "marked": [],
                "not_judged": 6,
                "planted": 327,
                "found": 287,
                "named": 241,
            },
        ),
    ],
)
def test_the_figures_of_a_written_set(name: str, expected: Figures) -> None:
    written: list[Written] = json.loads((SETS / f"{name}.json").read_text("utf-8"))
    marked: list[str] = []
    not_judged = planted = found = named = 0
    for statement in written:
        report = check_statement_result(result(*statement["blocks"]))
        marked += [statement["id"]] if report.findings else []
        not_judged += not report.statement
        for fault in statement["faults"]:
            if not fault["shows"]:
                continue
            blocks = list(statement["blocks"])
            kind, _, page = blocks[fault["block"]]
            blocks[fault["block"]] = (kind, fault["text"], page)
            report = check_statement_result(result(*blocks))
            element = f"p{page}-{fault['block'] + 1}"
            rows = fault["rows"] or [None]
            planted += 1
            found += bool(report.findings)
            named += at_the_place(report, ((element, row) for row in rows))

    figures: Figures = {
        "sound": len(written),
        "marked": marked,
        "not_judged": not_judged,
        "planted": planted,
        "found": found,
        "named": named,
    }
    assert figures == expected


@pytest.mark.parametrize(
    ("seeds", "expected"),
    [
        (
            range(200),
            {
                "sound": 200,
                "marked": [],
                "not_judged": 0,
                "planted": 986,
                "found": 960,
                "named": 891,
            },
        ),
        (
            range(200, 400),
            {
                "sound": 200,
                "marked": [],
                "not_judged": 0,
                "planted": 977,
                "found": 956,
                "named": 884,
            },
        ),
    ],
    ids=["tuned_on", "held_out"],
)
def test_the_figures_of_generated_statements(seeds: range, expected: Figures) -> None:
    marked: list[str] = []
    sound = not_judged = planted = found = named = 0
    for number, case in enumerate(cases(seeds)):
        report = check_statement_result(case.result)
        if case.fault is None:
            sound += 1
            marked += [str(number)] if report.findings else []
            not_judged += not report.statement
            continue
        planted += 1
        found += bool(report.findings)
        named += at_the_place(report, case.places)

    figures: Figures = {
        "sound": sound,
        "marked": marked,
        "not_judged": not_judged,
        "planted": planted,
        "found": found,
        "named": named,
    }
    assert figures == expected
