"""Corrections (C317): what a person puts in place of what was read, kept in a
file of its own, never in the result."""

import errno
import hashlib
import json
import logging
import os
import socket
import stat
import threading
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from avikala_app.corrections import Corrected, Corrections, apply
from avikala_app.keep import Keep, folder_of
from avikala_app.shapes import (
    Block,
    CorrectionsFile,
    SourceBlock,
    TableBlock,
    TextBlock,
)
from avikala_app.sources import AsRead
from avikala_app.sources.recording import SAMPLES
from findings_support import (
    added,
    change,
    corrected,
    kept,
    looked_at,
    opened_document,
    opened_page,
    put,
)
from marks_support import finding, recording
from opened_support import element, files, plain_pages
from webapp_support import (
    TOKEN,
    Running,
    get,
    private_file,
    running,
    started,
    token_in,
)


def _sha256(path: Path) -> str:
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def _opened(tmp_path: Path) -> tuple[Path, Path]:
    elements = [
        element(1, text="Rent for Mrach"),
        element(2, status="failed"),
        element(3, type="formula", text="a^2 + b^2", text_format="latex"),
    ]
    return files(tmp_path, plain_pages(1), elements)


def test_nothing_corrected_is_an_empty_file(tmp_path: Path) -> None:
    document, result = _opened(tmp_path)
    with running(opened=(document, result)) as app:
        opened_document(app)
        found = kept(app)

    assert found == {
        "schema_version": "1.0.0",
        "document": _sha256(document),
        "result": _sha256(result),
        "revision": 1,
        "corrections": [],
    }


def test_a_correction_is_kept_with_what_was_read(tmp_path: Path) -> None:
    folder = tmp_path / "app"
    opened = _opened(tmp_path)
    before = opened[1].read_bytes()
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        first = change("p1-1", "Rent for Mrach", "Rent for March")
        status, said = put(app, corrected(app, first))
        assert (status, said) == (200, {"revision": 2})

    # A new start of the app finds it.
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        found = kept(app)

    assert found["revision"] == 2
    assert found["corrections"] == [first]
    # The result is never written again.
    assert opened[1].read_bytes() == before
    (file,) = folder.rglob("corrections.json")
    assert CorrectionsFile.model_validate_json(file.read_bytes(), strict=True)
    assert file.relative_to(folder).parts[:2] == (
        found["document"].removeprefix("sha256:"),
        found["result"].removeprefix("sha256:"),
    )


@pytest.fixture(scope="module")
def statement() -> Generator[Running]:
    """One start of the app with its samples, for the tests that save on the
    statement: each sends the whole file, so none depends on another."""
    with running() as app:
        yield app


def _refused(*entries: tuple[int, str]) -> dict[str, Any]:
    """The answer that names these entries as not kept."""
    return {
        "error": "Some of what was sent is not of this document, so nothing was saved.",
        "refused": [{"at": at, "why": why} for at, why in entries],
    }


def _saved_over(app: Running, *entries: Any) -> tuple[int, Any]:
    """Save these as the whole of the statement's corrections."""
    return put(
        app,
        corrected(app, *entries, document="statement"),
        document="statement",
    )


# The lost row of the statement sample, on its second page.
_LOST = ["18 Mar", "Paper bags, Wick Packaging", "96.35", "", "5,528.88"]


def test_the_lost_row_of_the_statement_is_added_changed_and_taken_out(
    statement: Running,
) -> None:
    row = added("a1", "p2-2", 7, *_LOST)
    assert _saved_over(statement, row)[0] == 200
    assert kept(statement, "statement")["corrections"] == [row]

    changed = added("a1", "p2-2", 7, *_LOST[:2], "96.53", "", "5,528.70")
    assert _saved_over(statement, changed)[0] == 200
    assert kept(statement, "statement")["corrections"] == [changed]

    assert _saved_over(statement)[0] == 200
    assert kept(statement, "statement")["corrections"] == []


def test_the_samples_own_corrections_are_of_the_sample(statement: Running) -> None:
    """``corrections.json`` of the statement names what it holds, and each place."""
    example = json.loads((SAMPLES / "statement" / "corrections.json").read_text())
    mine = kept(statement, "statement")
    assert (example["document"], example["result"]) == (
        mine["document"],
        mine["result"],
    )

    status, said = _saved_over(statement, *example["corrections"])

    assert status == 200, said


def test_a_sample_s_folder_is_never_written_to(statement: Running) -> None:
    def files_of_the_sample() -> dict[str, bytes]:
        return {
            str(path): path.read_bytes()
            for path in (SAMPLES / "statement").rglob("*")
            if path.is_file()
        }

    before = files_of_the_sample()
    assert _saved_over(statement, looked_at("p3-f2"))[0] == 200
    assert files_of_the_sample() == before


def test_a_second_window_is_told_and_neither_side_is_lost(tmp_path: Path) -> None:
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        # Both windows load the same file.
        loaded = kept(app)
        mine = change("p1-1", "Rent for Mrach", "Rent for March")
        theirs = change("p1-3", "a^2 + b^2", "a^2 - b^2")
        assert put(app, {**loaded, "corrections": [mine]})[0] == 200

        status, said = put(app, {**loaded, "corrections": [theirs]})

        assert status == 409
        assert said["error"] == (
            "Corrections were saved from another window since this one loaded "
            "them, so these were not saved."
        )
        assert said["current"]["corrections"] == [mine]
        assert said["current"]["revision"] == 2
        assert kept(app)["corrections"] == [mine]
        # With what is kept in hand, both go in.
        both = {**said["current"], "corrections": [mine, theirs]}
        assert put(app, both) == (200, {"revision": 3})


def test_of_two_saves_at_the_same_moment_one_is_refused(tmp_path: Path) -> None:
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        loaded = kept(app)
        entry = change("p1-1", "Rent for Mrach", "Rent for March")
        both = {**loaded, "corrections": [entry]}
        with ThreadPoolExecutor(8) as pool:
            statuses = [status for status, _ in pool.map(put, [app] * 8, [both] * 8)]

    assert sorted(statuses) == [200, *[409] * 7]


@pytest.mark.parametrize("revision", [1, 3], ids=["older", "newer"])
def test_a_revision_that_is_not_the_kept_one_is_refused(
    tmp_path: Path, revision: int
) -> None:
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        assert put(app, corrected(app))[0] == 200  # Now at revision 2.
        status, _ = put(app, {**kept(app), "revision": revision})

    assert status == 409


def test_corrections_of_another_reading_are_refused(tmp_path: Path) -> None:
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        other = {**kept(app), "result": f"sha256:{'0' * 64}"}

        status, said = put(app, other)

    assert status == 409
    assert said["error"].startswith("These corrections are of another reading")
    assert said["current"]["revision"] == 1


def test_a_document_read_again_keeps_its_old_corrections_beside_the_old_result(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "app"
    first = _opened(tmp_path)
    entry = change("p1-1", "Rent for Mrach", "Rent for March")
    with running(opened=first, folder=folder) as app:
        opened_document(app)
        assert put(app, corrected(app, entry))[0] == 200

    # The same document with another result.
    again = tmp_path / "again"
    again.mkdir()
    second = files(again, first[0].read_bytes(), [element(1, text="Rent for May")])
    with running(opened=second, folder=folder) as app:
        opened_document(app)
        assert kept(app)["corrections"] == []
        assert put(app, corrected(app))[0] == 200

    with running(opened=first, folder=folder) as app:
        opened_document(app)
        assert kept(app)["corrections"] == [entry]
    (of_document,) = folder.iterdir()
    assert len(list(of_document.iterdir())) == 2


def test_after_any_series_of_corrections_the_result_is_byte_for_byte_the_same(
    tmp_path: Path,
) -> None:
    opened = _opened(tmp_path)
    before = opened[1].read_bytes()
    series: list[list[dict[str, Any]]] = [
        [change("p1-1", "Rent for Mrach", "Rent for March")],
        [
            change("p1-1", "Rent for Mrach", "Rent for May"),
            change("p1-2", "", "Typed by hand"),
        ],
        [change("p1-2", "", "Typed by hand")],
        [],
        [change("p1-3", "a^2 + b^2", "a^2 - b^2")],
    ]
    with running(opened=opened) as app:
        opened_document(app)
        for entries in series:
            status, said = put(app, corrected(app, *entries))
            assert status == 200, said
            file = CorrectionsFile.model_validate_json(
                json.dumps(kept(app)), strict=True
            )
            assert [
                e.model_dump(mode="json", exclude_none=True) for e in file.corrections
            ] == entries

    assert opened[1].read_bytes() == before


def test_markup_formulas_and_reversing_characters_stay_text(tmp_path: Path) -> None:
    hostile = "<img src=x onerror=alert(1)> \u202e00.001\u202c $\\href{x}{y}$ \x00"
    folder = tmp_path / "app"
    with running(opened=_opened(tmp_path), folder=folder) as app:
        opened_document(app)
        entry = change("p1-1", "Rent for Mrach", hostile)
        assert put(app, corrected(app, entry))[0] == 200
        answer = app.call("/api/documents/opened/corrections")

    assert answer.headers["content-type"] == ["application/json"]
    assert answer.headers["x-content-type-options"] == ["nosniff"]
    assert json.loads(answer.body)["corrections"][0]["now"] == hostile
    (file,) = folder.rglob("corrections.json")
    assert json.loads(file.read_bytes())["corrections"][0]["now"] == hostile


def test_text_with_math_is_corrected_in_its_source_form(tmp_path: Path) -> None:
    source = r"At \(r = p/12\) each month."
    with running(
        opened=files(tmp_path, plain_pages(1), [element(1, text=source)])
    ) as app:
        opened_document(app)
        # What the runs alone would give is not what was read.
        status, _ = put(
            app, corrected(app, change("p1-1", "At $r = p/12$ each month.", "x"))
        )
        assert status == 422
        entry = change("p1-1", source, r"At \(r = p/4\) each quarter.")
        assert put(app, corrected(app, entry))[0] == 200


# Of the statement: p1-1 is a figure, p1-6 a table of 18 rows and 5 columns with
# one row of headings, p3-5 a part that failed.
_NOT_THERE = {
    "no such element": (
        change("p9-9", "a", "b"),
        "There is no such part in this document.",
    ),
    "no such block": (
        {
            **change("p1-2", "Quillhaven Bank", "b"),
            "place": {"element": "p1-2", "block": 2},
        },
        "There is nothing there that was read.",
    ),
    "a picture": (change("p1-1", "", "b"), "There is nothing there that was read."),
    "a table as a whole": (
        change("p1-6", "", "b"),
        "A table is corrected cell by cell.",
    ),
    "a cell of no table": (
        change("p1-2", "a", "b", row=1, column=1),
        "That part is not shown as a table, and has no cells.",
    ),
    "no such row": (
        change("p1-6", "", "b", row=19, column=1),
        "The table has 18 rows and 5 columns, and that place is not among them.",
    ),
    "no such column": (
        change("p1-6", "", "b", row=2, column=6),
        "The table has 18 rows and 5 columns, and that place is not among them.",
    ),
    "not what was read in the cell": (
        change("p1-6", "1,000.00", "b", row=10, column=3),
        "What was read there is not what you changed.",
    ),
    "not what was read": (
        change("p1-2", "Quillhaven", "b"),
        "What was read there is not what you changed.",
    ),
    "something where nothing was read": (
        change("p3-5", "text", "b"),
        "What was read there is not what you changed.",
    ),
    "a row of no table": (
        added("a1", "p1-2", 2, "a"),
        "A row can be added to a table only.",
    ),
    "a row before the heading": (
        added("a1", "p1-6", 1, "", "", "", "", ""),
        "A row is added among the rows below the headings.",
    ),
    "a row past the end": (
        added("a1", "p1-6", 20, "", "", "", "", ""),
        "A row is added among the rows below the headings.",
    ),
    "a row of too few cells": (
        added("a1", "p1-6", 2, "a", "b"),
        "A row of this table has 5 cells.",
    ),
    "a row of too many cells": (
        added("a1", "p1-6", 2, *"abcdef"),
        "A row of this table has 5 cells.",
    ),
    "an added row oddly named": (
        added("a 1", "p1-6", 2, *"abcde"),
        "The added row is not named as the app names one.",
    ),
    "no such finding": (
        looked_at("p1-f9"),
        "The mark that it answers is not in this document.",
    ),
    "no time": (
        {**looked_at("p3-f2"), "at": "yesterday"},
        "Its time is not written as the app writes it.",
    ),
    "a time that is none": (
        {**looked_at("p3-f2"), "at": "2027-13-45T10:12:00Z"},
        "Its time is not written as the app writes it.",
    ),
    "a text too long": (
        change("p1-2", "Quillhaven Bank", "x" * 200_001),
        "It is longer than 200,000 characters, which is the most one place can hold.",
    ),
}


@pytest.mark.parametrize("case", _NOT_THERE)
def test_a_correction_of_what_is_not_there_is_refused(
    statement: Running, case: str
) -> None:
    entry, why = _NOT_THERE[case]
    before = kept(statement, "statement")

    status, said = _saved_over(statement, entry)

    assert (status, said) == (422, _refused((0, why)))
    assert kept(statement, "statement") == before


@pytest.mark.parametrize(
    "entries",
    [
        [
            change("p1-2", "Quillhaven Bank", "a"),
            change("p1-2", "Quillhaven Bank", "b"),
        ],
        [added("a1", "p1-6", 2, *"abcde"), added("a1", "p1-6", 3, *"abcde")],
        [looked_at("p3-f2"), looked_at("p3-f2")],
    ],
    ids=["a place", "an added row", "a finding"],
)
def test_the_file_has_one_entry_for_each_thing(
    statement: Running, entries: list[dict[str, Any]]
) -> None:
    status, said = _saved_over(statement, *entries)

    assert (status, said) == (
        422,
        _refused((1, "It is about the same thing as another change.")),
    )


@pytest.mark.parametrize(
    "body",
    [
        b"not JSON",
        b"[]",
        b"[" * 100_000,
        {"revision": None},
        {"schema_version": "2.0.0"},
        {"document": "statement"},
        {"extra": 1},
        {"revision": "1"},
    ],
    ids=[
        "no JSON",
        "no object",
        "deep",
        "a null",
        "another version",
        "no hash",
        "a field more",
        "a revision in words",
    ],
)
def test_what_is_not_a_corrections_file_is_refused(
    statement: Running, body: bytes | dict[str, Any]
) -> None:
    if isinstance(body, dict):
        body = json.dumps({**kept(statement, "statement"), **body}).encode()

    status, answer = put(statement, body, "statement")

    assert (status, answer) == (
        422,
        {
            "error": "The app could not read what this page sent, so nothing of it "
            "was saved."
        },
    )


def test_half_a_character_is_refused(statement: Running) -> None:
    whole = corrected(
        statement, change("p1-2", "Quillhaven Bank", "HALF"), document="statement"
    )
    body = json.dumps(whole).replace("HALF", "\\ud800").encode()

    status, _ = put(statement, body, "statement")

    assert status == 422
    assert kept(statement, "statement")["revision"] == whole["revision"]


def test_more_than_the_file_may_hold_is_not_read(statement: Running) -> None:
    status, said = put(statement, b" " * (16 * 1024**2 + 1), "statement")

    assert (status, said) == (
        413,
        {
            "error": "Your changes are larger than the app keeps for one document, "
            "so the last of them are not saved. Take some back with U."
        },
    )


def test_more_corrections_than_are_kept_are_refused(statement: Running) -> None:
    rows = [added(f"a{at}", "p1-6", 2, *"abcde") for at in range(20_001)]

    status, said = _saved_over(statement, *rows)

    assert (status, said) == (
        413,
        {
            "error": "There are more changes than the app keeps for one document "
            "(20,000), so the last of them are not saved. Take some back with U."
        },
    )


@pytest.mark.parametrize("method", ["GET", "PUT"])
def test_corrections_of_what_is_not_there_are_missing(
    statement: Running, method: str
) -> None:
    path = "/api/documents/nothing/corrections"
    assert statement.call(path, method=method, body=b"{}").status == 404


@pytest.mark.parametrize(
    "path",
    [
        "/api/documents/statement/corrections",
        "/api/documents/opened/corrections",
    ],
)
def test_corrections_need_the_key_and_the_app_s_own_page(
    statement: Running, path: str
) -> None:
    for method in ("GET", "PUT"):
        assert statement.call(path, method=method, token=None).status == 401
        other = [("Origin", "http://127.0.0.1:1")]
        assert statement.call(path, method=method, headers=other).status == 403


def test_a_document_that_was_not_opened_has_no_corrections(tmp_path: Path) -> None:
    document, result = _opened(tmp_path)
    result.write_bytes(b"not a result")
    with running(opened=(document, result)) as app:
        opened_document(app)
        assert app.call("/api/documents/opened/corrections").status == 404


def test_a_finding_that_was_looked_at_is_the_opened_document_s_own(
    tmp_path: Path,
) -> None:
    opened = _opened(tmp_path)
    folder = tmp_path / "app"
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        (finding,) = opened_page(app).findings
        assert put(app, corrected(app, looked_at(finding.id)))[0] == 200
    with running(opened=opened, folder=folder) as app:
        opened_document(app)
        assert [one.id for one in opened_page(app).findings] == [finding.id]
        # Kept, it stays as it is, whatever is added beside it.
        entries = [looked_at(finding.id), change("p1-1", "Rent for Mrach", "Rent")]
        assert put(app, corrected(app, *entries))[0] == 200


def test_an_entry_that_is_kept_does_not_lock_the_file(tmp_path: Path) -> None:
    """An entry that no longer fits, as one kept by another version of the app may
    not, stays while other corrections are saved."""
    folder = tmp_path / "app"
    with running(opened=_opened(tmp_path), folder=folder) as app:
        opened_document(app)
        assert put(app, corrected(app))[0] == 200
        (file,) = folder.rglob("corrections.json")
        stale = change("p9-9", "a", "b")
        content = {**json.loads(file.read_bytes()), "corrections": [stale]}
        file.write_text(json.dumps(content))
        new = change("p1-1", "Rent for Mrach", "Rent")

        assert put(app, corrected(app, stale, new))[0] == 200
        # Changed, it is judged like any other.
        other = change("p9-9", "a", "c")
        assert put(app, corrected(app, other, new))[0] == 422


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not JSON",
        b'{"schema_version": "9.0.0"}',
        b" " * (16 * 1024**2 + 1),
    ],
    ids=["empty", "no JSON", "another version", "too large"],
)
def test_a_kept_file_that_cannot_be_read_is_left_as_it_is(
    tmp_path: Path, content: bytes
) -> None:
    folder = tmp_path / "app"
    with running(opened=_opened(tmp_path), folder=folder) as app:
        opened_document(app)
        loaded = kept(app)
        assert put(app, loaded)[0] == 200
        (file,) = folder.rglob("corrections.json")
        file.write_bytes(content)

        read = app.call("/api/documents/opened/corrections")
        status, said = put(app, {**loaded, "revision": 2})

    assert read.status == status == 500
    assert json.loads(read.body) == said
    assert str(file) in said["error"]
    assert said["error"].endswith("nothing is saved over it.")
    assert file.read_bytes() == content


def test_what_is_kept_can_be_read_by_its_user_alone(tmp_path: Path) -> None:
    folder = tmp_path / "data" / "app"
    before = os.umask(0o000)
    try:
        with running(opened=_opened(tmp_path), folder=folder) as app:
            opened_document(app)
            assert put(app, corrected(app))[0] == 200
    finally:
        os.umask(before)

    made = [folder, *folder.rglob("*")]
    # The folder, the document's, the result's and three files: the corrections,
    # where each is, and the lock.
    assert len(made) == 6
    for path in made:
        expected = 0o700 if path.is_dir() else 0o600
        assert stat.S_IMODE(path.stat().st_mode) == expected, path


@pytest.mark.parametrize(
    ("number", "said"),
    [
        (errno.ENOSPC, "there is no room left on the disk that holds"),
        (errno.EDQUOT, "there is no room left on the disk that holds"),
        (errno.EACCES, "cannot be written."),
        (errno.EIO, "cannot be written: Input/output error."),
    ],
    ids=["full", "over the quota", "not allowed", "another fault"],
)
@pytest.mark.parametrize("at", ["Path.replace", "os.fsync"])
def test_a_save_that_fails_is_said_and_loses_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    number: int,
    said: str,
    at: str,
) -> None:
    folder = tmp_path / "app"
    first = change("p1-1", "Rent for Mrach", "Rent for March")

    def fails(*args: object) -> None:
        raise OSError(number, os.strerror(number))

    with running(opened=_opened(tmp_path), folder=folder) as app:
        opened_document(app)
        assert put(app, corrected(app, first))[0] == 200
        (file,) = folder.rglob("corrections.json")
        before = file.read_bytes()
        with monkeypatch.context() as broken:
            broken.setattr("avikala_app.keep.fcntl", None)
            broken.setattr(f"avikala_app.keep.{at}", fails)
            status, answer = put(app, corrected(app))

        assert status == 507
        assert answer["error"].startswith("The change was not saved: ")
        assert said in answer["error"]
        assert str(folder) in answer["error"]
        assert file.read_bytes() == before
        assert sorted(path.name for path in file.parent.iterdir()) == [
            ".lock",
            "corrections.json",
            "places.json",
        ]
        # Once it is put right, the same change goes in.
        assert put(app, corrected(app))[0] == 200


@pytest.mark.parametrize("closed", ["folder", "a file in the way"])
def test_a_folder_that_cannot_be_written_is_said(tmp_path: Path, closed: str) -> None:
    folder = tmp_path / "app"
    if closed == "folder":
        folder.mkdir(mode=0o500)
    else:
        folder.write_text("not a folder")
    try:
        with running(opened=_opened(tmp_path), folder=folder) as app:
            opened_document(app)
            read = app.call("/api/documents/opened/corrections")
            status, answer = put(
                app,
                {
                    "schema_version": "1.0.0",
                    "document": _sha256(tmp_path / "statement.pdf"),
                    "result": _sha256(tmp_path / "result.json"),
                    "revision": 1,
                    "corrections": [],
                },
            )
    finally:
        if closed == "folder":
            folder.chmod(0o700)

    if closed == "folder":
        assert read.status == 200  # Nothing is kept yet, which can be said.
        assert status == 507
        assert (
            answer["error"] == f"The change was not saved: {folder} cannot be written."
        )
    else:
        assert read.status == 500
        assert status in (500, 507)
        assert str(folder) in answer["error"]


def _until_opened(port: int, token: str) -> None:
    until = time.monotonic() + 30
    while get(port, "/api/documents/opened", token).json()["state"] == "opening":
        assert time.monotonic() < until, "still opening"
        time.sleep(0.05)


def test_ending_the_app_right_after_an_answer_loses_nothing(tmp_path: Path) -> None:
    document, result = _opened(tmp_path)
    folder = tmp_path / "app"
    arguments = [str(document), "--result", str(result), "--no-open"]
    environment = {"AVIKALA_APP_DIR": str(folder)}
    path = "/api/documents/opened/corrections"
    entry = change("p1-1", "Rent for Mrach", "Rent for March")

    with started(tmp_path, *arguments, environment=environment) as app:
        token = token_in(private_file(app.said))
        _until_opened(app.port, token)
        loaded = get(app.port, path, token).json()
        answer = httpx.put(
            f"http://127.0.0.1:{app.port}{path}",
            headers={"Authorization": f"Bearer {token}"},
            json={**loaded, "corrections": [entry]},
            trust_env=False,
        )
        app.process.kill()  # No chance to finish anything.
        app.process.wait()
    assert answer.json() == {"revision": 2}

    with started(tmp_path, *arguments, environment=environment) as app:
        token = token_in(private_file(app.said))
        _until_opened(app.port, token)
        assert get(app.port, path, token).json()["corrections"] == [entry]


@pytest.mark.parametrize(
    ("environment", "folder"),
    [
        ({}, Path.home() / ".local/share/avikala/app"),
        ({"AVIKALA_APP_DIR": ""}, Path.home() / ".local/share/avikala/app"),
        ({"AVIKALA_APP_DIR": "/elsewhere/kept"}, Path("/elsewhere/kept").resolve()),
    ],
    ids=["not set", "empty", "set"],
)
def test_where_the_app_keeps(environment: dict[str, str], folder: Path) -> None:
    assert folder_of(environment) == folder


def test_only_hashes_name_a_folder(tmp_path: Path) -> None:
    keep = Keep(tmp_path)
    with pytest.raises(ValueError, match="hashes"):
        keep.path("../..", f"sha256:{'0' * 64}", "corrections.json")


def test_a_save_cut_off_half_way_keeps_nothing_and_says_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with running(opened=_opened(tmp_path)) as app:
        opened_document(app)
        # The server's logger passes nothing up, so it is listened to itself.
        said = logging.getLogger("uvicorn.error")
        said.addHandler(caplog.handler)
        with socket.create_connection(("127.0.0.1", app.port)) as connection:
            connection.sendall(
                f"PUT /api/documents/opened/corrections HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{app.port}\r\n"
                f"Authorization: Bearer {TOKEN}\r\n"
                'Content-Length: 1000\r\n\r\n{"schema'.encode()
            )
            time.sleep(0.2)
        time.sleep(0.2)

        assert kept(app)["revision"] == 1
        said.removeHandler(caplog.handler)

    assert [record.getMessage() for record in caplog.records] == []


# A table with spans, and a line of text after it.
_HTML = (
    "<table><thead><tr><th rowspan='2'>Area</th><th colspan='2'>Sold</th></tr>"
    "<tr><th>Count</th><th>Amount</th></tr></thead>"
    "<tr><td rowspan='2'>North</td><td>2</td><td>12.00</td></tr>"
    "<tr><td>3</td><td>24.50</td></tr></table>\n"
    "Without tax."
)
_WHOLE = (
    "# Rates at \\(r\\)\n\nPaid at $ r $ a month.\n\n"
    "| Item | Amount |\n|---|---|\n| Pens | 12 |"
)


def _saved_and_applied(
    tmp_path: Path, elements: list[dict[str, Any]], *entries: dict[str, Any]
) -> Corrected:
    """Save these corrections of an opened result, and give the document with
    what the app then keeps."""
    opened = files(tmp_path, plain_pages(1), elements)
    with running(opened=opened, folder=tmp_path / "app") as app:
        opened_document(app)
        status, said = put(app, corrected(app, *entries))
        assert status == 200, said
        saved = CorrectionsFile.model_validate_json(json.dumps(kept(app)), strict=True)
        page = opened_page(app)
    read = AsRead(saved.document, saved.result, [page])
    made = apply(read, saved.corrections)
    assert made.not_applied == []
    return made


def _texts(block: Block) -> dict[tuple[int, int], str]:
    assert isinstance(block, TableBlock)
    return {(cell.row, cell.column): cell.text for cell in block.table.cells}


def test_a_cell_and_an_added_row_of_an_opened_table_are_saved_and_applied(
    tmp_path: Path,
) -> None:
    table = element(1, type="table", text=_HTML, text_format="html")

    made = _saved_and_applied(
        tmp_path,
        [table],
        change("p1-1", "24.50", "34.50", row=4, column=3),
        added("a1", "p1-1", 4, "", "1", "5.00"),
        change("p1-1", "3", "4", row=4, column=2),
    )

    grid, after = made.pages[0].elements[0].blocks
    assert _texts(grid)[5, 3] == "34.50"
    assert _texts(grid)[4, 3] == "5.00"
    assert made.rows == {("p1-1", 1): [1, 2, 3, "a1", 4]}
    assert isinstance(after, TextBlock)
    assert after.written() == "Without tax."


def test_the_parts_of_a_page_read_whole_are_corrected_each_on_its_own(
    tmp_path: Path,
) -> None:
    whole = element(
        1, type="other", bounding_box=[0, 0, 1, 1], text=_WHOLE, text_format="markdown"
    )

    made = _saved_and_applied(
        tmp_path,
        [whole],
        # Each in its source form: a heading's without its marks.
        {
            **change("p1-1", "Rates at \\(r\\)", "Rates at \\(s\\)"),
            "place": {"element": "p1-1", "block": 1},
        },
        {
            **change("p1-1", "Paid at $ r $ a month.", "Paid at $ s $ a year."),
            "place": {"element": "p1-1", "block": 2},
        },
        {
            **change("p1-1", "12", "13", row=2, column=2),
            "place": {"element": "p1-1", "block": 3, "row": 2, "column": 2},
        },
        {
            **added("a1", "p1-1", 3, "Ink", "10"),
            "row_added": {"id": "a1", "element": "p1-1", "block": 3, "before": 3},
        },
    )

    heading, text, table = made.pages[0].elements[0].blocks
    assert isinstance(heading, TextBlock)
    assert isinstance(text, TextBlock)
    assert (heading.written(), heading.heading) == ("Rates at \\(s\\)", 1)
    assert text.written() == "Paid at $ s $ a year."
    assert _texts(table) == {
        (1, 1): "Item",
        (1, 2): "Amount",
        (2, 1): "Pens",
        (2, 2): "13",
        (3, 1): "Ink",
        (3, 2): "10",
    }


def test_a_page_read_whole_that_is_one_heading_is_corrected_without_its_mark(
    tmp_path: Path,
) -> None:
    whole = element(
        1,
        type="other",
        bounding_box=[0, 0, 1, 1],
        text="# At \\(r\\)",
        text_format="markdown",
    )

    made = _saved_and_applied(
        tmp_path, [whole], change("p1-1", "At \\(r\\)", "At \\(s\\)")
    )

    (heading,) = made.pages[0].elements[0].blocks
    assert isinstance(heading, TextBlock)
    assert (heading.written(), heading.heading) == ("At \\(s\\)", 1)


def test_a_table_shown_as_it_was_read_is_corrected_as_its_text(tmp_path: Path) -> None:
    text = "<table><tr><td><a href='x'>Pens</a></td><td>12</td></tr></table>"
    table = element(1, type="table", text=text, text_format="html")

    made = _saved_and_applied(
        tmp_path, [table], change("p1-1", text, text.replace("12", "13"))
    )

    (block,) = made.pages[0].elements[0].blocks
    assert isinstance(block, SourceBlock)
    assert block.text == text.replace("12", "13")


def test_a_cell_past_what_the_browser_draws_is_corrected(tmp_path: Path) -> None:
    rows = "".join(f"<tr><td>{at}</td><td>1</td></tr>" for at in range(2_000 - 1))
    table = element(
        1,
        type="table",
        text=f"<table><tr><th>A</th><th>B</th></tr>{rows}</table>",
        text_format="html",
    )

    made = _saved_and_applied(
        tmp_path,
        [table],
        change("p1-1", "1", "7", row=2_000, column=2),
        added("a1", "p1-1", 2_001, "last", "8"),
    )

    (block,) = made.pages[0].elements[0].blocks
    assert _texts(block)[2_000, 2] == "7"
    assert _texts(block)[2_001, 1] == "last"


def test_a_displayed_formula_in_brackets_is_corrected_with_them(tmp_path: Path) -> None:
    """Shown as a text of one run of math, which keeps its source."""
    whole = element(
        1,
        type="other",
        bounding_box=[0, 0, 1, 1],
        text="Then:\n\n\\[ a + b \\]",
        text_format="markdown",
    )
    entry = {
        **change("p1-1", "\\[ a + b \\]", "\\[ a - b \\]"),
        "place": {"element": "p1-1", "block": 2},
    }

    made = _saved_and_applied(tmp_path, [whole], entry)

    _, formula = made.pages[0].elements[0].blocks
    assert isinstance(formula, TextBlock)
    assert formula.written() == "\\[ a - b \\]"


def test_a_save_whose_folder_cannot_be_flushed_is_in_place_and_said_to_be(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new file has replaced the old one by then, so "not saved" would be
    untrue, and the change sent again would be refused as another window's."""
    folder = tmp_path / "app"
    said: list[str] = []
    first = change("p1-1", "Rent for Mrach", "Rent for March")

    def fails(path: Path) -> None:
        raise OSError(errno.EIO, os.strerror(errno.EIO))

    with running(opened=_opened(tmp_path), folder=folder, say=said.append) as app:
        opened_document(app)
        assert put(app, corrected(app, first))[0] == 200
        with monkeypatch.context() as broken:
            # The folders are there by now: only the flush after the file is
            # put in place is left.
            broken.setattr("avikala_app.keep._flush_folder", fails)
            status, answer = put(app, corrected(app))

        assert (status, answer) == (200, {"revision": 3})
        assert kept(app)["corrections"] == []
        (line,) = said
        assert line.startswith("avikala app: the change is saved, but ")
        assert "may not survive a power cut" in line
        assert str(folder) in line
        assert put(app, corrected(app, first)) == (200, {"revision": 4})


@pytest.mark.parametrize(("system", "by"), [("darwin", "drive"), ("linux", "fsync")])
def test_the_folder_is_flushed_to_the_disk_itself_after_the_file_is_put_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, system: str, by: str
) -> None:
    """On macOS ``fsync`` stops at the drive's own cache, for a folder as for a
    file, so the rename could be lost with the power."""
    keep = Keep(tmp_path / "app")
    flushed: list[tuple[str, str]] = []

    def note(file: int, how: str) -> None:
        folder = stat.S_ISDIR(os.fstat(file).st_mode)
        flushed.append(("folder" if folder else "file", how))

    class Disk:
        LOCK_EX = 2
        F_FULLFSYNC = 51

        def fcntl(self, file: int, operation: int) -> None:
            assert operation == self.F_FULLFSYNC
            note(file, "drive")

        def flock(self, file: int, operation: int) -> None:
            pass

    monkeypatch.setattr("avikala_app.keep.fcntl", Disk())
    monkeypatch.setattr("avikala_app.keep.sys", SimpleNamespace(platform=system))

    def fsync(file: int) -> None:
        note(file, "fsync")

    monkeypatch.setattr(os, "fsync", fsync)
    document, result = f"sha256:{'1' * 64}", f"sha256:{'2' * 64}"
    keep.write(document, result, "corrections.json", b"first")
    flushed.clear()

    assert keep.write(document, result, "corrections.json", b"second") is None

    assert flushed == [("file", by), ("folder", by)]


@pytest.mark.parametrize("text_format", ["markdown", "html"])
def test_a_table_s_caption_is_corrected_as_a_whole(
    tmp_path: Path, text_format: str
) -> None:
    """Text ahead of a table is drawn as its caption, and can hold figures. Its
    place is the table's block, with no row or column."""
    said = "All amounts in thousands."
    texts = {
        "markdown": f"{said}\n\n| Item | Amount |\n|---|---|\n| Pens | 1 |",
        "html": f"<table><caption>{said}</caption><tr><td>Pens</td><td>1</td></tr>"
        "</table>",
    }
    table = element(1, type="table", text=texts[text_format], text_format=text_format)
    now = "All amounts in millions."

    made = _saved_and_applied(
        tmp_path,
        [table],
        change("p1-1", said, now),
        change("p1-1", "1", "7", row=2 if text_format == "markdown" else 1, column=2),
    )

    (block,) = made.pages[0].elements[0].blocks
    assert isinstance(block, TableBlock)
    assert block.table.caption == now
    assert "7" in _texts(block).values()


def _listed(app: Running, document: str) -> Any:
    found = json.loads(app.call("/api/documents").body)["documents"]
    return next(one for one in found if one["id"] == document)


def test_the_list_of_documents_says_what_a_person_changed_and_answered(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "app"
    with running(folder=folder) as app:
        assert "corrected" not in _listed(app, "statement")
        row = added("a1", "p2-2", 7, *_LOST)
        first = json.loads(app.call("/api/documents/statement/pages/1").body)
        left = {
            "finding": first["findings"][0]["id"],
            "looked_at": True,
            "at": "2027-01-05T10:12:00Z",
        }
        assert _saved_over(app, row, left)[0] == 200

        assert _listed(app, "statement")["corrected"] == {"changed": 1, "left": 1}
        assert "corrected" not in _listed(app, "invoice")

        # A file that cannot be read says that the list cannot tell.
        (file,) = folder.rglob("corrections.json")
        file.write_bytes(b"{")
        listed = _listed(app, "statement")

    assert listed["checks"][-1] == {
        "id": "corrections",
        "name": "What you changed",
        "state": "could_not_run",
        "why": "The file of your changes cannot be read.",
    }


def _delete(folder: Path, document: str) -> None:
    """Remove what is kept of a document, as a deletion does."""
    Keep(folder).remove(document)


def test_a_save_under_way_while_its_document_is_deleted_makes_nothing_anew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "app"
    with running(opened=_opened(tmp_path), folder=folder) as app:
        opened_document(app)
        # The first save, which would be taken for one into a folder of its own.
        sent = corrected(app, change("p1-1", "Rent for Mrach", "Rent for March"))
        document = sent["document"]
        # A document that the app keeps has its folder before anything is changed.
        (folder / document.removeprefix("sha256:")).mkdir(parents=True)
        stands = Corrections.stands

        def deleted_meanwhile(self: Corrections, read: AsRead) -> int | None:
            stood = stands(self, read)
            _delete(folder, document)  # As soon as the save is under way.
            return stood

        monkeypatch.setattr(Corrections, "stands", deleted_meanwhile)
        status, answer = put(app, sent)

        assert status == 410
        assert "was deleted" in answer["error"]
        assert not (folder / document.removeprefix("sha256:")).exists()
        assert list(folder.iterdir()) == []


def test_a_deletion_waits_for_the_save_that_is_writing(tmp_path: Path) -> None:
    keep = Keep(tmp_path / "app")
    document = f"sha256:{'1' * 64}"
    folder = keep.folder / ("1" * 64)
    folder.mkdir(parents=True)

    with keep.changing():
        # Another writer's hold, as another app's process has its own.
        other = threading.Thread(target=Keep(keep.folder).remove, args=[document])
        other.start()
        other.join(0.2)
        assert other.is_alive(), "it did not wait"
        assert folder.is_dir()
    other.join(5)
    assert not other.is_alive()
    assert not folder.exists()


def test_a_mark_answered_after_part_of_it_was_changed_is_not_counted_as_left(
    tmp_path: Path,
) -> None:
    cells = [{"row": row, "column": 1, "text": f"{row}.00"} for row in range(2, 6)]
    table = {"rows": 5, "columns": 1, "header_rows": 1, "cells": cells}
    element = {
        "id": "p1-0",
        "type": "table",
        "label": "table",
        "box": [0.1, 0.1, 0.9, 0.9],
        "status": "succeeded",
        "blocks": [{"kind": "table", "table": table}],
    }
    marks = [
        finding("both", "doubtful", element="p1-0", block=1, rows=[2, 3]),
        finding("other", "doubtful", element="p1-0", block=1, rows=[5]),
    ]
    samples = recording(tmp_path / "samples", [([element], marks)])
    with running(samples=samples, folder=tmp_path / "app") as app:
        entries = [
            change("p1-0", "2.00", "2.50", row=2, column=1),
            looked_at("both"),
            looked_at("other"),
        ]
        assert (
            put(app, corrected(app, *entries, document="written"), "written")[0] == 200
        )
        (listed,) = json.loads(app.call("/api/documents").body)["documents"]

    # One was said to be right as it was read, and of the other a part was changed.
    assert listed["corrected"] == {"changed": 1, "left": 1}
