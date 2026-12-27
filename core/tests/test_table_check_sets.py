"""The table checks on sets of tables of our own, sound and with a planted fault.
The figures of ``docs/table-check.md`` are those asserted here.

- ``tuning.json`` and ``held_out.json``: the sets the first rules were fixed and
  measured on.
- ``review_sound.json``: sound tables that a review of the first rules wrote to
  look wrong. The rules were changed on them.
- ``fresh.json`` and ``second_review.json``: written separately from the rules,
  and run once on the rules as they then were. The second is a review's sound
  tables with one fault of each kind planted in each, chosen at random.

The rules have changed since each of these was first run, so none of them
measures them on tables they have not met.
"""

import json
from collections import Counter
from pathlib import Path
from typing import NotRequired, TypedDict

import pytest

from slm_ocr.pipeline.table_check import check_table
from slm_ocr.pipeline.table_grid import read_table
from slm_ocr.result import TextFormat

SETS = Path(__file__).resolve().parent / "table_sets"


class Case(TypedDict):
    id: str
    fault: NotRequired[str | None]
    html: str
    rows: NotRequired[list[int]]


@pytest.mark.parametrize(
    ("name", "sound", "marked", "planted", "caught"),
    [
        ("review_sound", 77, ["top_n"], 0, {}),
        (
            "tuning",
            40,
            [],
            40,
            {
                "dropped_row": 5,
                "shifted_value": 2,
                "merged_rows": 0,
                "cut_off": 8,
                "wrong_digit": 5,
            },
        ),
        (
            "held_out",
            40,
            [],
            40,
            {
                "dropped_row": 2,
                "shifted_value": 4,
                "merged_rows": 2,
                "cut_off": 2,
                "wrong_digit": 2,
            },
        ),
        (
            "fresh",
            160,
            [],
            60,
            {
                "dropped_row": 5,
                "shifted_value": 5,
                "merged_rows": 4,
                "cut_off": 6,
                "wrong_digit": 6,
            },
        ),
        (
            "second_review",
            155,
            [],
            860,
            {
                "dropped_row": 34,
                "shifted_value": 22,
                "merged_rows": 9,
                "cut_off_between_rows": 0,
                "cut_off_in_a_row": 87,
                "wrong_digit": 30,
            },
        ),
    ],
)
def test_what_is_caught_and_what_is_falsely_marked(
    name: str, sound: int, marked: list[str], planted: int, caught: dict[str, int]
) -> None:
    cases: list[Case] = json.loads((SETS / f"{name}.json").read_text("utf-8"))
    found: Counter[str] = Counter()
    faulty = 0
    sound_marked: list[str] = []
    for case in cases:
        table = read_table(case["html"], TextFormat.HTML)
        assert table is not None
        findings = check_table(table).findings
        if fault := case.get("fault"):
            faulty += 1
            found[fault] += bool(findings)
        elif findings:
            sound_marked.append(case["id"])

    assert (len(cases) - faulty, faulty) == (sound, planted)
    assert sound_marked == marked
    assert found == caught
