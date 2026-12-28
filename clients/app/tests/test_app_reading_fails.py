"""A reading that goes wrong ends that reading only: a process that hangs,
crashes, is refused memory or tells what no parse would (C305). The stand-in
reading process does what each document says."""

import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from document_support import STANDIN_READING, a_page, scripted, text_pages
from library_support import (
    document,
    page,
    page_states,
    post,
    read,
    taken,
    until,
)
from slm_ocr_app.sources.library import Limits
from webapp_support import running

_COMMAND = [sys.executable, STANDIN_READING]
_QUICK = Limits(silence=5, step=5, margin=0)

_WHOLE = [{"open": True}, *a_page(1), *a_page(2), {"finish": True}]


@pytest.mark.parametrize(
    ("went_wrong", "said"),
    [
        ([{"crash": True}], "ended before it had finished"),
        ([{"hang": True}], "did not answer in time"),
        ([{"freeze": True}], "did not answer in time"),
        ([{"say": "not an answer"}], "sent what is not an answer"),
        ([{"say": '{"kind": "page", "page": 2}'}], "sent what is not an answer"),
        ([{"done": 1}], "sent what is not an answer"),
        ([], "ended before it had finished"),
        ([{"fail": "no_memory"}], "more memory than the app allows"),
        ([{"fail": "fault"}], "The process that reads it failed"),
    ],
    ids=[
        "a crash",
        "a hang",
        "a freeze",
        "not a frame",
        "a page that was not laid out",
        "done twice",
        "it just ends",
        "no memory",
        "a fault",
    ],
)
def test_it_ends_that_reading_only_and_keeps_what_was_read(
    went_wrong: list[dict[str, object]], said: str
) -> None:
    content = scripted([{"open": True}, *a_page(1), *went_wrong], text_pages(2))
    sound = scripted(_WHOLE, text_pages(2))
    started = time.monotonic()

    with running(command=_COMMAND, limits=_QUICK) as app:
        id_ = taken(app, content)
        found = read(app, id_)
        kept = page(app, id_, 1)["elements"]
        # The app goes on, and reads the next one.
        other = read(app, taken(app, sound))

    assert time.monotonic() - started < 90
    assert found["state"] == "failed"
    assert found["error"]["code"] == "processing_failed"
    assert said in found["error"]["message"]
    assert page_states(found) == ["done", "failed"]
    assert [element["status"] for element in kept] == ["succeeded", "succeeded"]
    assert other["state"] == "finished", other.get("error")


def test_what_is_read_is_shown_as_it_comes(tmp_path: Path) -> None:
    go = tmp_path / "go"
    steps = [
        {"open": True},
        {"lay": 2, "parts": 2},
        {"read": 2, "part": 2},
        {"gate": str(go)},
        *a_page(1),
        {"read": 2, "part": 1, "failed": True},
        {"done": 2},
        {"finish": True},
    ]

    with running(command=_COMMAND) as app:
        id_ = taken(app, scripted(steps, text_pages(2)))
        midway = until(app, id_, lambda one: page_states(one)[1] == "reading")
        until(app, id_, lambda one: bool(page(app, id_, 2)["elements"][1]["blocks"]))
        second = page(app, id_, 2)["elements"]
        go.touch()
        ended = read(app, id_)
        changed = document(app, id_, since=midway["revision"])["changed"]

    assert page_states(midway) == ["waiting", "reading"]
    assert [one["status"] for one in second] == ["waiting", "succeeded"]
    assert ended["state"] == "finished"
    assert ended["findings"]["failed"] == 1
    assert changed == [1, 2]


def test_what_was_found_and_not_read_is_counted_apart_from_what_failed() -> None:
    steps = [
        {"open": True},
        {"lay": 1, "parts": 4},
        {"read": 1, "part": 1, "failed": True},
        {"read": 1, "part": 2},
        {"crash": True},
    ]

    with running(command=_COMMAND, limits=_QUICK) as app:
        id_ = taken(app, scripted(steps, text_pages(2)))
        found = read(app, id_)
        parts = page(app, id_, 1)["elements"]

    first, second = found["pages"]
    assert (first["state"], first.get("in_part")) == ("failed", True)
    assert (second["state"], second.get("in_part")) == ("failed", None)
    assert found["parts_not_read"] == 2
    assert found["findings"]["failed"] == 1
    assert [one["status"] for one in parts] == [
        "failed",
        "succeeded",
        "waiting",
        "waiting",
    ]


def test_a_page_whose_parts_were_all_read_is_not_said_to_be_read_in_part() -> None:
    """The reading ended between its last part and the page's end."""
    steps = [
        {"open": True},
        {"lay": 1, "parts": 2},
        {"read": 1, "part": 1},
        {"read": 1, "part": 2},
        {"crash": True},
    ]

    with running(command=_COMMAND, limits=_QUICK) as app:
        id_ = taken(app, scripted(steps, text_pages(2)))
        found = read(app, id_)

    assert page_states(found) == ["done", "failed"]
    assert "parts_not_read" not in found


def test_an_element_ends_as_the_type_it_was_done_with(tmp_path: Path) -> None:
    """What layout calls a part is not yet what it is: a photographed page is laid
    out as a picture and done as text, as its answer says."""
    go = tmp_path / "go"
    steps = [
        {"open": True},
        {"lay": 1, "parts": 1, "type": "figure"},
        {"gate": str(go)},
        {"read": 1, "part": 1, "type": "other"},
        {"done": 1},
        {"finish": True},
    ]

    with running(command=_COMMAND) as app:
        id_ = taken(app, scripted(steps))
        until(app, id_, lambda one: page_states(one) == ["reading"])
        [waiting] = page(app, id_, 1)["elements"]
        go.touch()
        ended = read(app, id_)
        [done] = page(app, id_, 1)["elements"]

    assert waiting["status"] == "waiting"
    assert ended["state"] == "finished"
    assert (done["type"], done["status"]) == ("other", "succeeded")
    assert done["blocks"] == [{"kind": "text", "runs": [{"text": "Part 1 of page 1."}]}]


def test_a_reading_that_ends_before_it_read_anything_keeps_what_was_there(
    tmp_path: Path,
) -> None:
    """Read again, and the process stuck: what the reading before had stays."""
    content = scripted(
        [{"gate": str(tmp_path / "go")}, {"open": True}, *a_page(1), {"finish": True}]
    )

    with running(command=_COMMAND, limits=Limits(silence=5, step=3, margin=0)) as app:
        (tmp_path / "go").touch()
        id_ = taken(app, content)
        first = read(app, id_)
        before = page(app, id_, 1)
        (tmp_path / "go").unlink()  # The next reading tells nothing in time.
        assert post(app, f"/api/documents/{id_}/read").status == 202
        second = read(app, id_)
        after = page(app, id_, 1)

    assert first["state"] == "finished"
    assert second["state"] == "failed"
    assert after == before
    assert page_states(second) == ["done"]
