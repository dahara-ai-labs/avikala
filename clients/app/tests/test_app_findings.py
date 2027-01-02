"""Findings (C316): what the checks say of a document, in the answers about its
pages and itself."""

import asyncio
import hashlib
import os
import re
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

import checks_standin
from avikala.pipeline.table_check import TableChecked, check_table
from avikala.pipeline.table_grid import Table
from avikala.result import Result
from avikala_app import findings
from avikala_app.shapes import (
    Check,
    Document,
    Element,
    Finding,
    Page,
    SourceBlock,
    TableBlock,
)
from findings_support import answered, opened_document, opened_page
from opened_support import element, files, plain_pages
from webapp_support import running

# What the reader that ships asks and a result made before it does not hold: said
# quietly, after every check, and no check that failed.
_NOT_ASKED = {
    "id": "unsure_reading",
    "name": "Parts the reader was not sure of",
    "state": "could_not_run",
    "quiet": True,
}


def _asked(document: Document) -> list[Check]:
    """The checks that were asked of the result, the last entry being that how
    sure the reader was is not known."""
    *asked, last = document.checks
    assert last.model_dump(exclude_none=True) == _NOT_ASKED
    return asked


def test_a_part_that_was_not_read_is_a_finding(tmp_path: Path) -> None:
    elements = [
        element(1),
        element(
            2,
            status="failed",
            error={"message": "the token limit cut off the recogniser's answer"},
        ),
    ]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        document = opened_document(app)
        page = opened_page(app)

    (finding,) = page.findings
    assert finding.model_dump(exclude_none=True, exclude={"id"}) == {
        "check": "reading",
        "kind": "failed",
        "page": 1,
        "element": "p1-2",
        "reason": "This part could not be read. The answer broke off before its "
        "end, so nothing of it was kept.",
    }
    assert finding.id.startswith("reading-")
    assert document.findings.failed == 1


def _table(*rows: Sequence[str], **fields: Any) -> dict[str, Any]:
    """A table element of these rows, the first of them its headings."""
    head, *body = rows
    text = "".join(
        f"<tr>{''.join(f'<td>{cell}</td>' for cell in row)}</tr>" for row in body
    )
    heads = "".join(f"<th>{cell}</th>" for cell in head)
    html = f"<table><thead><tr>{heads}</tr></thead>{text}</table>"
    return element(1, type="table", text=html, text_format="html", **fields)


_GOODS = [("Item", "Amount"), ("Pens", "12.00"), ("Paper", "24.50")]


def _findings(tmp_path: Path, *elements: dict[str, Any]) -> tuple[Document, Page]:
    """The opened document of these elements, and its first page."""
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        return opened_document(app), opened_page(app)


def _without_ids(page: Page) -> list[dict[str, Any]]:
    return [one.model_dump(exclude_none=True, exclude={"id"}) for one in page.findings]


def test_a_total_that_does_not_add_up_is_marked_at_its_cell(tmp_path: Path) -> None:
    document, page = _findings(tmp_path, _table(*_GOODS, ("Total", "46.50")))

    assert _without_ids(page) == [
        {
            "check": "tables",
            "kind": "does_not_add_up",
            "page": 1,
            "element": "p1-1",
            "block": 1,
            # Counted from 1, the row of headings among them.
            "rows": [4],
            "columns": [2],
            "reason": "The total here was read as 46.50, but the figures above it "
            "add up to 36.50. The document may itself be wrong, or a figure may "
            "have been misread.",
            "found": "46.50",
            "expected": "36.50",
        }
    ]
    assert document.findings.does_not_add_up == 1
    name = "Shape of tables and their stated totals (1 is marked)"
    assert [check.model_dump(exclude_none=True) for check in _asked(document)] == [
        {"id": "reading", "name": "Every part found was read", "state": "done"},
        {"id": "tables", "name": name, "state": "done"},
    ]


_HEADS = ("Item", "Amount")


def _over_pages(
    *tables: tuple[tuple[str, str], list[str]],
    total_of_first: str | None = None,
    total_of_last: str,
) -> list[dict[str, Any]]:
    """A table on each page, of these figures under these headings, with a total
    stated under the last and, where given, under the first."""
    made: list[dict[str, Any]] = []
    for number, (heads, figures) in enumerate(tables, 1):
        rows: list[tuple[str, str]] = list(zip(("Pens", "Paper"), figures, strict=True))
        if number == 1 and total_of_first is not None:
            rows.append(("Total", total_of_first))
        if number == len(tables):
            rows.append(("Total", total_of_last))
        table = _table(heads, *rows)
        made.append({**table, "id": f"p{number}-1", "page": number})
        made[-1]["reading_order"] = number
    return made


@pytest.mark.parametrize(
    ("elements", "found", "expected"),
    [
        pytest.param(
            _over_pages(
                (_HEADS, ["10", "20"]),
                (_HEADS, ["40", "50"]),
                (_HEADS, ["60", "70"]),
                total_of_last="220",
            ),
            "220",
            "130",
            id="a total over pages that forgot the first",
        ),
        pytest.param(
            _over_pages(
                (_HEADS, ["10", "20"]),
                (_HEADS, ["40", "50"]),
                total_of_first="30",
                total_of_last="120",
            ),
            "120",
            "90",
            id="a second account that holds the first too",
        ),
        pytest.param(
            _over_pages(
                (("Name", "Qty"), ["10", "20"]),
                (_HEADS, ["40", "50"]),
                total_of_first="30",
                total_of_last="120",
            ),
            "120",
            "90",
            id="the same under other headings",
        ),
    ],
)
def test_a_wrong_total_after_a_page_is_marked(
    tmp_path: Path, elements: list[dict[str, Any]], found: str, expected: str
) -> None:
    """However the tables of neighbouring pages may come to be judged together."""
    last = len(elements)
    opened = files(tmp_path, plain_pages(last), elements)
    with running(opened=opened) as app:
        document = opened_document(app)
        [mark] = opened_page(app, last).findings

    assert (mark.kind, mark.found, mark.expected) == (
        "does_not_add_up",
        found,
        expected,
    )
    assert document.findings.does_not_add_up == 1


def test_a_total_that_holds_is_no_finding(tmp_path: Path) -> None:
    document, page = _findings(tmp_path, _table(*_GOODS, ("Total", "36.50")))

    assert page.findings == []
    assert document.findings.does_not_add_up == 0
    assert [check.state for check in _asked(document)] == ["done", "done"]


def test_a_total_over_the_columns_is_marked_at_its_cell(tmp_path: Path) -> None:
    rows = [
        ("Item", "North", "South", "Total"),
        ("Pens", "10", "20", "30"),
        ("Paper", "11", "21", "32"),
        ("Ink", "12", "22", "99"),
    ]
    _, page = _findings(tmp_path, _table(*rows))

    (finding,) = page.findings
    assert (finding.kind, finding.rows, finding.columns) == (
        "does_not_add_up",
        [4],
        [4],
    )
    assert (finding.found, finding.expected) == ("99", "34")
    assert finding.reason.startswith(
        "The total here was read as 99, but the figures beside it in its row add "
        "up to 34."
    )


def test_a_total_that_cannot_be_judged_says_why(tmp_path: Path) -> None:
    rows = [
        ("Item", "Share"),
        ("Pens", "40 %"),
        ("Paper", "40 %"),
        ("Total", "100 %"),
    ]
    document, page = _findings(tmp_path, _table(*rows))

    assert _without_ids(page) == [
        {
            "check": "tables",
            "kind": "could_not_be_judged",
            "page": 1,
            "element": "p1-1",
            "block": 1,
            "rows": [4],
            "columns": [2],
            "reason": "This total could not be judged: percentages are not added.",
        }
    ]
    assert document.findings.could_not_be_judged == 1
    assert [check.state for check in _asked(document)] == ["done", "done"]


@pytest.mark.parametrize(
    ("rows", "marked", "said"),
    [
        (
            [("Day", "In", "Out"), ("1", "5", "6"), ("2", "7"), ("3", "8", "9")],
            [3],
            "Row 3 has 2 columns where most rows have 3",
        ),
        (
            [("Day", "In"), ("1", "5", "6"), ("2", "7", "8"), ("3", "8", "9")],
            [1],
            "Header row 1 has 2 columns where most rows have 3",
        ),
        (
            [("Item", "Amount"), ("Pens", "1"), ("Paper", "2"), ("Total", None)],
            [4],
            "the table may be cut off",
        ),
    ],
    ids=["a short row", "headings one out", "cut off"],
)
def test_a_table_of_the_wrong_shape_is_doubtful(
    tmp_path: Path, rows: list[Sequence[str | None]], marked: list[int], said: str
) -> None:
    written = [[cell for cell in row if cell is not None] for row in rows]

    _, page = _findings(tmp_path, _table(*written))

    (finding,) = page.findings
    assert (finding.kind, finding.element, finding.block, finding.rows) == (
        "doubtful",
        "p1-1",
        1,
        marked,
    )
    assert said in finding.reason
    assert finding.reason.endswith(
        "The document may itself be wrong, or the table may have been misread."
    )


def _with(*extra: Callable[[findings.Subject], findings.Answer]) -> findings.Checks:
    """The app's own checks and these, each registered by its function."""
    checks = findings.checks()
    for one in extra:
        checks.register(one, identifier=one.__name__, name=f"Check {one.__name__}")
    return checks


def test_a_new_check_is_added_by_registering_one_function(tmp_path: Path) -> None:
    opened = files(tmp_path, plain_pages(1), [_table(*_GOODS)])
    with running(opened=opened, checks=_with(checks_standin.long_names)) as app:
        document = opened_document(app)
        (finding,) = opened_page(app).findings

    assert (finding.check, finding.element, finding.rows, finding.columns) == (
        "long_names",
        "p1-1",
        [1],
        [1],
    )
    assert document.findings.doubtful == 1
    assert [check.id for check in _asked(document)] == [
        "reading",
        "tables",
        "totals",  # The table states none that is recognised.
        "long_names",
    ]


@pytest.mark.parametrize(
    ("check", "why"),
    [
        (checks_standin.raises, "It failed while it ran."),
        (checks_standin.crashes, "It stopped before it was done."),
        (checks_standin.hangs, "It took longer than 5 s, and was stopped."),
        (checks_standin.holds_the_lock, "It took longer than 5 s, and was stopped."),
        (checks_standin.floods, "It gave back more than the app takes."),
        (checks_standin.answers_nonsense, "It failed while it ran."),
    ],
    ids=["raises", "crashes", "hangs", "holds the lock", "floods", "nonsense"],
)
def test_a_check_that_fails_counts_as_not_run(
    tmp_path: Path,
    check: Callable[[findings.Subject], findings.Answer],
    why: str,
) -> None:
    elements = [_table(*_GOODS, ("Total", "46.50"))]
    opened = files(tmp_path, plain_pages(1), elements)
    checks = _with(check, checks_standin.long_names)
    with running(opened=opened, checks=checks, check_time_limit=5) as app:
        document = opened_document(app)
        page = opened_page(app)
        picture = app.call("/api/documents/opened/pages/1/image")

    assert document.state == "finished"
    assert picture.status == 200
    states = {one.id: (one.state, one.why) for one in document.checks}
    assert states[check.__name__] == ("could_not_run", why)
    # The others, before it and after it, ran.
    assert states["tables"] == ("done", None)
    assert states["long_names"] == ("done", None)
    assert [one.check for one in page.findings] == ["long_names", "tables"]


def test_a_finding_is_held_to_a_place_that_is_there(tmp_path: Path) -> None:
    opened = files(
        tmp_path,
        plain_pages(1),
        [element(1), {**_table(*_GOODS), "id": "p1-2", "reading_order": 2000}],
    )
    with running(opened=opened, checks=_with(checks_standin.everywhere)) as app:
        document = opened_document(app)
        page = opened_page(app)

    placed = {
        one.reason: (one.element, one.block, one.rows, one.columns, one.rows_added)
        for one in page.findings
    }
    nowhere = (None, None, None)
    assert placed == {
        "At page.": (None, None, *nowhere),
        "At element.": ("p1-1", None, *nowhere),
        "At cell.": ("p1-2", 1, [2], [1], None),
        "At no element.": (None, None, *nowhere),
        "At no block.": ("p1-2", None, *nowhere),
        "At no row.": ("p1-2", 1, *nowhere),
        "At no column.": ("p1-2", 1, *nowhere),
        "At no added row.": ("p1-2", 1, *nowhere),
    }
    # In the order of the page: what is about the page first.
    assert [one.element for one in page.findings] == [
        None,
        None,
        "p1-1",
        "p1-2",
        "p1-2",
        "p1-2",
        "p1-2",
        "p1-2",
    ]
    (check,) = [one for one in document.checks if one.id == "everywhere"]
    # It ran, and not all of what it found is listed.
    assert (check.state, check.why) == (
        "incomplete",
        "It named a page that the document does not have.",
    )
    assert document.findings.doubtful == 8


def test_more_findings_than_are_listed_are_said_to_be(tmp_path: Path) -> None:
    opened = files(tmp_path, plain_pages(1), [element(1)])
    with running(opened=opened, checks=_with(checks_standin.too_many)) as app:
        document = opened_document(app)

    assert document.findings.doubtful == 5_000
    assert _asked(document)[-1].state == "incomplete"
    assert _asked(document)[-1].why == (
        "It gave more than 5,000 findings, and only the first 5,000 are listed."
    )


@pytest.mark.parametrize(
    ("message", "said"),
    [
        (
            "the engine did not answer in time.",
            ". No answer came in time, so nothing of it was read.",
        ),
        # The pipeline's two messages where an inked part or page came back empty.
        (
            "layout detection found no region on this page, which has ink on it",
            ": layout detection found no region on this page, which has ink on it.",
        ),
    ],
)
def test_a_whole_page_that_failed_is_a_finding_for_the_page(
    tmp_path: Path, message: str, said: str
) -> None:
    whole = element(
        1,
        status="failed",
        type="other",
        bounding_box=[0, 0, 1, 1],
        error={"message": message},
    )

    document, page = _findings(tmp_path, whole)

    # It was not read whole, and is not shown so.
    assert page.elements[0].whole_page is None
    (finding,) = page.findings
    assert finding.element == "p1-1"
    assert finding.reason == f"This page could not be read{said}"
    assert document.findings.failed == 1
    # It was not read whole: it was not read, and so not checked.
    (tables,) = [one for one in document.checks if one.id == "tables"]
    assert (tables.state, tables.why) == (
        "could_not_run",
        "The page was not read, so no table on it was checked.",
    )


def test_an_empty_answer_over_ink_is_a_finding_with_the_pipeline_s_words(
    tmp_path: Path,
) -> None:
    message = "the recogniser's answer was empty, although there is ink to read"

    _, page = _findings(
        tmp_path, element(1, status="failed", error={"message": message})
    )

    (finding,) = page.findings
    assert (finding.kind, finding.element) == ("failed", "p1-1")
    assert finding.reason == f"This part could not be read: {message}."


def test_tables_in_a_page_read_whole_are_said_not_to_be_checked(
    tmp_path: Path,
) -> None:
    text = "# March\n\n| Item | Amount |\n|---|---|\n| Pens | 1 |\n| Total | 9 |"
    whole = element(
        1, type="other", bounding_box=[0, 0, 1, 1], text=text, text_format="markdown"
    )

    document, page = _findings(tmp_path, whole)

    assert page.findings == []
    (tables,) = [one for one in document.checks if one.id == "tables"]
    assert (tables.state, tables.why) == (
        "could_not_run",
        "The page was read whole, and this check does not look into such text.",
    )


def test_pages_read_whole_are_named(tmp_path: Path) -> None:
    elements = [element(1)] + [
        element(
            1,
            number,
            type="other",
            bounding_box=[0, 0, 1, 1],
            text_format="markdown",
        )
        for number in (2, 3)
    ]
    with running(opened=files(tmp_path, plain_pages(3), elements)) as app:
        document = opened_document(app)

    assert _asked(document)[-1].why == (
        "Pages 2 and 3 were read whole, and this check does not look into such text."
    )


def test_a_table_that_cannot_be_read_is_named_at_its_place(tmp_path: Path) -> None:
    unreadable = element(1, type="table", text="<table></table>", text_format="html")
    sound = {**_table(*_GOODS, ("Total", "46.50")), "id": "p1-2", "reading_order": 2000}

    document, page = _findings(tmp_path, unreadable, sound)

    assert [(one.kind, one.element) for one in page.findings] == [
        ("could_not_be_judged", "p1-1"),
        ("does_not_add_up", "p1-2"),
    ]
    assert page.findings[0].reason == (
        "This table was not checked: it could not be read as rows and columns."
    )
    (tables,) = [one for one in document.checks if one.id == "tables"]
    # It ran on the other: in part, and not "could not run".
    assert (tables.state, tables.why) == (
        "incomplete",
        "1 table could not be read, so it was not checked. The other tables were "
        "checked.",
    )


def test_a_failed_table_is_one_finding_and_is_not_checked(tmp_path: Path) -> None:
    failed = element(1, type="table", status="failed")

    document, page = _findings(tmp_path, failed)

    assert [(one.check, one.kind) for one in page.findings] == [("reading", "failed")]
    assert _asked(document)[-1].why == (
        "1 table could not be read, so it was not checked."
    )


def test_the_totals_of_a_column_that_cannot_be_judged_are_one_finding(
    tmp_path: Path,
) -> None:
    rows = [
        ("Item", "Quantity", "Price", "Total"),
        ("Pens", "2", "3.10", "6.20"),
        ("Paper", "3", "4.10", "12.30"),
        ("Ink", "4", "5.10", "20.40"),
    ]

    document, page = _findings(tmp_path, _table(*rows))

    (finding,) = page.findings
    assert (finding.kind, finding.rows, finding.columns) == (
        "could_not_be_judged",
        [2, 3, 4],
        [4],
    )
    assert finding.reason == (
        "The totals in this column could not be judged: no columns add up to it in "
        "most rows."
    )
    assert document.findings.could_not_be_judged == 1


def test_a_finding_keeps_its_id_when_it_is_found_again(tmp_path: Path) -> None:
    elements = [_table(*_GOODS, ("Total", "46.50")), element(2, status="failed")]
    opened = files(tmp_path, plain_pages(1), elements)
    with running(opened=opened) as app:
        opened_document(app)
        first = [one.id for one in opened_page(app).findings]
    with running(opened=opened) as app:
        opened_document(app)
        again = [one.id for one in opened_page(app).findings]

    assert first == again
    assert len(set(first)) == 2
    assert [one.split("-")[0] for one in first] == ["tables", "reading"]

    # Another figure is another thing found.
    changed = [_table(*_GOODS, ("Total", "47.50")), element(2, status="failed")]
    with running(opened=files(tmp_path, plain_pages(1), changed)) as app:
        opened_document(app)
        now = [one.id for one in opened_page(app).findings]
    assert now[0] != first[0]
    assert now[1] == first[1]


@pytest.mark.parametrize(
    ("identifier", "function"),
    [
        ("Sums", checks_standin.long_names),
        ("tables", checks_standin.long_names),
        ("inner", checks_standin.made()),
    ],
    ids=["an ID of other letters", "an ID twice", "a function that is not at the top"],
)
def test_a_check_that_could_not_be_run_apart_is_not_registered(
    identifier: str, function: Callable[[findings.Subject], findings.Answer]
) -> None:
    checks = findings.checks()

    with pytest.raises(ValueError, match="check"):
        checks.register(function, identifier=identifier, name="Another")


async def _no_pages() -> list[Page]:
    return []


def test_a_result_that_changed_is_not_checked(tmp_path: Path) -> None:
    _, result = files(tmp_path, plain_pages(1), [_table(*_GOODS)])
    said: list[str] = []

    async def check() -> findings.Marked:
        checker = findings.Checker(findings.checks(), say=said.append)
        try:
            size = result.stat().st_size
            return await checker.run(result, "0" * 64, size, _no_pages())
        finally:
            await checker.close()

    marked = asyncio.run(check())

    assert [(one.id, one.state, one.why) for one in marked.checks][-1] == (
        "tables",
        "could_not_run",
        "The result file changed while it was being checked.",
    )
    assert said


def test_a_check_run_in_the_server_that_raises_counts_as_not_run(
    tmp_path: Path,
) -> None:
    _, result = files(tmp_path, plain_pages(1), [element(1)])
    checks = findings.Checks()
    checks.register(checks_standin.raises, identifier="here", name="Here", here=True)
    said: list[str] = []

    async def check() -> findings.Marked:
        checker = findings.Checker(checks, say=said.append)
        try:
            return await checker.run(result, "0" * 64, 1, _no_pages())
        finally:
            await checker.close()

    marked = asyncio.run(check())

    assert [(one.state, one.why) for one in marked.checks] == [
        ("could_not_run", "It failed while it ran.")
    ]
    # The terminal is told the kind of fault, and nothing it said.
    assert said == ["avikala app: the check here did not run: ValueError"]


def test_a_check_still_running_does_not_hold_the_app_open(tmp_path: Path) -> None:
    opened = files(tmp_path, plain_pages(1), [element(1)])
    checks = _with(checks_standin.hangs)
    began = time.monotonic()

    with running(opened=opened, checks=checks) as app:
        found = Document.model_validate(answered(app, "/api/documents/opened"))
        assert found.state == "opening"
        time.sleep(1)

    assert time.monotonic() - began < 10


def test_the_check_process_answers_one_check_of_one_result(tmp_path: Path) -> None:
    """The process's own end, run here: a table of every sort at once."""
    markdown = "| Item | Amount |\n|---|---|\n| Pens | 1 |"
    elements = [
        _table(*_GOODS, ("Total", "46.50")),
        {**_table(*_GOODS, ("Total", "36,50")), "id": "p1-2"},
        element(3, type="other", text=markdown),
        element(4, type="table", text="<table></table>", text_format="html"),
        element(5, type="table", status="failed"),
        {
            **_table(
                ("Day", "In", "Out"), ("1", "5", "6"), ("2", "7"), ("3", "8", "9")
            ),
            "id": "p1-6",
        },
    ]
    for at, one in enumerate(elements):
        one["reading_order"] = at
    _, result = files(tmp_path, plain_pages(1), elements)
    data = result.read_bytes()
    request: dict[str, Any] = {
        "check": "avikala_app.findings:table_shapes_and_totals",
        "paths": [],
        "result": str(result),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
    }

    answer, body = findings.handle(request)

    assert body == b""
    assert [(one["kind"], one["element"]) for one in answer["findings"]] == [
        ("does_not_add_up", "p1-1"),
        ("could_not_be_judged", "p1-3"),
        ("could_not_be_judged", "p1-4"),
        ("doubtful", "p1-6"),
    ]
    assert answer["could_not_run"] == (
        "2 tables could not be read, so they were not checked. 1 part has lines like a "
        "table's rows outside its tables, and they were not checked. The other tables "
        "were checked."
    )
    result.write_bytes(data + b" ")
    assert findings.handle(request) == ({"changed": True}, b"")
    result.unlink()
    assert findings.handle(request) == ({"changed": True}, b"")


@pytest.mark.parametrize(
    ("message", "plain"),
    [
        (
            "the engine did not answer in time: ReadTimeout",
            "No answer came in time, so nothing of it was read.",
        ),
        (
            "the recogniser's table cannot be read: a row is short",
            "Its table came back broken, so nothing of it was kept.",
        ),
        (
            "not read: the reading ended before this part was read",
            "The reading ended before it was read.",
        ),
    ],
)
def test_why_a_part_was_not_read_is_said_in_plain_words(
    tmp_path: Path, message: str, plain: str
) -> None:
    _, page = _findings(
        tmp_path, element(1, status="failed", error={"message": message})
    )

    assert page.findings[0].reason == f"This part could not be read. {plain}"


def test_a_long_error_message_is_not_quoted_whole(tmp_path: Path) -> None:
    message = "no\n  answer " + "x" * 1_000

    _, page = _findings(
        tmp_path, element(1, status="failed", error={"message": message})
    )

    assert page.findings[0].reason == (
        f"This part could not be read: no answer {'x' * 290}…"
    )


def _table_findings(tmp_path: Path, *elements: dict[str, Any]) -> findings.Answer:
    """What the table check says of these elements, run here."""
    _, path = files(tmp_path, plain_pages(1), elements)
    result = Result.model_validate_json(path.read_bytes())
    return findings.table_shapes_and_totals(findings.subject(result))


def test_the_totals_of_a_table_too_large_to_judge_are_one_finding(
    tmp_path: Path,
) -> None:
    head = ["Item", "A", "B", "C", "D", "E"]
    rows = [[f"Row {at}", "1", "1", "1", "1", "1"] for at in range(1_700)]

    answer = _table_findings(
        tmp_path, _table(head, *rows, ["Total", "9", "9", "9", "9", "9"])
    )

    (finding,) = answer.findings
    assert (finding.kind, finding.rows, finding.columns) == (
        "could_not_be_judged",
        (),
        (),
    )
    assert finding.reason == (
        "5 totals of this table could not be judged: the table is too large for "
        "its totals to be judged."
    )


def test_a_table_the_check_fails_on_is_named_and_the_others_are_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails_on_two_columns(table: Table) -> TableChecked:
        if table.column_count == 2:
            raise ValueError("canary")
        return check_table(table)

    monkeypatch.setattr("avikala_app.findings.check_table", fails_on_two_columns)
    other = _table(("A", "B", "C"), ("1", "2", "3"))

    answer = _table_findings(
        tmp_path,
        _table(*_GOODS),
        {**other, "id": "p1-2", "reading_order": 2000},
    )

    (finding,) = answer.findings
    assert (finding.kind, finding.element) == ("could_not_be_judged", "p1-1")
    assert answer.could_not_run == (
        "1 table could not be read, so it was not checked. The other tables were "
        "checked."
    )


@pytest.mark.parametrize(
    ("rows", "said"),
    [
        (
            [
                ("Item", "Amount"),
                ("Pens", "12.00"),
                ("Paper", "24.00"),
                ("Subtotal", "36.00"),
                ("Ink", "5.00"),
                ("Glue", "6.00"),
                ("Subtotal", "99.00"),
            ],
            # The first subtotal and the two rows after it.
            "the figures in rows 4 to 6 add up to 47.00",
        ),
        (
            [
                ("Item", "Amount"),
                ("Pens", "12.00"),
                ("Paper", "24.00"),
                ("Ink", "1.00"),
                ("Total", "99.00"),
            ],
            "the figures above it add up to 37.00",
        ),
    ],
    ids=["after a subtotal", "all the rows above"],
)
def test_a_sum_says_which_figures_it_is_of(
    tmp_path: Path, rows: list[Sequence[str]], said: str
) -> None:
    answer = _table_findings(tmp_path, _table(*rows))

    (finding,) = [one for one in answer.findings if one.kind == "does_not_add_up"]
    assert said in finding.reason


def _shown_at(page: Page, finding: Finding) -> str:
    """The text of the cell that a finding names, in the table the page shows."""
    (element,) = [one for one in page.elements if one.id == finding.element]
    assert finding.block
    block = element.blocks[finding.block - 1]
    assert isinstance(block, TableBlock)
    ((row,), (column,)) = (finding.rows or [], finding.columns or [])
    (cell,) = [
        one for one in block.table.cells if (one.row, one.column) == (row, column)
    ]
    return cell.text


# A table with a heading over two columns, a label over two rows and a note ahead.
_SPANNED_HTML = (
    "Sales in March<table><thead>"
    "<tr><th rowspan='2'>Area</th><th rowspan='2'>Item</th>"
    "<th colspan='2'>Sold</th></tr>"
    "<tr><th>Count</th><th>Amount</th></tr></thead>"
    "<tr><td rowspan='2'>North</td><td>Pens</td><td>2</td><td>12.00</td></tr>"
    "<tr><td>Paper</td><td>3</td><td>24.50</td></tr>"
    "<tr><td colspan='3'>Total</td><td>46.50</td></tr></table>"
)
_MARKDOWN = (
    "| Item | Amount |\n|---|---|\n| Pens | 12.00 |\n| Paper | 24.50 |\n"
    "| Total | 46.50 |\n\nPrices without tax."
)


@pytest.mark.parametrize(
    ("text", "text_format", "cell"),
    [(_SPANNED_HTML, "html", (5, 4)), (_MARKDOWN, "markdown", (4, 2))],
    ids=["HTML with spans", "Markdown"],
)
def test_a_finding_lands_on_the_cell_that_is_shown(
    tmp_path: Path, text: str, text_format: str, cell: tuple[int, int]
) -> None:
    table = element(1, type="table", text=text, text_format=text_format)

    _, page = _findings(tmp_path, table)

    (finding,) = page.findings
    assert (finding.kind, finding.block) == ("does_not_add_up", 1)
    assert (finding.rows, finding.columns) == ([cell[0]], [cell[1]])
    assert _shown_at(page, finding) == finding.found == "46.50"
    assert finding.expected == "36.50"


def test_a_table_shown_as_it_was_read_is_checked_and_marked_as_a_whole(
    tmp_path: Path,
) -> None:
    """Markup that is no table's is not drawn as a grid, so no cell of it can be
    named; the check still reads the table."""
    text = _table(*_GOODS, ("Total", "46.50"))["text"].replace(
        "Pens", "<a href='x'>Pens</a>"
    )
    table = element(1, type="table", text=text, text_format="html")

    document, page = _findings(tmp_path, table)

    (block,) = page.elements[0].blocks
    assert isinstance(block, SourceBlock)
    (finding,) = page.findings
    assert (finding.kind, finding.element, finding.block) == (
        "does_not_add_up",
        "p1-1",
        1,
    )
    assert (finding.rows, finding.columns) == (None, None)
    assert finding.found == "46.50"
    assert [one.state for one in _asked(document)] == ["done", "done"]


def test_a_table_in_a_part_of_another_type_is_checked(tmp_path: Path) -> None:
    """A part of no known type read as Markdown is split as a page read whole is,
    and its tables are drawn: what is drawn is checked."""
    part = element(
        1,
        type="other",
        # A region has its label, and so is no page read whole.
        layout_label="sidebar",
        text=f"Totals\n\n{_MARKDOWN}",
        text_format="markdown",
    )

    document, page = _findings(tmp_path, part)

    (finding,) = page.findings
    assert (finding.kind, finding.block, finding.rows) == ("does_not_add_up", 2, [4])
    assert _asked(document)[-1].state == "done"


def test_a_table_past_what_is_drawn_is_checked_whole(tmp_path: Path) -> None:
    rows = [[f"Row {at}", "1", "1", "1"] for at in range(900)]
    head = ["Item", "A", "B", "C"]

    _, page = _findings(tmp_path, _table(head, *rows, ["Total", "900", "900", "901"]))

    (finding,) = page.findings
    assert (finding.rows, finding.columns) == ([902], [4])
    assert _shown_at(page, finding) == "901"


def test_every_part_that_was_not_read_is_listed_however_many(tmp_path: Path) -> None:
    """The bound on a check's findings is not for the parts that failed: their
    count stays true."""
    elements = [
        element(number, status="failed", reading_order=number)
        for number in range(1, 6_001)
    ]

    document, page = _findings(tmp_path, *elements)

    assert document.findings.failed == len(page.findings) == 6_000
    assert [one.state for one in _asked(document)] == ["done", "done"]
    assert len({one.id for one in page.findings}) == 6_000


def test_a_page_read_whole_that_is_one_table_is_not_checked_either(
    tmp_path: Path,
) -> None:
    text = _table(*_GOODS, ("Total", "46.50"))["text"]
    whole = element(
        1, type="other", bounding_box=[0, 0, 1, 1], text=text, text_format="markdown"
    )

    document, page = _findings(tmp_path, whole)

    assert page.findings == []
    assert _asked(document)[-1].why == (
        "The page was read whole, and this check does not look into such text."
    )


def test_a_row_that_may_be_missing_is_said_only_above_a_row_that_is_there(
    tmp_path: Path,
) -> None:
    opened = files(tmp_path, plain_pages(1), [_table(*_GOODS)])
    with running(opened=opened, checks=_with(checks_standin.missing_rows)) as app:
        page = opened_page(app)

    assert [(one.reason, one.rows, one.missing_above) for one in page.findings] == [
        ("Above row 9.", None, None),
        ("Above row 2.", [2], True),
    ]


@pytest.mark.parametrize(
    ("mark", "shown", "why"),
    [
        ("<sup>6</sup>", "10^6", "it is not summed because of raised digits"),
        ("<SUB>6</SUB>", "10_6", "it is not summed because of raised digits"),
        ("<s>6</s>", "10~~6~~", "a value could not be read as a number"),
        ("<del >6</del>", "10~~6~~", "a value could not be read as a number"),
        ("<strike>6</strike>", "10~~6~~", "a value could not be read as a number"),
    ],
)
def test_a_total_over_raised_or_struck_text_is_said_not_to_be_judged(
    tmp_path: Path, mark: str, shown: str, why: str
) -> None:
    """The grid says such text apart from the figure beside it, so that 10 to the
    sixth does not read 106, and the total over it is not judged."""
    marked = _table(*_GOODS, ("Ink", f"10{mark}"), ("Total", "46.50"))
    sound = {**_table(*_GOODS, ("Total", "46.50")), "id": "p1-2", "reading_order": 2000}

    document, page = _findings(tmp_path, marked, sound)

    (block,) = page.elements[0].blocks
    assert isinstance(block, TableBlock)
    assert shown in [cell.text for cell in block.table.cells]
    assert [(one.kind, one.element) for one in page.findings] == [
        ("could_not_be_judged", "p1-1"),
        ("does_not_add_up", "p1-2"),
    ]
    assert page.findings[0].reason == f"This total could not be judged: {why}."
    assert page.findings[0].found is None
    (tables,) = [one for one in document.checks if one.id == "tables"]
    assert (tables.state, tables.why) == ("done", None)


def _amounts(total: int, pens: str = "1.00") -> list[tuple[str, str]]:
    """Rows whose stated total, a number that is nowhere else, does not hold."""
    return [
        ("Item", "Amount"),
        ("Pens", pens),
        ("Ink", "2.00"),
        ("Total", f"{total}.00"),
    ]


def _html(total: int, pens: str = "1.00") -> str:
    return _table(*_amounts(total, pens))["text"]


def _md(total: int) -> str:
    head, *body = [f"| {item} | {amount} |" for item, amount in _amounts(total)]
    return "\n".join([head, "|---|---|", *body])


def _rows(total: int) -> str:
    """Rows that no table is around."""
    return f"| Glue | 3.00 |\n| Total | {total}.00 |"


def _of(kind: str, text_format: str, text: str, **fields: Any) -> dict[str, Any]:
    return element(1, type=kind, text=text, text_format=text_format, **fields)


_REGION = {"layout_label": "sidebar"}
_WHOLE_PAGE = {"bounding_box": [0, 0, 1, 1]}

# Every way a table can come to be on the page: the element, the totals that are
# marked, and the totals that the check says it did not look at.
_WAYS: dict[str, tuple[dict[str, Any], set[int], set[int]]] = {
    "html": (_of("table", "html", _html(901)), {901}, set()),
    "html in a part of no known type": (
        _of("other", "html", _html(901), **_REGION),
        {901},
        set(),
    ),
    "markdown": (_of("table", "markdown", _md(901)), {901}, set()),
    "html and then markdown": (
        _of("table", "html", f"{_html(901)}\n\n{_md(902)}"),
        {901, 902},
        set(),
    ),
    "two of markdown": (
        _of("table", "markdown", f"{_md(901)}\n\n{_md(902)}"),
        {901, 902},
        set(),
    ),
    # Core reads them as one grid, so the second total stands below headings.
    "two of html": (
        _of("table", "html", f"{_html(901)}\n\n{_html(902)}"),
        {901, 902},
        set(),
    ),
    "html declared as markdown": (
        _of("table", "markdown", f"{_html(901)}\n\n{_html(902)}"),
        {901, 902},
        set(),
    ),
    "rows after a blank line": (
        _of("table", "markdown", f"{_md(901)}\n\n{_rows(902)}"),
        {901},
        {902},
    ),
    # Core reads them into the grid above them.
    "rows after an html table": (
        _of(
            "table",
            "html",
            f"{_html(901)}\n\n<tr><td>Total</td><td>902.00</td></tr>",
        ),
        {901, 902},
        set(),
    ),
    "rows ahead of a table": (
        _of("table", "markdown", f"{_rows(902)}\n\n{_md(901)}"),
        {901},
        {902},
    ),
    "a part of text read as markdown": (
        _of("text", "markdown", f"Totals\n\n{_md(901)}\n\nNet.", **_REGION),
        {901},
        set(),
    ),
    "a table alone in a part of no known type": (
        _of("other", "markdown", _md(901), **_REGION),
        {901},
        set(),
    ),
    "a table shown as text": (
        _of("text", "html", f"As below. {_html(902)}", **_REGION),
        set(),
        {902},
    ),
    "a Markdown table shown as text": (
        element(1, type="text", text=_md(902), **_REGION),
        set(),
        {902},
    ),
    "a table shown as it was read": (
        _of("table", "html", _html(901, "<a href='x'>1.00</a>")),
        {901},
        set(),
    ),
    "a table in other markup": (
        _of("table", "html", f"<div>{_html(901)}</div>"),
        {901},
        set(),
    ),
    "a table with raised text": (
        _of("table", "html", _html(907, "10<sup>6</sup>")),
        {907},
        set(),
    ),
    "a page read whole": (
        _of("other", "markdown", f"# March\n\n{_md(901)}\n\n{_html(902)}")
        | _WHOLE_PAGE,
        set(),
        {901, 902},
    ),
}


def _cells_of(shown: Element, finding: Finding) -> set[int]:
    """The totals in the cells that a finding names."""
    if not finding.block or not finding.rows:
        return set()
    block = shown.blocks[finding.block - 1]
    assert isinstance(block, TableBlock)
    return set[int]().union(
        *(
            _totals_of(cell.text)
            for cell in block.table.cells
            if cell.row in finding.rows and cell.column in (finding.columns or [])
        )
    )


def _totals_of(block: object) -> set[int]:
    return {int(one) for one in re.findall(r"\b(9\d\d)\.00", repr(block))}


@pytest.mark.parametrize("way", _WAYS)
def test_a_table_that_is_drawn_is_checked_or_said_not_to_be(
    tmp_path: Path, way: str
) -> None:
    given, marked, unchecked = _WAYS[way]

    document, page = _findings(tmp_path, given)

    (shown,) = page.elements
    on_screen = set[int]().union(*(_totals_of(block) for block in shown.blocks))
    # A finding of the total itself: it does not add up, or cannot be judged at
    # its cell. A table shown as it was read has no cells to name.
    flagged = {
        int(float(one.found or ""))
        for one in page.findings
        if one.kind == "does_not_add_up"
    }.union(*(_cells_of(shown, one) for one in page.findings))
    # One at a block with no cell: what is there was not checked.
    said = set[int]().union(
        *(
            _totals_of(shown.blocks[one.block - 1])
            for one in page.findings
            if one.kind == "could_not_be_judged" and one.block and not one.rows
        ),
        on_screen if shown.whole_page else set[int](),
    )
    assert on_screen == marked | unchecked
    assert flagged == marked
    assert said - flagged == unchecked
    (tables,) = [one for one in document.checks if one.id == "tables"]
    # In part where a table was checked as well, and else not at all.
    short = "incomplete" if marked else "could_not_run"
    assert tables.state == (short if unchecked else "done")
    assert bool(tables.why) == bool(unchecked)


def test_each_check_has_a_process_of_its_own_that_is_ended(tmp_path: Path) -> None:
    checks = findings.Checks()
    for name in ("first", "second"):
        checks.register(checks_standin.process, identifier=name, name=name)

    with running(
        opened=files(tmp_path, plain_pages(1), [element(1)]), checks=checks
    ) as app:
        opened_document(app)
        first, second = [int(one.reason) for one in opened_page(app).findings]
        # Ended while the app runs, so that none keeps a result in its memory.
        for process in (first, second):
            with pytest.raises(ProcessLookupError):
                os.kill(process, 0)

    assert first != second


_NO_TOTAL = "No stated total was recognised in its tables, so no sums were checked."
_SUMS = {
    "id": "totals",
    "name": "Sums of stated totals",
    "state": "could_not_run",
    "why": _NO_TOTAL,
}


def _said_of_tables(document: Document) -> list[dict[str, Any]]:
    """The checks but that of what was read."""
    return [one.model_dump(exclude_none=True) for one in _asked(document)[1:]]


@pytest.mark.parametrize(
    "rows",
    [
        [*_GOODS, ("कुल", "99.00")],
        [*_GOODS, ("মোট", "99.00")],
        [("Item", "Amount"), ("Pens", "१२"), ("Total", "९९")],
        [("Item", "Amount"), ("Pens", "১২"), ("Paper", "২৪")],
        [*_GOODS],
    ],
    ids=["hindi word", "bengali word", "hindi digits", "bengali digits", "none"],
)
def test_sums_are_not_said_to_be_checked_where_no_total_is_recognised(
    tmp_path: Path, rows: list[tuple[str, str]]
) -> None:
    document, page = _findings(tmp_path, _table(*rows))

    assert page.findings == []
    assert _said_of_tables(document) == [
        {"id": "tables", "name": "Shape of tables", "state": "done"},
        _SUMS,
    ]


@pytest.mark.parametrize(
    ("last", "said"),
    [
        ([("Total", "36.50")], "1 adds up"),
        ([("Total", "46.50")], "1 is marked"),
        ([("Total", "36.50"), ("Grand total", "36.50")], "2 add up"),
        ([("Total", "1.00"), ("Grand total", "2.00")], "2 are marked"),
    ],
)
def test_what_was_checked_says_how_many_stated_totals_came_to_what(
    tmp_path: Path, last: list[tuple[str, str]], said: str
) -> None:
    document, _ = _findings(tmp_path, _table(*_GOODS, *last))

    name = f"Shape of tables and their stated totals ({said})"
    assert _said_of_tables(document) == [
        {"id": "tables", "name": name, "state": "done"}
    ]


@pytest.mark.parametrize(
    "elements",
    [
        [element(1)],
        [_table(("Item", "Note"), ("Pens", "blue"), ("Paper", "white"))],
        # Figures that head, or that number the rows, are none to add up.
        [_table(("Year", "2024"), ("1", "blue"), ("2", "white"))],
    ],
    ids=["no table", "words", "row numbers"],
)
def test_a_document_with_no_table_of_figures_says_nothing_of_totals(
    tmp_path: Path, elements: list[dict[str, Any]]
) -> None:
    document, _ = _findings(tmp_path, *elements)

    assert _said_of_tables(document) == [
        {"id": "tables", "name": "Shape of tables", "state": "done"}
    ]


@pytest.mark.parametrize(
    ("others", "said"),
    [
        (
            1,
            "In 1 of its tables with figures no stated total was recognised, so "
            "its sums were not checked.",
        ),
        (
            2,
            "In 2 of its tables with figures no stated total was recognised, so "
            "their sums were not checked.",
        ),
    ],
)
def test_a_table_left_unsummed_beside_one_that_is_summed_is_said(
    tmp_path: Path, others: int, said: str
) -> None:
    summed = _table(*_GOODS, ("Total", "36.50"))
    unsummed = [
        _table(*_GOODS, ("কুল", "99.00"))
        | {"id": f"p1-{number}", "reading_order": 1000 + number}
        for number in range(2, 2 + others)
    ]
    # A single figure has no sum, and its table is not said to have been left.
    single = _table(("Item", "Amount"), ("Due", "12.00")) | {
        "id": "p1-9",
        "reading_order": 1009,
    }
    document, _ = _findings(tmp_path, summed, *unsummed, single)

    name = "Shape of tables and their stated totals (1 adds up)"
    assert _said_of_tables(document) == [
        {"id": "tables", "name": name, "state": "done"},
        _SUMS | {"state": "incomplete", "why": said},
    ]


_DETAILS = {
    "western": [("Invoice number", "20260317"), ("Date", "17.03.2026"),
                ("Customer number", "55102")],
    "short year": [("Date", "17.03.26"), ("Due", "01.04.26"), ("Version", "1.2.3")],
    "hindi": [("बिल नंबर", "२०२६०३१७"), ("तारीख", "१७.०३.२०२६"), ("ग्राहक", "५५१०२")],
    "bengali": [("চালান নম্বর", "২০২৬০৩১৭"), ("তারিখ", "১৭.০৩.২০২৬"),
                ("গ্রাহক", "৫৫১০২")],
    "rates": [("VAT", "5.00%"), ("CGST", "2.50%"), ("Qty", "12")],
    "one amount": [("Due", "1,234.50"), ("Order", "55102"), ("Lines", "3")],
    "years": [("From", "2025"), ("To", "2026")],
    "telephone": [("Phone", "98765 43210"), ("Office", "+91 98765-43210"),
                  ("Toll free", "1800 180 1234")],
    "whole numbers": [("Order", "55102"), ("Customer", "771205"), ("Pin", "700001")],
    "grouped rates": [("Margin", "1,200%"), ("Yield", "12,000%")],
    "one grouped": [("Due", "12,000"), ("Order", "55102")],
}  # fmt: skip


def _beside_a_summed_table(tmp_path: Path, rows: list[tuple[str, str]]) -> Document:
    summed = _table(*_GOODS, ("Total", "36.50"))
    other = _table(("Detail", "Value"), *rows) | {"id": "p1-9", "reading_order": 1009}
    return _findings(tmp_path, other, summed)[0]


@pytest.mark.parametrize("rows", _DETAILS.values(), ids=_DETAILS)
def test_the_details_of_an_invoice_are_not_said_to_be_left_unsummed(
    tmp_path: Path, rows: list[tuple[str, str]]
) -> None:
    document = _beside_a_summed_table(tmp_path, rows)

    assert [one.id for one in _asked(document)] == ["reading", "tables"]


@pytest.mark.parametrize(
    "amounts",
    [
        ["5.00", "2.50"],
        ["12,50", "1.234,00"],
        ["₹500", "₹1,23,456"],
        ["Rs. 500", "450/-"],
        ["१२.५०", "१,२३४.००"],  # noqa: RUF001
        ["৳৫০০", "৳৪৫০"],
        ["(5.00)", "-2.50"],
        ["$5", "USD 20"],
        ["5.00 Dr", "1,200.00 Cr"],
        ["रु. 500.00", "रुपये 450"],
        ["টাকা ৫০০", "৪৫০ টাকা"],
        ["12,000", "1,500"],
        ["1,20,000", "12,34,567"],
        ["১২,০০০", "১,৫০০"],  # noqa: RUF001
        ["१,२०,०००", "१२,०००"],  # noqa: RUF001
        ["৫০০/=", "৪৫০/="],
        ["500/-", "450/="],
        # Many invoices write them with no comma.
        ["1234.50", "2499.99"],
        ["১২৩৪.৫০", "২৪৯৯.৯৯"],
        ["8471.30", "9983.11"],
        ["12, 000", "1, 20, 000"],
        ["12,000/- only", "450/= only"],
    ],
)
def test_a_table_of_amounts_with_no_total_is_said_to_be_left_unsummed(
    tmp_path: Path, amounts: list[str]
) -> None:
    rows = [("a", amounts[0]), ("b", amounts[1])]
    document = _beside_a_summed_table(tmp_path, rows)

    assert [one.id for one in _asked(document)] == ["reading", "tables", "totals"]


_CODES = ("8471.30", "9983.11")


def _is_said_unsummed(tmp_path: Path, *rows: Sequence[str]) -> bool:
    """Whether a table of these rows, beside a summed one, is said to be left."""
    summed = _table(*_GOODS, ("Total", "36.50"))
    other = _table(*rows) | {"id": "p1-9", "reading_order": 1009}
    checks = [one.id for one in _findings(tmp_path, other, summed)[0].checks]
    assert checks[:2] == ["reading", "tables"]
    return "totals" in checks


@pytest.mark.parametrize(
    "heading",
    ["HSN", "SAC", "HS Code", "HSN/SAC", "HSN / SAC Code", "HSN No.", "SAC No", "Code",
     "Item Code", "Item No.", "H.S.N.", "Tariff", "Tariff Heading", "कोड", "কোড",
     "एचएसएन", "एचएसएन कोड", "এইচএসএন", "এইচএসএন/কোড নং",
     "HSNCode", "HSN Code*", "HSN (GST)", "Customs Tariff Heading", "Tariff Code (HS)",
     "एसएसी", "एचएसएन/एसएसी", "এসএসি", "এইচএসএন/এসএসি"],
)  # fmt: skip
def test_a_column_that_its_heading_calls_codes_holds_no_amounts(
    tmp_path: Path, heading: str
) -> None:
    rows = [("Item", heading), ("Laptop", _CODES[0]), ("Service", _CODES[1])]

    assert not _is_said_unsummed(tmp_path, *rows)


@pytest.mark.parametrize(
    "heading",
    ["Value", "Item", "HSN / Amount", "Code / Rate", "Amount (SAC)", "কোড ও টাকা"],
)
def test_a_heading_that_says_more_than_codes_leaves_the_amounts(
    tmp_path: Path, heading: str
) -> None:
    rows = [("Item", heading), ("Laptop", _CODES[0]), ("Service", _CODES[1])]

    assert _is_said_unsummed(tmp_path, *rows)


@pytest.mark.parametrize("codes_first", [True, False])
@pytest.mark.parametrize(("amounts", "said"), [(("1234.50", "2499.99"), True),
                                               (("1234.50", ""), False)])  # fmt: skip
def test_a_column_of_amounts_beside_one_of_codes_is_still_summed_or_said(
    tmp_path: Path, codes_first: bool, amounts: tuple[str, str], said: bool
) -> None:
    columns = [("HSN", *_CODES), ("Amount", *amounts)]
    if not codes_first:
        columns.reverse()
    rows = zip(("Item", "Laptop", "Service"), *columns, strict=True)

    assert _is_said_unsummed(tmp_path, *rows) is said


@pytest.mark.parametrize("codes_first", [True, False])
@pytest.mark.parametrize(
    ("other", "said"),
    # An amount beyond doubt beside them shows them to be no amounts.
    [
        ("₹500", False),
        ("12,000", False),
        ("45,000.00", False),
        ("500/-", False),
        ("12", True),
        ("x", True),
    ],
)
def test_with_no_heading_another_column_of_amounts_shows_which_are_codes(
    tmp_path: Path, codes_first: bool, other: str, said: bool
) -> None:
    columns = [("", *_CODES), ("", other, "")]
    if not codes_first:
        columns.reverse()
    rows = zip(("", "Laptop", "Service"), *columns, strict=True)

    assert _is_said_unsummed(tmp_path, *rows) is said


@pytest.mark.parametrize(
    "heading",
    ["No.", "Nos", "Roll Nos", "Number", "Khasra No.", "Khata", "Plot", "Token",
     "Account", "A/c No.", "Invoice", "खसरा नं.", "खाता संख्या", "क्रमांक", "দাগ নং",
     "হিসাব নম্বর", "রোল"],
)  # fmt: skip
def test_a_column_of_numbers_of_something_holds_no_amounts(
    tmp_path: Path, heading: str
) -> None:
    rows = [("Owner", heading), ("Ram", "101,102"), ("Shyam", "215,216")]

    assert not _is_said_unsummed(tmp_path, *rows)


@pytest.mark.parametrize(
    "heading",
    ["No. / Amount", "Invoice Amount", "Invoice Value", "Account Balance", "Plot Price",
     "खाता राशि", "হিসাব নম্বর / টাকা", "Note"],
)  # fmt: skip
def test_a_heading_that_names_an_amount_too_keeps_them(
    tmp_path: Path, heading: str
) -> None:
    rows = [("Owner", heading), ("Ram", "101,102"), ("Shyam", "215,216")]

    assert _is_said_unsummed(tmp_path, *rows)


def _titled(*headings: str) -> dict[str, Any]:
    """A table with a title across it, above its row of headings."""
    heads = "".join(f"<th>{one}</th>" for one in headings)
    body = "<tr><td>Laptop</td><td>8471.30</td><td>{}</td></tr>"
    text = (
        f"<table><thead><tr><th colspan='3'>Tax Invoice</th></tr><tr>{heads}</tr>"
        f"</thead>{body.format('1234.50')}{body.format('')}</table>"
    )
    return element(1, type="table", text=text, text_format="html")


@pytest.mark.parametrize(
    ("headings", "said"),
    # A title is no heading of a column: it neither hides codes nor makes numbers.
    [(("Item", "HSN", "Amount"), False), (("Item", "Value", "Amount"), True)],
)
def test_a_title_above_the_headings_says_nothing_of_a_column(
    tmp_path: Path, headings: tuple[str, str, str], said: bool
) -> None:
    summed = _table(*_GOODS, ("Total", "36.50"))
    other = _titled(*headings) | {"id": "p1-9", "reading_order": 1009}

    checks = [one.id for one in _findings(tmp_path, other, summed)[0].checks]

    assert ("totals" in checks) is said


def test_one_amount_that_spans_two_rows_counts_once(tmp_path: Path) -> None:
    text = (
        "<table><thead><tr><th>Item</th><th>Value</th></tr></thead>"
        "<tr><td>a</td><td rowspan='2'>12,000</td></tr><tr><td>b</td></tr></table>"
    )
    other = element(1, type="table", text=text, text_format="html")
    summed = _table(*_GOODS, ("Total", "36.50"))
    other |= {"id": "p1-9", "reading_order": 1009}

    checks = [one.id for one in _asked(_findings(tmp_path, other, summed)[0])]

    assert checks == ["reading", "tables"]
