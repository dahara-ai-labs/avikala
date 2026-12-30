"""What became of each finding, after a person's changes and answers, is one answer
(task 14.9): the screen, the Markdown, the Excel file, the CSV files and the
interface are held to a reckoning of their own on made tables, and so to each
other, in their places, their kinds and the screen's words.

A table has two columns of figures and a total under each. Some have a row whose
figures were run together, which is doubted, and some a row short of a cell."""

import csv
import hashlib
import io
import json
import random
import re
import shutil
import subprocess
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from avikala.pipeline.numbers import read_number
from avikala.pipeline.table_check import TableChecked, check_table
from avikala.pipeline.table_grid import read_table
from avikala.result import Result, TextFormat
from avikala_app import files
from avikala_app.content import by_page, page_of
from avikala_app.findings import Grid, identified, of_table
from avikala_app.shapes import Finding, Gaps, TableBlock
from opened_support import element
from xlsx_reader import read_xlsx

_AT = "2027-01-05T10:12:00Z"
_WEB = Path(__file__).resolve().parents[1] / "src/avikala_app/web"
_RUN = """
const { dealt, openCounts } = await import(`${process.argv[1]}/corrections/dealt.js`);
const { wordOf } = await import(`${process.argv[1]}/marks/model.js`);
let given = "";
for await (const piece of process.stdin) given += piece;
const made = JSON.parse(given).map(({ findings, entries, tables, checked }) => {
  const tableAt = (element, block) => tables[`${element} ${block}`];
  const told = dealt(findings, entries, tableAt, checked, 1);
  const counts = { failed: 0, doubtful: 0, does_not_add_up: 0, could_not_be_judged: 0 };
  for (const finding of findings) counts[finding.kind] += 1;
  return {
    counts: openCounts(counts, told, checked).counts,
    marks: told.map((one) => [
      wordOf(one),
      one.element,
      [...(one.rows ?? []), ...(one.rows_added ?? [])],
      one.columns ?? [],
    ]),
  };
});
process.stdout.write(JSON.stringify(made));
"""
_WRONG, _UNJUDGED, _DOUBTFUL = "does_not_add_up", "could_not_be_judged", "doubtful"
_WORDS = {
    _WRONG: "Does not add up",
    _UNJUDGED: "Could not be judged",
    _DOUBTFUL: "Doubtful",
}
_KINDS = {words: kind for kind, words in _WORDS.items()}
_SEEDS = 200

# A mark's place: its kind, its table, its rows as the files write them, and its
# columns.
type Place = tuple[str, str, tuple[int, ...], tuple[int, ...]]


@dataclass
class _Made:
    body: list[list[str]]
    totals: list[str] = field(default_factory=list[str])
    changes: dict[tuple[int, int], str] = field(
        default_factory=dict[tuple[int, int], str]
    )
    """By row and column as read, from 1."""
    added: list[list[str]] = field(default_factory=list[list[str]])
    answered: bool = False
    doubled: int | None = None
    """The row, from 1, whose figures were run together."""

    @property
    def read(self) -> list[list[str]]:
        return [["Item", "Debit", "Credit"], *self.body, ["Total", *self.totals]]

    @property
    def now(self) -> list[list[str]]:
        rows = [list(row) for row in self.read]
        for (row, column), text in self.changes.items():
            rows[row - 1][column - 1] = text
        return [*rows[:-1], *self.added, rows[-1]]

    @property
    def changed(self) -> bool:
        return bool(self.changes or self.added)

    def written(self, row: int) -> int:
        """The number of the row ``row`` as read, among the added ones."""
        return row + (len(self.added) if row == len(self.read) else 0)


def _figure(chance: random.Random) -> str:
    """A value near a hundred, so that none can be the sum of others: the check
    takes no sum of a column that may hold subtotals."""
    return f"{chance.randint(101, 109)}.00"


def _sum(cells: list[str]) -> Decimal:
    return sum(
        (
            Decimal(token)
            for cell in cells
            for token in cell.split()
            if re.fullmatch(r"\d+\.\d\d", token)
        ),
        Decimal(0),
    )


def _column(rows: list[list[str]], column: int) -> list[str]:
    """What stands under the head and above the total of a column."""
    return [row[column - 1] for row in rows[1:-1] if len(row) >= column]


def _made(chance: random.Random) -> _Made:
    made = _Made(
        [
            [f"Part {at}", _figure(chance), _figure(chance)]
            for at in range(chance.randint(3, 4))
        ]
    )
    odd = chance.random()
    at = chance.randrange(len(made.body))
    if odd < 0.4:
        made.body[at][1:] = [f"{_figure(chance)} {_figure(chance)}" for _ in (2, 3)]
        made.doubled = at + 2
    elif odd < 0.55:
        del made.body[at][2]
    for column in (2, 3):
        right = _sum([row[column - 1] for row in made.body if len(row) >= column])
        made.totals.append(f"{right + chance.choice((0, 0, 0, 3)):.2f}")
    _change(made, chance)
    made.answered = chance.random() < 0.2
    return made


def _put(made: _Made, row: int, column: int, text: str) -> None:
    if text != made.read[row - 1][column - 1]:
        made.changes[row, column] = text
    else:
        made.changes.pop((row, column), None)


def _change(made: _Made, chance: random.Random) -> None:
    words = ("see note", "", "ten pounds")
    last = len(made.read)
    cells = [
        (row, column)
        for row, held in enumerate(made.body, 2)
        for column in range(2, len(held) + 1)
    ]
    kinds = ("value", "value", "value", "total", "label", "row")
    if made.doubled:
        kinds = (*kinds, "apart", "apart", "apart")
    for _ in range(chance.choice((0, 1, 1, 2, 3))):
        kind = chance.choice(kinds)
        if kind == "apart":
            assert made.doubled is not None
            for column in (2, 3)[: chance.choice((1, 2, 2, 2))]:
                _put(made, made.doubled, column, _figure(chance))
        elif kind == "value":
            row, column = chance.choice(cells)
            number = _figure(chance)
            _put(made, row, column, chance.choice((number, number, *words)))
        elif kind == "total":
            column = chance.choice((2, 3))
            right = f"{_sum(_column(made.now, column)):.2f}"
            _put(made, last, column, chance.choice((right, "999.00", *words)))
        elif kind == "label":
            _put(made, last, 1, "Items")
        else:
            first = chance.choice((_figure(chance), "", "five or so"))
            made.added.append(["Added", first, _figure(chance)])
    if chance.random() < 0.3:
        # Each stated total put right for what now stands above it.
        for column in (2, 3):
            _put(made, last, column, f"{_sum(_column(made.now, column)):.2f}")


def _html(rows: list[list[str]]) -> str:
    written = (
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table>{''.join(written)}</table>"


def _checked(rows: list[list[str]]) -> TableChecked:
    table = read_table(_html(rows), TextFormat.HTML)
    assert table is not None
    return check_table(table)


def _doubts(
    checked: TableChecked,
) -> list[tuple[str, tuple[int, ...], tuple[int, ...]]]:
    return [
        (f"{one.reason}", one.rows, one.columns)
        for one in checked.findings
        if f"{one.reason}" != "total_does_not_add_up"
    ]


def _numbers_in(text: str) -> int:
    return sum(read_number(token) is not None for token in text.split())


@dataclass
class _Expected:
    """What is to be said of the marks, from core's answers on tables built here,
    as read and with the changes. What is under test is how the app and its files
    carry them."""

    opened: set[Place] = field(default_factory=set[Place])
    holds: set[Place] = field(default_factory=set[Place])
    """Sums that did not add up and now do."""
    gone: set[Place] = field(default_factory=set[Place])
    """Doubts that are settled."""
    judged: set[Place] = field(default_factory=set[Place])
    """Totals that could not be judged and now are."""


def _sum_becomes(was: str, now: str | None, *, answered: bool) -> str | None:
    """The kind of the open mark at a stated total, if any, from the answer for it
    as read and now."""
    if was == "does_not_hold":
        if now == "holds":
            return None
        if now != "does_not_hold":
            return _UNJUDGED
        return None if answered else _WRONG
    if now == "does_not_hold":
        return _WRONG
    if now == "not_judged" or (was == "not_judged" and now is None):
        return _UNJUDGED
    return None


def _expect(expected: _Expected, name: str, made: _Made) -> None:
    read, now = _checked(made.read), _checked(made.now)
    after = {(one.row, one.column): f"{one.answer}" for one in now.totals}

    def place(kind: str, rows: tuple[int, ...], columns: tuple[int, ...]) -> Place:
        written = tuple(made.written(row) for row in rows) if made.changed else rows
        return (kind, name, written, columns)

    for total in read.totals:
        was, at = f"{total.answer}", (total.row, total.column)
        anew = after.get((made.written(at[0]), at[1])) if made.changed else was
        where = place(_WRONG, (at[0],), (at[1],))
        if was == "does_not_hold" and anew == "holds":
            expected.holds.add(where)
        if was == "not_judged" and anew in ("holds", "does_not_hold"):
            expected.judged.add((_UNJUDGED, *where[1:]))
        if mark := _sum_becomes(was, anew, answered=made.answered):
            expected.opened.add((mark, *where[1:]))
    there = {(rule, rows) for rule, rows, _ in _doubts(now)}
    was_doubted = set[tuple[str, tuple[int, ...]]]()
    for rule, rows, columns in _doubts(read):
        written = tuple(made.written(row) for row in rows)
        was_doubted.add((rule, written))
        # Only a row read as two can be put right by what stands in its cells.
        apart = (
            made.changed
            and rule == "two_numbers"
            and (rule, written) not in there
            and all(
                (row, column) in made.changes
                and _numbers_in(made.changes[row, column]) < 2
                for row in rows
                for column in columns
            )
        )
        if apart:
            expected.gone.add(place(_DOUBTFUL, rows, columns))
        elif not made.answered:
            expected.opened.add(place(_DOUBTFUL, rows, columns))
    if made.changed:
        expected.opened.update(
            (_DOUBTFUL, name, rows, columns)
            for rule, rows, columns in _doubts(now)
            if (rule, rows) not in was_doubted
        )


def _entries(name: str, made: _Made) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = [
        {
            "place": {"element": name, "block": 1, "row": row, "column": column},
            "read": made.read[row - 1][column - 1],
            "now": text,
            "at": _AT,
        }
        for (row, column), text in made.changes.items()
    ]
    entries += (
        {
            "row_added": {
                "id": f"{name}-a{number}",
                "element": name,
                "block": 1,
                "before": len(made.read),
            },
            "now": values,
            "at": _AT,
        }
        for number, values in enumerate(made.added)
    )
    return entries


@dataclass
class _Case:
    taken: files.Taken
    expected: _Expected
    screen: dict[str, Any]
    names: dict[str, list[int | str]]
    """Of each table that was changed, the name of each of its rows as written."""


def _case(seed: int, folder: Path, *, foreign: bool) -> _Case:
    """``foreign`` gives each finding an ID that the check would not."""
    chance = random.Random(seed)  # noqa: S311 - made cases, not a secret
    tables = {f"p1-{n}": _made(chance) for n in range(1, chance.randint(1, 3) + 1)}
    elements = [
        element(n, type="table", text=_html(made.read), text_format="html")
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
        read = read_table(_html(made.read), TextFormat.HTML)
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
        and finding.kind in (_WRONG, _DOUBTFUL)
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
    expected = _Expected()
    names: dict[str, list[int | str]] = {}
    for name, made in tables.items():
        _expect(expected, name, made)
        if made.changed:
            added = [f"{name}-a{number}" for number in range(len(made.added))]
            numbers = range(1, len(made.read) + 1)
            names[name] = [*numbers[:-1], *added, numbers[-1]]
    return _Case(taken, expected, screen, names)


def _numbers(said: str) -> tuple[int, ...]:
    return tuple(int(one) for one in re.findall(r"\d+", said))


def _listed(rows: list[dict[str, str]]) -> set[Place]:
    """The places of the findings listed that are still open."""
    return {
        (
            _KINDS[row["Kind"]],
            row["Element"],
            _numbers(row["Rows"]),
            _numbers(row["Columns"]),
        )
        for row in rows
        if (row.get("Now") or "") in ("", "Found after your changes")
    }


def _in_workbook(taken: files.Taken) -> tuple[set[Place], int]:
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
    return _listed(listed), marked


def _in_csv(taken: files.Taken) -> set[Place]:
    with zipfile.ZipFile(io.BytesIO(files.csv_zip(taken, as_read=False))) as held:
        text = held.read("findings.csv").decode("utf-8-sig")
    return _listed(list(csv.DictReader(io.StringIO(text, newline=""))))


_LINE = re.compile(
    r"^> (?:Found after your changes\. )?"
    r"(Does not add up|Could not be judged|Doubtful), page 1, table (p1-\d+)"
    r"(?:, (rows? [\d, and]+?))?(?:, (columns? [\d, and]+?))?:"
)


def _in_markdown(taken: files.Taken) -> set[Place]:
    lines = files.markdown(taken, as_read=False).decode().splitlines()
    return {
        (_KINDS[found[1]], found[2], _numbers(found[3] or ""), _numbers(found[4] or ""))
        for line in lines
        if (found := _LINE.match(line))
    }


@pytest.fixture(scope="module", params=[False, True], ids=["own ids", "foreign ids"])
def cases(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> list[_Case]:
    folder = tmp_path_factory.mktemp("outcomes")
    return [_case(seed, folder, foreign=request.param) for seed in range(_SEEDS)]


def _told(case: _Case) -> str:
    return json.dumps(case.screen["entries"])


def test_the_cases_reach_every_outcome(cases: list[_Case]) -> None:
    reached = Counter[str]()
    for case in cases:
        reached.update(place[0] for place in case.expected.opened)
        reached["holds"] += len(case.expected.holds)
        reached["gone"] += len(case.expected.gone)
        reached["none"] += not case.expected.opened
    wanted = (_WRONG, _UNJUDGED, _DOUBTFUL, "holds", "none")
    assert min(reached[one] for one in wanted) > 15, reached
    assert reached["gone"] > 5, reached


def test_the_interface_says_that_a_finding_goes_only_where_it_does(
    cases: list[_Case],
) -> None:
    for seed, case in enumerate(cases):
        said = Counter(
            (one["outcome"], one["table"]["element"])
            for one in case.screen["checked"]["findings"]
            if one["outcome"] in ("holds", "gone")
        )
        expected = Counter(("holds", place[1]) for place in case.expected.holds)
        settled = case.expected.gone | case.expected.judged
        expected.update(("gone", place[1]) for place in settled)
        assert said == expected, (seed, _told(case))


def test_the_files_leave_open_what_the_figures_leave_open(cases: list[_Case]) -> None:
    for seed, case in enumerate(cases):
        said = (seed, _told(case))
        opened = case.expected.opened
        workbook, marked = _in_workbook(case.taken)
        assert workbook == opened, said
        assert marked == sum(one[0] != _UNJUDGED for one in opened), said
        assert _in_csv(case.taken) == opened, said
        assert _in_markdown(case.taken) == opened, said


def test_the_page_leaves_the_same_marks_open(cases: list[_Case]) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed: just check-app")

    ran = subprocess.run(  # noqa: S603 - Node, over the app's own modules
        [node, "--input-type=module", "-e", _RUN, _WEB.as_uri()],
        input=json.dumps([case.screen for case in cases]),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )

    for seed, (case, told) in enumerate(
        zip(cases, json.loads(ran.stdout), strict=True)
    ):
        said = (seed, _told(case))
        by_word: dict[str, set[Place]] = {}
        for word, table, rows, columns in told["marks"]:
            assert isinstance(table, str), said
            assert isinstance(word, str), said
            names = case.names.get(table)
            written = tuple(
                sorted(names.index(row) + 1 for row in rows) if names else rows
            )
            kind = _KINDS.get(word, word)
            by_word.setdefault(word, set()).add((kind, table, written, tuple(columns)))
        opened = set[Place]().union(*(by_word.get(one, set()) for one in _KINDS))
        assert opened == case.expected.opened, said

        def at(places: set[Place]) -> set[tuple[str, tuple[int, ...]]]:
            return {(one[1], one[3]) for one in places}

        assert at(by_word.get("Adds up now", set())) == at(case.expected.holds), said
        assert at(by_word.get("No longer found", set())) == at(case.expected.gone), said
        counted = Counter(
            {kind: count for kind, count in told["counts"].items() if count}
        )
        assert counted == Counter(one[0] for one in case.expected.opened), said
