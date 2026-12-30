"""An answer to a mark that the check gives on corrected figures (14.9) is kept
like any other, and an entry that is not kept is named."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from findings_support import (
    added,
    answered,
    change,
    corrected,
    kept,
    looked_at,
    opened_document,
    put,
)
from opened_support import element, files, plain_pages
from webapp_support import Running, running
from xlsx_reader import read_xlsx

_ROWS = [
    ["Item", "A", "B"],
    ["x", "10.00", "1.00"],
    ["y", "20.00", "2.00"],
    ["z", "5.00", "7.00"],
    ["Total", "35.00", "10.00"],
]
_TABLE = "<table>{}</table>".format(
    "".join(
        "<tr>{}</tr>".format("".join(f"<{tag}>{text}</{tag}>" for text in row))
        for tag, row in zip(("th", "td", "td", "td", "td"), _ROWS, strict=True)
    )
)


def _opened(folder: Path, text: str = "Rent for Mrach") -> tuple[Path, Path]:
    elements = [
        element(1, type="table", id="t1", text=_TABLE, text_format="html"),
        element(2, text=text),
        element(3, type="table", id="t2", text=_TABLE, text_format="html"),
    ]
    return files(folder, plain_pages(1), elements)


def _figure(row: int, column: int, now: str) -> dict[str, Any]:
    return change("t1", _ROWS[row - 1][column - 1], now, row=row, column=column)


def _checked(app: Running) -> list[dict[str, Any]]:
    """The marks that the check gives on the corrected figures, newly."""
    found = answered(app, "/api/documents/opened/corrections/checked")
    return [one["finding"] for one in found["findings"] if one["outcome"] == "new"]


def _saved(app: Running, *entries: Any) -> None:
    status, said = put(app, corrected(app, *entries))
    assert status == 200, said


def _download(app: Running, kind: str) -> bytes:
    answer = app.call(f"/api/documents/opened/downloads/{kind}")
    assert answer.status == 200, (answer.status, answer.body)
    return answer.body


def test_an_answer_to_a_mark_of_a_change_is_saved_and_is_there_after_a_restart(
    tmp_path: Path,
) -> None:
    opened = _opened(tmp_path)
    folder = tmp_path / "app"
    wrong = _figure(3, 2, "12.00")
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        _saved(app, wrong)
        [mark] = _checked(app)
        _saved(app, wrong, looked_at(mark["id"]))
        _saved(app, wrong, looked_at(mark["id"]), _figure(4, 3, "7.00 "))
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        assert [one.get("finding") for one in kept(app)["corrections"]][1] == mark["id"]
        assert [one["id"] for one in _checked(app)] == [mark["id"]]
        markdown = _download(app, "markdown").decode()
        workbook = read_xlsx(_download(app, "xlsx"))

    assert "1 marked place that you left as read, on page 1." in markdown
    said = [str(row[-1]) for row in workbook["Findings"].rows()]
    assert "Found after your changes; Left as read by you" in said


@pytest.mark.parametrize(
    "later",
    [
        pytest.param([_figure(3, 2, "13.00")], id="the figure changed again"),
        pytest.param([_figure(5, 2, "37.00")], id="the total changed to fit"),
        pytest.param([], id="the change taken back"),
    ],
)
def test_an_answer_whose_mark_has_gone_holds_up_nothing(
    tmp_path: Path, later: Sequence[dict[str, Any]]
) -> None:
    opened = _opened(tmp_path)
    folder = tmp_path / "app"
    wrong = _figure(3, 2, "12.00")
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        _saved(app, wrong)
        [mark] = _checked(app)
        answer = looked_at(mark["id"])
        _saved(app, wrong, answer)
        entries = [answer, *([wrong] if "total" in str(later) else []), *later]
        _saved(app, *entries)
        assert mark["id"] not in [one["id"] for one in _checked(app)]
        other = change("p1-2", "Rent for Mrach", "Rent")
        _saved(app, *entries, other)
        _download(app, "markdown")
        # And where it comes back, it is answered still.
        _saved(app, wrong, answer, other)
        assert [one["id"] for one in _checked(app)] == [mark["id"]]
        assert "left as read" in _download(app, "markdown").decode()


def test_two_answers_and_one_on_an_added_row_are_kept(tmp_path: Path) -> None:
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        entries = [
            _figure(3, 2, "12.00"),
            added("r1", "t1", 5, "w", "3.00", "1.00"),
            change("t2", "5.00", "8.00", row=4, column=2),
        ]
        _saved(app, *entries)
        marks = _checked(app)
        assert len(marks) == 2
        _saved(app, *entries, *(looked_at(one["id"]) for one in marks))
        markdown = _download(app, "markdown").decode()

    assert "2 marked places that you left as read, on page 1." in markdown


def test_a_kept_file_that_holds_such_an_answer_is_saved_on(tmp_path: Path) -> None:
    folder = tmp_path / "app"
    with running(opened=_opened(tmp_path), folder=folder) as app:
        opened_document(app)
        _saved(app)
        (file,) = folder.rglob("corrections.json")
        held = [looked_at("tables-0123456789abcdef"), looked_at("tables-of-before")]
        content = {**json.loads(file.read_bytes()), "corrections": held}
        file.write_text(json.dumps(content))

        _saved(app, *held, _figure(3, 2, "12.00"))


def test_the_mark_of_a_change_is_listed_with_its_page_once_the_reading_is_another(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "app"
    wrong = _figure(3, 2, "12.00")
    with running(opened=_opened(tmp_path), folder=folder) as app:
        opened_document(app)
        _saved(app, wrong)
        [mark] = _checked(app)
        _saved(app, wrong, looked_at(mark["id"]))
    with running(opened=_opened(tmp_path, "Rent for March"), folder=folder) as app:
        opened_document(app)
        [reading] = answered(app, "/api/documents/opened/corrections/earlier")[
            "readings"
        ]

    assert [one.get("page") for one in reading["items"]] == [1, 1]


# --- What is not kept is named ---

_UNFIT = [
    pytest.param(looked_at("f-not-there"), "mark", id="an unknown mark"),
    pytest.param(change("p9-9", "a", "b"), "no such part", id="an unknown part"),
    pytest.param(change("p1-2", "other", "b"), "read there", id="read otherwise"),
    pytest.param(change("t1", "", "b", row=9, column=1), "rows", id="outside"),
    pytest.param(added("r1", "t1", 1, "a", "b", "c"), "below the headings", id="above"),
    pytest.param(added("r1", "t1", 2, "a"), "3 cells", id="too few cells"),
    pytest.param(added("r 1", "t1", 2, "a", "b", "c"), "row", id="an odd name"),
    pytest.param(
        change("p1-2", "Rent for Mrach", "x" * 200_001), "200,000", id="too long"
    ),
    pytest.param(
        {**looked_at("tables-0123456789abcdef"), "at": "noon"}, "time", id="no time"
    ),
    pytest.param(
        {**change("p1-2", "Rent for Mrach", "b"), "now": 4}, "written", id="a number"
    ),
    pytest.param(
        change("p1-2", "Rent for Mrach", "HALF"), "character", id="half a character"
    ),
]


@pytest.mark.parametrize(("entry", "words"), _UNFIT)
def test_each_entry_that_is_not_kept_is_named_with_why_in_plain_words(
    tmp_path: Path, entry: dict[str, Any], words: str
) -> None:
    good = _figure(3, 2, "12.00")
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        before = kept(app)
        entries = [good, entry, looked_at("g-not-there")]
        body = json.dumps(corrected(app, *entries)).replace("HALF", "\\ud800")
        status, said = put(app, body.encode())

        assert status == 422, said
        # What is not written as an entry is named first, by itself.
        named = [1] if words in ("written", "character") else [1, 2]
        assert [one["at"] for one in said["refused"]] == named
        why = said["refused"][0]["why"]
        assert words in why
        for one in (*(each["why"] for each in said["refused"]), said["error"]):
            assert "Correction" not in one
            assert "finding" not in one
        assert kept(app) == before
        # Without what was named, the rest is kept.
        _saved(app, good)


@pytest.mark.parametrize(
    "body",
    [b"{}", b"not JSON", b'{"corrections": 4}', b'{"corrections": [], "more": 1}'],
)
def test_what_is_wrong_as_a_whole_names_no_entry(tmp_path: Path, body: bytes) -> None:
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        status, said = put(app, body)

    assert status == 422
    assert "refused" not in said
    assert said["error"] == (
        "The app could not read what this page sent, so nothing of it was saved."
    )


def _counted(app: Running) -> dict[str, int]:
    """What the list of documents counts as changed and as left as read."""
    documents = answered(app, "/api/documents")["documents"]
    return next(one for one in documents if one["id"] == "opened")["corrected"]


def test_an_answer_whose_mark_a_later_change_took_is_not_counted_as_left(
    tmp_path: Path,
) -> None:
    wrong = _figure(3, 2, "12.00")
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        _saved(app, wrong)
        [mark] = _checked(app)
        _saved(app, wrong, looked_at(mark["id"]))
        assert _checked(app) != []
        assert _counted(app) == {"changed": 1, "left": 1}

        # The total is put to fit, and the mark is no more.
        _saved(app, wrong, looked_at(mark["id"]), _figure(5, 2, "27.00"))
        assert _checked(app) == []
        assert _counted(app) == {"changed": 2, "left": 0}

        # With every change taken back, no check runs, and the mark is no more.
        _saved(app, looked_at(mark["id"]))
        assert _counted(app) == {"changed": 0, "left": 0}

        # Made again, it is there again, and so is what was said of it.
        _saved(app, wrong, looked_at(mark["id"]))
        _checked(app)
        assert _counted(app) == {"changed": 1, "left": 1}


def test_an_answer_to_a_mark_of_what_was_read_that_now_holds_is_not_counted(
    tmp_path: Path,
) -> None:
    table = _TABLE.replace("35.00", "36.00")
    elements = [element(1, type="table", id="t1", text=table, text_format="html")]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        [mark] = answered(app, "/api/documents/opened/pages/1")["findings"]
        _saved(app, looked_at(mark["id"]))
        assert _counted(app) == {"changed": 0, "left": 1}

        _saved(
            app, looked_at(mark["id"]), change("t1", "36.00", "35.00", row=5, column=2)
        )
        answered(app, "/api/documents/opened/corrections/checked")

        assert _counted(app) == {"changed": 1, "left": 0}
        offer = answered(app, "/api/documents/opened/downloads")
        said = [line["text"] for line in offer["changed"]]
        assert "1 sum that now adds up with your change, on page 1." in said
        assert not any("no longer found" in one for one in said)


_CUT = (
    "<table><thead><tr><th>Item</th><th>Amount</th></tr></thead>"
    "<tr><td>Pens</td><td>10.00</td></tr><tr><td>Ink</td><td>5.00</td></tr>"
    "<tr><td>Total</td></tr></table>"
)


@pytest.mark.parametrize(
    ("typed", "outcome"),
    [("15.00", "gone"), ("see over", "kept"), ("", "found")],
    ids=["the total", "words", "nothing"],
)
def test_the_total_that_was_missing_is_typed_and_its_mark_goes(
    tmp_path: Path, typed: str, outcome: str
) -> None:
    elements = [element(1, type="table", id="t1", text=_CUT, text_format="html")]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        [mark] = answered(app, "/api/documents/opened/pages/1")["findings"]
        assert "a total with no value" in mark["reason"]
        entries = [change("t1", "", typed, row=4, column=2)] if typed else []
        entries.append(change("t1", "Ink", "Inks", row=3, column=1))
        _saved(app, *entries)

        found = answered(app, "/api/documents/opened/corrections/checked")

        [again] = [
            one for one in found["findings"] if one.get("replaces") == mark["id"]
        ]
        assert again["outcome"] == outcome
