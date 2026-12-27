"""The table checks on two sets of tables of our own, sound and with a planted
fault. The figures of ``docs/table-check.md`` are those asserted here.

The rules were fixed on ``tuning.json``. ``held_out.json`` was written apart,
without sight of the checks, and was first run once they were fixed. It has now
been read: a rule changed after that is not measured by it any more.
"""

import json
from collections import Counter
from pathlib import Path
from typing import TypedDict

import pytest

from slm_ocr.pipeline.table_check import check_table
from slm_ocr.pipeline.table_grid import read_table
from slm_ocr.result import TextFormat

SETS = Path(__file__).resolve().parent / "table_sets"


class Case(TypedDict):
    id: str
    fault: str | None
    html: str
    rows: list[int]


@pytest.mark.parametrize(
    ("name", "planted", "caught"),
    [
        (
            "tuning",
            {
                "dropped_row": 9,
                "shifted_value": 7,
                "merged_rows": 8,
                "cut_off": 9,
                "wrong_digit": 7,
            },
            {
                "dropped_row": 6,
                "shifted_value": 2,
                "merged_rows": 3,
                "cut_off": 8,
                "wrong_digit": 5,
            },
        ),
        (
            "held_out",
            dict.fromkeys(
                (
                    "dropped_row",
                    "shifted_value",
                    "merged_rows",
                    "cut_off",
                    "wrong_digit",
                ),
                8,
            ),
            {
                "dropped_row": 3,
                "shifted_value": 5,
                "merged_rows": 7,
                "cut_off": 4,
                "wrong_digit": 2,
            },
        ),
    ],
)
def test_what_is_caught_and_what_is_falsely_marked(
    name: str, planted: dict[str, int], caught: dict[str, int]
) -> None:
    cases: list[Case] = json.loads((SETS / f"{name}.json").read_text("utf-8"))
    found: Counter[str] = Counter()
    faults: Counter[str] = Counter()
    sound = 0
    marked: list[str] = []
    elsewhere: list[str] = []
    for case in cases:
        table = read_table(case["html"], TextFormat.HTML)
        assert table is not None
        findings = check_table(table).findings
        if case["fault"] is None:
            sound += 1
            marked += [case["id"]] if findings else []
            continue
        faults[case["fault"]] += 1
        if findings:
            found[case["fault"]] += 1
            rows = set(case["rows"])
            if not any(rows & set(finding.rows) for finding in findings):
                elsewhere.append(case["id"])

    assert (sound, marked) == (40, [])
    assert faults == planted
    assert found == caught
    assert elsewhere == []  # Every mark on a faulty table names a faulty row.
