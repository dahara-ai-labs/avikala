"""A document given to the app is read here, page by page, and kept (C302, C305,
C315). The engine is the tests' stand-in and the layout model is the real one."""

import asyncio
import hashlib
import json
import os
import signal
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from avikala.local import engine as local_engine
from avikala.result import Result
from avikala_app import processes, server
from avikala_app.engine import EngineAddress
from document_support import PHOTOGRAPH, PICTURE, TEXT_PAGE, text_pages
from engine_support import StandInEngine, standin_engine
from library_support import (
    answered,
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
from opened_support import plain_pages
from standin_engine import MODEL
from webapp_support import AVIKALA, BIN, Running, nothing_listens, running, started

pytestmark = pytest.mark.usefixtures("layout_weights")


def _engine(engine: StandInEngine) -> EngineAddress:
    return EngineAddress(engine.url, named=True)


# One request at a time, so that regions are read in their order.
_IN_TURN = {"--concurrency": "1"}


def _everything(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))


@pytest.mark.parametrize(
    ("flags", "state"),
    [((), "done"), (("--no-probabilities",), "could_not_run")],
)
def test_a_reading_says_whether_how_sure_the_reader_was_is_checked(
    tmp_path: Path, flags: tuple[str, ...], state: str
) -> None:
    """With the reader that ships, which asks for it: an engine that gives none
    is said to have given none, and nothing says it was read before."""
    with (
        standin_engine(*flags) as engine,
        running(_engine(engine), folder=tmp_path, flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(1))
        found = read(app, id_)

    [of_it] = [one for one in found["checks"] if one["id"] == "unsure_reading"]
    assert of_it["state"] == state
    assert "quiet" not in of_it
    assert "again" not in of_it
    if state == "could_not_run":
        assert "no token probabilities" in of_it["why"]


def test_a_document_is_read_and_kept_for_its_user_alone(tmp_path: Path) -> None:
    content = text_pages(2)
    folder = tmp_path / "kept"
    before = os.umask(0o000)
    try:
        with (
            standin_engine() as engine,
            running(_engine(engine), folder=folder, flags=_IN_TURN) as app,
        ):
            id_ = taken(app, content)
            found = read(app, id_)
            elements = [page(app, id_, number)["elements"] for number in (1, 2)]
            pictured = app.call(f"/api/documents/{id_}/pages/2/image")
    finally:
        os.umask(before)

    assert id_ == hashlib.sha256(content).hexdigest()
    assert found["state"] == "finished"
    assert found["source"] == "library"
    assert found["name"] == "statement.pdf"
    assert found["read_by"] == {
        "recogniser": MODEL,
        "shape": "two-stage",
        # The app did not start it.
        "engine_at": engine.url.removeprefix("http://"),
    }
    assert page_states(found) == ["done", "done"]
    assert found["findings"]["failed"] == 1  # The stand-in cuts off one answer.
    # The app's two, that no stated total was recognised in the tables, and the
    # pipeline's own, from the result of the reading.
    assert [(check["id"], check["state"]) for check in found["checks"]] == [
        ("reading", "done"),
        ("tables", "done"),
        ("totals", "could_not_run"),
        ("lost_column", "done"),
        ("unsure_reading", "done"),
    ]
    assert "sent_to" not in found
    statuses = [element["status"] for part in elements for element in part]
    assert statuses.count("failed") == 1
    assert statuses.count("succeeded") == len(statuses) - 1
    assert pictured.status == 200
    assert pictured.headers["content-type"] == ["image/jpeg"]
    for path in [folder, *folder.rglob("*")]:
        expected = 0o700 if path.is_dir() else 0o600
        assert stat.S_IMODE(path.stat().st_mode) == expected, path
    kept = _everything(folder / id_)
    assert "document" in kept
    assert any(name.endswith("/result.json") for name in kept)
    assert any(name.endswith("/report.json") for name in kept)
    # What was kept while it was read is gone.
    assert not [name for name in kept if name.startswith("journal")]


def _read_the_first_page(engine: StandInEngine, app: Running, id_: str) -> None:
    """Let one request at a time be answered until the first page is done, and
    little after it."""
    while True:
        engine.wait_until(lambda asked: asked["held"] == 1)
        if page_states(document(app, id_))[0] == "done":
            return
        answered_before = engine.asked()["answered"]
        engine.release(1)
        engine.wait_until(
            lambda asked, before=answered_before: asked["answered"] > before
        )


def test_the_first_pages_are_read_before_the_document_is(tmp_path: Path) -> None:
    with (
        standin_engine("--gate") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(4))
        _read_the_first_page(engine, app, id_)
        midway = document(app, id_)
        first = page(app, id_, 1)["elements"]
        last = page(app, id_, 4)["elements"]
        revision = midway["revision"]
        engine.release()
        ended = read(app, id_)
        changed = document(app, id_, since=revision)["changed"]
        unchanged = document(app, id_, since=ended["revision"])["changed"]

    assert midway["state"] == "reading"
    assert page_states(midway)[0] == "done"
    assert page_states(midway)[3] != "done"
    assert all(element["status"] != "waiting" for element in first)
    assert not any(element["blocks"] for element in last)
    assert ended["state"] == "finished"
    assert changed == sorted(changed)
    assert 4 in changed
    assert unchanged == []


@pytest.mark.parametrize("picture", [PICTURE, PHOTOGRAPH], ids=["png", "jpeg"])
def test_a_picture_shows_its_regions_before_its_page_is_done(picture: Path) -> None:
    # The photograph has one part, which must not be the one that is cut off.
    with (
        standin_engine("--gate", "--nothing-cut-off") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, picture.read_bytes(), picture.name)
        engine.wait_until(lambda asked: asked["held"] == 1)
        midway = until(app, id_, lambda one: page_states(one) == ["reading"])
        regions = page(app, id_, 1)["elements"]
        engine.release()
        ended = read(app, id_)
        done = page(app, id_, 1)["elements"]

    assert midway["state"] == "reading"
    assert regions
    assert {element["status"] for element in regions} <= {"waiting", "succeeded"}
    assert "waiting" in {element["status"] for element in regions}
    assert [element["box"] for element in regions] == [one["box"] for one in done]
    assert ended["state"] == "finished"


def _parsed(path: Path, url: str, tmp_path: Path) -> dict[str, Any]:
    """The result ``avikala parse`` gives, with the settings the app reads with."""
    output = tmp_path / "parsed.json"
    subprocess.run(  # noqa: S603 - the project's own command
        [
            AVIKALA, "parse", str(path), "--output", str(output),
            "--engine-url", url, "--model", MODEL,
            "--profile", local_engine.DEFAULT_PROFILE, "--concurrency", "1",
        ],
        env={
            "PATH": str(BIN),
            "HOME": os.environ["HOME"],
            "ORT_DISABLE_TELEMETRY": "1",
        },
        check=False,
        capture_output=True,
    )  # fmt: skip
    return json.loads(output.read_text())


@pytest.mark.parametrize(
    ("content", "cut_off"),
    [
        (lambda: text_pages(2), False),
        (TEXT_PAGE.read_bytes, True),
        (PICTURE.read_bytes, True),
        (PHOTOGRAPH.read_bytes, False),
    ],
    ids=["pdf", "pdf with a part not read", "png", "jpeg"],
)
def test_it_ends_as_the_result_that_parse_gives(
    content: Callable[[], bytes], cut_off: bool, tmp_path: Path
) -> None:
    # One page with a part that fails, or several with none: two identical pages
    # are laid out in either order, so what is cut off would land on either.
    given = content()
    path = tmp_path / "given"
    path.write_bytes(given)
    folder = tmp_path / "kept"

    options = () if cut_off else ("--nothing-cut-off",)
    with standin_engine(*options) as engine:
        expected = _parsed(path, engine.url, tmp_path)
    with (
        standin_engine(*options) as engine,
        running(_engine(engine), folder=folder, flags=_IN_TURN) as app,
    ):
        read(app, taken(app, given))

    [result] = folder.rglob("result.json")
    assert Result.model_validate_json(result.read_bytes()) == (
        Result.model_validate(expected, strict=False)
    )


# --- Taking a document, and refusing one ---


@pytest.mark.parametrize(
    ("content", "status", "code", "said"),
    [
        (b"", 422, "unsupported_document_type", "It is empty"),
        (b"PK\x03\x04 a spreadsheet", 422, "unsupported_document_type", "PDF, PNG"),
        (b"%PDF-1.7 and no more", 422, "unreadable_document", "cannot open it"),
    ],
    ids=["empty", "not a PDF or a picture", "broken"],
)
def test_what_cannot_be_read_is_refused_and_not_kept(
    content: bytes, status: int, code: str, said: str, tmp_path: Path
) -> None:
    folder = tmp_path / "kept"
    with running(folder=folder) as app:
        answer = take(app, content)
        documents = listed(app)

    assert answer.status == status
    error = answered(answer)["error"]
    assert error["code"] == code
    assert said in error["message"]
    assert documents == []
    assert [one for one in _everything(folder) if one != ".incoming"] == []


def test_a_pdf_that_needs_a_password_is_said_so(tmp_path: Path) -> None:
    from document_support import locked_pdf

    with running() as app:
        error = answered(take(app, locked_pdf()))["error"]

    assert error["code"] == "unreadable_document"
    assert error["message"].startswith("It needs a password")


def test_more_pages_than_are_taken_are_refused() -> None:
    with running(flags={"--max-pages": "2"}) as app:
        answer = take(app, plain_pages(3))
        limits = answered(app.call())["limits"]

    assert answer.status == 422
    assert answered(answer)["error"]["code"] == "too_many_pages"
    assert "more than 2 pages" in answered(answer)["error"]["message"]
    assert limits["pages"] == 2


def test_a_document_too_large_is_refused_before_its_bytes_are_taken_in() -> None:
    with running() as app:
        # The length alone, and not a byte of it.
        answer = app.call(
            "/api/documents",
            method="POST",
            headers=[("Content-Length", str(100 * 1024**2 + 1))],
        )

    assert answer.status == 413
    error = answered(answer)["error"]
    assert error["code"] == "document_too_large"
    assert "documents of up to 100 MB" in error["message"]


@pytest.mark.parametrize(
    "name",
    [
        '<img src=x onerror="alert(1)">.pdf',
        "../../../etc/passwd",
        "a\nnew\x1b[2Jline\u202egpj.pdf",
        "n" * 300 + ".pdf",
        "C:\\Users\\nobody\\scan.pdf",
        "%2e%2e%2f 100%.pdf",
    ],
    ids=["markup", "a path", "control characters", "long", "a Windows path", "escapes"],
)
def test_a_name_is_only_ever_shown(name: str, tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with running(folder=folder) as app:
        id_ = taken(app, plain_pages(1), name)
        found = document(app, id_)
        [entry] = listed(app)

    assert found["name"] == name
    assert entry["name"] == name
    assert {path.name for path in folder.iterdir()} == {".incoming", id_}
    assert {path.name for path in (folder / id_).iterdir()} <= {
        "about.json",
        "document",
        "reading.lock",
    }


def test_a_call_that_changes_needs_the_key_and_the_app_s_own_page() -> None:
    with running() as app:
        id_ = taken(app, plain_pages(1))
        for method, path in [
            ("POST", "/api/documents"),
            ("DELETE", "/api/documents"),
            ("DELETE", f"/api/documents/{id_}"),
            ("POST", f"/api/documents/{id_}/stop"),
            ("POST", f"/api/documents/{id_}/read"),
        ]:
            assert app.call(path, method=method, token=None).status == 401
            foreign = [("Origin", "http://127.0.0.1:1")]
            assert app.call(path, method=method, headers=foreign).status == 403
        still = listed(app)

    assert [one["id"] for one in still] == [id_]


# --- One at a time, stopping, reading again ---


def test_a_second_document_waits_its_turn() -> None:
    with (
        standin_engine("--gate") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        first = taken(app, text_pages(1), "first.pdf")
        second = taken(app, text_pages(2), "second.pdf")
        engine.wait_until(lambda asked: asked["held"] == 1)
        waiting = document(app, second)
        states = {one["name"]: one["state"] for one in listed(app)}
        engine.release()
        ended = [read(app, first), read(app, second)]

    assert waiting["state"] == "waiting"
    assert page_states(waiting) == ["waiting", "waiting"]
    assert states == {"first.pdf": "reading", "second.pdf": "waiting"}
    assert [one["state"] for one in ended] == ["finished", "finished"]


def test_stopping_sends_nothing_more_and_keeps_what_was_read() -> None:
    with (
        standin_engine("--gate") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(3))
        _read_the_first_page(engine, app, id_)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        stopped = document(app, id_)
        first = page(app, id_, 1)["elements"]
        sent = len(engine.completions())
        engine.release()
        time.sleep(1)
        sent_later = len(engine.completions())
        [entry] = listed(app)
        # Read again, from the start.
        assert post(app, f"/api/documents/{id_}/read").status == 202
        again = read(app, id_)

    assert stopped["state"] == "stopped"
    assert stopped["stopped_by"] == "person"
    assert page_states(stopped)[0] == "done"
    assert page_states(stopped)[2] == "failed"  # Not read, and not to be.
    assert {check["id"]: check["state"] for check in stopped["checks"]} == {
        "reading": "could_not_run",
        "tables": "incomplete",
        "totals": "could_not_run",
        "unsure_reading": "could_not_run",
    }
    assert stopped["checks"][-1]["quiet"]  # Said, and no failure.
    assert f"{entry['pages_read']} of 3 pages" in stopped["checks"][0]["why"]
    assert any(element["blocks"] for element in first)
    assert sent_later == sent
    assert entry["pages_read"] >= 1
    assert entry["state"] == "stopped"
    assert again["state"] == "finished"
    assert page_states(again) == ["done", "done", "done"]
    assert "stopped_by" not in again


def _elements(app: Running, id_: str, pages: int) -> list[dict[str, Any]]:
    return [
        element
        for number in range(1, pages + 1)
        for element in page(app, id_, number)["elements"]
    ]


def test_stopping_in_the_middle_of_a_page_says_what_was_read(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with standin_engine("--gate", "--nothing-cut-off") as engine:
        with running(_engine(engine), folder=folder, flags=_IN_TURN) as app:
            id_ = taken(app, TEXT_PAGE.read_bytes())
            engine.release(6)
            until(
                app,
                id_,
                lambda _: (
                    [one["status"] for one in _elements(app, id_, 1)].count("succeeded")
                    == 6
                ),
            )
            assert post(app, f"/api/documents/{id_}/stop").status == 200
            stopped = document(app, id_)
            parts = _elements(app, id_, 1)
            [entry] = listed(app)
        # What is kept says the same at the next start.
        with running(_engine(engine), folder=folder) as app:
            again = document(app, id_)
            [entry_again] = listed(app)

    waiting = [one for one in parts if one["status"] == "waiting"]
    assert len(waiting) == len(parts) - 6 > 0
    for found, listing in ((stopped, entry), (again, entry_again)):
        assert found["pages"][0]["state"] == "failed"
        assert found["pages"][0]["in_part"] is True
        assert found["parts_not_read"] == len(waiting)
        assert found["findings"]["failed"] == 0
        assert (listing["pages_read"], listing["pages_in_part"]) == (0, 1)
        check = found["checks"][0]
        assert check["why"] == (
            "The reading did not finish: 0 of 1 page was read whole, and 1 in part."
        )


def test_a_document_that_waits_can_be_taken_out_of_the_queue() -> None:
    with (
        standin_engine("--gate") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        first = taken(app, text_pages(1))
        second = taken(app, text_pages(2))
        post(app, f"/api/documents/{second}/stop")
        stopped = document(app, second)
        engine.release()
        read(app, first)
        later = document(app, second)

    assert stopped["state"] == later["state"] == "stopped"
    assert later["stopped_by"] == "person"
    assert page_states(later) == ["failed", "failed"]


def test_ending_the_app_mid_way_loses_no_page_read(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with standin_engine("--gate") as engine:
        with running(_engine(engine), folder=folder, flags=_IN_TURN) as app:
            id_ = taken(app, text_pages(3))
            waiting = taken(app, text_pages(2))
            _read_the_first_page(engine, app, id_)
            before = page(app, id_, 1)
        engine.release()
        with running(_engine(engine), folder=folder, flags=_IN_TURN) as app:
            found = document(app, id_)
            after = page(app, id_, 1)
            queued = document(app, waiting)
            post(app, f"/api/documents/{id_}/read")
            again = read(app, id_)

    assert found["state"] == "stopped"
    assert found["stopped_by"] == "app"
    assert page_states(found)[0] == "done"
    assert after["elements"] == before["elements"]
    assert queued["state"] == "stopped"
    assert queued["stopped_by"] == "app"
    assert again["state"] == "finished"


@pytest.mark.parametrize("by", [signal.SIGINT, signal.SIGKILL])
def test_the_app_ended_or_killed_mid_way_keeps_what_was_read(
    by: int, tmp_path: Path
) -> None:
    """As a person runs it, and however it ends."""
    folder = tmp_path / "kept"
    (tmp_path / "given.pdf").write_bytes(text_pages(3))
    id_ = hashlib.sha256((tmp_path / "given.pdf").read_bytes()).hexdigest()
    with standin_engine("--gate") as engine:
        with started(
            tmp_path,
            "--no-open",
            "--engine-url",
            engine.url,
            "--concurrency",
            "1",
            str(tmp_path / "given.pdf"),
            environment=_as_run(folder),
        ) as app:
            # Page 1's parts, and then some of the rest.
            stops = time.monotonic() + 60
            while not any((folder / id_).glob("journal-*")):
                assert time.monotonic() < stops, "nothing was written of the reading"
                time.sleep(0.05)
            for _ in range(6):
                engine.wait_until(lambda asked: asked["held"] == 1)
                engine.release(1)
            engine.wait_until(lambda asked: asked["held"] == 1)
            app.process.send_signal(by)
            app.process.wait(30)
        sent = len(engine.completions())
        engine.release()
        time.sleep(1)
        assert len(engine.completions()) == sent  # Nothing outlives the app.

    with running(folder=folder) as later:
        found = document(later, id_)
        read_of_it = [
            element
            for number in (1, 2, 3)
            for element in page(later, id_, number)["elements"]
            if element["status"] != "waiting"
        ]

    assert found["state"] == "stopped"
    assert found["stopped_by"] == "app"
    assert len(read_of_it) >= 6


def _as_run(folder: Path) -> dict[str, str]:
    return {
        "AVIKALA_APP_DIR": str(folder),
        "AVIKALA_MODELS_DIR": str(Path.home() / ".cache/avikala/models"),
    }


def test_dropping_a_kept_document_again_opens_it_or_finishes_it(
    tmp_path: Path,
) -> None:
    with standin_engine() as engine:
        with running(_engine(engine), flags=_IN_TURN) as app:
            id_ = taken(app, TEXT_PAGE.read_bytes(), "first.pdf")
            read(app, id_)
            sent = len(engine.completions())
            again = taken(app, TEXT_PAGE.read_bytes(), "renamed.pdf")
            found = document(app, again)
        later = len(engine.completions())

    assert again == id_
    assert found["state"] == "finished"
    assert found["name"] == "renamed.pdf"
    assert 0 < sent == later


# --- Why a reading does not finish ---


def test_with_no_engine_it_says_what_starts_one_and_is_read_later() -> None:
    url = nothing_listens()
    port = int(url.rsplit(":", 1)[1])
    with running(EngineAddress(url)) as app:
        id_ = taken(app, TEXT_PAGE.read_bytes())
        failed = read(app, id_)
        with standin_engine("--port", str(port)):
            post(app, f"/api/documents/{id_}/read")
            again = read(app, id_)

    assert failed["state"] == "failed"
    assert failed["error"]["code"] == "no_engine"
    assert f"127.0.0.1:{port}" in failed["error"]["message"]
    if sys.platform == "darwin":
        assert failed["error"]["command"] == "uv run avikala setup"
    assert again["state"] == "finished"
    assert "error" not in again


def test_an_engine_that_stops_part_way_keeps_what_was_read() -> None:
    # Each page has 14 parts: two pages are read, and some of the third.
    with (
        standin_engine("--die-after", "30", "--nothing-cut-off") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(3))
        found = read(app, id_)
        pages = [page(app, id_, number)["elements"] for number in (1, 2, 3)]

    assert found["state"] == "failed"
    assert found["error"]["code"] == "engine_stopped"
    assert "read the document again" in found["error"]["message"]
    assert sorted(set(page_states(found))) == ["done", "failed"]
    assert sum(bool(element["blocks"]) for part in pages for element in part) >= 29
    # What was read was checked, so the check of tables ran in part.
    assert {check["id"]: check["state"] for check in found["checks"]} == {
        "reading": "could_not_run",
        "tables": "incomplete",
        "totals": "could_not_run",
        "unsure_reading": "could_not_run",
    }
    assert found["checks"][-1]["quiet"]  # Said, and no failure.
    # What was on its way did not fail of its own: it was not read.
    parts = [element for part in pages for element in part]
    assert {element["status"] for element in parts} == {"succeeded", "waiting"}
    assert found["findings"]["failed"] == 0
    waiting = sum(element["status"] == "waiting" for element in parts)
    assert found["parts_not_read"] == waiting > 0


def test_another_model_and_missing_weights_are_said(tmp_path: Path) -> None:
    with (
        standin_engine("--served", "Qwen/Qwen3.5-4B") as engine,
        running(_engine(engine)) as app,
    ):
        wrong = read(app, taken(app, TEXT_PAGE.read_bytes()))
    with standin_engine() as engine:
        flags = {"--models-dir": str(tmp_path / "none")}
        with running(_engine(engine), flags=flags) as app:
            missing = read(app, taken(app, TEXT_PAGE.read_bytes()))

    assert wrong["error"]["code"] == "engine_wrong_model"
    assert "Qwen/Qwen3.5-4B" in wrong["error"]["message"]
    assert MODEL in wrong["error"]["message"]
    assert missing["error"]["code"] == "layout_model_missing"
    folder = local_engine.quoted(tmp_path / "none")
    assert missing["error"]["command"] == (
        f"uv run avikala models fetch --models-dir {folder}"
    )


# --- Deleting, and forgetting ---


def test_deleting_leaves_nothing_of_the_document(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with standin_engine() as engine, running(_engine(engine), folder=folder) as app:
        gone = taken(app, TEXT_PAGE.read_bytes())
        stays = taken(app, plain_pages(1), "stays.pdf")
        read(app, gone)
        read(app, stays)
        # As a correction of its result would be kept.
        [result] = (folder / gone).glob("*/result.json")
        (result.parent / "corrections.json").write_text("{}")
        assert post(app, f"/api/documents/{gone}", "DELETE").status == 204
        missing = app.call(f"/api/documents/{gone}").status
        left = [one["id"] for one in listed(app)]

    assert missing == 404
    assert left == [stays]
    assert {path.name for path in folder.iterdir()} == {".incoming", stays}


@pytest.mark.parametrize("path", ["/api/documents/{}", "/api/documents"])
def test_deleting_does_not_wait_for_a_page_that_is_being_drawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    folder = tmp_path / "kept"
    real = processes.DocumentProcess._exchange  # pyright: ignore[reportPrivateUsage]
    drawing, drawn = threading.Event(), threading.Event()

    async def held(
        self: processes.DocumentProcess, process: Any, request: dict[str, Any]
    ) -> Any:
        if request.get("do") == "picture":
            drawing.set()
            while not drawn.is_set():
                await asyncio.sleep(0.02)
        return await real(self, process, request)

    with standin_engine() as engine, running(_engine(engine), folder=folder) as app:
        id_ = taken(app, TEXT_PAGE.read_bytes())
        read(app, id_)
        monkeypatch.setattr(processes.DocumentProcess, "_exchange", held)
        picture = f"/api/documents/{id_}/pages/1/image?width=200"
        asked = threading.Thread(target=app.call, args=(picture,))
        asked.start()
        answers: list[int] = []
        delete = threading.Thread(
            target=lambda: answers.append(post(app, path.format(id_), "DELETE").status)
        )
        try:
            assert drawing.wait(10)
            delete.start()
            delete.join(10)
            # Answered, and gone, while the page is still being drawn.
            assert answers == [204]
            assert not (folder / id_).exists()
        finally:
            drawn.set()
            asked.join(10)
            delete.join(10)
        assert not (folder / id_).exists()


def test_a_document_being_read_can_be_deleted() -> None:
    with (
        standin_engine("--gate") as engine,
        running(_engine(engine), flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(2))
        engine.wait_until(lambda asked: asked["held"] == 1)
        assert post(app, f"/api/documents/{id_}", "DELETE").status == 204
        sent = len(engine.completions())
        engine.release()
        time.sleep(1)
        assert len(engine.completions()) == sent
        assert listed(app) == []


def test_deleting_all_leaves_nothing_of_any_of_them(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine("--gate") as engine,
        running(_engine(engine), folder=folder, flags=_IN_TURN) as app,
    ):
        taken(app, text_pages(2))
        taken(app, plain_pages(1))
        corrected = folder / ("c" * 64) / ("d" * 64)
        corrected.mkdir(parents=True)
        (corrected / "corrections.json").write_text("{}")
        (folder / "a file of the user's").write_text("theirs")
        assert post(app, "/api/documents", "DELETE").status == 204
        assert listed(app) == []

    assert {path.name for path in folder.iterdir()} == {
        ".incoming",
        "a file of the user's",
    }


def test_with_forget_nothing_is_left_at_the_end(tmp_path: Path) -> None:
    (tmp_path / "given.pdf").write_bytes(plain_pages(1))
    (tmp_path / "t").mkdir()
    kept = tmp_path / "kept"
    with started(
        tmp_path,
        "--no-open",
        "--forget",
        str(tmp_path / "given.pdf"),
        environment={"AVIKALA_APP_DIR": str(kept), "TMPDIR": str(tmp_path / "t")},
    ) as app:
        until_listed = time.monotonic() + 30
        while not list((tmp_path / "t").rglob("about.json")):
            assert time.monotonic() < until_listed
            time.sleep(0.05)
        assert app.end() == 0

    assert not kept.exists()
    assert list((tmp_path / "t").iterdir()) == []


def test_the_state_says_how_long_documents_are_kept() -> None:
    with running() as app:
        assert answered(app.call())["keeps"] == "until_deleted"
    with running(forget=True) as app:
        assert answered(app.call())["keeps"] == "until_stopped"


# --- Two apps on one folder ---


def test_another_app_on_the_folder_leaves_a_reading_alone(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    with (
        standin_engine("--gate") as engine,
        running(_engine(engine), folder=folder, flags=_IN_TURN) as app,
    ):
        id_ = taken(app, text_pages(2))
        engine.wait_until(lambda asked: asked["held"] == 1)
        with running(_engine(engine), folder=folder) as other:
            seen = document(other, id_)
            statuses = [
                post(other, f"/api/documents/{id_}/stop").status,
                post(other, f"/api/documents/{id_}/read").status,
                post(other, f"/api/documents/{id_}", "DELETE").status,
            ]
            engine.release()
            ended = read(app, id_)
            seen_later = read(other, id_)

    assert seen["state"] == "reading"
    assert statuses == [409, 409, 409]
    assert ended["state"] == seen_later["state"] == "finished"


# --- The command line ---


def test_a_document_given_on_the_command_line_is_read(tmp_path: Path) -> None:
    given = tmp_path / "given.pdf"
    given.write_bytes(TEXT_PAGE.read_bytes())
    id_ = hashlib.sha256(given.read_bytes()).hexdigest()

    with standin_engine() as engine, running(_engine(engine), given=given) as app:
        found = read(app, id_)

    assert found["state"] == "finished"
    assert found["name"] == "given.pdf"


def test_a_given_document_that_is_refused_says_why(tmp_path: Path) -> None:
    given = tmp_path / "figures.xlsx"
    given.write_bytes(b"PK\x03\x04 a spreadsheet")
    said: list[str] = []

    with running(given=given, say=said.append) as app:
        id_ = hashlib.sha256(given.read_bytes()).hexdigest()
        found = read(app, id_)

    assert found["state"] == "failed"
    assert found["pages"] == []
    assert found["error"]["code"] == "unsupported_document_type"
    assert any("PDF, PNG and JPEG" in line for line in said)


def test_a_document_of_which_nothing_could_be_read_says_so() -> None:
    """Its one part fails: there is no result, and the part is shown as not
    read."""
    with standin_engine() as engine, running(_engine(engine), flags=_IN_TURN) as app:
        id_ = taken(app, PHOTOGRAPH.read_bytes(), "photograph.jpg")
        found = read(app, id_)
        [element] = page(app, id_, 1)["elements"]

    assert found["state"] == "failed"
    assert found["error"]["code"] == "processing_failed"
    assert found["error"]["message"].startswith("Nothing could be read: ")
    assert found["findings"]["failed"] == 1
    assert element["status"] == "failed"


# Runs one of the app's modules as it is run, and writes down that it was
# started, and the first time it imports Pillow's fonts.
_NOTING_FONTS = """\
import runpy, sys

notes, module = sys.argv[1], sys.argv[2]
sys.argv = [module, *sys.argv[3:]]


def note(what):
    with open(notes, "a") as written:
        written.write(what + " " + module + "\\n")


class Noting:
    def find_spec(self, name, path=None, target=None):
        if name == "PIL.ImageFont":
            note("fonts")
        return None


note("started")
sys.meta_path.insert(0, Noting())
runpy.run_module(module, run_name="__main__", alter_sys=True)
"""


def test_no_process_of_the_app_loads_pillow_s_fonts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nothing the app does draws text, so none of its processes needs them.
    wrapper, notes = tmp_path / "noting.py", tmp_path / "notes"
    wrapper.write_text(_NOTING_FONTS)
    spawned = processes._spawned  # pyright: ignore[reportPrivateUsage]

    async def noted(command: Sequence[str], cpu_seconds: int) -> Any:
        python, apart, run_module, module = command
        assert (apart, run_module) == ("-P", "-m")
        return await spawned(
            (python, apart, str(wrapper), str(notes), module), cpu_seconds
        )

    monkeypatch.setattr(processes, "_spawned", noted)
    sample = Path(server.__file__).parent / "samples/statement/document.pdf"

    with (
        standin_engine() as engine,
        running(_engine(engine), folder=tmp_path / "kept", flags=_IN_TURN) as app,
    ):
        for content, name in (
            (sample.read_bytes(), "statement.pdf"),
            (PHOTOGRAPH.read_bytes(), "photograph.jpg"),
        ):
            id_ = taken(app, content, name)
            assert read(app, id_)["state"] == "finished"
            assert app.call(f"/api/documents/{id_}/pages/1/image").status == 200
            until(app, id_, lambda one: all(c["state"] for c in one["checks"]))

    written = notes.read_text().splitlines()
    assert {line.split()[1] for line in written if line.startswith("started")} == {
        "avikala_app.reading",
        "avikala_app.findings",
        "avikala_app.language",
        "avikala_app.pictures",
    }
    assert [line for line in written if line.startswith("fonts")] == []
