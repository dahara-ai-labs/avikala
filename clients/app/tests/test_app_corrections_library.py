"""Corrections of a document that the app read itself: what reading it again, its
deletion and the list of documents make of them (14.5 with 14.8). The engine is
the tests' stand-in and the layout model is the real one."""

import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from document_support import text_pages
from engine_support import standin_engine
from findings_support import corrected, looked_at, put
from library_support import document, listed, page, post, read, taken, until
from slm_ocr_app.engine import EngineAddress
from webapp_support import Running, running

pytestmark = pytest.mark.usefixtures("layout_weights")

_IN_TURN = {"--concurrency": "1"}


def _some_part_is_read(app: Running, id_: str) -> None:
    """Wait for one part of either page: which is asked for first is not fixed."""
    until(
        app,
        id_,
        lambda _: any(
            one["status"] == "succeeded"
            for number in (1, 2)
            for one in page(app, id_, number)["elements"]
        ),
    )


def _a_change(app: Running, id_: str) -> dict[str, Any]:
    """A correction of the first part that has a text."""
    for element in (
        one for number in (1, 2) for one in page(app, id_, number)["elements"]
    ):
        for number, block in enumerate(element["blocks"], 1):
            if block["kind"] == "text":
                was = "".join(
                    run.get("text", run.get("latex", "")) for run in block["runs"]
                )
                return {
                    "place": {"element": element["id"], "block": number},
                    "read": was,
                    "now": f"{was} put right",
                    "at": "2027-01-05T10:12:00Z",
                }
    raise AssertionError("no part with a text")


def _kept_of(app: Running, id_: str) -> tuple[int, Any]:
    answer = app.call(f"/api/documents/{id_}/corrections")
    return answer.status, json.loads(answer.body)


def test_a_document_read_again_starts_without_the_old_corrections(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url, named=True), folder=folder, flags=_IN_TURN
        ) as app,
    ):
        id_ = taken(app, text_pages(2))
        read(app, id_)
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert put(app, sent, id_)[0] == 200
        (of_the_first,) = listed(app)

    with (
        # Every part that is let through succeeds.
        standin_engine("--gate", "--nothing-cut-off") as engine,
        running(
            EngineAddress(engine.url, named=True), folder=folder, flags=_IN_TURN
        ) as app,
    ):
        assert post(app, f"/api/documents/{id_}/read").status == 202
        until(app, id_, lambda one: one["state"] == "reading")
        asked = app.call(f"/api/documents/{id_}/corrections").status
        refused, said = put(app, sent, id_)
        while_read = listed(app)[0].get("corrected")
        # Stopped with a part of it read, it is another reading than the first.
        # Until it has asked for a part, what is shown is the reading before.
        engine.wait_until(lambda told: told["held"] >= 1)
        engine.release(1)
        _some_part_is_read(app, id_)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        read(app, id_)
        status, after = _kept_of(app, id_)
        of_the_second = listed(app)[0].get("corrected")

    assert of_the_first["corrected"] == {"changed": 1, "left": 0}
    assert (asked, refused, while_read) == (404, 409, None)
    assert "nothing was saved" in said["error"]
    assert (status, after["corrections"], of_the_second) == (200, [], None)
    # The old corrections stay beside the old result.
    assert len(list(folder.glob(f"{id_}/*/corrections.json"))) == 1


def test_a_stopped_reading_is_corrected_as_a_finished_one() -> None:
    with (
        standin_engine("--gate", "--nothing-cut-off") as engine,
        running(EngineAddress(engine.url, named=True), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(2))
        engine.release(1)
        _some_part_is_read(app, id_)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        assert document(app, id_)["state"] == "stopped"
        sent = corrected(app, _a_change(app, id_), document=id_)
        status, _ = put(app, sent, id_)
        (one,) = listed(app)

    assert status == 200
    assert one["corrected"] == {"changed": 1, "left": 0}


def test_a_mark_left_on_a_document_read_here_is_counted(tmp_path: Path) -> None:
    with (
        standin_engine() as engine,
        running(EngineAddress(engine.url, named=True), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(2))
        read(app, id_)
        (finding,) = [
            one
            for number in (1, 2)
            for one in page(app, id_, number)["findings"]
            if one["kind"] == "failed"
        ]
        sent = corrected(app, looked_at(finding["id"]), document=id_)
        status, _ = put(app, sent, id_)
        (one,) = listed(app)
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        gone = put(app, sent, id_)[0]

    assert status == 200
    assert one["corrected"] == {"changed": 0, "left": 1}
    assert gone == 404


def test_a_reading_that_ended_with_nothing_read_has_nothing_to_correct() -> None:
    with (
        standin_engine("--gate") as engine,
        running(EngineAddress(engine.url, named=True), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(1))
        engine.wait_until(lambda told: told["held"] >= 1)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        read(app, id_)
        answer = app.call(f"/api/documents/{id_}/corrections")

    assert (answer.status, answer.body) == (204, b"")
