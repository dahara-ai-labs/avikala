"""A document with a person's corrections in it: its tables checked again on the
corrected figures, and where each finding then stands (task 14.9)."""

import json
import random
import re
from dataclasses import dataclass
from typing import Any

import pytest

from avikala.pipeline.table_check import Answer, check_table
from avikala.pipeline.table_grid import Table, read_table
from avikala.result import Element, ElementStatus, ElementType, Result, TextFormat
from avikala_app import corrected
from avikala_app import findings as checking
from avikala_app.content import by_page, drawn, page_of
from avikala_app.corrected import Again, Checked, check_again, stands, table_of
from avikala_app.findings import checks
from avikala_app.shapes import (
    AddedRow,
    Correction,
    Finding,
    LookedAt,
    Page,
    Place,
    RowAdded,
)
from avikala_app.sources.recording import SAMPLES

_AT = "2027-01-05T10:12:00Z"
# A total that is wrong, and a row that is one cell short.
_SUM = (
    "<table><tr><th>Item</th><th>Amount</th></tr><tr><td>Pens</td><td>4.00</td></tr>"
    "<tr><td>Glue</td><td>2.00</td></tr><tr><td>Total</td><td>9.00</td></tr></table>"
)
_SHAPE = (
    "<table><tr><th>A</th><th>B</th><th>C</th></tr>"
    "<tr><td>1</td><td>2</td><td>3</td></tr><tr><td>1</td><td>2</td></tr>"
    "<tr><td>4</td><td>5</td><td>6</td></tr></table>"
)


def change(
    element: str,
    read: str,
    now: str,
    row: int | None = None,
    column: int | None = None,
    block: int = 1,
) -> Correction:
    place = Place(element=element, block=block, row=row, column=column)
    return Correction(place=place, read=read, now=now, at=_AT)


def added(element: str, before: int, now: list[str], id_: str = "a1") -> RowAdded:
    row = AddedRow(id=id_, element=element, block=1, before=before)
    return RowAdded(row_added=row, now=now, at=_AT)


def looked(finding: str) -> LookedAt:
    return LookedAt(finding=finding, looked_at=True, at=_AT)


@dataclass
class Sample:
    elements: list[list[Element]]
    pages: list[Page]
    """As the sample shows them, with its findings."""

    @property
    def findings(self) -> list[Finding]:
        return [finding for page in self.pages for finding in page.findings]

    def check(self, entries: list[Any]) -> Checked:
        return check_again(flat(self), entries, self.findings)

    def stands(self, entries: list[Any]) -> list[tuple[str, str]]:
        found = stands(
            self.findings, entries, self.check(entries), table_of(self.pages)
        )
        return [(one.finding.check, one.state) for one in found]


def sample(folder: str) -> Sample:
    result = Result.model_validate_json((SAMPLES / folder / "result.json").read_bytes())
    pages = [
        Page.model_validate_json(path.read_bytes(), strict=True)
        for path in sorted((SAMPLES / folder / "pages").glob("*.json"))
    ]
    return Sample(by_page(result), pages)


def flat(held: Sample) -> list[Element]:
    return [element for page in held.elements for element in page]


def test_putting_right_the_wrong_figure_of_the_delivery_note_clears_its_mark() -> None:
    note = sample("delivery")
    fix = change("p1-4", "43", "48", row=4, column=4)

    checked = note.check([fix])

    assert checked.tables == [("p1-4", 1)]
    assert checked.findings == [Again("holds", replaces=note.findings[0].id)]
    assert note.stands([fix]) == [("tables", "holds"), ("reading", "open")]


def test_a_total_that_still_does_not_add_up_says_so_of_the_changed_figures() -> None:
    note = sample("delivery")
    fix = change("p1-4", "43", "44", row=4, column=4)

    checked = note.check([fix])

    [one] = checked.findings
    wrong = one.finding
    assert wrong is not None
    assert (wrong.kind, wrong.rows, wrong.columns) == ("does_not_add_up", [6], [4])
    assert (wrong.found, wrong.expected) == ("572", "568")
    assert wrong.reason.startswith("With your changes, the total here is 572, but ")
    [first, _] = stands(note.findings, [fix], checked, table_of(note.pages))
    assert first.state == "open"
    assert not first.new
    # The finding keeps the ID it had, so that the person stays at it.
    assert first.finding.id == note.findings[0].id
    assert first.finding.expected == "568"


def test_nothing_is_marked_on_the_sound_invoice_until_a_figure_is_made_wrong() -> None:
    invoice = sample("invoice")
    element = next(one for one in flat(invoice) if one.type == "table")
    table = table_of(invoice.pages)(element.id, 1)
    assert table is not None
    assert invoice.findings == []
    cell = next(one for one in table.cells if one.row == 2 and one.column == 4)

    sound = invoice.check([change(element.id, "1", "1", 2, 2)])
    wrong = change(element.id, cell.text, "685.00", row=2, column=4)
    broken = invoice.check([wrong])

    assert sound.findings == []
    # A "Net total" is judged only where it holds (docs/table-check.md).
    [one] = stands([], [wrong], broken, table_of(invoice.pages))
    assert (one.finding.kind, one.state, one.new) == (
        "could_not_be_judged",
        "open",
        True,
    )


def test_a_text_and_a_caption_are_not_checked_again() -> None:
    report = sample("report")
    title = flat(report)[0]
    table = next(one for one in flat(report) if one.type == "table")
    assert title.text is not None

    checked = report.check(
        [change(title.id, title.text, "Another"), change(table.id, "", "Sails")]
    )

    assert checked == Checked([], [])


def test_the_made_up_financial_findings_stay_as_a_person_left_them() -> None:
    statement = sample("statement")
    [digit] = statement.pages[0].findings
    assert digit.element is not None
    fix = change(digit.element, "178.60", "118.60", row=10, column=3)
    lost = statement.pages[1].findings[0]
    assert lost.element is not None
    row = added(
        lost.element,
        7,
        ["18 Mar", "Paper bags, Wick Packaging", "96.35", "", "5,528.88"],
    )
    failed = statement.pages[2].findings[-1]
    entries: list[Any] = [fix, row, looked(failed.id)]

    # Its balance is marked by a check that does not run again: the tables are not
    # said to have been checked. The other mark of that table is not one the check
    # itself gives, so nothing is concluded of it.
    assert statement.check(entries).tables == []
    [kept] = statement.check(entries).findings
    assert (kept.outcome, kept.replaces) == ("kept", "p2-f2")
    assert statement.stands(entries) == [
        ("statement", "changed"),
        ("statement", "changed"),
        ("tables", "open"),
        ("statement", "open"),
        ("reading", "looked_at"),
    ]


def test_an_added_total_row_is_named_by_its_id() -> None:
    source = (
        "<table><tr><th>Item</th><th>Amount</th></tr><tr><td>a</td><td>1.00</td></tr>"
        "<tr><td>b</td><td>2.00</td></tr></table>"
    )
    elements = [_element(source)]

    checked = check_again(elements, [added("p1-1", 4, ["Total", "4.00"], "r7")], [])

    [wrong] = [one.finding for one in checked.findings if one.finding]
    assert (wrong.kind, wrong.rows, wrong.rows_added) == (
        "does_not_add_up",
        None,
        ["r7"],
    )


def _element(text: str) -> Element:
    return Element.model_validate_json(
        json.dumps(
            {
                "id": "p1-1",
                "type": "table",
                "page": 1,
                "bounding_box": [0.1, 0.1, 0.9, 0.9],
                "reading_order": 0,
                "status": "succeeded",
                "text": text,
                "text_format": "html",
            }
        )
    )


def _html(rows: list[list[str]]) -> str:
    head = "".join(f"<th>{cell}</th>" for cell in rows[0])
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
        for row in rows[1:]
    )
    return f"<table><tr>{head}</tr>{body}</table>"


@pytest.mark.parametrize("seed", range(200))
def test_what_is_found_again_is_what_a_table_written_so_would_be_found_to_hold(
    seed: int,
) -> None:
    """Against a table made with the changes in it, which shares no code with
    how the app puts them in."""
    chance = random.Random(seed)  # noqa: S311 - made tables, not a secret
    columns = chance.randint(2, 4)
    count = chance.randint(2, 6)
    values = [[chance.randint(1, 40) for _ in range(columns - 1)] for _ in range(count)]
    rows = [["Item", *(f"Amount {n}" for n in range(1, columns))]]
    rows += [[f"item {n}", *(f"{v}.00" for v in row)] for n, row in enumerate(values)]
    totals = [
        sum(column) + chance.choice((0, 0, 0, 1))
        for column in zip(*values, strict=True)
    ]
    rows.append(["Total", *(f"{total}.00" for total in totals)])

    # What a person changes, kept as the model and as entries.
    model: list[tuple[int | str, list[str]]] = [
        (number, list(row)) for number, row in enumerate(rows, start=1)
    ]
    entries: list[Any] = []
    for _ in range(chance.randint(1, 3)):
        row = chance.randint(2, len(rows))
        column = chance.randint(2, columns)
        if any(
            isinstance(one, Correction)
            and (one.place.row, one.place.column) == (row, column)
            for one in entries
        ):
            continue
        now = chance.choice((f"{chance.randint(1, 60)}.00", "", "n/a"))
        entries.append(change("p1-1", rows[row - 1][column - 1], now, row, column))
        next(cells for name, cells in model if name == row)[column - 1] = now
    for number in range(chance.randint(0, 2)):
        before = chance.randint(2, len(rows) + 1)
        now_ = [f"new {number}"]
        now_ += [f"{chance.randint(1, 9)}.00" for _ in range(columns - 1)]
        entries.append(added("p1-1", before, now_, f"r{number}"))
        # Before the row of that number, after those added there before.
        at = next(
            (at for at, (name, _) in enumerate(model) if name == before), len(model)
        )
        model.insert(at, (f"r{number}", now_))

    checked = check_again([_element(_html(rows))], entries, [])

    table = read_table(_html([cells for _, cells in model]), TextFormat.HTML)
    assert table is not None
    expected = check_table(table)
    names = [name for name, _ in model]

    def place(rows_: list[int], column: int) -> tuple[str, str, int]:
        named = [names[row - 1] for row in rows_]
        return (
            str([one for one in named if isinstance(one, int)] or None),
            str([one for one in named if isinstance(one, str)] or None),
            column,
        )

    wrong = sorted(
        place([total.row], total.column)
        for total in expected.totals
        if total.answer is Answer.DOES_NOT_HOLD
    )
    found = sorted(
        (str(one.rows), str(one.rows_added), (one.columns or [0])[0])
        for one in (each.finding for each in checked.findings)
        if one is not None and one.kind == "does_not_add_up"
    )
    assert found == wrong
    assert checked.tables == [("p1-1", 1)]


def test_the_app_s_own_check_is_the_one_that_runs_again() -> None:
    assert [check.id for check in checks()] == ["reading", "tables"]


def test_a_page_of_the_result_is_what_the_sample_shows() -> None:
    note = sample("delivery")

    assert [element.blocks for element in page_of(1, note.elements[0]).elements] == [
        element.blocks for element in note.pages[0].elements
    ]


# What a person has answered is kept by the finding's ID, so what goes into one
# stays, whatever a rule is called.
_KEPT_IDS = [
    ("total", "tables-3fcb1158d2da09f4", _SUM),
    ("row_length", "tables-7d72dda4b9514ecc", _SHAPE),
]


@pytest.mark.parametrize(("rule", "identifier", "html"), _KEPT_IDS)
def test_a_finding_keeps_its_id_under_a_rule_name_a_result_could_hold(
    rule: str, identifier: str, html: str
) -> None:
    table = read_table(html, TextFormat.HTML)
    assert table is not None
    grid = checking.Grid(1, "p1-1", 1, table)

    [found] = checking.of_table(grid, table, changed=False)

    assert found.rule == rule
    assert re.fullmatch("[a-z0-9_-]{1,40}", found.rule)
    assert checking.identified([("tables", found)])[0].id == identifier


def _one_table(
    text: str, *, whole: bool = False
) -> tuple[list[Element], list[Finding]]:
    """An element of that table, or a page read whole with it, and what the check
    finds in it as read."""
    made = (
        Element(
            id="p1-1",
            type=ElementType.OTHER,
            page=1,
            bounding_box=(0.0, 0.0, 1.0, 1.0),
            reading_order=0,
            status=ElementStatus.SUCCEEDED,
            text=text,
            text_format=TextFormat.MARKDOWN,
        )
        if whole
        else _element(text)
    )
    table = read_table(text, TextFormat.HTML)
    assert table is not None
    found = checking.of_table(checking.Grid(1, "p1-1", 1, table), table, changed=False)
    return [made], checking.identified([("tables", one) for one in found])


_THREE = _html([["Item", "Amount"], ["a", "10.00"], ["b", "20.00"], ["Total", "35.00"]])


@pytest.mark.parametrize(
    ("entries", "why"),
    [
        ([change("p1-1", "35.00", "see note", row=4, column=2)], "no longer checked"),
        ([change("p1-1", "Total", "Items", row=4, column=1)], "no longer checked"),
        ([change("p1-1", "10.00", "ten pounds", row=2, column=2)], "not be judged"),
        ([change("p1-1", "10.00", "", row=2, column=2)], "not be judged"),
        ([added("p1-1", 4, ["c", "five or so"])], "not be judged"),
    ],
    ids=["total as words", "label", "addend as words", "addend cleared", "row"],
)
def test_a_sum_that_can_no_longer_be_judged_is_not_said_to_add_up(
    entries: list[Any], why: str
) -> None:
    elements, found = _one_table(_THREE)
    [finding] = found
    assert finding.kind == "does_not_add_up"

    checked = check_again(elements, entries, found)
    [standing] = [
        one
        for one in stands(found, entries, checked, table_of(()))
        if one.finding.id == finding.id
    ]

    assert standing.state == "open"
    assert standing.finding.kind == "could_not_be_judged"
    assert why in standing.finding.reason
    assert "As it was read, it did not add up." in standing.finding.reason
    others = [one for one in checked.findings if one.replaces is None]
    assert not any(one.finding and one.finding.rows == finding.rows for one in others)


def test_a_sum_put_right_adds_up() -> None:
    elements, found = _one_table(_THREE)
    fix = change("p1-1", "35.00", "30.00", row=4, column=2)

    [standing] = stands(found, [fix], check_again(elements, [fix], found), table_of(()))

    assert standing.state == "holds"


def test_no_table_of_a_page_read_whole_is_checked_again() -> None:
    elements, _ = _one_table(_THREE, whole=True)
    cell = change("p1-1", "10.00", "11.00", row=2, column=2)

    assert check_again(elements, [cell], []) == Checked([], [])


# A finding's ID need not be the one the check would give: a sample's are written
# by hand, and a reading kept by another version may name a rule otherwise.
_FOREIGN = "p1-f1"


def _outcome_of(
    entries: list[Any], finding: Finding, html: str = _THREE
) -> tuple[str, str, str]:
    """What the interface says became of ``finding``, its state, and its kind."""
    elements, _ = _one_table(html)
    checked = check_again(elements, entries, [finding])
    [said] = [one for one in checked.findings if one.replaces == finding.id]
    [standing] = [
        one
        for one in stands([finding], entries, checked, table_of(()))
        if one.finding.id == finding.id
    ]
    return said.outcome, standing.state, standing.finding.kind


@pytest.mark.parametrize(
    ("row", "column", "was", "now", "expected"),
    [
        (4, 2, "35.00", "30.00", ("holds", "holds", "does_not_add_up")),
        (4, 2, "35.00", "36.00", ("found", "open", "does_not_add_up")),
        # What is in words is not taken for a total.
        (4, 2, "35.00", "forty", ("not_checked", "open", "could_not_be_judged")),
        (2, 2, "10.00", "forty", ("not_judged", "open", "could_not_be_judged")),
        (2, 2, "10.00", "", ("not_judged", "open", "could_not_be_judged")),
        (4, 1, "Total", "Items", ("not_checked", "open", "could_not_be_judged")),
    ],
    ids=[
        "put right",
        "another figure",
        "total as words",
        "addend as words",
        "addend cleared",
        "label",
    ],
)
def test_a_sum_under_a_foreign_id_holds_only_where_it_was_judged_to(
    row: int, column: int, was: str, now: str, expected: tuple[str, str, str]
) -> None:
    _, [own] = _one_table(_THREE)
    finding = own.model_copy(update={"id": _FOREIGN})

    assert _outcome_of([change("p1-1", was, now, row, column)], finding) == expected


@pytest.mark.parametrize(
    "elsewhere", [{"rows": [3]}, {"columns": [1]}], ids=["row", "column"]
)
def test_what_the_check_does_not_give_is_never_said_to_hold(
    elsewhere: dict[str, list[int]],
) -> None:
    _, [own] = _one_table(_THREE)
    finding = own.model_copy(update={"id": _FOREIGN, **elsewhere})

    said = _outcome_of([change("p1-1", "35.00", "30.00", 4, 2)], finding)

    # It stands as it was.
    assert said == ("kept", "open", "does_not_add_up")


def test_a_table_that_cannot_be_checked_leaves_its_findings_as_they_were(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    elements, [finding] = _one_table(_THREE)
    fix = change("p1-1", "10.00", "11.00", 2, 2)

    def broken(table: Table) -> object:
        raise RuntimeError("a check that failed")

    monkeypatch.setattr(corrected, "check_table", broken)
    checked = check_again(elements, [fix], [finding])

    assert checked.tables == []
    assert [(one.outcome, one.finding) for one in checked.findings] == [
        ("kept", finding)
    ]
    [standing] = stands([finding], [fix], checked, table_of(()))
    assert standing.state == "open"


def test_no_mark_of_a_sample_is_said_to_be_gone_after_an_unrelated_change() -> None:
    # A sample's marks are written by hand: each is the check's own, or stands as
    # it is. Its sums are the check's own.
    seen: list[str] = []
    for folder in sorted(SAMPLES.iterdir()):
        held = sample(folder.name)
        for finding in held.findings:
            if finding.check != "tables" or finding.kind == "could_not_be_judged":
                continue
            [element] = [e for e in flat(held) if e.id == finding.element]
            [table] = [table for _, table in drawn(element) if table is not None]
            first = change(element.id, table.cells[0].text, "x", 1, 1)
            said = {one.replaces: one.outcome for one in held.check([first]).findings}
            seen.append(said[finding.id])
            if finding.kind == "does_not_add_up":
                assert said[finding.id] == "found", (folder.name, finding.id)
    assert set(seen) <= {"found", "kept"}, seen
    assert "found" in seen


# --- A finding goes only on positive evidence ---

_TWO = _html(
    [
        ["Item", "Debit", "Credit"],
        ["a", "10.00", "1.00"],
        ["b", "20.00 30.00", "2.00 3.00"],
        ["c", "5.00", "1.00"],
        ["Total", "65.00", "7.00"],
    ]
)


def _after(entries: list[Any], html: str, kind: str = "doubtful") -> tuple[str, str]:
    """What the interface says became of the one finding of ``kind``, and its
    state."""
    elements, found = _one_table(html)
    [finding] = [one for one in found if one.kind == kind]
    said, state, _ = _outcome_of_found(entries, elements, found, finding)
    return said, state


def _outcome_of_found(
    entries: list[Any],
    elements: list[Element],
    found: list[Finding],
    finding: Finding,
) -> tuple[str, str, str]:
    checked = check_again(elements, entries, found)
    said = [one for one in checked.findings if one.replaces == finding.id]
    standing = [
        one
        for one in stands(found, entries, checked, table_of(()))
        if one.finding.id == finding.id
    ]
    outcome = said[0].outcome if said else ""
    if not standing:  # Nothing is claimed of it any more.
        return outcome, "gone", finding.kind
    [one] = standing
    return outcome, one.state, one.finding.kind


def _cells(*changes: tuple[int, int, str]) -> list[Any]:
    rows = [
        ["Item", "Debit", "Credit"],
        ["a", "10.00", "1.00"],
        ["b", "20.00 30.00", "2.00 3.00"],
        ["c", "5.00", "1.00"],
        ["Total", "65.00", "7.00"],
    ]
    return [
        change("p1-1", rows[row - 1][column - 1], now, row, column)
        for row, column, now in changes
    ]


@pytest.mark.parametrize(
    "entries",
    [
        _cells((5, 2, "see note"), (5, 3, "see note")),
        _cells((5, 1, "End")),
        _cells((2, 2, "10.00 11.00"), (2, 3, "1.00 2.00")),
        # One of the two cells put right, and the row still holds two numbers.
        _cells((3, 2, "20.00")),
        # Both named cells changed, and each still two numbers.
        _cells((3, 2, "21.00 30.00"), (3, 3, "2.00 4.00")),
        [added("p1-1", 5, ["d", "1.00", "1.00"])],
    ],
    ids=[
        "totals to words",
        "label",
        "another row doubled",
        "one of two cells",
        "still two numbers",
        "a row added",
    ],
)
def test_a_doubt_stays_where_nothing_shows_that_it_is_settled(
    entries: list[Any],
) -> None:
    said, state = _after(entries, _TWO)

    assert said in ("kept", "found")
    assert state == "open"


def test_a_doubt_goes_where_its_own_place_was_put_right() -> None:
    fix = _cells((3, 2, "20.00"), (3, 3, "2.00"))

    assert _after(fix, _TWO) == ("gone", "gone")


@pytest.mark.parametrize(
    "entries",
    [
        [change("p1-1", "2.00", "3.00", 4, 3)],
        [change("p1-1", "2", "words", 3, 2)],
        [added("p1-1", 5, ["d", "4.00", "4.00"])],
    ],
    ids=["a cell of another row", "the row's values to words", "a row added"],
)
def test_a_fault_of_a_row_s_width_never_goes_by_a_change(entries: list[Any]) -> None:
    html = (
        "<table><tr><th>Item</th><th>Qty</th><th>Amount</th></tr>"
        "<tr><td>a</td><td>1</td><td>1.00</td></tr>"
        "<tr><td>b</td><td>2</td></tr>"
        "<tr><td>c</td><td>3</td><td>2.00</td></tr></table>"
    )

    said, state = _after(entries, html)

    assert said in ("", "kept", "found")
    assert state == "open"


def test_a_table_that_looked_cut_off_no_longer_does_with_the_rows_added() -> None:
    html = (
        "<table><tr><th>Item</th><th>Amount</th></tr>"
        "<tr><td>a</td><td>1.00</td></tr><tr><td>b</td><td>2.00</td></tr>"
        "<tr><td>Total</td></tr></table>"
    )
    below = added("p1-1", 5, ["", "3.00"])
    above = added("p1-1", 4, ["c", "3.00"])

    assert _after([below], html) == ("gone", "gone")
    assert _after([above], html)[1] == "open"
    # A row with nothing in it is none of those that may be missing.
    for blank in (["", ""], ["", "  "]):
        assert _after([added("p1-1", 5, blank)], html)[1] == "open"
    # Nor does it take away from one that holds something.
    both = [added("p1-1", 5, ["", ""]), added("p1-1", 5, ["", "3.00"], "a2")]
    assert _after(both, html) == ("gone", "gone")


def test_what_could_not_be_judged_stays_until_it_is_judged() -> None:
    html = _html([["Item", "Amount"], ["a", "10.00"], ["b", "n/a"], ["Total", "30.00"]])
    label = change("p1-1", "Total", "Items", 4, 1)
    fix = change("p1-1", "n/a", "20.00", 3, 2)

    assert _after([label], html, "could_not_be_judged")[1] == "open"
    assert _after([fix], html, "could_not_be_judged") == ("gone", "gone")


def test_a_sample_s_doubt_is_not_said_a_second_time_in_the_check_s_words() -> None:
    held = sample("report")
    [mark] = [one for one in held.findings if one.check == "tables"]
    assert mark.element is not None
    [element] = [e for e in flat(held) if e.id == mark.element]
    [table] = [table for _, table in drawn(element) if table is not None]
    cell = table.at(2, 1)
    assert cell is not None

    checked = held.check([change(mark.element, cell.text, "7", 3, 2)])

    assert [(one.outcome, one.replaces) for one in checked.findings] == [
        ("kept", mark.id)
    ]
