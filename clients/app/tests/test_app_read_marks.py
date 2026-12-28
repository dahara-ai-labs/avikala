"""The checks of a document read here (C316): nothing is said to be checked while
it is read, they run on what was read when the reading ends, and of one not read to
its end nothing says that no problem was found. The corrections of one reading stay
beside its result."""

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

import checks_standin
from document_support import text_pages
from engine_support import StandInEngine, standin_engine
from library_support import (
    answered,
    document,
    listed,
    page,
    post,
    read,
    taken,
)
from slm_ocr_app import findings
from slm_ocr_app.engine import EngineAddress
from webapp_support import Running, running

pytestmark = pytest.mark.usefixtures("layout_weights")

# One request at a time, so that regions are read in their order.
_IN_TURN = {"--concurrency": "1"}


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
    assert [one["id"] for one in ended["checks"]] == ["reading", "tables"]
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
    assert [one["id"] for one in stopped["checks"]] == ["reading", "tables"]
    assert {one["state"] for one in stopped["checks"]} == {"could_not_run"}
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
