"""What a file says is still open is what the screen marks (task 14.9): the files
work out in Python what a person's changes and answers leave of each finding, the
page does in JavaScript, and the two are held to each other on made cases."""

import json
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter

from avikala_app.corrected import Checked, Entry, stands
from avikala_app.shapes import Finding, Table

_DEALT = (
    Path(__file__).resolve().parents[1] / "src/avikala_app/web/corrections/dealt.js"
)
_RUN = """
const { dealt } = await import(process.argv[1]);
let given = "";
for await (const piece of process.stdin) given += piece;
const states = JSON.parse(given).map(({ findings, entries, tables }) => {
  const tableAt = (element, block) => tables[`${element} ${block}`];
  return dealt(findings, entries, tableAt).map((one) => one.state ?? "open");
});
process.stdout.write(JSON.stringify(states));
"""
_AT = "2027-01-05T10:12:00Z"


def _table(chance: random.Random) -> dict[str, Any]:
    rows, columns = chance.randint(2, 6), chance.randint(2, 4)
    taken: set[tuple[int, int]] = set()
    cells: list[dict[str, Any]] = []
    for row in range(1, rows + 1):
        for column in range(1, columns + 1):
            if (row, column) in taken:
                continue
            high = 2 if row < rows and chance.random() < 0.1 else 1
            wide = 2 if column < columns and chance.random() < 0.1 else 1
            if any(
                (row + down, column + along) in taken
                for down in range(high)
                for along in range(wide)
            ):
                high = wide = 1
            taken |= {
                (row + down, column + along)
                for down in range(high)
                for along in range(wide)
            }
            cell: dict[str, Any] = {"row": row, "column": column, "text": "1"}
            if high > 1:
                cell["row_span"] = high
            if wide > 1:
                cell["column_span"] = wide
            cells.append(cell)
    return {"rows": rows, "columns": columns, "header_rows": 1, "cells": cells}


def _numbers(chance: random.Random, most: int) -> list[int]:
    return sorted(chance.sample(range(1, most + 1), chance.randint(1, 2)))


def _finding(
    chance: random.Random, number: int, tables: dict[str, Any]
) -> dict[str, Any]:
    found: dict[str, Any] = {
        "id": f"f{number}",
        "check": "tables",
        "kind": chance.choice(
            ["failed", "doubtful", "does_not_add_up", "could_not_be_judged"]
        ),
        "page": 1,
        "reason": "A reason.",
    }
    if chance.random() < 0.05:
        return found
    found["element"] = chance.choice(["t", "u", "x"])
    if chance.random() < 0.9:
        found["block"] = 1
        if table := tables.get(f"{found['element']} 1"):
            if chance.random() < 0.7:
                found["rows"] = _numbers(chance, table["rows"])
            if chance.random() < 0.6:
                found["columns"] = _numbers(chance, table["columns"])
            if "rows" in found and chance.random() < 0.15:
                found["missing_above"] = True
    return found


def _entry(
    chance: random.Random,
    number: int,
    tables: dict[str, Any],
    findings: int,
) -> dict[str, Any]:
    element = chance.choice(["t", "u", "x"])
    table = tables.get(f"{element} 1")
    kind = chance.random()
    if kind < 0.25:
        return {
            "finding": f"f{chance.randrange(findings)}",
            "looked_at": True,
            "at": _AT,
        }
    if kind < 0.4 and table:
        return {
            "row_added": {
                "id": f"a{number}",
                "element": element,
                "block": 1,
                "before": chance.randint(2, table["rows"] + 1),
            },
            "now": [""] * table["columns"],
            "at": _AT,
        }
    place: dict[str, Any] = {"element": element, "block": 1}
    if table and chance.random() < 0.85:
        cell = chance.choice(table["cells"])
        place |= {"row": cell["row"], "column": cell["column"]}
    return {"place": place, "read": "1", "now": "2", "at": _AT}


def _case(seed: int) -> dict[str, Any]:
    chance = random.Random(seed)  # noqa: S311 - made cases, not a secret
    tables = {"t 1": _table(chance), "u 1": _table(chance)}
    findings = [_finding(chance, n, tables) for n in range(chance.randint(1, 8))]
    entries = [
        _entry(chance, n, tables, len(findings)) for n in range(chance.randint(0, 10))
    ]
    return {"findings": findings, "entries": entries, "tables": tables}


def test_the_files_and_the_page_leave_the_same_marks_open() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed: just check-app")
    cases = [_case(seed) for seed in range(3000)]
    entry: TypeAdapter[Entry] = TypeAdapter(Entry)

    ran = subprocess.run(  # noqa: S603 - Node, over the app's own module
        [node, "--input-type=module", "-e", _RUN, _DEALT.as_uri()],
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )

    seen: dict[str, int] = {}
    for seed, (case, on_screen) in enumerate(
        zip(cases, json.loads(ran.stdout), strict=True)
    ):
        tables = {
            name: Table.model_validate(table) for name, table in case["tables"].items()
        }

        in_files = [
            one.state
            for one in stands(
                [Finding.model_validate(one) for one in case["findings"]],
                [entry.validate_python(one) for one in case["entries"]],
                Checked([]),
                lambda element, block, held=tables: held.get(f"{element} {block}"),
            )
        ]
        assert in_files == on_screen, (seed, case)
        for state in in_files:
            seen[state] = seen.get(state, 0) + 1
    # The cases reach every state there is without a check that ran again.
    assert min(seen[state] for state in ("open", "changed", "looked_at")) > 100, seen
