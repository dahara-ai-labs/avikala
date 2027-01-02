"""The Word file and the web page of a document (#386), as the app gives them:
core's writers, given the elements with the corrections in them, the findings and
checks, the pictures, and the lines that the Markdown says of the file. The text
of a document is untrusted, and runs nothing in one and opens nothing in the
other."""

import hashlib
import html
import io
import json
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any, Literal
from xml.etree import ElementTree

import pytest

from avikala.result import Result
from avikala_app.files import Asked, Taken, document, taken
from avikala_app.shapes import Gaps, UnreadPart
from avikala_app.taken_pictures import Source
from certificate import certificate
from findings_support import (
    answered,
    change,
    corrected,
    looked_at,
    opened_document,
    put,
)
from opened_support import element, files, pdf, plain_pages
from test_app_downloads import download, offered, saved_as
from webapp_support import Answer, Running, running

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "html": "text/html; charset=utf-8",
}
_KINDS: tuple[Literal["docx", "html"], ...] = ("docx", "html")


def _words_of_word(data: bytes) -> str:
    """The text of a Word file, a line for each paragraph."""
    with zipfile.ZipFile(io.BytesIO(data)) as held:
        root = ElementTree.fromstring(held.read("word/document.xml"))  # noqa: S314 - ours
    return "\n".join(
        "".join(run.text or "" for run in paragraph.iter(f"{_W}t"))
        for paragraph in root.iter(f"{_W}p")
    )


def _words_of_page(data: bytes) -> str:
    """The text of a web page, a line for each block."""
    body = data.decode().partition("<body>")[2]
    body = re.sub(r"</(p|h\d|li|tr|caption|pre|div|figure)>|<br>", "\n", body)
    return html.unescape(re.sub(r"<[^>]*>", "", body))


def words_of(kind: str, data: bytes) -> str:
    return _words_of_word(data) if kind == "docx" else _words_of_page(data)


def _both(app: Running, name: str = "opened", rest: str = "") -> dict[str, Answer]:
    return {kind: download(app, name, kind, rest) for kind in _KINDS}


def test_both_files_of_a_document_are_had_with_its_pictures(tmp_path: Path) -> None:
    with running(opened=certificate(tmp_path)) as app:
        opened_document(app)
        made = _both(app)
        found = offered(app, "opened")

    assert "no_document" not in found
    for kind, one in made.items():
        assert one.status == 200, one.body
        assert one.headers["content-type"] == [_TYPES[kind]]
        assert saved_as(one) == f"certificate.{kind}"
        assert one.headers["x-content-type-options"] == ["nosniff"]
        [told] = one.headers["avikala-pictures"]
        assert "%22saved%22%3A%203" in told
    assert made["html"].body.count(b'src="data:image/png;base64,') == 3
    with zipfile.ZipFile(io.BytesIO(made["docx"].body)) as held:
        assert len([one for one in held.namelist() if "media/" in one]) == 3


def test_the_files_say_at_their_top_what_the_markdown_says(tmp_path: Path) -> None:
    elements = [
        element(1, type="paragraph", text="A line that was read."),
        element(2, status="failed"),
    ]
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        opened_document(app)
        markdown = download(app, "opened", "markdown").body.decode()
        made = _both(app)

    head = markdown.partition("\n\n")[0]
    lines = [one[2:] for one in head.split("\n") if one.startswith("> ")]
    assert "1 part was not read, on page 1." in lines
    for kind, one in made.items():
        said = words_of(kind, one.body)
        for line in lines:
            # But that a part is named by what it is, not by its identifier.
            named = line.replace("\\", "").replace("part p1-2", "paragraph")
            assert named in said, (kind, named)
        assert "This part of page 1 was not read." in said


def words_of_both(app: Running) -> dict[str, str]:
    """The words of the Word file and of the web page of the opened document."""
    return {kind: words_of(kind, one.body) for kind, one in _both(app).items()}


def _save(app: Running, *entries: dict[str, Any]) -> None:
    status, said = put(app, corrected(app, *entries))
    assert status == 200, said


def _fixed(app: Running) -> None:
    """One word put right, and the part that was not read typed."""
    _save(
        app,
        change("p1-1", read="Totl of the year.", now="Total of the year."),
        change("p1-2", read="", now="Typed in by hand."),
    )


def test_corrections_are_in_both_and_as_read_holds_nothing_typed(
    tmp_path: Path,
) -> None:
    elements = [
        element(1, type="paragraph", text="Totl of the year."),
        element(2, type="paragraph", status="failed"),
    ]
    with running(
        opened=files(tmp_path, plain_pages(1), elements), folder=tmp_path / "kept"
    ) as app:
        opened_document(app)
        _fixed(app)
        changed = _both(app)
        read = _both(app, rest="?as_read=1")

    for kind, one in changed.items():
        said = words_of(kind, one.body)
        assert "With your 2 changes." in said
        assert "Total of the year." in said
        assert "Typed in by hand." in said
        assert "Typed by you: this part was not read." in said
        assert "Totl" not in said
    for kind, one in read.items():
        assert saved_as(one) == f"statement (as read).{kind}"
        said = words_of(kind, one.body)
        assert "Totl of the year." in said
        assert "As read: your 2 changes are not in it." in said
        assert "Typed in by hand." not in said
        assert "Total of the year." not in said
        assert "Typed by you" not in said
        assert b"Typed in by hand" not in one.body


def test_a_table_put_right_is_a_table_in_both(tmp_path: Path) -> None:
    table = (
        "<table><tr><th>Item</th><th>Sum</th></tr>"
        "<tr><td>Tea</td><td>4</td></tr><tr><td>Total</td><td>4</td></tr></table>"
    )
    elements = [element(1, type="table", text=table, text_format="html")]
    with running(
        opened=files(tmp_path, plain_pages(1), elements), folder=tmp_path / "kept"
    ) as app:
        opened_document(app)
        _save(app, change("p1-1", read="Tea", now="Coffee", row=2, column=1))
        made = _both(app)

    assert b'dir="auto">Coffee</td>' in made["html"].body
    with zipfile.ZipFile(io.BytesIO(made["docx"].body)) as held:
        written = held.read("word/document.xml").decode()
    assert "<w:tbl>" in written
    assert "Coffee" in written


def test_an_answered_mark_is_said_in_both(tmp_path: Path) -> None:
    table = (
        "<table><tr><th>Item</th><th>Amount</th></tr><tr><td>a</td><td>10.00</td>"
        "</tr><tr><td>b</td><td>20.00</td></tr><tr><td>Total</td><td>35.00</td></tr>"
        "</table>"
    )
    elements = [element(1, type="table", text=table, text_format="html")]
    with running(
        opened=files(tmp_path, plain_pages(1), elements), folder=tmp_path / "kept"
    ) as app:
        opened_document(app)
        found = answered(app, "/api/documents/opened/pages/1")["findings"]
        [sum_] = [one for one in found if one["kind"] == "does_not_add_up"]
        _save(app, looked_at(sum_["id"]))
        made = _both(app)

    for kind, one in made.items():
        assert "Left as read by you, page 1" in words_of(kind, one.body)


_HOSTILE = [
    "<script>fetch('http://evil.example')</script>",
    '<img src="x" onerror="alert(1)">',
    "[click](javascript:alert(1))",
    '=HYPERLINK("http://evil.example")',
    '{ DDEAUTO "cmd" "/c calc" }',
    '</w:t></w:r><w:fldSimple w:instr="INCLUDEPICTURE x"/>',
    "\x00\x01\ufffe end",
    "right\u202eto left",
]


def test_hostile_text_runs_nothing_and_opens_nothing(tmp_path: Path) -> None:
    elements = [
        element(at, type="paragraph", text=text) for at, text in enumerate(_HOSTILE, 1)
    ]
    elements.append(
        element(
            20,
            type="table",
            text=(
                "<table><tr><td>&lt;script&gt;</td>"
                "<td>&lt;a href=x&gt;</td></tr></table>"
            ),
            text_format="html",
        )
    )
    written = files(tmp_path, plain_pages(1), elements)
    renamed = written[0].with_name("odd & <name>.pdf")
    shutil.copy(written[0], renamed)
    with running(opened=(renamed, written[1])) as app:
        opened_document(app)
        made = _both(app)

    page = made["html"].body.decode()
    assert "<script" not in page
    assert "<img" not in page
    assert 'onerror="' not in page
    assert "href" not in page.replace("&lt;a href=x&gt;", "")
    assert "<title>odd &amp; &lt;name&gt;.pdf</title>" in page
    assert "default-src 'none'" in page
    with zipfile.ZipFile(io.BytesIO(made["docx"].body)) as held:
        for part in held.namelist():
            if not part.endswith((".xml", ".rels")):
                continue
            text = held.read(part).decode()
            ElementTree.fromstring(held.read(part))  # noqa: S314 - ours
            assert 'TargetMode="External"' not in text, part
            assert "<w:fldSimple" not in text, part
            assert "<w:instrText" not in text, part
            assert "<w:fldChar" not in text, part
            assert "vbaProject" not in text, part
    for one in made.values():
        assert "\u202e".encode() not in one.body


def test_a_sample_s_files_say_that_its_pictures_are_not_in_them() -> None:
    with running() as app:
        made = _both(app, "report")

    for kind, one in made.items():
        assert one.status == 200, one.body
        assert "avikala-pictures" not in one.headers
        said = words_of(kind, one.body)
        assert "a sample holds only pictures of its pages." in said
    assert b"data:image" not in made["html"].body


def _taken(folder: Path, content: dict[str, Any], **more: Any) -> Taken:
    data = json.dumps(content, ensure_ascii=False).encode()
    Result.model_validate_json(data)
    path = folder / "result.json"
    path.write_bytes(data)
    given: dict[str, Any] = {
        "do": "file",
        "result": str(path),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "document": f"sha256:{'d' * 64}",
        "name": "scan.pdf",
    }
    found = taken(Asked(**(given | more)))
    assert found is not None
    return found


def _result(pages: int, elements: list[dict[str, Any]]) -> dict[str, Any]:
    sizes = [
        {"number": number, "width": 600, "height": 800, "unit": "point"}
        for number in range(1, pages + 1)
    ]
    return {
        "schema_version": "1.1.0",
        "pages": sizes,
        "markdown": "",
        "elements": elements,
    }


def test_text_read_from_the_right_is_set_so_in_both(tmp_path: Path) -> None:
    urdu = "ہمارے ملک کے ہر گاؤں میں ایک کتب خانہ ہونا چاہیے"
    elements = [element(1, type="paragraph", text=urdu)]
    found = _taken(tmp_path, _result(1, elements), language="ur")

    _, page = document(found, "html", as_read=False)
    _, word = document(found, "docx", as_read=False)

    assert b'<html lang="ur">' in page
    assert f'<p dir="auto">{urdu}</p>'.encode() in page
    with zipfile.ZipFile(io.BytesIO(word)) as held:
        written = held.read("word/document.xml").decode()
    assert "<w:bidi/>" in written
    assert 'w:bidi="ur-IN"' in written


@pytest.mark.parametrize("kind", _KINDS)
def test_five_hundred_pages_are_within_the_limits(
    tmp_path: Path, kind: Literal["docx", "html"]
) -> None:
    rows = "".join(
        f"<tr><td>Entry {row}</td><td>{row}.00</td></tr>" for row in range(20)
    )
    elements: list[dict[str, Any]] = []
    for page in range(1, 501):
        elements += [
            element(1, page, type="paragraph", text="Words of a page. " * 40),
            element(
                2, page, type="table", text=f"<table>{rows}</table>", text_format="html"
            ),
        ]
    found = _taken(tmp_path, _result(500, elements))

    began = time.monotonic()
    _, content = document(found, kind, as_read=False)

    assert time.monotonic() - began < 60
    assert len(content) < 320 * 1024**2
    assert "Page 500" in words_of(kind, content)


def _source(path: Path, folder: Path, **limits: Any) -> Source:
    folder.mkdir()
    given: dict[str, Any] = {
        "path": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "max_document_bytes": 10**8,
        "max_pages": 500,
        "max_bytes": 10**8,
        "max_seconds": 60.0,
        "folder": str(folder),
    }
    return Source(**(given | limits))


@pytest.mark.parametrize("kind", _KINDS)
def test_pictures_past_their_room_are_left_out_and_said(
    tmp_path: Path, kind: Literal["docx", "html"]
) -> None:
    written, read = certificate(tmp_path)
    source = _source(written, tmp_path / "cut", max_bytes=1)
    found = _taken(tmp_path, json.loads(read.read_bytes()), pictures=source)

    told, content = document(found, kind, as_read=False)

    said = words_of(kind, content)
    assert "0 of 3 pictures are in this file. Not in it: 3 (" in said
    pictures = told["pictures"]
    assert isinstance(pictures, dict)
    assert pictures["saved"] == 0
    assert pictures["of"] == 3


@pytest.mark.parametrize("kind", _KINDS)
def test_no_picture_is_cut_of_a_part_that_was_not_read(
    tmp_path: Path, kind: Literal["docx", "html"]
) -> None:
    written = tmp_path / "scan.pdf"
    written.write_bytes(pdf(["/MediaBox [0 0 600 800]\n%%\n0 0 600 800 re f"]))
    gaps = Gaps(
        parts=[UnreadPart(page=1, id="p1-2", type="figure", box=(0.1, 0.5, 0.9, 0.9))]
    )
    found = _taken(
        tmp_path,
        _result(1, [element(1, type="paragraph", text="A line.")]),
        pictures=_source(written, tmp_path / "cut"),
        gaps=gaps.model_dump(),
    )

    told, content = document(found, kind, as_read=False)

    assert b"data:image" not in content
    assert told["pictures"] == {
        "saved": 0,
        "of": 1,
        "not": {"not read: the reading ended before this part was read": 1},
    }
