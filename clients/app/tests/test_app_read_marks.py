"""The checks of a document read here (C316): nothing is said to be checked while
it is read, they run on what was read when the reading ends, and of one not read to
its end nothing says that no problem was found. The corrections of one reading stay
beside its result."""

import hashlib
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

import checks_standin
from avikala.result import Result
from avikala_app import content, findings
from avikala_app.engine import EngineAddress
from avikala_app.keep import NotKeptError
from document_support import STANDIN_READING, a_page, scripted, text_pages
from engine_support import StandInEngine, standin_engine
from findings_support import opened_document
from library_support import (
    answered,
    document,
    listed,
    page,
    post,
    read,
    taken,
    until,
)
from opened_support import element, files
from webapp_support import Running, running

pytestmark = pytest.mark.usefixtures("layout_weights")

# One request at a time, so that regions are read in their order.
_IN_TURN = {"--concurrency": "1"}
# What makes a page from a result, as the library uses it.
_PAGE_OF = "avikala_app.sources.library.page_of"
_WRITE = "avikala_app.keep.Keep.write"
# A reading process that does what a document asks, step by step.
_COMMAND = (sys.executable, STANDIN_READING)


def _engine(engine: StandInEngine) -> EngineAddress:
    return EngineAddress(engine.url, named=True)


def _answers(engine: StandInEngine, app: Running, id_: str, done: int) -> None:
    """Let one request at a time be answered until ``done`` pages are."""
    while True:
        engine.wait_until(lambda asked: asked["held"] == 1)
        states = [one["state"] for one in document(app, id_)["pages"]]
        if states.count("done") == done:
            return
        before = engine.asked()["answered"]
        engine.release(1)
        engine.wait_until(lambda asked, before=before: asked["answered"] > before)


def _corrections(app: Running, id_: str) -> Any:
    return app.call(f"/api/documents/{id_}/corrections")


def _findings(app: Running, id_: str, pages: int) -> list[dict[str, Any]]:
    return [
        finding
        for number in range(1, pages + 1)
        for finding in page(app, id_, number)["findings"]
    ]


def test_nothing_is_said_to_be_checked_while_it_is_read_and_then_it_is_marked(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine("--gate") as engine,
        running(_engine(engine), flags=_IN_TURN, folder=folder) as app,
    ):
        id_ = taken(app, text_pages(2))
        _answers(engine, app, id_, done=1)
        midway = document(app, id_)
        midway_findings = _findings(app, id_, 2)
        midway_listed = listed(app)[0]
        refused = _corrections(app, id_).status
        engine.release()
        ended = read(app, id_)
        since = document(app, id_, since=midway["revision"])
        found = _findings(app, id_, 2)
        [entry] = [one for one in listed(app) if one["id"] == id_]
        corrections = answered(_corrections(app, id_))

    assert midway["state"] == "reading"
    assert midway["checks"] == []
    assert midway_listed["checks"] == []
    assert midway_findings == []
    assert refused == 404
    assert ended["state"] == "finished"
    ids = [one["id"] for one in ended["checks"]]
    # The last two are the pipeline's own, from the result of the reading.
    assert ids == ["reading", "tables", "totals", "lost_column", "unsure_reading"]
    assert ended["checks"][0]["state"] == "done"
    # The stand-in cuts off the first text it is asked for.
    [failed] = [one for one in found if one["kind"] == "failed"]
    assert ended["findings"]["failed"] == 1
    assert entry["findings"] == ended["findings"]
    assert entry["checks"] == ended["checks"]
    # Whoever follows it asks again for the page that is marked.
    assert failed["page"] in since["changed"]
    assert corrections["result"].startswith("sha256:")
    assert corrections["corrections"] == []
    [kept] = folder.glob("*/*/marks.json")
    assert kept.parent.name == corrections["result"].removeprefix("sha256:")


def test_of_a_reading_that_was_stopped_nothing_says_that_no_problem_was_found(
    tmp_path: Path,
) -> None:
    with (
        standin_engine("--gate", "--nothing-cut-off") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(3))
        _answers(engine, app, id_, done=1)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        engine.release()
        stopped = document(app, id_)
        # Pages finish in any order.
        elements = [e for n in (1, 2, 3) for e in page(app, id_, n)["elements"]]
        unread = [e for e in elements if e["status"] == "waiting"]
        found = _findings(app, id_, 3)
        [entry] = listed(app)
        corrections = answered(_corrections(app, id_))

    assert stopped["state"] == "stopped"
    ids = [one["id"] for one in stopped["checks"]]
    assert ids == ["reading", "tables", "totals", "unsure_reading"]
    assert stopped["checks"][-1]["quiet"]
    # What was read was checked, so the check of tables ran in part.
    assert [one["state"] for one in stopped["checks"]] == [
        "could_not_run",
        "incomplete",
        "could_not_run",  # No stated total in what was read.
        "could_not_run",  # How sure the reader was is not known.
    ]
    assert "did not finish" in stopped["checks"][0]["why"]
    assert stopped["checks"][0]["name"] == "Every part found was read"
    # What the reading ended before is neither a failure nor a finding.
    assert any(one["status"] == "succeeded" for one in elements)
    assert unread
    assert stopped["findings"]["failed"] == 0
    assert not {one.get("element") for one in found} & {e["id"] for e in unread}
    assert entry["checks"] == stopped["checks"]
    assert corrections["corrections"] == []


def test_a_document_read_again_starts_without_the_corrections_of_the_old_reading(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine() as engine,
        running(_engine(engine), flags=_IN_TURN, folder=folder) as app,
    ):
        id_ = taken(app, text_pages(1))
        read(app, id_)
        [failed] = _findings(app, id_, 1)
        empty = answered(_corrections(app, id_))
        looked = {
            "finding": failed["id"],
            "looked_at": True,
            "at": "2027-01-05T10:13:10Z",
        }
        sent = {**empty, "corrections": [looked]}
        saved = app.call(
            f"/api/documents/{id_}/corrections",
            method="PUT",
            body=json.dumps(sent).encode(),
        )
        kept = answered(_corrections(app, id_))
        # The stand-in cuts off only the first text it is ever asked for, so
        # this reading has another result.
        post(app, f"/api/documents/{id_}/read")
        again = read(app, id_)
        new = answered(_corrections(app, id_))

    assert saved.status == 200
    assert kept["corrections"] == [looked]
    assert again["state"] == "finished"
    assert again["findings"]["failed"] == 0
    assert new["result"] != kept["result"]
    assert new["corrections"] == []
    old = folder / id_ / kept["result"].removeprefix("sha256:") / "corrections.json"
    assert json.loads(old.read_text())["corrections"] == [looked]


def test_the_checks_are_kept_and_run_again_in_another_version(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine() as engine,
        running(_engine(engine), flags=_IN_TURN, folder=folder) as app,
    ):
        id_ = taken(app, text_pages(1))
        ended = read(app, id_)
    [kept] = folder.glob("*/*/marks.json")
    said = json.loads(kept.read_text())

    # What the app of now kept is taken as it is, and no check runs.
    said["findings"] = []
    kept.write_text(json.dumps(said))
    with running(folder=folder) as app:
        taken_as_it_is = document(app, id_)
    said["version"] = "another"
    kept.write_text(json.dumps(said))
    with running(folder=folder) as app:
        run_again = document(app, id_)

    assert ended["findings"]["failed"] == 1
    assert taken_as_it_is["findings"]["failed"] == 0
    assert run_again["findings"] == ended["findings"]


def test_nothing_of_a_document_deleted_while_it_is_checked_is_written_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    started = tmp_path / "check-started"
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    checks = findings.checks()
    checks.register(checks_standin.takes_a_while, identifier="slow", name="Slow")
    with (
        standin_engine() as engine,
        running(_engine(engine), folder=folder, checks=checks) as app,
    ):
        id_ = taken(app, text_pages(1))

        def follow() -> None:
            # The first answer of the ended reading waits for the checks.
            while not started.exists():
                app.call(f"/api/documents/{id_}")
                time.sleep(0.02)

        asked = threading.Thread(target=follow)
        asked.start()
        stops = time.monotonic() + 120
        while not started.exists():
            assert time.monotonic() < stops
            time.sleep(0.02)
        removed = app.call(f"/api/documents/{id_}", method="DELETE")
        asked.join(60)
        left = [path.name for path in folder.rglob("*") if id_ in str(path)]

    assert removed.status in (200, 204)
    assert left == []


@pytest.mark.parametrize("ended", ["finished", "stopped"])
def test_what_the_checks_found_is_shown_where_it_cannot_be_kept(
    ended: str, tmp_path: Path
) -> None:
    folder = tmp_path / "kept"
    failed_part = [
        {"open": True},
        {"lay": 1, "parts": 2},
        {"read": 1, "part": 1, "failed": True},
        {"read": 1, "part": 2},
        {"done": 1},
    ]
    # A reading that is stopped has no result of its own.
    held = {"gate": str(tmp_path / "never")}
    last = {"finish": True} if ended == "finished" else held
    with (
        standin_engine() as engine,
        running(_engine(engine), command=_COMMAND, folder=folder) as app,
    ):
        id_ = taken(app, scripted([*failed_part, last]))
        if ended == "stopped":
            until(app, id_, lambda found: found["findings"]["failed"] == 1)
            post(app, f"/api/documents/{id_}/stop")
        else:
            read(app, id_)
    # Nothing can be written beside the document, nor beside its result.
    sealed = [folder / id_, *(one for one in (folder / id_).iterdir() if one.is_dir())]
    for one in folder.glob("*/*/marks.json"):
        one.unlink()
    if ended == "stopped":
        # What stands for its result is to be made again, and cannot be kept.
        for one in folder.glob("*/*/result.json"):
            one.unlink()
    for one in sealed:
        one.chmod(0o500)
    try:
        with running(folder=folder, command=_COMMAND) as app:
            found = document(app, id_)
            findings_ = page(app, id_, 1)["findings"]
    finally:
        for one in sealed:
            one.chmod(0o700)

    assert found["findings"]["failed"] == 1
    assert [one["kind"] for one in findings_] == ["failed"]


def test_a_reading_begun_while_the_old_result_is_checked_lends_it_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, gate = tmp_path / "kept", tmp_path / "read-on"
    # Page 2 is laid out, and read once there is the file: both readings of the
    # document make the same result.
    asked = scripted(
        [
            {"open": True},
            *a_page(1),
            {"lay": 2, "parts": 1},
            {"gate": str(gate)},
            {"read": 2, "part": 1, "failed": True},
            {"done": 2},
            {"finish": True},
        ],
        text_pages(2),
    )
    with standin_engine() as engine:
        gate.touch()
        with running(_engine(engine), command=_COMMAND, folder=folder) as app:
            id_ = taken(app, asked)
            read(app, id_)
        for one in folder.glob("*/*/marks.json"):
            one.unlink()
        gate.unlink()

        # The old result is held between its first page and its second, on the way
        # to being checked.
        started, let = threading.Event(), threading.Event()
        real = content.page_of

        def held(*given: Any) -> Any:
            if not started.is_set():
                started.set()
                let.wait(60)
            return real(*given)

        monkeypatch.setattr(_PAGE_OF, held)
        with running(_engine(engine), command=_COMMAND, folder=folder) as app:
            asking = threading.Thread(target=app.call, args=(f"/api/documents/{id_}",))
            asking.start()
            assert started.wait(60)
            # Read again, as far as its pages laid out, then the old checks go on.
            assert post(app, f"/api/documents/{id_}/read").status == 202
            # The old pages are shown until the new reading has its own.
            until(
                app,
                id_,
                lambda found: (
                    [one["state"] for one in found["pages"]] != ["done", "done"]
                    and found["state"] == "reading"
                ),
            )
            time.sleep(0.5)  # Page 2 is laid out next.
            let.set()
            asking.join(60)
            gate.touch()
            ended = read(app, id_)
            findings_ = page(app, id_, 2)["findings"]

    assert ended["findings"]["failed"] == 1
    assert [one["kind"] for one in findings_] == ["failed"]


def test_a_stop_before_anything_is_found_leaves_the_old_result_as_checked(
    tmp_path: Path,
) -> None:
    gate = tmp_path / "read-on"
    asked = scripted(
        [
            {"open": True},
            {"lay": 1, "parts": 1},
            {"read": 1, "part": 1, "failed": True},
            {"done": 1},
            {"finish": True},
        ]
    )
    with standin_engine() as engine, running(_engine(engine), command=_COMMAND) as app:
        id_ = taken(app, asked)
        ended = read(app, id_)
        holds = taken(app, scripted([{"open": True}, {"gate": str(gate)}]))
        post(app, f"/api/documents/{id_}/read")
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        stopped = document(app, id_)
        post(app, f"/api/documents/{holds}/stop")
        gate.touch()

    assert stopped["state"] == "stopped"
    assert stopped["checks"] == ended["checks"]
    assert stopped["findings"] == ended["findings"]


def test_the_list_does_not_wait_for_checks_that_are_at_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    asked = scripted([{"open": True}, *a_page(1), {"finish": True}])
    with (
        standin_engine() as engine,
        running(_engine(engine), command=_COMMAND, folder=folder) as app,
    ):
        id_ = taken(app, asked)
        read(app, id_)
    for one in folder.glob("*/*/marks.json"):
        one.unlink()
    checks = findings.checks()
    checks.register(checks_standin.waits_to_be_let, identifier="slow", name="Slow")
    with running(folder=folder, command=_COMMAND, checks=checks) as app:
        [first] = listed(app)
        (tmp_path / "check-go").touch()
        stops = time.monotonic() + 120
        while (later := listed(app)[0])["checks"] == first["checks"]:
            assert time.monotonic() < stops
            time.sleep(0.05)

    assert [(one["state"], one["why"]) for one in first["checks"]] == [
        ("could_not_run", "Not checked yet.")
    ]
    asked = [one for one in later["checks"] if not one.get("quiet")]
    assert {one["state"] for one in asked} == {"done"}
    # The scripted reader does not say how sure it was.
    assert [one["id"] for one in later["checks"] if one.get("quiet")] == [
        "unsure_reading"
    ]


def test_a_document_deleted_on_its_way_to_be_checked_is_answered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    asked = scripted([{"open": True}, *a_page(1), {"finish": True}])
    with standin_engine() as engine:
        with running(_engine(engine), command=_COMMAND, folder=folder) as app:
            id_ = taken(app, asked)
            read(app, id_)
        for one in folder.glob("*/*/marks.json"):
            one.unlink()
        started, let = threading.Event(), threading.Event()
        real = content.page_of

        def held(*given: Any) -> Any:
            started.set()
            let.wait(60)
            return real(*given)

        monkeypatch.setattr(_PAGE_OF, held)
        answers: list[int] = []
        with running(_engine(engine), command=_COMMAND, folder=folder) as app:
            asking = threading.Thread(
                target=lambda: answers.append(app.call(f"/api/documents/{id_}").status)
            )
            asking.start()
            assert started.wait(60)
            assert app.call(f"/api/documents/{id_}", method="DELETE").status in (
                200,
                204,
            )
            let.set()
            asking.join(60)
            left = [path.name for path in folder.rglob("*") if id_ in str(path)]

    assert answers in ([200], [404])
    assert left == []


def _not_kept(*_: object) -> None:
    raise NotKeptError("The disk is full.")


def test_checks_that_fail_in_any_way_leave_the_list_and_the_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    asked = scripted(
        [
            {"open": True},
            {"lay": 1, "parts": 2},
            {"read": 1, "part": 1, "failed": True},
            {"gate": str(tmp_path / "never")},
        ]
    )
    with (
        standin_engine() as engine,
        running(_engine(engine), command=_COMMAND, folder=folder) as app,
    ):
        id_ = taken(app, asked)
        until(app, id_, lambda found: found["findings"]["failed"] == 1)

        # A full disk: what was read cannot be kept, nor held to be checked.
        def full(*_: object, **__: object) -> Any:
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(_WRITE, _not_kept)
        monkeypatch.setattr("tempfile.NamedTemporaryFile", full)
        post(app, f"/api/documents/{id_}/stop")
        found = document(app, id_)
        [entry] = listed(app)
        shown = app.call(f"/api/documents/{id_}/pages/1").status

    assert shown == 200
    assert found["state"] == entry["state"] == "stopped"
    assert {one["state"] for one in found["checks"]} == {"could_not_run"}
    assert entry["checks"] == found["checks"]


def test_what_is_taken_of_a_reading_that_was_stopped_says_what_it_lacks(
    tmp_path: Path,
) -> None:
    with (
        standin_engine("--gate", "--nothing-cut-off") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(3))
        _answers(engine, app, id_, done=1)
        early = app.call(f"/api/documents/{id_}/downloads/json")
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        engine.release()
        document(app, id_)
        made = app.call(f"/api/documents/{id_}/downloads/json")
        theirs = app.call(f"/api/documents/{id_}/downloads/corrections")

    # Nothing is given of a document that is still being read.
    assert early.status == 409
    assert made.status == 200, made.body
    assert "%28partly%20read%29" in str(made.headers["content-disposition"])
    result = Result.model_validate_json(made.body)
    failed = {one.page for one in result.elements if one.status.value == "failed"}
    assert failed >= {3}
    digest = hashlib.sha256(made.body).hexdigest()
    if theirs.status == 200:
        assert json.loads(theirs.body)["result"] == f"sha256:{digest}"


def test_a_result_that_changed_on_disk_is_not_given(tmp_path: Path) -> None:
    document_, result = files(tmp_path, text_pages(1), [element(1)])
    with running(opened=(document_, result), folder=tmp_path / "kept") as app:
        opened_document(app)
        result.write_bytes(result.read_bytes() + b" ")
        answer = app.call("/api/documents/opened/downloads/json")

    assert answer.status != 200
