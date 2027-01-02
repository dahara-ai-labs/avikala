"""Findings and checks that come with a result (``findings`` and ``checks`` of
``result.v1`` 1.1.0), beside those the app makes: one place reads them, and the
same finding is shown once, the result's own."""

import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from avikala_app import findings
from avikala_app.shapes import Document, Page
from findings_support import (
    answered,
    change,
    corrected,
    looked_at,
    opened_document,
    opened_page,
    put,
)
from opened_support import element, files, plain_pages
from webapp_support import Running, running

_LOST = "This table may have lost a column in reading: compare it with the page."

# Three columns as read, and a total that is wrong by one.
_TABLE = (
    "<table><tr><td>Item</td><td>Budget</td><td>Actual</td></tr>"
    "<tr><td>Pens</td><td>10.00</td><td>12.00</td></tr>"
    "<tr><td>Ink</td><td>5.00</td><td>6.00</td></tr>"
    "<tr><td>Total</td><td>15.00</td><td>19.00</td></tr></table>"
)


def _elements() -> list[dict[str, Any]]:
    return [
        element(1, type="table", id="t1", text=_TABLE, text_format="html"),
        element(2, id="words", text="Paid in full."),
    ]


def _lost(**more: Any) -> dict[str, Any]:
    return {
        "check": "lost_column",
        "rule": "one_column_more",
        "kind": "doubtful",
        "page": 1,
        "element": "t1",
        "reason": _LOST,
        **more,
    }


def _done(identifier: str = "lost_column") -> dict[str, Any]:
    return {"id": identifier, "state": "done"}


def _opened(
    folder: Path,
    said: Sequence[Any] = (),
    checked: Sequence[Any] = (),
    **running_with: Any,
) -> tuple[Path, Path]:
    document, result = files(folder, plain_pages(1), _elements())
    made = json.loads(result.read_bytes())
    made |= {"schema_version": "1.1.0", "findings": [*said], "checks": [*checked]}
    result.write_text(json.dumps(made))
    return document, result


def _shown(
    folder: Path, said: Sequence[Any] = (), checked: Sequence[Any] = ()
) -> tuple[Document, Page]:
    with running(opened=_opened(folder, said, checked)) as app:
        return opened_document(app), opened_page(app)


def _by_check(page: Page, check: str) -> list[dict[str, Any]]:
    return [
        found.model_dump(exclude_none=True, exclude={"id", "check"})
        for found in page.findings
        if found.check == check
    ]


def _checks(document: Document) -> dict[str, tuple[str, str | None]]:
    return {one.id: (one.state, one.why) for one in document.checks}


def _without_how_sure(document: Document) -> dict[str, tuple[str, str | None]]:
    """The checks of a document whose result does not hold how sure the reader
    was, which is said quietly, without it."""
    assert [one.quiet for one in document.checks if one.id == "unsure_reading"] == [
        True
    ]
    return {
        one: said for one, said in _checks(document).items() if one != "unsure_reading"
    }


def test_the_one_reader_of_a_result_s_lists() -> None:
    said = {
        "findings": [_lost(table=1, missing_after=2, rows=[2], columns=[3])],
        "checks": [_done(), {"id": "other", "state": "could_not_run", "why": "No."}],
    }

    read = findings.reported(json.dumps({"markdown": "x", **said}).encode())

    assert read is not None
    (found,) = read.findings
    assert (found.check, found.rule, found.kind, found.table) == (
        "lost_column",
        "one_column_more",
        "doubtful",
        1,
    )
    assert (found.missing_after, found.rows, found.columns) == (2, (2,), (3,))
    assert [(one.id, one.state, one.why) for one in read.checks] == [
        ("lost_column", "done", None),
        ("other", "could_not_run", "No."),
    ]


@pytest.mark.parametrize(
    "result",
    [
        {"schema_version": "1.0.0", "markdown": ""},
        {"markdown": 'a "findings" of my own', "findings": [], "checks": []},
    ],
    ids=["1.0.0", "none found"],
)
def test_a_result_without_the_lists_says_nothing(result: dict[str, Any]) -> None:
    read = findings.reported(json.dumps(result).encode())

    assert read is not None
    assert (read.findings, read.checks) == ((), ())


def test_lists_that_cannot_be_read_are_never_taken_for_empty_ones() -> None:
    said = {"findings": [{**_lost(), "page": 0}], "checks": [_done()]}

    assert findings.reported(json.dumps(said).encode()) is None


def test_a_lost_column_of_the_result_is_a_mark_on_its_table(tmp_path: Path) -> None:
    document, page = _shown(tmp_path, [_lost(missing_after=2)], [_done()])

    assert _by_check(page, "lost_column") == [
        {
            "kind": "doubtful",
            "page": 1,
            "element": "t1",
            "block": 1,
            "missing_after": 2,
            "reason": _LOST,
        }
    ]
    # Beside the app's own: the total is wrong too.
    assert len(_by_check(page, "tables")) == 1
    assert document.findings.doubtful == 1
    assert _checks(document)["lost_column"] == ("done", None)
    names = {one.id: one.name for one in document.checks}
    assert names["lost_column"] == "Whether a table may have lost a column"


def test_a_check_that_the_result_says_could_not_run_is_shown_so(
    tmp_path: Path,
) -> None:
    why = "It found more than 1000 and lists the first 1000."
    checked = [{"id": "lost_column", "state": "could_not_run", "why": why}]

    document, _ = _shown(tmp_path, [], checked)

    assert _checks(document)["lost_column"] == ("could_not_run", why)


def test_no_check_is_claimed_that_neither_ran_here_nor_is_in_the_result(
    tmp_path: Path,
) -> None:
    document, _ = _shown(tmp_path)

    assert sorted(_without_how_sure(document)) == ["reading", "tables"]


def test_a_check_the_app_does_not_know_is_shown_with_its_reason(
    tmp_path: Path,
) -> None:
    other = _lost(check="seen_twice", rule="r", element="words", reason="Twice.")

    document, page = _shown(tmp_path, [other], [_done("seen_twice")])

    assert _by_check(page, "seen_twice") == [
        {"kind": "doubtful", "page": 1, "element": "words", "reason": "Twice."}
    ]
    assert {one.id: one.name for one in document.checks}["seen_twice"] == ("Seen twice")


@pytest.mark.parametrize(
    ("said", "placed"),
    [
        ({"missing_after": 0}, {"block": 1, "missing_after": 0}),
        ({"missing_after": 3}, {"block": 1, "missing_after": 3}),
        ({"missing_after": 4}, {"block": 1}),
        ({"table": 1}, {"block": 1}),
        ({"table": 2, "missing_after": 1}, {}),
    ],
    ids=["first", "last", "past the end", "table one", "no such table"],
)
def test_a_finding_is_held_to_a_place_that_is_there(
    tmp_path: Path, said: dict[str, Any], placed: dict[str, Any]
) -> None:
    _, page = _shown(tmp_path, [_lost(**said)])

    (found,) = _by_check(page, "lost_column")

    where = {key: found[key] for key in ("block", "missing_after") if key in found}
    assert where == placed


@pytest.mark.parametrize("kind", ["failed", "sure"])
def test_a_kind_that_a_result_cannot_give_is_read_as_doubtful(
    tmp_path: Path, kind: str
) -> None:
    """``failed`` is the app's own, made from the element (C316); a kind that
    is not known is read as doubtful, with its reason."""
    said = _lost(check="other", kind=kind, element="words", reason="Gone.")

    document, page = _shown(tmp_path, [said], [_done("other")])

    (found,) = _by_check(page, "other")
    assert (found["kind"], found["reason"]) == ("doubtful", "Gone.")
    assert document.findings.failed == 0
    assert "result" not in _checks(document)


_PART = "Nothing was read of page 2, so it was not looked at."
_NONE = "Each page was read whole, so no table's picture was looked at."


@pytest.mark.parametrize(
    ("checked", "shown"),
    [
        (
            [{"id": "lost_column", "state": "incomplete", "why": _PART}],
            {"lost_column": ("incomplete", _PART)},
        ),
        (
            [{"id": "lost_column", "state": "could_not_run", "why": _NONE}],
            {"lost_column": ("could_not_run", _NONE)},
        ),
        (
            [
                _done("seen_twice"),
                {"id": "lost_column", "state": "incomplete", "why": _PART},
                {"id": "other", "state": "could_not_run", "why": "No."},
            ],
            {
                "seen_twice": ("done", None),
                "lost_column": ("incomplete", _PART),
                "other": ("could_not_run", "No."),
            },
        ),
    ],
    ids=["in part", "not at all", "several"],
)
def test_each_state_of_a_check_is_shown_as_the_result_says_it(
    tmp_path: Path,
    checked: list[Any],
    shown: dict[str, tuple[str, str | None]],
) -> None:
    document, _ = _shown(tmp_path, [], checked)

    states = _checks(document)
    assert {one: states[one] for one in shown} == shown


def _twice(subject: findings.Subject) -> findings.Answer:
    """A check of the app's that says the same as the result does, and one thing
    that the result does not."""
    return findings.Answer(
        [
            findings.Found(
                kind="doubtful",
                rule="one",
                reason=f"The app's, row {row}.",
                page=1,
                element="t1",
                block=1,
                rows=(row,),
            )
            for row in (2, 3)
        ]
    )


def test_the_same_finding_is_shown_once_and_as_the_result_says(
    tmp_path: Path,
) -> None:
    checks = findings.Checks()
    checks.register(_twice, identifier="both", name="Both", here=True)
    said = _lost(check="both", rule="one", table=1, rows=[2], reason="The result's.")

    with running(
        opened=_opened(tmp_path, [said, said], [_done("both")]), checks=checks
    ) as app:
        page = opened_page(app)

    assert [found.reason for found in page.findings] == [
        "The result's.",
        "The app's, row 3.",
    ]


def test_it_stays_until_it_is_answered(tmp_path: Path) -> None:
    opened = _opened(tmp_path, [_lost()], [_done()])
    with running(opened=opened) as app:
        (mark,) = [f for f in opened_page(app).findings if f.check == "lost_column"]
        status, _ = put(app, corrected(app, looked_at(mark.id)))
        assert status == 200
        assert _listed(app)["corrected"] == {"changed": 0, "left": 1}

        # A figure changed after it is not a change of the column.
        entry = change("t1", "5.00", "5.50", row=3, column=2)
        status, _ = put(app, corrected(app, looked_at(mark.id), entry))
        assert status == 200

        assert _listed(app)["corrected"] == {"changed": 1, "left": 1}
        assert mark.id in {f.id for f in opened_page(app).findings}


def _listed(app: Running) -> Any:
    until = time.monotonic() + 30
    while True:
        answer = json.loads(app.call("/api/documents").body)
        for one in answer["documents"]:
            if one["id"] == "opened":
                return one
        assert time.monotonic() < until


# The contract's own examples of the two lists, kept here byte for byte.
_EXAMPLES = Path(__file__).parent / "reported_examples"

# The examples that the app's model reads in spite of the schema: a kind it
# does not know is doubtful. Every other one is refused, the whole result.
_READ_ALL_THE_SAME = {"finding-of-a-part-not-read", "finding-of-unknown-kind"}


@pytest.mark.parametrize(
    "example", sorted(one.stem for one in (_EXAMPLES / "invalid").iterdir())
)
def test_an_example_that_breaks_a_rule_is_refused_or_read_as_doubt(
    tmp_path: Path, example: str
) -> None:
    written = tmp_path / "statement.pdf"
    written.write_bytes(plain_pages(1, 612, 792))
    result = tmp_path / "result.json"
    result.write_bytes((_EXAMPLES / f"invalid/{example}.json").read_bytes())

    with running(opened=(written, result)) as app:
        document = opened_document(app)

        if example not in _READ_ALL_THE_SAME:
            assert document.error is not None
            assert document.error.code == "result_invalid"
            assert document.checks == []
        else:
            assert document.error is None
            (mark,) = opened_page(app).findings
            assert mark.kind == "doubtful"


def test_the_contract_s_example_is_read_as_it_says(tmp_path: Path) -> None:
    given = (_EXAMPLES / "valid/findings-and-checks.json").read_bytes()
    said = json.loads(given)
    written = tmp_path / "statement.pdf"
    written.write_bytes(plain_pages(1, 612, 792))
    result = tmp_path / "result.json"
    result.write_bytes(given)

    read = findings.reported(given)
    with running(opened=(written, result)) as app:
        shown, page = opened_document(app), opened_page(app)

    assert read is not None
    assert [
        one.model_dump(mode="json", exclude_none=True) for one in read.findings
    ] == said["findings"]
    states = _checks(shown)
    for check in said["checks"]:
        assert states[check["id"]] == (check["state"], check.get("why"))
    marked = {one.reason: one.kind for one in page.findings}
    for one in said["findings"]:
        assert marked[one["reason"]] == one["kind"]


def _unseen(rule: str, element_id: str = "t1", **more: Any) -> dict[str, Any]:
    said = {"rule": rule, "kind": "could_not_be_judged", "element": element_id}
    return _lost(**said, reason=f"Not looked at: {rule}.", **more)


_RULES = ["small_table", "little_writing", "no_grid", "further_table"]
# A grainy scan can hide a large table.
_NAMED = ["sideways", "grainy", "no_picture", "a_rule_not_known"]


@pytest.mark.parametrize("state", ["done", "incomplete"])
def test_what_a_check_could_not_judge_is_said_under_it_and_not_marked(
    tmp_path: Path, state: str
) -> None:
    said = [_lost(), *(_unseen(rule) for rule in [*_RULES, *_NAMED])]
    checked = {"id": "lost_column", "state": state}
    checked |= {} if state == "done" else {"why": "Page 2 was not read."}

    document, page = _shown(tmp_path, said, [checked])

    (mark,) = _by_check(page, "lost_column")
    assert mark["kind"] == "doubtful"
    assert document.findings.could_not_be_judged == 0
    assert document.findings.gathered == len(_RULES) + len(_NAMED)
    (check,) = [one for one in document.checks if one.id == "lost_column"]
    assert check.unjudged is not None
    assert [
        (place.rule, place.named, place.page, place.element, place.block, place.table)
        for place in check.unjudged
    ] == [
        (rule, True if rule in _NAMED else None, 1, "t1", 1, 1)
        for rule in [*_RULES, *_NAMED]
    ]
    assert check.unjudged[0].reason == "Not looked at: small_table."


def test_what_another_check_could_not_judge_stays_a_mark(tmp_path: Path) -> None:
    said = _unseen("small_table", element_id="words") | {"check": "other"}

    document, page = _shown(tmp_path, [said], [_done("other")])

    assert [one["kind"] for one in _by_check(page, "other")] == ["could_not_be_judged"]
    assert document.findings.could_not_be_judged == 1
    assert document.findings.gathered is None


def test_a_finding_of_a_check_that_the_result_does_not_list_stays_a_mark(
    tmp_path: Path,
) -> None:
    document, page = _shown(tmp_path, [_unseen("small_table")])

    assert len(_by_check(page, "lost_column")) == 1
    assert document.findings.gathered is None


def test_the_list_of_documents_counts_the_places_and_does_not_hold_them(
    tmp_path: Path,
) -> None:
    said = [_unseen("small_table"), _unseen("sideways")]

    with running(opened=_opened(tmp_path, said, [_done()])) as app:
        opened_document(app)
        documents = answered(app, "/api/documents")["documents"]
        (listed,) = [one for one in documents if one["id"] == "opened"]

    assert listed["findings"]["gathered"] == 2
    assert [check for check in listed["checks"] if "unjudged" in check] == []


def _of_the_document(**more: Any) -> dict[str, Any]:
    """A finding about the whole document: it has no page."""
    said = _lost(check="language_script", rule="latin_only", reason="Latin.", **more)
    del said["element"], said["page"]
    return said


def _opened_with(folder: Path, *said: dict[str, Any]) -> tuple[Path, Path]:
    document, result = files(folder, plain_pages(2), _elements())
    made = json.loads(result.read_bytes())
    made |= {"schema_version": "1.1.0", "findings": [*said], "checks": []}
    result.write_text(json.dumps(made))
    return document, result


def _on(app: Running, page: int) -> list[tuple[str, str | None, bool | None]]:
    return [
        (one.reason, one.element, one.whole_document)
        for one in opened_page(app, page).findings
        if one.check != "tables"
    ]


def test_the_whole_document_s_finding_is_said_to_be_and_listed_first(
    tmp_path: Path,
) -> None:
    on_page_1 = _lost(check="other", reason="Page one.")
    del on_page_1["element"]
    on_page_2 = {**on_page_1, "page": 2, "reason": "Page two."}

    opened = _opened_with(tmp_path, on_page_1, _of_the_document(), on_page_2)
    with running(opened=opened) as app:
        opened_document(app)
        first, second = _on(app, 1), _on(app, 2)

    # One of page 1 is about page 1, though it names no element either.
    assert first == [("Latin.", None, True), ("Page one.", None, None)]
    assert second == [("Page two.", None, None)]


@pytest.mark.parametrize("rule", ["any", "latin_only"])
def test_page_one_and_no_element_is_about_page_one(tmp_path: Path, rule: str) -> None:
    """Whatever the rule is called: only having no page is the sign."""
    said = _lost(check="language_script", rule=rule, reason="Here.")
    del said["element"]

    with running(opened=_opened_with(tmp_path, said)) as app:
        opened_document(app)

        assert _on(app, 1) == [("Here.", None, None)]


def test_a_finding_with_no_page_is_the_document_s_whatever_its_rule(
    tmp_path: Path,
) -> None:
    said = _lost(check="other", rule="any", reason="All of it.")
    del said["element"], said["page"]

    with running(opened=_opened_with(tmp_path, said)) as app:
        opened_document(app)

        assert _on(app, 1) == [("All of it.", None, True)]
        assert _on(app, 2) == []


def test_an_answer_to_it_is_listed_later_as_the_document_s(tmp_path: Path) -> None:
    opened = _opened_with(tmp_path, _of_the_document())
    folder = tmp_path / "kept"
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        (mark,) = [one for one in opened_page(app).findings if one.whole_document]
        assert put(app, corrected(app, looked_at(mark.id)))[0] == 200

    made = json.loads(opened[1].read_bytes())
    made["findings"] = []
    opened[1].write_text(json.dumps(made))
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        listed = answered(app, "/api/documents/opened/corrections/earlier")

    (item,) = [item for one in listed["readings"] for item in one["items"]]
    assert item.get("whole_document") is True
    assert "page" not in item


@pytest.mark.parametrize(
    "other",
    [
        {"rows": [10]},
        {"rows": [9], "found": "90"},
        {"rows": [9], "expected": "95"},
        {"rows": [9], "reason": "Another thing."},
        {"rows": [9], "table": 3},
    ],
    ids=["rows with no place", "found", "expected", "reason", "table with no place"],
)
def test_two_findings_of_a_result_are_two_however_they_are_placed(
    tmp_path: Path, other: dict[str, Any]
) -> None:
    """Placing can take away what told them apart."""
    first = _lost(rows=[9])
    second = {**first, **other}

    _, page = _shown(tmp_path, [first, second, first], [_done()])

    shown = [one for one in page.findings if one.check == "lost_column"]
    assert len(shown) == 2
    assert len({one.id for one in shown}) == 2


def test_the_lists_are_read_however_their_names_are_written() -> None:
    said = json.dumps({"findings": [_lost()], "checks": [_done()]})
    written = said.replace('"findings"', '"\\u0066indings"')
    written = written.replace('"checks"', '"\\u0063hecks"')
    assert written != said
    assert json.loads(written) == json.loads(said)

    read = findings.reported(written.encode())

    assert read is not None
    assert (len(read.findings), len(read.checks)) == (1, 1)


@pytest.mark.parametrize("rule", ["no_picture", "further_table"])
def test_a_place_that_holds_several_tables_says_so(tmp_path: Path, rule: str) -> None:
    two = _TABLE + "<p>and</p>" + _TABLE
    tables = [
        element(1, type="table", id="t1", text=two, text_format="html"),
        element(2, type="table", id="t2", text=_TABLE, text_format="html"),
    ]
    document, result = files(tmp_path, plain_pages(1), tables)
    made = json.loads(result.read_bytes())
    said = [_unseen(rule), _unseen("small_table", element_id="t2")]
    made |= {"schema_version": "1.1.0", "findings": said, "checks": [_done()]}
    result.write_text(json.dumps(made))

    with running(opened=(document, result)) as app:
        shown = opened_document(app)

    (check,) = [one for one in shown.checks if one.id == "lost_column"]
    assert check.unjudged is not None
    assert [(one.element, one.several) for one in check.unjudged] == [
        ("t1", True),
        ("t2", None),
    ]


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("incomplete", "incomplete"),
        ("could_not_run", "could_not_run"),
        ("done", "done"),
    ],
)
def test_of_one_check_the_app_and_the_result_name_the_worse_state_is_shown(
    tmp_path: Path, said: str, shown: str
) -> None:
    """A result may name a check as the app does its own: here ``tables``,
    which the app ran on all of this document."""
    checked = {"id": "tables", "state": said}
    checked |= {} if said == "done" else {"why": "One was not."}

    document, _ = _shown(tmp_path, [], [checked])

    states = _without_how_sure(document)
    assert states["tables"][0] == shown
    assert sorted(states) == ["reading", "tables"]
