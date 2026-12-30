"""Corrections of a document that the app read itself: what reading it again, its
deletion and the list of documents make of them (14.5 with 14.8). The engine is
the tests' stand-in and the layout model is the real one."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from avikala_app.engine import EngineAddress
from document_support import STANDIN_READING, a_page, scripted, text_pages
from engine_support import standin_engine
from findings_support import corrected, looked_at, put
from library_support import (
    answered,
    document,
    listed,
    page,
    post,
    read,
    take,
    taken,
    until,
)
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


def _earlier(app: Running, id_: str) -> Any:
    answer = app.call(f"/api/documents/{id_}/corrections/earlier")
    assert answer.status == 200
    return json.loads(answer.body)


def _close(app: Running, id_: str, shown: Any) -> int:
    named = [
        {"result": one["result"], "revision": one["revision"]}
        for one in shown["readings"]
    ]
    return app.call(
        f"/api/documents/{id_}/corrections/earlier/close",
        method="POST",
        headers=[("Origin", app.origin), ("Content-Type", "application/json")],
        body=json.dumps({"readings": named}).encode(),
    ).status


def _kept_of(app: Running, id_: str) -> tuple[int, Any]:
    answer = app.call(f"/api/documents/{id_}/corrections")
    return answer.status, json.loads(answer.body)


def test_a_reading_that_reads_the_same_keeps_the_corrections(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine("--nothing-cut-off") as engine,
        running(
            EngineAddress(engine.url, named=True), folder=folder, flags=_IN_TURN
        ) as app,
    ):
        id_ = taken(app, text_pages(2))
        read(app, id_)
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert put(app, sent, id_)[0] == 200

        assert post(app, f"/api/documents/{id_}/read").status == 202
        until(app, id_, lambda one: one["state"] == "finished")
        (again,) = listed(app)

        assert again["corrected"] == {"changed": 1, "left": 0}
        assert _kept_of(app, id_)[1]["corrections"] == sent["corrections"]
        assert _earlier(app, id_) == {"readings": [], "unread": []}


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
        (second,) = listed(app)
        of_the_second = second.get("corrected")
        left_behind = _earlier(app, id_)

    assert of_the_first["corrected"] == {"changed": 1, "left": 0}
    assert (asked, refused, while_read) == (404, 409, None)
    assert "nothing was saved" in said["error"]
    assert (status, after["corrections"], of_the_second) == (200, [], None)
    # The old corrections stay beside the old result, and are listed.
    assert len(list(folder.glob(f"{id_}/*/corrections.json"))) == 1
    assert second["earlier"] is True
    (reading,) = left_behind["readings"]
    assert [one["change"] for one in reading["items"]] == sent["corrections"]
    assert [one["page"] for one in reading["items"]] == [1]
    assert left_behind["unread"] == []

    # Also after the app is started again, until the list is closed.
    with (
        standin_engine() as engine,
        running(EngineAddress(engine.url, named=True), folder=folder) as app,
    ):
        again = _earlier(app, id_)
        closed = _close(app, id_, again)
        then = _earlier(app, id_)
        (after_closing,) = listed(app)

    assert again == left_behind
    assert closed == 200
    assert then["readings"] == []
    assert "earlier" not in after_closing
    # Closing the list deletes nothing.
    assert len(list(folder.glob(f"{id_}/*/corrections.json"))) == 1


def test_the_same_result_again_shows_its_corrections_and_no_list(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine("--nothing-cut-off") as engine,
        running(
            EngineAddress(engine.url, named=True), folder=folder, flags=_IN_TURN
        ) as app,
    ):
        id_ = taken(app, text_pages(2))
        read(app, id_)
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert put(app, sent, id_)[0] == 200
        assert post(app, f"/api/documents/{id_}/read").status == 202
        until(app, id_, lambda one: one["state"] == "finished")
        read(app, id_)
        _, after = _kept_of(app, id_)
        (one,) = listed(app)
        left_behind = _earlier(app, id_)

    assert after["corrections"] == sent["corrections"]
    assert one["corrected"] == {"changed": 1, "left": 0}
    assert "earlier" not in one
    assert left_behind == {"readings": [], "unread": []}


def test_a_new_reading_stopped_before_it_found_anything_leaves_the_corrections(
    tmp_path: Path,
) -> None:
    folder, gate = tmp_path / "kept", tmp_path / "go"
    content = scripted(
        [
            {"open": True},
            {"gate": str(gate)},
            {"lay": 1, "parts": 1},
            {"read": 1, "part": 1},
            {"done": 1},
            {"finish": True},
        ]
    )
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=folder,
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        gate.touch()
        id_ = taken(app, content)
        read(app, id_)
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert put(app, sent, id_)[0] == 200
        gate.unlink()
        assert post(app, f"/api/documents/{id_}/read").status == 202
        until(app, id_, lambda one: one["state"] == "reading")
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        read(app, id_)
        _, after = _kept_of(app, id_)
        (one,) = listed(app)
        left_behind = _earlier(app, id_)

    assert one["state"] == "stopped"
    assert after["corrections"] == sent["corrections"]
    assert "earlier" not in one
    assert left_behind == {"readings": [], "unread": []}


def test_a_new_reading_that_ended_with_nothing_read_lists_the_earlier_changes(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine() as engine,
        running(EngineAddress(engine.url, named=True), folder=folder) as app,
    ):
        id_ = taken(app, text_pages(1))
        read(app, id_)
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert put(app, sent, id_)[0] == 200

    with (
        standin_engine("--gate") as engine,
        running(EngineAddress(engine.url, named=True), folder=folder) as app,
    ):
        assert post(app, f"/api/documents/{id_}/read").status == 202
        # Its parts are found, and none of them is read.
        engine.wait_until(lambda told: told["held"] >= 1)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        read(app, id_)
        status = app.call(f"/api/documents/{id_}/corrections").status
        saved = put(app, sent, id_)[0]
        (one,) = listed(app)
        left_behind = _earlier(app, id_)
        closed = _close(app, id_, left_behind)
        (then,) = listed(app)

    assert (status, saved) == (204, 409)
    assert one["earlier"] is True
    (reading,) = left_behind["readings"]
    assert [change["change"] for change in reading["items"]] == sent["corrections"]
    assert closed == 200
    assert "earlier" not in then


def test_a_list_that_was_closed_is_shown_again_after_the_reading_was_seen_again(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine() as engine,
        running(EngineAddress(engine.url, named=True), folder=folder) as app,
    ):
        id_ = taken(app, text_pages(1))
        read(app, id_)
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert put(app, sent, id_)[0] == 200
        (result,) = [one.parent for one in folder.glob(f"{id_}/*/corrections.json")]
        (result / "closed.json").write_text('{"revision": 2}')
        # Shown by themselves again, they are not ones that were closed.
        assert _kept_of(app, id_)[1]["corrections"] == sent["corrections"]
        assert not (result / "closed.json").exists()


def test_a_deleted_document_is_said_to_be_deleted_and_no_other(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine() as engine,
        running(EngineAddress(engine.url, named=True), folder=folder) as app,
    ):
        content = text_pages(1)
        id_ = taken(app, content)
        read(app, id_)
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        kept = _kept_of(app, id_)
        saved = put(app, sent, id_)
        told = json.loads(app.call("/api/documents").body)
        never = _kept_of(app, "0" * 64)[0]
        # Taken in again, it is there.
        assert taken(app, content) == id_
        read(app, id_)
        back = json.loads(app.call("/api/documents").body)

    assert (kept[0], saved[0], never) == (410, 410, 404)
    assert "deleted" in saved[1]["error"]
    assert told["deleted"] == [id_]
    assert "deleted" not in back


def test_a_stopped_reading_whose_checks_cannot_be_had_is_not_said_to_be_empty(
    tmp_path: Path,
) -> None:
    folder, content = tmp_path / "kept", text_pages(2)
    with (
        standin_engine("--gate", "--nothing-cut-off") as engine,
        running(
            EngineAddress(engine.url, named=True), folder=folder, flags=_IN_TURN
        ) as app,
    ):
        id_ = taken(app, content)
        engine.release(1)
        _some_part_is_read(app, id_)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert put(app, sent, id_)[0] == 200

    # What the checks kept cannot be read.
    (marks,) = folder.glob(f"{id_}/*/marks.json")
    marks.unlink()
    marks.mkdir()
    with (
        standin_engine() as engine,
        running(EngineAddress(engine.url, named=True), folder=folder) as app,
    ):
        status, said = _kept_of(app, id_)
        saved = put(app, sent, id_)[0]
        # Nor is it read again unasked, as what it would start without is unknown.
        given = take(app, content)
        state = document(app, id_)["state"]

    assert (status, saved) == (503, 503)
    assert "cannot be had" in said["error"]
    unknown = {"changed": 0, "left": 0, "unknown": True}
    assert (answered(given), state) == ({"id": id_, "held": unknown}, "stopped")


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
    assert gone == 410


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


def test_a_stopped_document_with_changes_is_not_read_again_by_giving_it_again(
    tmp_path: Path,
) -> None:
    """A new reading would start without the changes: the answer says so, for the
    page to ask, as before "Read it again"."""
    content = _stops_after_a_part(tmp_path / "go")
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        id_ = _stopped_in_part(app, content)
        sent = corrected(app, _a_change(app, id_), document=id_)
        assert put(app, sent, id_)[0] == 200

        given = take(app, content)
        assert given.status == 201
        assert answered(given) == {"id": id_, "held": {"changed": 1, "left": 0}}
        assert document(app, id_)["state"] == "stopped"
        assert _kept_of(app, id_)[1]["corrections"] == sent["corrections"]

        # With nothing changed it is read again, as before.
        sent["corrections"] = []
        sent["revision"] = _kept_of(app, id_)[1]["revision"]
        assert put(app, sent, id_)[0] == 200
        given = take(app, content)
        assert answered(given) == {"id": id_}
        assert document(app, id_)["state"] in ("waiting", "opening", "reading")
        assert post(app, f"/api/documents/{id_}/stop").status == 200


_WAITS_AT_THE_GATE = [
    {"lay": 1, "parts": 1},
    {"read": 1, "part": 1},
    {"done": 1},
    {"finish": True},
]


def _stops_after_a_part(gate: Path) -> bytes:
    """Read to its end only once ``gate`` is there."""
    return scripted(
        [
            {"open": True},
            {"lay": 1, "parts": 2},
            {"read": 1, "part": 1},
            {"gate": str(gate)},
            {"read": 1, "part": 2},
            {"done": 1},
            {"finish": True},
        ]
    )


def _left_whole(app: Running, gate: Path, content: bytes) -> str:
    """A document whose second reading was stopped before it read anything: the
    whole result of the first one stands."""
    gate.touch()
    id_ = taken(app, content)
    read(app, id_)
    gate.unlink()
    assert post(app, f"/api/documents/{id_}/read").status == 202
    until(app, id_, lambda one: one["state"] == "reading")
    assert post(app, f"/api/documents/{id_}/stop").status == 200
    assert read(app, id_)["kept_whole"] is True
    return id_


def _part_of_page_1_is_read(app: Running, id_: str) -> None:
    until(
        app,
        id_,
        lambda _: any(
            one["status"] == "succeeded" for one in page(app, id_, 1)["elements"]
        ),
    )


def _stopped_in_part(app: Running, content: bytes) -> str:
    """A document whose reading was stopped with one of its two parts read."""
    id_ = taken(app, content)
    _part_of_page_1_is_read(app, id_)
    assert post(app, f"/api/documents/{id_}/stop").status == 200
    assert "kept_whole" not in read(app, id_)
    return id_


def test_a_changed_document_named_on_the_command_line_is_not_read_again(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "kept"
    content = _stops_after_a_part(tmp_path / "go")
    file = tmp_path / "statement.pdf"
    file.write_bytes(content)
    command = [sys.executable, STANDIN_READING]
    with standin_engine() as engine:
        address = EngineAddress(engine.url)
        with running(address, folder=folder, command=command) as app:
            id_ = _stopped_in_part(app, content)
            sent = corrected(app, _a_change(app, id_), document=id_)
            assert put(app, sent, id_)[0] == 200
        with running(address, folder=folder, command=command, given=file) as app:
            one = until(app, id_, lambda one: one["state"] != "opening")
            _, after = _kept_of(app, id_)

    assert one["state"] == "stopped"
    assert after["corrections"] == sent["corrections"]


def test_a_document_of_which_the_page_holds_an_unsaved_change_is_asked_about(
    tmp_path: Path,
) -> None:
    """Nothing of it is on the disk: the page says, as it gives the file, of
    which documents it holds a change."""
    content = _stops_after_a_part(tmp_path / "go")
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        id_ = _stopped_in_part(app, content)
        given = take(app, content, unsaved=[id_])
        assert answered(given) == {"id": id_, "held": {"changed": 0, "left": 0}}
        assert document(app, id_)["state"] == "stopped"

        # Of another document: this one is read again.
        given = take(app, content, unsaved=["0" * 64])
        assert answered(given) == {"id": id_}
        assert document(app, id_)["state"] in ("waiting", "opening", "reading")
        assert post(app, f"/api/documents/{id_}/stop").status == 200


def test_a_whole_result_is_opened_as_it_stands_though_the_page_holds_a_change(
    tmp_path: Path,
) -> None:
    gate = tmp_path / "go"
    content = scripted([{"open": True}, {"gate": str(gate)}, *_WAITS_AT_THE_GATE])
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        id_ = _left_whole(app, gate, content)
        given = take(app, content, unsaved=[id_])

        # Nothing is asked, and no reading is queued.
        assert answered(given) == {"id": id_}
        assert document(app, id_)["state"] == "stopped"


def test_a_whole_result_that_a_new_reading_left_is_not_read_by_giving_it_again(
    tmp_path: Path,
) -> None:
    folder, gate = tmp_path / "kept", tmp_path / "go"
    content = scripted(
        [{"open": True}, {"gate": str(gate)}, *a_page(1), {"finish": True}]
    )
    command = [sys.executable, STANDIN_READING]
    gate.touch()
    with standin_engine() as engine:
        address = EngineAddress(engine.url)
        with running(address, folder=folder, command=command) as app:
            id_ = taken(app, content)
            assert "kept_whole" not in read(app, id_)
            # Read again, and stopped before anything of it was told.
            gate.unlink()
            assert post(app, f"/api/documents/{id_}/read").status == 202
            until(app, id_, lambda one: one["state"] == "reading")
            assert "kept_whole" not in document(app, id_)
            assert post(app, f"/api/documents/{id_}/stop").status == 200
            stopped = read(app, id_)
            assert (stopped["state"], stopped["kept_whole"]) == ("stopped", True)
            sent = corrected(app, _a_change(app, id_), document=id_)
            assert put(app, sent, id_)[0] == 200

            # Given again, it opens as it stands, and nothing is asked.
            again = take(app, content)
            assert (again.status, json.loads(again.body)) == (201, {"id": id_})
            assert document(app, id_)["state"] == "stopped"

        # An app that was ended in the middle of it.
        about = folder / id_ / "about.json"
        kept = json.loads(about.read_text())
        del kept["stopped_by"]
        about.write_text(json.dumps(kept | {"state": "reading"}))
        with running(address, folder=folder, command=command) as app:
            found = document(app, id_)
            assert (found["state"], found["stopped_by"]) == ("stopped", "app")
            assert found["kept_whole"] is True
            assert json.loads(take(app, content).body) == {"id": id_}
            assert document(app, id_)["state"] == "stopped"

        # And named on the command line.
        named = tmp_path / "named.pdf"
        named.write_bytes(content)
        with running(address, folder=folder, command=command, given=named) as app:
            found = until(app, id_, lambda one: one["state"] != "opening")
            assert found["name"] == "named.pdf"
            assert (found["state"], found["kept_whole"]) == ("stopped", True)
            assert _kept_of(app, id_)[1]["corrections"] == sent["corrections"]


def test_a_document_is_read_again_only_from_the_reading_that_stands(
    tmp_path: Path,
) -> None:
    """A window that missed the news asks from the reading it still shows."""
    gate = tmp_path / "go"
    content = _stops_after_a_part(gate)
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        gate.touch()
        id_ = taken(app, content)
        seen = read(app, id_)["reading"]
        gate.unlink()
        again = f"/api/documents/{id_}/read"
        assert post(app, f"{again}?reading={seen}").status == 202
        # The new reading has taken the place of the first one.
        until(
            app,
            id_,
            lambda _: (
                [one["status"] for one in page(app, id_, 1)["elements"]]
                == ["succeeded", "waiting"]
            ),
        )
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        stands = read(app, id_)["reading"]
        assert stands != seen

        refused = post(app, f"{again}?reading={seen}")

        assert (refused.status, json.loads(refused.body)) == (
            412,
            {"error": "it was read anew since"},
        )
        assert document(app, id_)["state"] == "stopped"
        assert post(app, f"{again}?reading={stands}").status == 202
        assert post(app, f"/api/documents/{id_}/stop").status == 200


def test_a_reading_of_which_there_is_nothing_has_a_name_too(tmp_path: Path) -> None:
    gate = tmp_path / "go"
    content = scripted([{"open": True}, {"gate": str(gate)}, *_WAITS_AT_THE_GATE])
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        id_ = taken(app, content)
        until(app, id_, lambda one: one["state"] == "reading")
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        seen = read(app, id_)["reading"]
        gate.touch()
        assert post(app, f"/api/documents/{id_}/read?reading={seen}").status == 202
        assert read(app, id_)["reading"] != seen

        # The window that saw nothing read may not give up what was read since.
        refused = post(app, f"/api/documents/{id_}/read?reading={seen}")

        assert refused.status == 412


def test_a_whole_result_is_said_to_be_read_by_what_read_it(tmp_path: Path) -> None:
    folder, gate = tmp_path / "kept", tmp_path / "go"
    content = scripted([{"open": True}, {"gate": str(gate)}, *_WAITS_AT_THE_GATE])
    command = [sys.executable, STANDIN_READING]
    gate.touch()
    with standin_engine() as engine:
        here = EngineAddress(engine.url)
        with running(here, folder=folder, command=command) as app:
            id_ = taken(app, content)
            first = read(app, id_)
        # Read again by an app with another engine, and stopped before anything.
        gate.unlink()
        port = engine.url.rsplit(":", 1)[1]
        elsewhere = EngineAddress(f"http://0.0.0.0:{port}", named=True)
        with running(elsewhere, folder=folder, command=command) as app:
            assert post(app, f"/api/documents/{id_}/read").status == 202
            under_way = until(app, id_, lambda one: one["state"] == "reading")
            assert post(app, f"/api/documents/{id_}/stop").status == 200
            stopped = read(app, id_)
            (in_list,) = listed(app)
        # As after it is loaded from the folder.
        with running(here, folder=folder, command=command) as app:
            later = document(app, id_)

    assert under_way["sent_to"] == f"0.0.0.0:{port}"
    for found in (stopped, later):
        assert found["kept_whole"] is True
        assert found["read_by"] == first["read_by"]
        assert "sent_to" not in found
    assert in_list["read_by"] == first["read_by"]


def test_a_document_given_again_says_that_its_reading_was_kept(
    tmp_path: Path,
) -> None:
    folder, gate = tmp_path / "kept", tmp_path / "go"
    content = scripted([{"open": True}, {"gate": str(gate)}, *_WAITS_AT_THE_GATE])
    command = [sys.executable, STANDIN_READING]
    file = tmp_path / "statement.pdf"
    file.write_bytes(content)
    gate.touch()
    with standin_engine() as engine:
        address = EngineAddress(engine.url)
        with running(address, folder=folder, command=command) as app:
            id_ = taken(app, content)
            assert "given_again" not in read(app, id_)
            assert take(app, content).status == 201
            assert document(app, id_)["given_again"] is True
            # It is told once: whoever opens it next is not told.
            assert "given_again" not in document(app, id_)
            assert take(app, content).status == 201
            # Read anew, it is not the kept one any more.
            gate.unlink()
            assert post(app, f"/api/documents/{id_}/read").status == 202
            assert "given_again" not in document(app, id_)
            assert post(app, f"/api/documents/{id_}/stop").status == 200
            read(app, id_)
            # A whole result that the stopped reading left is a kept one too.
            assert take(app, content).status == 201
            assert document(app, id_)["given_again"] is True
        with running(address, folder=folder, command=command, given=file) as app:
            found = until(app, id_, lambda one: one["state"] != "opening")
            assert found["given_again"] is True


@pytest.mark.skipif(sys.platform == "win32", reason="a folder's mode does not bind")
def test_it_is_read_again_where_what_read_it_cannot_be_noted(tmp_path: Path) -> None:
    folder, gate = tmp_path / "kept", tmp_path / "go"
    content = scripted([{"open": True}, {"gate": str(gate)}, *_WAITS_AT_THE_GATE])
    gate.touch()
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=folder,
            command=[sys.executable, STANDIN_READING],
        ) as app,
    ):
        id_ = taken(app, content)
        read(app, id_)
        gate.unlink()
        results = [one for one in (folder / id_).iterdir() if one.is_dir()]
        for one in results:
            one.chmod(0o500)
        try:
            assert post(app, f"/api/documents/{id_}/read").status == 202
            assert post(app, f"/api/documents/{id_}/stop").status == 200
            # What read the result that is kept whole is not guessed at.
            assert "read_by" not in read(app, id_)
        finally:
            for one in results:
                one.chmod(0o700)
