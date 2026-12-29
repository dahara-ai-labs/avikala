"""What became of each finding, after a person's changes and answers, is one answer
(task 14.9): the screen, the Markdown, the Excel file, the CSV files and the
interface are held to a reckoning of their own on made tables, and so to each
other, in number and kind."""

import csv
import hashlib
import io
import json
import random
import shutil
import subprocess
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from avikala.pipeline.table_check import check_table
from avikala.pipeline.table_grid import read_table
from avikala.result import Result, TextFormat
from avikala_app import files
from avikala_app.content import by_page, page_of
from avikala_app.findings import Grid, identified, of_table
from avikala_app.shapes import Finding, Gaps, TableBlock
from opened_support import element
from xlsx_reader import read_xlsx

_AT = "2027-01-05T10:12:00Z"
_WEB = Path(__file__).resolve().parents[1] / "src/avikala_app/web/corrections"
_DEALT = _WEB / "dealt.js"
_RUN = """
const { dealt, openCounts } = await import(process.argv[1]);
let given = "";
for await (const piece of process.stdin) given += piece;
const made = JSON.parse(given).map(({ findings, entries, tables, checked }) => {
  const tableAt = (element, block) => tables[`${element} ${block}`];
  const told = dealt(findings, entries, tableAt, checked, 1);
  const counts = { failed: 0, doubtful: 0, does_not_add_up: 0, could_not_be_judged: 0 };
  for (const finding of findings) counts[finding.kind] += 1;
  return openCounts(counts, told, checked).counts;
});
process.stdout.write(JSON.stringify(made));
"""
_WRONG, _UNJUDGED = "does_not_add_up", "could_not_be_judged"
_WORDS = {_WRONG: "Does not add up", _UNJUDGED: "Could not be judged"}
_SEEDS = 150


@dataclass
class _Made:
    values: list[str]
    total: str
    label: str = "Total"
    now: list[str] = field(default_factory=list[str])
    added: list[str] = field(default_factory=list[str])
    total_now: str = ""
    label_now: str = ""
    answered: bool = False

    @property
    def changed(self) -> bool:
        return (
            self.now != self.values
            or bool(self.added)
            or (self.total_now, self.label_now) != (self.total, self.label)
        )


def _figure(chance: random.Random) -> str:
    """A value near a hundred, so that none can be the sum of others: the check
    takes no sum of a column that may hold subtotals."""
    return f"{chance.randint(101, 109)}.00"


def _made(chance: random.Random) -> _Made:
    values = [_figure(chance) for _ in range(chance.randint(2, 4))]
    right = sum(Decimal(one) for one in values)
    total = f"{right + chance.choice((0, 0, 3)):.2f}"
    made = _Made(values, total)
    made.now, made.total_now, made.label_now = list(values), total, made.label
    words = ("see note", "", "ten pounds")
    for _ in range(chance.choice((0, 1, 1, 2, 3))):
        kind = chance.choice(("value", "value", "value", "total", "label", "row"))
        if kind == "value":
            at = chance.randrange(len(values))
            number = _figure(chance)
            made.now[at] = chance.choice((number, number, *words))
        elif kind == "total":
            fixed = sum(
                (Decimal(one) for one in made.now if one.endswith(".00")), Decimal(0)
            )
            made.total_now = chance.choice((f"{fixed:.2f}", "999.00", *words))
        elif kind == "label":
            made.label_now = "Items"
        else:
            made.added.append(chance.choice((_figure(chance), "", "five or so")))
    made.answered = chance.random() < 0.2
    if chance.random() < 0.4:
        # The stated total put right for what stands above it.
        figures = [*made.now, *made.added]
        if all(one.endswith(".00") for one in figures):
            made.total_now = f"{sum(map(Decimal, figures)):.2f}"
    return made


def _expected(made: _Made) -> str | None:
    """The kind of the one mark that is open on a table's total, if any."""
    was = _outcome(made)
    now = _outcome(made, changed=True) if made.changed else was
    if now == "wrong":
        return None if was == "wrong" and made.answered else _WRONG
    if now == "cannot" or (now == "no total" and was == "wrong"):
        return _UNJUDGED
    return None


def _outcome(made: _Made, *, changed: bool = False) -> str:
    """What the figures of one table come to: the answer of core's check on a
    table built here, as read or with the changes. What is under test is how the
    app and its files carry that answer."""
    table = read_table(_html(made, changed=changed), TextFormat.HTML)
    assert table is not None
    answers = {total.answer for total in check_table(table).totals}
    if not answers:
        return "no total"
    [answer] = answers
    return {"holds": "holds", "does_not_hold": "wrong", "not_judged": "cannot"}[answer]


def _html(made: _Made, *, changed: bool = False) -> str:
    values = [*made.now, *made.added] if changed else made.values
    label, total = (
        (made.label_now, made.total_now) if changed else (made.label, made.total)
    )
    rows = [["Item", "Amount"]]
    rows += ([f"Part {at}", value] for at, value in enumerate(values))
    rows.append([label, total])
    written = (
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table>{''.join(written)}</table>"


def _entries(name: str, made: _Made) -> list[dict[str, Any]]:
    last = len(made.values) + 2

    def cell(row: int, column: int, read: str, now: str) -> dict[str, Any]:
        place = {"element": name, "block": 1, "row": row, "column": column}
        return {"place": place, "read": read, "now": now, "at": _AT}

    entries = [
        cell(at + 2, 2, was, now)
        for at, (was, now) in enumerate(zip(made.values, made.now, strict=True))
        if was != now
    ]
    if made.total_now != made.total:
        entries.append(cell(last, 2, made.total, made.total_now))
    if made.label_now != made.label:
        entries.append(cell(last, 1, made.label, made.label_now))
    entries += (
        {
            "row_added": {
                "id": f"{name}-a{number}",
                "element": name,
                "block": 1,
                "before": last,
            },
            "now": ["Added", value],
            "at": _AT,
        }
        for number, value in enumerate(made.added)
    )
    return entries


@dataclass
class _Case:
    taken: files.Taken
    expected: Counter[str]
    screen: dict[str, Any]
    put_right: set[str]
    """The tables of which the sum did not add up and now holds."""


def _case(seed: int, folder: Path, *, foreign: bool) -> _Case:
    """``foreign`` gives each finding an ID that the check would not."""
    chance = random.Random(seed)  # noqa: S311 - made cases, not a secret
    tables = {f"p1-{n}": _made(chance) for n in range(1, chance.randint(1, 3) + 1)}
    elements = [
        element(n, type="table", text=_html(made), text_format="html")
        for n, made in enumerate(tables.values(), 1)
    ]
    content = json.dumps(
        {
            "schema_version": "1.0.0",
            "pages": [{"number": 1, "width": 9, "height": 9, "unit": "pixel"}],
            "markdown": "",
            "elements": elements,
        }
    ).encode()
    page = page_of(1, by_page(Result.model_validate_json(content))[0])
    findings: list[Finding] = []
    for name, made in tables.items():
        read = read_table(_html(made), TextFormat.HTML)
        assert read is not None
        found = of_table(Grid(1, name, 1, read), read, changed=False)
        findings += identified([("tables", one) for one in found])
    if foreign:
        findings = [
            one.model_copy(update={"id": f"p1-f{number}"})
            for number, one in enumerate(findings, 1)
        ]
    entries = [one for name, made in tables.items() for one in _entries(name, made)]
    entries += (
        {"finding": finding.id, "looked_at": True, "at": _AT}
        for finding in findings
        if finding.element
        and tables[finding.element].answered
        and finding.kind == _WRONG
    )
    path = folder / f"{seed}-{foreign}.json"
    path.write_bytes(content)
    asked = files.Asked.model_validate(
        {
            "do": "file",
            "result": str(path),
            "sha256": hashlib.sha256(content).hexdigest(),
            "size": len(content),
            "document": "sha256:" + "0" * 64,
            "name": "made.pdf",
            "made_up": False,
            "revision": 1,
            "entries": entries,
            "findings": [one.model_dump(mode="json") for one in findings],
            "checks": [],
            "gaps": Gaps().model_dump(mode="json"),
            "unsaved": False,
            "earlier": False,
            "unreadable": False,
        }
    )
    taken = files.taken(asked)
    assert taken is not None
    shown = {
        f"{part.id} 1": part.blocks[0].table.model_dump(mode="json")
        for part in page.elements
        if isinstance(part.blocks[0], TableBlock)
    }
    screen = {
        "findings": [
            one.model_dump(mode="json", exclude_none=True) for one in findings
        ],
        "entries": entries,
        "tables": shown,
        "checked": files.checked_again(taken),
    }
    expected = Counter(filter(None, map(_expected, tables.values())))
    put_right = {
        name
        for name, made in tables.items()
        if made.changed
        and _outcome(made) == "wrong"
        and _outcome(made, changed=True) == "holds"
    }
    return _Case(taken, expected, screen, put_right)


def _open_rows(rows: list[dict[str, str]]) -> Counter[str]:
    """The kinds of the findings listed that are still open."""
    kinds = {words: kind for kind, words in _WORDS.items()}
    return Counter(
        kinds[row["Kind"]]
        for row in rows
        if (row.get("Now") or "") in ("", "Found after your changes")
    )


def _in_workbook(taken: files.Taken) -> tuple[Counter[str], int]:
    """The open findings the workbook lists, and how many it says to look at."""
    sheets = read_xlsx(files.xlsx(taken, as_read=False))
    rows = sheets["Findings"].rows() if "Findings" in sheets else []
    head = next((n for n, row in enumerate(rows) if row and row[0] == "Table"), None)
    listed: list[dict[str, str]] = []
    if head is not None:
        names = [str(one) for one in rows[head]]
        listed = [
            {name: str(value or "") for name, value in zip(names, row, strict=False)}
            for row in rows[head + 1 :]
        ]
    top = [str(row[0]) for row in sheets["Tables"].rows() if row and row[0]]
    marked = next(
        (int(line.split()[0]) for line in top if line.endswith("to look at:")), 0
    )
    return _open_rows(listed), marked


def _in_csv(taken: files.Taken) -> Counter[str]:
    with zipfile.ZipFile(io.BytesIO(files.csv_zip(taken, as_read=False))) as held:
        text = held.read("findings.csv").decode("utf-8-sig")
    return _open_rows(list(csv.DictReader(io.StringIO(text, newline=""))))


def _in_markdown(taken: files.Taken) -> Counter[str]:
    lines = files.markdown(taken, as_read=False).decode().splitlines()
    return Counter(
        kind
        for line in lines
        for kind, words in _WORDS.items()
        if line.removeprefix("> ")
        .removeprefix("Found after your changes. ")
        .startswith(f"{words}, ")
    )


@pytest.fixture(scope="module", params=[False, True], ids=["own ids", "foreign ids"])
def cases(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> list[_Case]:
    folder = tmp_path_factory.mktemp("outcomes")
    return [_case(seed, folder, foreign=request.param) for seed in range(_SEEDS)]


def test_the_cases_reach_every_outcome(cases: list[_Case]) -> None:
    reached = Counter[str]()
    for case in cases:
        reached += case.expected
        reached["none"] += not case.expected
    assert min(reached[one] for one in (_WRONG, _UNJUDGED, "none")) > 20, reached


def test_the_interface_says_that_a_sum_holds_only_where_it_does(
    cases: list[_Case],
) -> None:
    said_of = 0
    for seed, case in enumerate(cases):
        said = {
            one["table"]["element"]
            for one in case.screen["checked"]["findings"]
            if one["outcome"] == "holds"
        }
        assert said == case.put_right, (seed, case.screen["entries"])
        said_of += len(said)
    assert said_of > 15


def test_the_files_leave_open_what_the_figures_leave_open(cases: list[_Case]) -> None:
    for seed, case in enumerate(cases):
        said = (seed, case.screen["entries"])
        standing = Counter(
            one.finding.kind
            for one in case.taken.standing(as_read=False)
            if one.state == "open"
        )
        assert standing == case.expected, said
        workbook, marked = _in_workbook(case.taken)
        assert workbook == case.expected, said
        assert marked == case.expected[_WRONG], said
        assert _in_csv(case.taken) == case.expected, said
        assert _in_markdown(case.taken) == case.expected, said


def test_the_page_leaves_the_same_marks_open(cases: list[_Case]) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed: just check-app")

    ran = subprocess.run(  # noqa: S603 - Node, over the app's own module
        [node, "--input-type=module", "-e", _RUN, _DEALT.as_uri()],
        input=json.dumps([case.screen for case in cases]),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )

    for seed, (case, counts) in enumerate(
        zip(cases, json.loads(ran.stdout), strict=True)
    ):
        on_screen = Counter({kind: count for kind, count in counts.items() if count})
        assert on_screen == case.expected, (seed, case.screen["entries"])
