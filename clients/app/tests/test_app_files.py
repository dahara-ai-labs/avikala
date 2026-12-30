"""The files a person takes away (task 14.9): what each holds equals a model of
what was read and what was changed, which shares no code with what makes them.

Documents of every shape of table are made, with corrections of any place; each
Excel file is opened again with a reader of its own, and each JSON and
corrections file is held to its schema."""

import csv
import hashlib
import io
import json
import random
import zipfile
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from avikala.pipeline.markdown import to_markdown
from avikala.pipeline.table_grid import read_table
from avikala.result import Element, Result, TextFormat
from avikala_app.files import (
    Asked,
    Taken,
    file_of,
    offer,
    taken,
)
from avikala_app.shapes import (
    AddedRow,
    Check,
    Correction,
    CorrectionsFile,
    Finding,
    Gaps,
    LookedAt,
    Place,
    RowAdded,
    Unjudged,
    UnreadPart,
)
from xlsx_reader import external_targets, formulas, read_xlsx

_AT = "2027-01-05T10:12:00Z"
_DOCUMENT = f"sha256:{'d' * 64}"
_SCHEMAS = Path(__file__).resolve().parents[3] / "contracts"
_APP = Path(__file__).resolve().parents[1] / "src/avikala_app"

# No numbers, so that every cell of Excel is its text; and much that could be
# taken for a formula, a link or markup.
_WORDS = [
    "Item",
    "Paper bags",
    "=1+1",
    "=HYPERLINK(evil)",
    "+cmd|' /C calc'!A0",
    "-ab",
    "@SUM(A)",
    "a<b>c</b>",
    'quote " and & sign',
    "[x](javascript:y)",
    "বাংলা লেখা",
    "שלום",
    "semi;colon,comma",
    "tail ",
]


def word(chance: random.Random) -> str:
    return chance.choice(_WORDS).strip()


# --- The model ---


@dataclass
class Grid:
    """A table as the model has it: its rows, each a cell by where it starts."""

    columns: int
    head: int
    caption: str
    rows: list[dict[int, tuple[int, int, str]]]

    def places(self) -> list[list[str]]:
        """Each place of the grid, a merged cell's text in its first."""
        made = [[""] * self.columns for _ in self.rows]
        for row, cells in enumerate(self.rows):
            for column, (_, _, text) in cells.items():
                made[row][column] = text
        return made

    def html(self) -> str:
        written = ""
        for number, cells in enumerate(self.rows):
            tag = "th" if number < self.head else "td"
            written += "<tr>"
            for _, (row_span, column_span, text) in sorted(cells.items()):
                spans = f' rowspan="{row_span}"' if row_span > 1 else ""
                if column_span > 1:
                    spans += f' colspan="{column_span}"'
                written += f"<{tag}{spans}>{escape(text)}</{tag}>"
            written += "</tr>"
        caption = f"<caption>{escape(self.caption)}</caption>" if self.caption else ""
        return f"<table>{caption}{written}</table>"


def made_grid(chance: random.Random) -> Grid:
    rows, columns = chance.randint(2, 6), chance.randint(2, 4)
    head = chance.randint(0, 1)
    held: list[dict[int, tuple[int, int, str]]] = [{} for _ in range(rows)]
    taken_: set[tuple[int, int]] = set()
    for row in range(rows):
        for column in range(columns):
            if (row, column) in taken_:
                continue
            high = 1 if row < head else min(chance.choice((1, 1, 1, 2)), rows - row)
            wide = chance.choice((1, 1, 1, 2))
            if wide == 2 and column + 1 < columns and (row, column + 1) not in taken_:
                taken_.add((row, column + 1))
            else:
                wide = 1
            for down in range(high):
                taken_.update((row + down, column + over) for over in range(wide))
            held[row][column] = (high, wide, word(chance))
    caption = chance.choice(("", "Sails and more"))
    return Grid(columns, head, caption, held)


@dataclass
class Model:
    """A document as read, with what a person changed in it."""

    title: str
    grid: Grid
    formula: str
    code: str
    typed: str | None = None
    """What was typed for the part that was not read."""
    entries: list[Correction | RowAdded | LookedAt] = field(
        default_factory=list[Correction | RowAdded | LookedAt]
    )


def element(
    identifier: str, kind: str, text: str | None, order: int, **more: object
) -> dict[str, object]:
    made: dict[str, object] = {
        "id": identifier,
        "type": kind,
        "page": 1,
        "bounding_box": [0.1, 0.1, 0.9, 0.9],
        "reading_order": order,
        "status": "succeeded" if text is not None else "failed",
    }
    if text is None:
        made["error"] = {"message": "the engine did not answer"}
    else:
        made["text"] = text
    return made | more


def result_of(elements: list[dict[str, object]], pages: int = 1) -> dict[str, object]:
    read = [Element.model_validate_json(json.dumps(one)) for one in elements]
    return {
        "schema_version": "1.0.0",
        "pages": [
            {"number": number, "width": 100, "height": 100, "unit": "pixel"}
            for number in range(1, pages + 1)
        ],
        "markdown": to_markdown(read),
        "elements": elements,
    }


def document(model: Model) -> dict[str, object]:
    return result_of(
        [
            element("p1-1", "title", model.title, 0),
            element("p1-2", "table", model.grid.html(), 1, text_format="html"),
            element("p1-3", "formula", model.formula, 2, text_format="latex"),
            element("p1-4", "code", model.code, 3),
            element("p1-5", "paragraph", None, 4),
        ]
    )


def _correction(
    target: str,
    read: str,
    now: str,
    row: int | None = None,
    column: int | None = None,
) -> Correction:
    place = Place(element=target, block=1, row=row, column=column)
    return Correction(place=place, read=read, now=now, at=_AT)


def changed(model: Model, chance: random.Random) -> Model:
    """``model``, with corrections put into it and kept as entries."""
    entries: list[Correction | RowAdded | LookedAt] = []
    if chance.random() < 0.5:
        now = word(chance) + " new"
        entries.append(_correction("p1-1", model.title, now))
        model.title = now
    if chance.random() < 0.3:
        entries.append(_correction("p1-3", model.formula, "y = 2"))
        model.formula = "y = 2"
    if chance.random() < 0.3:
        entries.append(_correction("p1-4", model.code, "=run()"))
        model.code = "=run()"
    if chance.random() < 0.5:
        model.typed = word(chance) + " typed"
        entries.append(_correction("p1-5", "", model.typed))
    grid = model.grid
    anchors = [(row, column) for row, cells in enumerate(grid.rows) for column in cells]
    for row, column in chance.sample(anchors, min(len(anchors), chance.randint(0, 3))):
        row_span, column_span, was = grid.rows[row][column]
        now = word(chance)
        if now == was:
            continue
        entries.append(_correction("p1-2", was, now, row + 1, column + 1))
        grid.rows[row][column] = (row_span, column_span, now)
    if grid.caption and chance.random() < 0.3:
        entries.append(_correction("p1-2", grid.caption, "=Sales"))
        grid.caption = "=Sales"
    # Rows, counted as the table was read.
    added: list[tuple[int, list[str], str]] = []
    for number in range(chance.randint(0, 2)):
        before = chance.randint(grid.head, len(grid.rows))
        texts = [word(chance) for _ in range(grid.columns)]
        for row, cells in enumerate(grid.rows):
            for column, (row_span, column_span, _) in cells.items():
                if row < before < row + row_span:
                    texts[column : column + column_span] = [""] * column_span
        added.append((before, texts, f"r{number}"))
        place = AddedRow(id=f"r{number}", element="p1-2", block=1, before=before + 1)
        entries.append(RowAdded(row_added=place, now=texts, at=_AT))
    # Put in from the last, so that the earlier places stay where they were.
    for before, texts, _ in sorted(added, key=lambda one: (one[0], one[2]))[::-1]:
        covered = {
            over
            for row, cells in enumerate(grid.rows)
            for column, (row_span, column_span, _) in cells.items()
            if row < before < row + row_span
            for over in range(column, column + column_span)
        }
        for row, cells in enumerate(grid.rows):
            for column, (row_span, column_span, text) in list(cells.items()):
                if row < before < row + row_span:
                    cells[column] = (row_span + 1, column_span, text)
        grid.rows.insert(
            before,
            {
                column: (1, 1, text)
                for column, text in enumerate(texts)
                if column not in covered
            },
        )
    model.entries = entries
    return model


def asked(
    tmp_path: Path, result: dict[str, object], entries: list[Any], **more: Any
) -> Asked:
    data = json.dumps(result, ensure_ascii=False).encode()
    path = tmp_path / "result.json"
    path.write_bytes(data)
    given: dict[str, Any] = {
        "do": "file",
        "result": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "document": _DOCUMENT,
        "name": "scan.pdf",
        "entries": entries,
    }
    return Asked(**(given | more))


def held(
    tmp_path: Path, read: Model, entries: list[Any] | None = None, **more: Any
) -> Taken:
    given = read.entries if entries is None else entries
    found = taken(asked(tmp_path, document(read), given, **more))
    assert found is not None
    return found


def made(seed: int) -> tuple[Model, Model]:
    """A document as read, and the same with corrections."""
    chance = random.Random(seed)  # noqa: S311 - made documents, not a secret
    grid = made_grid(chance)
    title = f"{word(chance)} title"
    read = Model(title, grid, "x = 1", "print('a')")
    after = Model(
        title,
        Grid(grid.columns, grid.head, grid.caption, [dict(row) for row in grid.rows]),
        "x = 1",
        "print('a')",
    )
    return read, changed(after, chance)


def valid(data: bytes, schema: Path) -> Any:
    loaded = json.loads(data)
    validator = Draft202012Validator(json.loads(schema.read_bytes()))
    validator.validate(loaded)  # pyright: ignore[reportUnknownMemberType]
    return loaded


_SHOWN = 6  # A table starts in row 6 of its sheet.


def sheet_grid(data: bytes, rows: int, columns: int) -> list[list[str]]:
    table = read_xlsx(data)["Table 1"].from_row(_SHOWN).rows()
    made_ = [[""] * columns for _ in range(rows)]
    for row, values in enumerate(table):
        for column, value in enumerate(values):
            made_[row][column] = "" if value is None else str(value)
    return made_


def csv_grid(data: bytes) -> list[list[str]]:
    """The one table of the zip, with each guard taken off again."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = {
            name: list(
                csv.reader(
                    io.StringIO(archive.read(name).decode("utf-8-sig"), newline="")
                )
            )
            for name in archive.namelist()
        }
    grid = files["table-001.csv"]
    for name, row, column in files.get("guarded.csv", [[]])[1:]:
        if name == "table-001.csv":
            cell = grid[int(row) - 1][int(column) - 1]
            assert "'" in cell
            grid[int(row) - 1][int(column) - 1] = cell.replace("'", "", 1)
    return grid


@pytest.mark.parametrize("seed", range(150))
def test_the_tables_hold_what_was_read_or_what_was_changed(
    tmp_path: Path, seed: int
) -> None:
    read, after = made(seed)
    found = held(tmp_path, read, after.entries)

    for model, as_read in ((after, False), (read, True)):
        places = model.grid.places()
        written = file_of(found, "xlsx", as_read=as_read)
        assert sheet_grid(written, len(places), model.grid.columns) == places
        assert formulas(written) == []
        assert external_targets(written) == []
        assert csv_grid(file_of(found, "csv", as_read=as_read)) == places


@pytest.mark.parametrize("seed", range(150))
def test_the_markdown_holds_the_same(tmp_path: Path, seed: int) -> None:
    read, after = made(seed)
    found = held(tmp_path, read, after.entries)

    for model, as_read in ((after, False), (read, True)):
        written = file_of(found, "markdown", as_read=as_read).decode()
        body = written[written.index("\n\n", written.rindex("\n> ")) + 2 :]
        blocks = body.rstrip("\n").split("\n\n")
        expected = [
            element("p1-1", "title", model.title, 0),
            element("p1-3", "formula", model.formula, 2, text_format="latex"),
            element("p1-4", "code", model.code, 3),
        ]
        title, formula, code = (
            to_markdown([Element.model_validate_json(json.dumps(one))]).rstrip("\n")
            for one in expected
        )
        assert blocks[0] == title
        table = read_table(
            blocks[1].replace("&#91;", "[").replace("&#93;", "]"),
            TextFormat.HTML,
        )
        assert table is not None
        texts = [[""] * table.column_count for _ in range(table.row_count)]
        for cell in table.cells:
            texts[cell.row][cell.column] = cell.text
        assert texts == model.grid.places()
        assert table.caption == model.grid.caption
        assert blocks[2] == formula
        assert blocks[3] == code
        if model.typed is None:
            assert blocks[4:] == [
                "<!-- element p1-5 failed -->",
                "*A part of page 1 was not read.*",
            ]
        else:
            typed = element("p1-5", "paragraph", model.typed, 4)
            assert blocks[4:] == [
                to_markdown([Element.model_validate_json(json.dumps(typed))]).rstrip(
                    "\n"
                ),
                "*Typed by you: this part was not read.*",
            ]


@pytest.mark.parametrize("seed", range(40))
def test_the_json_is_the_result_as_read_and_the_corrections_are_their_own(
    tmp_path: Path, seed: int
) -> None:
    read, after = made(seed)
    looked = LookedAt(finding="reading-1", looked_at=True, at=_AT)
    after.entries = [*after.entries, looked]
    found = held(tmp_path, read, after.entries, revision=7)

    for as_read in (False, True):
        result = file_of(found, "json", as_read=as_read)
        assert result == (tmp_path / "result.json").read_bytes()
        valid(result, _SCHEMAS / "result.v1.schema.json")
        fixes = file_of(found, "corrections", as_read=as_read)
        valid(fixes, _APP / "corrections.schema.json")
        kept = CorrectionsFile.model_validate_json(fixes, strict=True)
        assert kept.corrections == after.entries
        assert kept.revision == 7
        assert kept.sends is None
        assert kept.result == f"sha256:{hashlib.sha256(result).hexdigest()}"


def _partial(tmp_path: Path) -> Taken:
    """A reading of three pages that was stopped on the second."""
    result = result_of(
        [
            element("p1-1", "title", "Read whole", 0),
            element("p2-1", "paragraph", "Read too", 1) | {"page": 2},
        ],
        pages=3,
    )
    result["markdown"] = ""
    gaps = Gaps(
        parts=[
            UnreadPart(
                page=2,
                id="p2-2",
                type="table",
                label="table",
                box=(0.1, 0.5, 0.9, 0.9),
            )
        ],
        pages=[3],
        in_part=[2],
    )
    checks = [
        Check(
            id="reading",
            name="Every part found was read",
            state="could_not_run",
            why="The reading did not finish: 1 of 3 pages was read whole.",
        )
    ]
    found = taken(asked(tmp_path, result, [], gaps=gaps, checks=checks))
    assert found is not None
    return found


def test_a_reading_that_ended_early_names_what_it_lacks_in_every_file(
    tmp_path: Path,
) -> None:
    found = _partial(tmp_path)

    # What the reading did not reach stands in the JSON as parts that failed, so
    # that a program reading it does not take a page for blank.
    data = file_of(found, "json", as_read=False)
    result = valid(data, _SCHEMAS / "result.v1.schema.json")
    assert [(one["id"], one["status"]) for one in result["elements"]] == [
        ("p1-1", "succeeded"),
        ("p2-1", "succeeded"),
        ("p2-2", "failed"),
        ("p3-0", "failed"),
    ]
    missing = result["elements"][-1]
    assert (missing["page"], missing["bounding_box"]) == (3, [0, 0, 1, 1])
    assert "before this page was read" in missing["error"]["message"]
    assert "<!-- element p3-0 failed -->" in result["markdown"]
    Result.model_validate_json(data)
    # The corrections that go with it name it by its hash.
    with_it = json.loads(file_of(found, "corrections", as_read=False))
    assert with_it["result"] == f"sha256:{hashlib.sha256(data).hexdigest()}"
    assert [(one.id, one.status.value) for one in found.result.elements] == [
        ("p1-1", "succeeded"),
        ("p2-1", "succeeded"),
        ("p2-2", "failed"),
        ("p3-0", "failed"),
    ]
    said = [
        "Page 3 was not read.",
        "Page 2 was read only in part.",
        "1 part was not read, on page 2.",
        "Not checked: whether every part found was read. The reading did not finish: "
        "1 of 3 pages was read whole.",
    ]
    assert [line.text for line in offer(found).read][1:] == said
    written = file_of(found, "markdown", as_read=False).decode()
    for line in said:
        assert f"> {line}\n" in written
    assert "*Page 3 was not read.*" in written
    assert "*A part of page 2 was not read.*" in written
    sheets = read_xlsx(file_of(found, "xlsx", as_read=False))
    first = [row[0] for row in sheets["Tables"].rows() if row]
    assert first[1:6] == ["As read, with no changes of yours.", *said]
    listed = {row[2]: row for row in sheets["Tables"].rows() if row and len(row) > 9}
    assert str(listed["p2-2"][9]).startswith("not read: ")
    assert not str(listed["p2-2"][9]).startswith("not read: not read:")
    with zipfile.ZipFile(io.BytesIO(file_of(found, "csv", as_read=False))) as held_:
        notes = held_.read("notes.csv").decode("utf-8-sig")
    for line in said:
        assert line in notes


def test_what_is_open_and_what_is_not_checked_is_said(tmp_path: Path) -> None:
    read, _ = made(1)
    findings = [
        Finding(
            id="tables-1",
            check="tables",
            kind="doubtful",
            page=1,
            element="p1-2",
            block=1,
            reason="Odd.",
        ),
        Finding(
            id="statement-1",
            check="statement",
            kind="could_not_be_judged",
            page=1,
            element="p1-2",
            reason="No balance.",
        ),
    ]
    typed = _correction("p1-1", read.title, "Another")
    read.entries = [typed]
    checks = [
        Check(
            id="statement",
            name="Balances of a statement",
            state="could_not_run",
            why="No opening balance was found.",
        )
    ]
    found = held(
        tmp_path,
        read,
        findings=findings,
        checks=checks,
        unsaved=True,
        earlier=True,
        made_up=True,
    )

    made_ = offer(found)

    assert [(line.kind, line.text) for line in made_.changed] == [
        ("none", "A sample written by hand, not read by a recogniser."),
        ("corrected", "With your 1 change."),
        ("failed", "Changes made on the screen that are not saved are not in it."),
        ("failed", "1 part was not read, on page 1."),
        (
            "doubtful",
            "1 place is still marked, on page 1: something there does not add up or "
            "is doubtful.",
        ),
        ("could_not_be_judged", "1 place could not be judged."),
        (
            "could_not_be_judged",
            "Not checked: balances of a statement. No opening balance was found.",
        ),
        ("corrected", "1 change of yours was not checked."),
        ("corrected", "Changes of an earlier reading of the document are not in it."),
    ]
    assert made_.read[1].text == "As read: your change is not in it."
    assert (made_.changes, made_.left, made_.tables) == (1, 0, 1)


def test_a_file_of_changes_that_cannot_be_read_says_so(tmp_path: Path) -> None:
    read, _ = made(2)

    found = held(tmp_path, read, unreadable=True)

    assert offer(found).changed[0].text == (
        "The file of your changes cannot be read, so none of them is in it."
    )


def test_a_result_that_is_another_now_is_not_taken(tmp_path: Path) -> None:
    read, _ = made(3)
    given = asked(tmp_path, document(read), [])
    (tmp_path / "result.json").write_bytes(b"{}")

    assert taken(given) is None


def test_a_change_that_does_not_fit_what_was_read_is_said(tmp_path: Path) -> None:
    read, _ = made(1)
    place = Place(element="p1-1", block=1)
    wrong = Correction(place=place, read="never read", now="x", at=_AT)

    found = held(tmp_path, read, [wrong])

    said = "1 change does not fit what was read, and is not in it."
    assert said in [line.text for line in offer(found).changed]


def test_the_markdown_s_count_of_open_findings_is_of_those_it_lists(
    tmp_path: Path,
) -> None:
    read, _ = made(1)
    findings = [
        Finding(
            id=f"tables-{number}",
            check="tables",
            kind="doubtful",
            page=1,
            element="p1-2",
            block=1,
            reason=f"Odd {number}.",
        )
        for number in (1, 2)
    ]
    places = [Unjudged(page=1, element="p1-2", rule="small_table", reason="Small.")]
    checks = [
        Check(
            id="lost_column",
            name="Lost columns",
            state="incomplete",
            why="Some.",
            unjudged=places,
        )
    ]
    left = LookedAt(finding="tables-2", looked_at=True, at=_AT)
    found = held(tmp_path, read, [left], findings=findings, checks=checks)

    written = file_of(found, "markdown", as_read=False).decode()

    said = (
        "> Findings: 1 open, 1 settled. Besides these, 1 place could not be judged "
        "and is said under its check."
    )
    assert said in written
    assert written.count("Odd 1.") == 1
