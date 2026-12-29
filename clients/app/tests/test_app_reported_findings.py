"""Findings and checks that come with a result (``findings`` and ``checks`` of
``result.v1`` 1.1.0), beside those the app makes: one place reads them, and the
same finding is shown once, the result's own."""

import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from avikala.result import Result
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


def test_the_one_reader_of_a_result_s_lists() -> None:
    said = {
        "findings": [_lost(table=1, missing_after=2, rows=[2], columns=[3])],
        "checks": [_done(), {"id": "other", "state": "could_not_run", "why": "No."}],
    }

    read = findings.reported(json.dumps({"markdown": "x", **said}).encode())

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
    assert read.unread == 0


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

    assert (list(read.findings), list(read.checks), read.unread) == ([], [], 0)


@pytest.mark.parametrize(
    "broken",
    [
        {**_lost(), "kind": 5},
        {**_lost(), "page": 0},
        {**_lost(), "reason": ""},
        {**_lost(), "rows": [0]},
        {**_lost(), "missing_after": -1},
        {**_lost(), "page": True},
        "a finding",
    ],
)
def test_what_cannot_be_read_is_counted_and_the_rest_is_read(broken: Any) -> None:
    said = {"findings": [broken, _lost()], "checks": [_done(), {"id": "x"}]}

    read = findings.reported(json.dumps(said).encode())

    assert [found.check for found in read.findings] == ["lost_column"]
    assert [one.id for one in read.checks] == ["lost_column"]
    assert read.unread == 2


@pytest.mark.parametrize(
    "broken",
    [
        {"id": "x", "state": "could_not_run"},
        {"id": "x", "state": "incomplete"},
        {"id": "x", "state": "halfway", "why": "No."},
        {"id": "x", "state": "done", "why": "No."},
        {"id": "Not a word", "state": "done"},
    ],
)
def test_a_check_says_why_only_and_always_where_it_is_not_done(
    broken: dict[str, Any],
) -> None:
    said = {"checks": [broken, _done()]}

    read = findings.reported(json.dumps(said).encode())

    assert ([one.id for one in read.checks], read.unread) == (["lost_column"], 1)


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

    assert sorted(_checks(document)) == ["reading", "tables"]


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
        ({"element": "nowhere", "missing_after": 1}, {}),
    ],
    ids=["first", "last", "past the end", "table one", "no such table", "no part"],
)
def test_a_finding_is_held_to_a_place_that_is_there(
    tmp_path: Path, said: dict[str, Any], placed: dict[str, Any]
) -> None:
    _, page = _shown(tmp_path, [_lost(**said)])

    (found,) = _by_check(page, "lost_column")

    where = {key: found[key] for key in ("block", "missing_after") if key in found}
    assert where == placed


def test_a_finding_of_a_page_the_document_does_not_have_is_said(
    tmp_path: Path,
) -> None:
    document, page = _shown(tmp_path, [_lost(page=7)], [_done()])

    assert _by_check(page, "lost_column") == []
    state, why = _checks(document)["lost_column"]
    assert state == "incomplete"
    assert why == "It named a page that the document does not have."


def test_what_of_the_result_cannot_be_read_is_said(tmp_path: Path) -> None:
    document, _ = _shown(tmp_path, ["?", _lost()], [_done()])

    assert _checks(document)["result"] == (
        "incomplete",
        "1 entry of what it says was checked could not be read.",
    )
    names = {one.id: one.name for one in document.checks}
    assert names["result"] == "What the result says of its checks"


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


# What the contract bounds: the longest of each that is read, and one past it.
_BOUNDS: list[tuple[str, str, Any, Any]] = [
    ("findings", "check", "a" * 40, "a" * 41),
    ("findings", "rule", "a" * 40, "a" * 41),
    ("findings", "reason", "a" * 1000, "a" * 1001),
    ("findings", "found", "1" * 1000, "1" * 1001),
    ("findings", "expected", "1" * 1000, "1" * 1001),
    ("findings", "rows", [1] * 1000, [1] * 1001),
    ("findings", "columns", [1] * 1000, [1] * 1001),
    ("checks", "id", "a" * 40, "a" * 41),
    ("checks", "why", "a" * 1000, "a" * 1001),
]


@pytest.mark.parametrize(
    ("of", "field", "longest", "past"),
    _BOUNDS,
    ids=[f"{of}-{field}" for of, field, _, _ in _BOUNDS],
)
def test_a_text_or_a_list_is_read_up_to_its_bound(
    of: str, field: str, longest: Any, past: Any
) -> None:
    entry = _lost() if of == "findings" else {"id": "x", "state": "incomplete"}
    entry |= {} if of == "findings" else {"why": "No."}

    held = findings.reported(json.dumps({of: [{**entry, field: longest}]}).encode())
    over = findings.reported(json.dumps({of: [{**entry, field: past}]}).encode())

    assert (len([*held.findings, *held.checks]), held.unread) == (1, 0)
    assert (len([*over.findings, *over.checks]), over.unread) == (0, 1)


@pytest.mark.parametrize("field", ["table", "rows", "columns", "missing_after"])
def test_a_place_in_a_table_needs_the_element_it_is_of(field: str) -> None:
    said = _lost(**{field: [1] if field in ("rows", "columns") else 1})
    del said["element"]

    read = findings.reported(json.dumps({"findings": [said]}).encode())

    assert (list(read.findings), read.unread) == ([], 1)


def test_no_more_checks_are_read_than_the_contract_holds(tmp_path: Path) -> None:
    checked = [_done(f"c{number}") for number in range(101)]

    document, _ = _shown(tmp_path, [], checked)

    states = _checks(document)
    assert "c99" in states
    assert "c100" not in states
    assert states["result"] == (
        "incomplete",
        "It holds more than 100 checks, and only the first 100 are listed.",
    )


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
        (
            # Listed twice: the worse of the two, with what each says.
            [
                {"id": "lost_column", "state": "incomplete", "why": "One."},
                {"id": "lost_column", "state": "could_not_run", "why": "Two."},
                _done(),
            ],
            {"lost_column": ("could_not_run", "One. Two.")},
        ),
    ],
    ids=["in part", "not at all", "several", "twice"],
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
    again = {**said, "reason": "Said twice."}

    with running(
        opened=_opened(tmp_path, [said, again], [_done("both")]), checks=checks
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


@pytest.mark.skipif(
    "findings" not in Result.model_fields,
    reason="result.v1 has no findings yet: this holds the reader to it when it does",
)
def test_the_reader_is_held_to_the_contract() -> None:
    schema = json.loads(
        (Path(__file__).parents[3] / "contracts/result.v1.schema.json").read_bytes()
    )
    defined = schema["$defs"]
    finding, check = defined["finding"], defined["check"]

    assert set(findings.ReportedFinding.model_fields) == set(finding["properties"])
    assert set(findings.ReportedCheck.model_fields) == set(check["properties"])
    every = _lost(
        table=1, rows=[1], columns=[1], missing_after=0, found="a", expected="b"
    )
    said = {"findings": [every], "checks": [_done()]}
    assert set(every) == set(finding["properties"])
    read = findings.reported(json.dumps(said).encode())
    assert (len(read.findings), len(read.checks), read.unread) == (1, 1, 0)


# The contract's own examples of the two lists, kept here byte for byte.
_EXAMPLES = Path(__file__).parent / "reported_examples"

# For each example that breaks a rule of the contract: how many findings and
# checks are still read, and how many entries are counted as unread. What only
# the result as a whole can show is read as a consumer reads it.
_BROKEN = {
    "check-could-not-run-without-why": (1, 0, 1),
    "check-done-with-why": (1, 0, 1),
    "check-incomplete-without-why": (1, 0, 1),
    "check-named-twice": (1, 2, 0),
    "finding-check-not-a-word": (0, 1, 1),
    "finding-of-a-check-that-could-not-run": (1, 1, 0),
    "finding-of-a-part-not-read": (1, 1, 0),
    "finding-of-unknown-kind": (1, 1, 0),
    "finding-on-missing-element": (1, 1, 0),
    "finding-on-missing-page": (1, 1, 0),
    "finding-reason-too-long": (0, 1, 1),
    "finding-row-zero": (0, 1, 1),
    "finding-rows-without-element": (0, 1, 1),
    "finding-rule-too-long": (0, 1, 1),
    "finding-without-reason": (0, 1, 1),
}


def test_every_example_that_breaks_a_rule_is_looked_at() -> None:
    assert sorted(one.stem for one in (_EXAMPLES / "invalid").iterdir()) == sorted(
        _BROKEN
    )


@pytest.mark.parametrize("name", sorted(_BROKEN))
def test_an_example_that_breaks_a_rule_is_read_as_far_as_it_holds(name: str) -> None:
    read = findings.reported((_EXAMPLES / f"invalid/{name}.json").read_bytes())

    assert (len(read.findings), len(read.checks), read.unread) == _BROKEN[name]
    assert all(one.kind != "failed" for one in read.findings)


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

    assert read.unread == 0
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


_RULES = ["small_table", "little_writing", "grainy", "no_grid", "further_table"]
_NAMED = ["sideways", "no_picture", "a_rule_not_known"]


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
