"""What the app's folder and its queue hold to when something goes wrong: a disk
that is full, a second app on the folder, a delete while a result is written.
The reading process is the tests' stand-in."""

import asyncio
import hashlib
import json
import sys
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from document_support import STANDIN_READING, a_page, scripted, text_pages
from engine_support import standin_engine
from library_support import (
    document,
    listed,
    page,
    page_states,
    post,
    read,
    take,
    taken,
    until,
)
from slm_ocr_app.engine import EngineAddress
from slm_ocr_app.keep import Keep, NotKeptError
from slm_ocr_app.processes import TellingProcess
from slm_ocr_app.sources.library import Library, Limits
from webapp_support import nothing_listens, running

_COMMAND = (sys.executable, STANDIN_READING)
_ONE_PAGE = scripted([{"open": True}, *a_page(1), {"finish": True}])


def _files(folder: Path) -> list[str]:
    return sorted(
        path.relative_to(folder).as_posix()
        for path in folder.rglob("*")
        if path.is_file()
    )


@contextmanager
def _a_full_disk(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    """The app cannot write what it says of a document."""

    def full(keep: Keep, document: str, name: str, content: bytes) -> None:
        raise NotKeptError("there is no room left on the disk")

    with monkeypatch.context() as broken:
        broken.setattr(Keep, "write_file", full)
        yield


def test_a_full_disk_leaves_the_document_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with running(folder=tmp_path / "kept", command=_COMMAND) as app:
        id_ = taken(app, _ONE_PAGE)
        read(app, id_)
        with _a_full_disk(monkeypatch):
            again = post(app, f"/api/documents/{id_}/read")
            dropped = take(app, _ONE_PAGE, "another-name.pdf")
        left = document(app, id_)
        statuses = [
            post(app, f"/api/documents/{id_}/read").status,
            post(app, f"/api/documents/{id_}", "DELETE").status,
        ]

    assert again.status == 507, again.body
    assert dropped.status == 507, dropped.body
    assert left["state"] == "finished"
    assert statuses == [202, 204]


def test_a_reading_left_unfinished_is_listed_although_it_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    with running(folder=folder, command=_COMMAND) as app:
        id_ = taken(app, _ONE_PAGE)
        read(app, id_)
    about = folder / id_ / "about.json"
    about.write_text(json.dumps(json.loads(about.read_text()) | {"state": "reading"}))

    with _a_full_disk(monkeypatch), running(folder=folder, command=_COMMAND) as app:
        states = [one["state"] for one in listed(app)]

    assert states == ["stopped"]


def test_a_document_that_cannot_be_recorded_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    with running(folder=folder, command=_COMMAND) as app:
        with _a_full_disk(monkeypatch):
            answer = take(app, _ONE_PAGE)
        found = listed(app)

    assert answer.status == 507, answer.body
    assert found == []
    assert _files(folder) == []


def test_deleting_while_the_result_is_written_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "kept"
    writing, go = threading.Event(), threading.Event()
    write = Library._write_result  # pyright: ignore[reportPrivateUsage]

    def held(*args: object) -> None:
        writing.set()
        go.wait(30)
        write(*args)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(Library, "_write_result", held)
    with running(folder=folder, command=_COMMAND) as app:
        id_ = taken(app, _ONE_PAGE)
        assert writing.wait(60)
        # The delete is sent while the thread that writes still waits.
        later = threading.Timer(1, go.set)
        later.start()
        status = post(app, f"/api/documents/{id_}", "DELETE").status
        # Whatever the thread still had to write is written.
        go.set()
        later.join()

    assert status == 204
    assert _files(folder) == []


@pytest.mark.parametrize("finished_before", [False, True], ids=["stopped", "finished"])
def test_a_second_app_writes_nothing_of_a_document_the_first_reads(
    finished_before: bool, tmp_path: Path
) -> None:
    """Also of one that it looked at before the reading began."""
    folder = tmp_path / "kept"
    gate = tmp_path / "go"
    content = scripted(
        [{"open": True}, {"gate": str(gate)}, *a_page(1), {"finish": True}]
    )
    about = folder / hashlib.sha256(content).hexdigest() / "about.json"

    with running(folder=folder, command=_COMMAND) as first:
        if finished_before:
            gate.touch()
        id_ = taken(first, content)
        if finished_before:
            read(first, id_)
            gate.unlink()
        else:
            post(first, f"/api/documents/{id_}/stop")
        with running(folder=folder, command=_COMMAND) as second:
            assert post(second, f"/api/documents/{id_}/read").status == 202
            until(second, id_, lambda found: found["state"] == "reading")
            kept = about.read_bytes()

            seen = document(first, id_)["state"]
            in_the_list = [one["state"] for one in listed(first)]
            dropped = take(first, content, "another-name.pdf")
            statuses = [
                post(first, f"/api/documents/{id_}/stop").status,
                post(first, f"/api/documents/{id_}/read").status,
                post(first, f"/api/documents/{id_}", "DELETE").status,
            ]
            left = about.read_bytes()
            gate.touch()
            ended = read(second, id_)
        seen_later = read(first, id_)

    assert seen == "reading"
    assert in_the_list == ["reading"]
    assert dropped.status == 201, dropped.body
    assert statuses == [409, 409, 409]
    assert left == kept
    assert ended["state"] == seen_later["state"] == "finished"


def test_reading_it_again_shows_what_was_read_until_a_page_is_laid_out(
    tmp_path: Path,
) -> None:
    gate = tmp_path / "go"
    gate.touch()
    content = scripted(
        [
            {"open": True},
            {"gate": str(gate)},
            *a_page(1),
            {"gate": f"{gate}.2"},
            *a_page(2),
            {"finish": True},
        ],
        text_pages(2),
    )
    Path(f"{gate}.2").touch()

    with running(folder=tmp_path / "kept", command=_COMMAND) as app:
        id_ = taken(app, content)
        read(app, id_)
        before = [page(app, id_, number)["elements"] for number in (1, 2)]
        gate.unlink()
        Path(f"{gate}.2").unlink()
        post(app, f"/api/documents/{id_}/read")
        meanwhile = until(app, id_, lambda found: found["state"] == "reading")
        shown = [page(app, id_, number)["elements"] for number in (1, 2)]
        since = meanwhile["revision"]
        gate.touch()
        laid_out = until(app, id_, lambda found: found["pages"][0]["state"] == "done")
        changed = document(app, id_, since)["changed"]
        second = page(app, id_, 2)["elements"]
        Path(f"{gate}.2").touch()
        read(app, id_)

    assert page_states(meanwhile) == ["waiting", "waiting"]
    assert all(before)
    assert shown == before
    assert page_states(laid_out) == ["done", "waiting"]
    # The page that has not been laid out again is told as changed too.
    assert changed == [1, 2]
    assert second == []


def test_a_refused_document_of_the_command_line_can_be_taken_off_the_list(
    tmp_path: Path,
) -> None:
    given = tmp_path / "figures.xlsx"
    given.write_bytes(b"PK\x03\x04 a spreadsheet")
    id_ = hashlib.sha256(given.read_bytes()).hexdigest()

    with running(folder=tmp_path / "kept", given=given, command=_COMMAND) as app:
        read(app, id_)
        status = post(app, f"/api/documents/{id_}", "DELETE").status
        found = listed(app)
        gone = app.call(f"/api/documents/{id_}").status

    assert status == 204
    assert found == []
    assert gone == 404


@pytest.mark.usefixtures("layout_weights")
def test_an_engine_is_waited_for_longer_than_one_step_may_take(tmp_path: Path) -> None:
    address = EngineAddress(nothing_listens())
    limits = Limits(silence=20, step=2, margin=0)

    with running(
        address,
        folder=tmp_path / "kept",
        flags={"--wait-ready": "8"},
        limits=limits,
    ) as app:
        id_ = taken(app, text_pages(1))
        began = time.monotonic()
        found = read(app, id_)
        took = time.monotonic() - began

    assert found["error"]["code"] == "engine_not_answering"
    assert took > 4


def test_a_document_read_to_the_end_can_be_read_again_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also while the process that read it is still being ended."""
    close = TellingProcess.close

    async def slow(process: TellingProcess) -> None:
        await asyncio.sleep(1)
        await close(process)

    monkeypatch.setattr(TellingProcess, "close", slow)
    gate = tmp_path / "go"
    gate.touch()
    content = scripted(
        [{"open": True}, {"gate": str(gate)}, *a_page(1), {"finish": True}]
    )
    with running(folder=tmp_path / "kept", command=_COMMAND) as app:
        id_ = taken(app, content)
        read(app, id_)
        gate.unlink()
        status = post(app, f"/api/documents/{id_}/read").status
        state = document(app, id_)["state"]
        gate.touch()
        read(app, id_)

    assert status == 202
    assert state in ("waiting", "reading")


# The reading process, with one thing it does to the document itself made to take
# for ever.
_STUCK = """
import sys, time
from slm_ocr.pipeline import parsing

parsing.{name} = lambda *args, **kwargs: time.sleep(600)
from slm_ocr_app import reading

reading.main()
"""


@pytest.mark.usefixtures("layout_weights")
@pytest.mark.parametrize(
    "name", ["open_document", "assembled"], ids=["in a thread", "on the loop"]
)
def test_a_step_of_its_own_that_does_not_end_stops_the_reading(
    name: str, tmp_path: Path
) -> None:
    command = (sys.executable, "-c", _STUCK.format(name=name))
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            command=command,
            limits=Limits(own=5),
        ) as app,
    ):
        id_ = taken(app, text_pages(1))
        found = read(app, id_, seconds=60)
        # The next one is read: nothing of the app's is held up.
        other = document(app, taken(app, text_pages(2)))

    assert found["state"] == "failed"
    assert found["error"]["code"] == "processing_failed"
    assert "longer than the app allows for one step" in found["error"]["message"]
    assert other["state"] in ("waiting", "reading", "failed")


@pytest.mark.usefixtures("layout_weights")
def test_the_wait_for_the_engine_is_no_step_of_its_own(tmp_path: Path) -> None:
    with (
        standin_engine("--gate") as engine,
        running(
            EngineAddress(engine.url),
            folder=tmp_path / "kept",
            limits=Limits(own=10),
        ) as app,
    ):
        id_ = taken(app, text_pages(1))
        engine.wait_until(lambda asked: asked["held"] > 0)
        time.sleep(12)
        meanwhile = document(app, id_)["state"]
        engine.release()
        found = read(app, id_)

    assert meanwhile == "reading"
    assert found["state"] == "finished"


@pytest.mark.parametrize("end", ["finish", "fail"])
@pytest.mark.parametrize("by", ["stop", "the app's end"])
def test_a_reading_that_has_just_ended_is_not_said_to_be_stopped(
    by: str, end: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The process that read it is still being ended."""
    close = TellingProcess.close

    async def slow(process: TellingProcess) -> None:
        await asyncio.sleep(1)
        await close(process)

    monkeypatch.setattr(TellingProcess, "close", slow)
    last: dict[str, object] = (
        {"finish": True} if end == "finish" else {"fail": "no_memory"}
    )
    content = scripted([{"open": True}, *a_page(1), last])
    ended = "finished" if end == "finish" else "failed"
    folder = tmp_path / "kept"

    with running(folder=folder, command=_COMMAND) as app:
        id_ = taken(app, content)
        read(app, id_)
        if by == "stop":
            assert post(app, f"/api/documents/{id_}/stop").status == 200
            assert document(app, id_)["state"] == ended
    with running(folder=folder, command=_COMMAND) as app:
        found = document(app, id_)

    assert found["state"] == ended
    assert "stopped_by" not in found


def test_a_stop_while_the_result_is_written_leaves_it_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writing, go = threading.Event(), threading.Event()
    write = Library._write_result  # pyright: ignore[reportPrivateUsage]

    def held(*args: object) -> None:
        writing.set()
        go.wait(30)
        write(*args)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(Library, "_write_result", held)
    with running(folder=tmp_path / "kept", command=_COMMAND) as app:
        id_ = taken(app, _ONE_PAGE)
        assert writing.wait(60)
        later = threading.Timer(1, go.set)
        later.start()
        status = post(app, f"/api/documents/{id_}/stop").status
        go.set()
        later.join()
        found = read(app, id_)

    assert status == 200
    assert found["state"] == "finished"
    assert "stopped_by" not in found
