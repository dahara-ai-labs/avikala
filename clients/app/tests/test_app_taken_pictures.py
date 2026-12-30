"""The pictures of a document as files (#372): one by itself, all of them in a
zip, and the Markdown beside them that links them, cut, named and listed as
``avikala parse --figures`` does it."""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import zipfile
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from avikala.pipeline.figure_files import figure_links, save_figures
from avikala.result import Result
from avikala_app import downloads
from avikala_app.engine import EngineAddress
from certificate import BOXES, EMBLEM, LOGO, PHOTO, certificate, document, parts
from document_support import STANDIN_READING, scripted
from engine_support import standin_engine
from findings_support import answered, change, corrected, opened_document, put
from library_support import post, taken, until
from opened_support import element, files, pdf
from test_app_downloads import download, saved_as
from webapp_support import Answer, Running, running

_NAMES = ["p1-1.png", "p1-3.png", "p1-5.png"]
STANDIN_FILES = str(Path(__file__).with_name("standin_files.py"))


@pytest.fixture
def temporary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temporary folder of the test's own, for the app and its processes."""
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setenv("TMPDIR", str(folder))
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@contextlib.contextmanager
def _opened(written: tuple[Path, Path]) -> Generator[Running]:
    """The app with this document and result, once it has opened them."""
    with running(opened=written) as app:
        opened_document(app)
        yield app


def _zip(answer: Answer) -> dict[str, bytes]:
    assert answer.status == 200, answer.body
    with zipfile.ZipFile(io.BytesIO(answer.body)) as held:
        return {one: held.read(one) for one in held.namelist()}


def _told(answer: Answer) -> Any:
    [said] = answer.headers["avikala-pictures"]
    return json.loads(urllib.parse.unquote(said))


def _picture(app: Running, identifier: str, document: str = "opened") -> Answer:
    return app.call(f"/api/documents/{document}/pictures/{identifier}")


def _colour(data: bytes) -> tuple[int, int, int]:
    image = Image.open(io.BytesIO(data)).convert("RGB")
    found = image.getpixel((image.width // 2, image.height // 2))
    assert isinstance(found, tuple)
    return found[0], found[1], found[2]


def _close(a: tuple[int, int, int], b: tuple[int, int, int]) -> bool:
    return all(abs(x - y) < 6 for x, y in zip(a, b, strict=True))


def _of_the_command(document: Path, result: Path, folder: Path) -> dict[str, bytes]:
    """What ``avikala parse --figures`` writes of the same document."""
    read = Result.model_validate_json(result.read_bytes())
    save_figures(document.read_bytes(), read, folder)
    return {one.name: one.read_bytes() for one in folder.iterdir()}


def test_the_screen_says_how_many_pictures_there_are(tmp_path: Path) -> None:
    with _opened(certificate(tmp_path, pages=2)) as app:
        found = answered(app, "/api/documents/opened/downloads")

    assert found["pictures"] == 6
    assert "pictures_note" not in found
    assert "no_pictures" not in found


def test_the_zip_of_pictures_is_what_the_command_saves(tmp_path: Path) -> None:
    document, result = certificate(tmp_path)
    expected = _of_the_command(document, result, tmp_path / "command")

    with _opened((document, result)) as app:
        made = download(app, "opened", "pictures")

    assert _zip(made) == expected
    assert sorted(expected) == ["figures.json", *_NAMES]
    assert saved_as(made) == "certificate (pictures).zip"
    assert made.headers["content-type"] == ["application/zip"]
    assert _told(made) == {"saved": 3, "of": 3, "not": {}}


def test_the_markdown_beside_the_pictures_links_them_as_the_command_does(
    tmp_path: Path,
) -> None:
    document, result = certificate(tmp_path)
    pictures = _of_the_command(document, result, tmp_path / "command" / "figures")
    read = Result.model_validate_json(result.read_bytes())
    saved = save_figures(document.read_bytes(), read, tmp_path / "again")
    links = figure_links(saved, tmp_path / "again", tmp_path / "text.md")

    with _opened((document, result)) as app:
        made = _zip(download(app, "opened", "markdown_pictures"))
        plain = download(app, "opened", "markdown").body.decode()

    assert sorted(made) == [
        "certificate.md",
        "figures/figures.json",
        *(f"figures/{one}" for one in _NAMES),
    ]
    assert {one: made[f"figures/{one}"] for one in pictures} == pictures
    text = made["certificate.md"].decode()
    assert list(links) == ["p1-1", "p1-3", "p1-5"]
    for name in _NAMES:
        assert f"](figures/{name})" in text
    assert "](" not in plain
    # Nothing but the links differs.
    for name in _NAMES:
        text = text.replace(f"](figures/{name})", "]")
    assert text.count("![") == 0
    assert plain.splitlines()[:3] == text.splitlines()[:3]


def test_one_picture_is_had_by_itself(tmp_path: Path) -> None:
    document, result = certificate(tmp_path, pages=2)
    expected = _of_the_command(document, result, tmp_path / "command")

    with _opened((document, result)) as app:
        made = [_picture(app, one) for one in ("p1-1", "p1-3", "p2-5")]
        title = _picture(app, "p1-2")
        nothing = _picture(app, "p9-9")

    assert [one.status for one in made] == [200, 200, 200]
    assert [saved_as(one) for one in made] == [
        "certificate (page 1, picture 1).png",
        "certificate (page 1, picture 2).png",
        "certificate (page 2, picture 3).png",
    ]
    assert [one.headers["content-type"] for one in made] == [["image/png"]] * 3
    assert [one.body for one in made] == [
        expected[one] for one in ("p1-1.png", "p1-3.png", "p2-5.png")
    ]
    colours = [_colour(one.body) for one in made]
    assert all(map(_close, colours, [LOGO, PHOTO, EMBLEM]))
    assert (title.status, nothing.status) == (404, 404)


def test_no_name_is_made_of_what_was_read(tmp_path: Path) -> None:
    found = parts()
    found[0]["id"] = "../../Specimen certificate"
    found[2]["text"] = "Awarded/to:nobody"
    document, result = files(
        tmp_path, certificate(tmp_path)[0].read_bytes(), found, "what? a:b.pdf"
    )

    with _opened((document, result)) as app:
        made = download(app, "opened", "markdown_pictures")
        one = _picture(app, "p1-3")

    assert saved_as(made) == "what- a-b (with pictures).zip"
    assert saved_as(one) == "what- a-b (page 1, picture 2).png"
    names = sorted(_zip(made))
    assert "what- a-b.md" in names
    assert all(".." not in one and "Specimen" not in one for one in names)


@pytest.mark.parametrize(
    ("limit", "value", "why"),
    [
        ("PICTURE_BYTES", 2000, "the document's pictures would be over 2,000 bytes"),
        ("PICTURE_TIME", 0.0, "there was not the time for it"),
    ],
)
def test_what_a_limit_leaves_out_is_named_and_said(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    limit: str,
    value: float,
    why: str,
) -> None:
    monkeypatch.setattr(downloads, limit, value)

    with _opened(certificate(tmp_path, pages=4)) as app:
        made = download(app, "opened", "markdown_pictures")
        alone = download(app, "opened", "pictures")

    held = _zip(made)
    listed = json.loads(held["figures/figures.json"])
    saved, left = len(listed["figures"]), len(listed["not_saved"])
    assert saved + left == 12
    assert left > 0
    assert _told(made) == _told(alone) == {"saved": saved, "of": 12, "not": {why: left}}
    assert sorted(one for one in held if one.endswith(".png")) == sorted(
        f"figures/{one['file']}" for one in listed["figures"]
    )
    text = held["certificate.md"].decode()
    said = f"{saved} of 12 pictures are in the folder figures; figures.json there"
    assert said in text


def test_the_markdown_beside_the_pictures_holds_the_corrections(
    tmp_path: Path,
) -> None:
    was = "Awarded to nobody at all."
    with _opened(certificate(tmp_path)) as app:
        status, _ = put(app, corrected(app, change("p1-4", was, "Awarded to you.")))
        assert status == 200
        made = download(app, "opened", "markdown_pictures")
        as_read = download(app, "opened", "markdown_pictures", "?as_read=1")

    changed, read = _zip(made), _zip(as_read)
    assert "Awarded to you." in changed["certificate.md"].decode()
    assert saved_as(as_read) == "certificate (as read) (with pictures).zip"
    text = read["certificate (as read).md"].decode()
    assert was in text
    assert "Awarded to you." not in text
    assert "](figures/p1-1.png)" in text


def test_a_document_read_here_gives_its_pictures(tmp_path: Path) -> None:
    steps = [
        {"open": True},
        {"elements": parts()},
        {"done": 1},
        {"finish": True},
    ]
    content = scripted(steps, document())
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url, named=True),
            command=(sys.executable, STANDIN_READING),
            folder=tmp_path / "kept",
        ) as app,
    ):
        id_ = taken(app, content, "certificate.pdf")
        until(app, id_, lambda found: found["state"] == "finished")
        found = answered(app, f"/api/documents/{id_}/downloads")
        made = _zip(download(app, id_, "pictures"))
        one = _picture(app, "p1-5", id_)

    assert found["pictures"] == 3
    assert sorted(made) == ["figures.json", *_NAMES]
    assert one.body == made["p1-5.png"]
    assert _close(_colour(one.body), EMBLEM)


def test_of_a_sample_the_screen_says_why_there_are_no_pictures_to_take() -> None:
    with running() as app:
        found = answered(app, "/api/documents/statement/downloads")
        one = _picture(app, "p1-1", "statement")
        made = download(app, "statement", "pictures")

    assert found["no_pictures"] == "A sample holds only pictures of its pages."
    assert found["pictures"] == 0
    assert one.status == 404
    assert made.status == 404


def test_a_document_without_pictures_is_offered_none(tmp_path: Path) -> None:
    written = files(tmp_path, pdf(["/MediaBox [0 0 100 100]\n%%\n"]), [element(1)])

    with _opened(written) as app:
        found = answered(app, "/api/documents/opened/downloads")

    assert found["pictures"] == 0
    assert "no_pictures" not in found


def test_a_file_that_has_changed_since_it_was_read_gives_no_picture(
    tmp_path: Path, temporary: Path
) -> None:
    document, result = certificate(tmp_path)

    with running(opened=(document, result), folder=tmp_path / "kept") as app:
        opened_document(app)
        assert _picture(app, "p1-1").status == 200
        document.write_bytes(document.read_bytes() + b"\n% more")
        made = [_picture(app, "p1-1"), download(app, "opened", "pictures")]
        assert list(temporary.iterdir()) == []

    assert all(one.status >= 400 for one in made)


def test_a_picture_is_given_to_no_one_without_the_key(tmp_path: Path) -> None:
    path = "/api/documents/opened/pictures/p1-1"
    with _opened(certificate(tmp_path)) as app:
        statuses = [
            app.call(path, token=None).status,
            app.call(path, headers=[("Origin", "http://evil.example")]).status,
            app.call(path, host="evil.example").status,
        ]

    assert statuses == [401, 403, 421]


def test_a_picture_that_is_the_whole_page_is_taken_whole(tmp_path: Path) -> None:
    page = "/MediaBox [0 0 100 100]\n%%\n1 0 0 rg 0 0 100 100 re f"
    whole = element(
        1, type="figure", layout_label="image", bounding_box=[0, 0, 1, 1], text=""
    )
    with _opened(files(tmp_path, pdf([page]), [whole])) as app:
        made = _picture(app, "p1-1")

    assert made.status == 200
    image = Image.open(io.BytesIO(made.body))
    assert image.width == image.height > 200
    assert len(BOXES) == 3


def _photograph() -> bytes:
    """A photographed page, drawn: grey paper with a red block near its top
    right."""
    image = Image.new("RGB", (400, 600), (200, 200, 195))
    image.paste((204, 34, 34), (280, 30, 360, 90))
    written = io.BytesIO()
    image.save(written, format="JPEG", quality=95)
    return written.getvalue()


@pytest.mark.parametrize(
    ("content", "name", "box", "size"),
    [
        (_photograph(), "photo.jpg", [0.7, 0.05, 0.9, 0.15], (80, 60)),
        # Turned a quarter: the block at the top left of the sheet is at the top
        # right of the page as it is shown.
        (
            pdf(
                [
                    "/MediaBox [0 0 600 400] /Rotate 90\n%%\n"
                    "0.8 0.133 0.133 rg 30 280 60 80 re f"
                ]
            ),
            "turned.pdf",
            [0.7, 0.05, 0.9, 0.15],
            None,
        ),
    ],
    ids=["photographed", "turned"],
)
def test_a_picture_is_cut_from_the_page_as_it_is_shown(
    tmp_path: Path,
    content: bytes,
    name: str,
    box: list[float],
    size: tuple[int, int] | None,
) -> None:
    logo = element(
        1,
        type="page_header",
        layout_label="header_image",
        bounding_box=box,
        text="",
    )
    with _opened(files(tmp_path, content, [logo], name)) as app:
        made = _picture(app, "p1-1")

    assert made.status == 200
    assert _close(_colour(made.body), (204, 34, 34))
    cut = Image.open(io.BytesIO(made.body)).convert("RGB")
    # The block fills what is cut.
    edge = cut.getpixel((2, cut.height // 2))
    assert isinstance(edge, tuple)
    assert edge[0] > 170
    assert edge[1] < 80
    if size:
        assert cut.size == size


def test_a_page_that_takes_too_long_to_draw_ends_the_process_and_leaves_nothing(
    tmp_path: Path, temporary: Path
) -> None:
    # The first page's pictures are cut and written before the second is drawn.
    said: list[str] = []

    with running(
        opened=certificate(tmp_path, pages=2),
        folder=tmp_path / "kept",
        files_command=(sys.executable, "-P", STANDIN_FILES),
        files_time_limit=8.0,
        say=said.append,
    ) as app:
        opened_document(app)
        made = [
            download(app, "opened", "pictures"),
            download(app, "opened", "markdown_pictures"),
            _picture(app, "p2-1"),
        ]
        plain = download(app, "opened", "markdown")
        one = _picture(app, "p1-1")
        # Nothing of the document is left on the disk, while the app runs.
        assert list(temporary.iterdir()) == []

    for answer in made:
        assert answer.status == 503
        assert json.loads(answer.body) == {
            "error": "It could not be made: it took too long."
        }
        assert "content-disposition" not in answer.headers
    assert plain.status == 200
    assert "Awarded to nobody at all." in plain.body.decode()
    assert one.status == 200
    assert list(temporary.iterdir()) == []
    assert any("the files were not made" in line for line in said)


_KINDS = (
    "markdown",
    "xlsx",
    "csv",
    "json",
    "corrections",
    "pictures",
    "markdown_pictures",
)
_TABLE = (
    "<table><tr><th>Item</th><th>Amount</th></tr>"
    "<tr><td>Tea</td><td>2</td></tr></table>"
)


def _with_a_table(folder: Path) -> tuple[Path, Path]:
    """The certificate with a table, of which a cell can be changed."""
    table = element(
        6,
        type="table",
        layout_label="table",
        bounding_box=[0.1, 0.6, 0.9, 0.8],
        text=_TABLE,
        text_format="html",
    )
    return files(folder, document(), [*parts(), table], "certificate.pdf")


def _clear(folder: Path) -> None:
    """What a system does that clears old temporary files."""
    for one in folder.iterdir():
        if one.is_dir():
            shutil.rmtree(one)
        else:
            one.unlink()


def _all_of(app: Running) -> dict[str, int]:
    """The status of everything that the files process is asked for."""
    asked = {kind: download(app, "opened", kind).status for kind in _KINDS}
    asked["offer"] = app.call("/api/documents/opened/downloads").status
    asked["check"] = app.call("/api/documents/opened/corrections/checked").status
    asked["picture"] = _picture(app, "p1-1").status
    return asked


def test_clearing_the_temporary_files_while_the_app_runs_stops_nothing(
    tmp_path: Path, temporary: Path
) -> None:
    with running(opened=_with_a_table(tmp_path), folder=tmp_path / "kept") as app:
        opened_document(app)
        status, _ = put(app, corrected(app, change("p1-6", "2", "3", row=2, column=2)))
        assert status == 200
        before = _all_of(app)
        _clear(temporary)
        after = _all_of(app)
        assert list(temporary.iterdir()) == []

    assert before == after == dict.fromkeys(before, 200)


def test_where_no_temporary_folder_can_be_made_only_the_pictures_say_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with running(opened=_with_a_table(tmp_path), folder=tmp_path / "kept") as app:
        opened_document(app)
        status, _ = put(app, corrected(app, change("p1-6", "2", "3", row=2, column=2)))
        assert status == 200
        monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "not there"))
        made = _all_of(app)
        said = [
            download(app, "opened", "pictures"),
            download(app, "opened", "markdown_pictures"),
            _picture(app, "p1-1"),
        ]

    refused = {"pictures", "markdown_pictures", "picture"}
    assert made == {kind: 503 if kind in refused else 200 for kind in made}
    for answer in said:
        assert json.loads(answer.body) == {
            "error": "It could not be made: there is no temporary folder to cut "
            "the pictures in."
        }


def test_an_app_stopped_while_pictures_are_cut_leaves_none_of_them(
    tmp_path: Path, temporary: Path
) -> None:
    def cut() -> list[Path]:
        return list(temporary.rglob("*.png"))

    with ThreadPoolExecutor(1) as other:
        with running(
            opened=certificate(tmp_path, pages=2),
            folder=tmp_path / "kept",
            files_command=(sys.executable, "-P", STANDIN_FILES),
        ) as app:
            opened_document(app)
            asked = other.submit(download, app, "opened", "pictures")
            until = time.monotonic() + 60
            while not cut():
                assert time.monotonic() < until, "no picture was cut"
                time.sleep(0.05)
        # The app is gone; what was asked of it ends one way or another.
        with contextlib.suppress(Exception):
            asked.result(timeout=30)

    assert cut() == []
    assert list(temporary.iterdir()) == []


def test_more_pictures_on_a_page_than_it_may_give_are_named_with_why(
    tmp_path: Path,
) -> None:
    content = pdf(["/MediaBox [0 0 600 800]\n%%\n0 g 10 10 580 780 re f"])
    small = [
        element(
            number,
            type="figure",
            layout_label="image",
            bounding_box=[0.05 + 0.008 * number, 0.1, 0.055 + 0.008 * number, 0.11],
            text="",
        )
        for number in range(1, 103)
    ]
    with _opened(files(tmp_path, content, small)) as app:
        found = answered(app, "/api/documents/opened/downloads")
        made = download(app, "opened", "pictures")

    # The row promises no more than a file will hold.
    assert found["pictures"] == 100
    assert found["pictures_note"] == (
        "At most 100 of the 102 pictures can be taken: a page may give 100 and a "
        "document 2,000. The rest are named in figures.json, with why."
    )
    assert _told(made) == {
        "saved": 100,
        "of": 102,
        "not": {"the page has more than 100 figures": 2},
    }


_UNREAD = "not read: the reading ended before this part was read"


def test_of_a_stopped_reading_only_the_pictures_that_the_text_shows_are_taken(
    tmp_path: Path,
) -> None:
    steps = [
        {"open": True},
        {"elements": parts(), "read": ["p1-1", "p1-2", "p1-3"]},
        {"gate": str(tmp_path / "never")},
    ]
    with (
        standin_engine() as engine,
        running(
            EngineAddress(engine.url, named=True),
            command=(sys.executable, STANDIN_READING),
            folder=tmp_path / "kept",
        ) as app,
    ):
        id_ = taken(app, scripted(steps, document()), "certificate.pdf")
        until(
            app,
            id_,
            lambda found: found["state"] == "reading" and found["revision"] > 3,
        )
        for _ in range(600):
            page = answered(app, f"/api/documents/{id_}/pages/1")
            if [one["status"] for one in page["elements"]].count("succeeded") == 3:
                break
            time.sleep(0.02)
        assert post(app, f"/api/documents/{id_}/stop").status == 200
        until(app, id_, lambda found: found["state"] == "stopped")
        found = answered(app, f"/api/documents/{id_}/downloads")
        alone = download(app, id_, "pictures")
        beside = _zip(download(app, id_, "markdown_pictures"))
        unread = _picture(app, "p1-5", id_)

    assert found["pictures"] == 2
    assert unread.status == 404
    held = _zip(alone)
    assert sorted(held) == ["figures.json", "p1-1.png", "p1-3.png"]
    listed = json.loads(held["figures.json"])
    assert listed["not_saved"] == [{"element_id": "p1-5", "page": 1, "reason": _UNREAD}]
    assert _told(alone) == {"saved": 2, "of": 3, "not": {_UNREAD: 1}}
    [name] = [one for one in beside if one.endswith(".md")]
    text = beside[name].decode()
    assert "A part of page 1 was not read." in text
    assert "figures/p1-5.png" not in text
    assert "figures/p1-1.png" in text


def _leftover(
    temporary: Path, name: str, *files: str, age: float = 7200, mode: int = 0o700
) -> Path:
    """A folder in the temporary folder with these files, made and last written
    ``age`` seconds ago."""
    folder = temporary / name
    folder.mkdir()
    for one in files:
        (folder / one).parent.mkdir(exist_ok=True)
        (folder / one).write_bytes(b"something")
    then = time.time() - age
    for one in [*folder.rglob("*"), folder]:
        os.utime(one, (then, then), follow_symlinks=False)
    folder.chmod(mode)
    return folder


def _start_and_stop(tmp_path: Path) -> None:
    with running(folder=tmp_path / "kept"):
        pass


@pytest.fixture
def gone() -> int:
    """The ID of a process that has ended."""
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


@pytest.mark.skipif(sys.platform == "win32", reason="not swept on Windows")
@pytest.mark.parametrize(
    "files",
    [
        (),
        ("figures.json", "p1-1.png", "p12-30.png"),
        ("figures/figures.json", "figures/p1-1.png"),
    ],
    ids=["empty", "pictures", "beside-markdown"],
)
def test_a_start_removes_what_an_app_killed_while_it_cut_left_behind(
    tmp_path: Path, temporary: Path, gone: int, files: tuple[str, ...]
) -> None:
    left = _leftover(temporary, f"avikala-pictures-{gone}-a1b2c3d4", *files)

    _start_and_stop(tmp_path)

    assert not left.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="not swept on Windows")
@pytest.mark.parametrize(
    ("name", "files", "age", "mode"),
    [
        # A person's own folder, whose name fits.
        ("avikala-pictures-2024-holidays", ("beach.jpg",), 7200, 0o700),
        ("avikala-pictures-{gone}-a1b2c3d4", ("p1-1.png",), 60, 0o700),
        ("avikala-pictures-{gone}-a1b2c3d4", ("p1-1.png",), 7200, 0o755),
        ("avikala-pictures-{gone}-a1b2c3d4", ("p1-1.png", "notes.txt"), 7200, 0o700),
        ("avikala-pictures-{gone}-a1b2c3d4", ("other/p1-1.png",), 7200, 0o700),
        ("avikala-pictures-{gone}-a1b2c3d4", ("figures/a.txt",), 7200, 0o700),
        ("avikala-pictures-{gone}-a1b2c3d4", ("figures/x/p1-1.png",), 7200, 0o700),
        ("avikala-pictures-notes", ("p1-1.png",), 7200, 0o700),
        ("avikala-pictures-{gone}-a1b2c3d4 copy", ("p1-1.png",), 7200, 0o700),
        ("my-avikala-pictures-{gone}-a1b2c3d4", ("p1-1.png",), 7200, 0o700),
        ("avikala-pictures-{here}-a1b2c3d4", ("p1-1.png",), 7200, 0o700),
    ],
    ids=[
        "a-persons-own",
        "young",
        "open-to-others",
        "holds-a-file-of-another",
        "holds-a-folder-of-another",
        "figures-holds-another",
        "figures-holds-a-folder",
        "no-process-in-its-name",
        "a-longer-name",
        "another-start",
        "of-a-process-that-runs",
    ],
)
def test_a_start_leaves_what_it_is_not_sure_of(
    tmp_path: Path,
    temporary: Path,
    gone: int,
    name: str,
    files: tuple[str, ...],
    age: float,
    mode: int,
) -> None:
    named = name.format(gone=gone, here=os.getpid())
    if "figures/x/p1-1.png" in files:
        (temporary / named / "figures").mkdir(parents=True)
    kept = temporary / named
    kept.mkdir(exist_ok=True)
    for one in files:
        (kept / one).parent.mkdir(parents=True, exist_ok=True)
        (kept / one).write_bytes(b"something")
    then = time.time() - age
    for one in [*kept.rglob("*"), kept]:
        os.utime(one, (then, then))
    kept.chmod(mode)

    _start_and_stop(tmp_path)

    assert all((kept / one).read_bytes() == b"something" for one in files)


@pytest.mark.skipif(sys.platform == "win32", reason="not swept on Windows")
def test_a_start_follows_no_link(tmp_path: Path, temporary: Path, gone: int) -> None:
    elsewhere = _leftover(tmp_path, "elsewhere", "p1-1.png")
    link = temporary / f"avikala-pictures-{gone}-linked00"
    link.symlink_to(elsewhere)
    holding = _leftover(temporary, f"avikala-pictures-{gone}-holding0")
    (holding / "p1-1.png").symlink_to(elsewhere / "p1-1.png")
    then = time.time() - 7200
    os.utime(holding / "p1-1.png", (then, then), follow_symlinks=False)
    os.utime(holding, (then, then))
    file = temporary / f"avikala-pictures-{gone}-afile000"
    file.write_text("a file")

    _start_and_stop(tmp_path)

    assert link.is_symlink()
    assert (holding / "p1-1.png").is_symlink()
    assert file.read_text() == "a file"
    assert (elsewhere / "p1-1.png").read_bytes() == b"something"


@pytest.mark.skipif(sys.platform == "win32", reason="not swept on Windows")
def test_the_folder_that_pictures_are_cut_into_says_which_app_made_it(
    tmp_path: Path, temporary: Path
) -> None:
    with running(
        opened=certificate(tmp_path, pages=2),
        folder=tmp_path / "kept",
        files_command=(sys.executable, "-P", STANDIN_FILES),
        files_time_limit=8.0,
    ) as app:
        opened_document(app)
        with ThreadPoolExecutor(1) as other:
            asked = other.submit(download, app, "opened", "pictures")
            until = time.monotonic() + 60
            while not (found := list(temporary.iterdir())):
                assert time.monotonic() < until, "no folder was made"
                time.sleep(0.02)
            [folder] = found
            assert re.fullmatch(
                rf"avikala-pictures-{os.getpid()}-[a-z0-9_]{{8}}", folder.name
            )
            assert asked.result().status == 503
