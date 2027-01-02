"""A document opened with its result (C302): what is answered about it, its page
pictures, and each way it is refused."""

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from avikala_app.shapes import Document, Documents, Page
from opened_support import element, files, pdf, picture, plain_pages, result_of
from webapp_support import Running, running

ROOT = Path(__file__).resolve().parents[3]


def _json(app: Running, path: str) -> Any:
    answer = app.call(path)
    assert answer.status == 200, answer.body
    return json.loads(answer.body)


def _document(app: Running) -> Document:
    """The opened document, once it is no longer being opened."""
    until = time.monotonic() + 30
    while True:
        found = Document.model_validate(_json(app, "/api/documents/opened"))
        if found.state != "opening":
            return found
        assert time.monotonic() < until, "still opening"
        time.sleep(0.05)


def test_an_opened_result_is_a_finished_document(tmp_path: Path) -> None:
    document = pdf(
        [
            "/MediaBox [0 0 595 842]\n%%\n",
            "/MediaBox [0 0 842 595]\n%%\n",
        ]
    )
    elements = [element(1), element(2, status="failed"), element(1, 2)]
    with running(opened=files(tmp_path, document, elements)) as app:
        found = _document(app)
        listed = Documents.model_validate(_json(app, "/api/documents"))

    assert found.model_dump(mode="json", exclude_none=True) == {
        "id": "opened",
        "name": "statement.pdf",
        "source": "opened",
        "state": "finished",
        "revision": 1,
        "changed": [1, 2],
        "pages": [
            {"number": n, "width": w, "height": h, "unit": "point", "state": "done"}
            for n, w, h in [(1, 595, 842), (2, 842, 595)]
        ],
        "findings": {
            "failed": 1,
            "doubtful": 0,
            "does_not_add_up": 0,
            "could_not_be_judged": 0,
        },
        "checks": [
            {"id": "reading", "name": "Every part found was read", "state": "done"},
            {"id": "tables", "name": "Shape of tables", "state": "done"},
            # The result does not say how sure its reader was.
            {
                "id": "unsure_reading",
                "name": "Parts the reader was not sure of",
                "state": "could_not_run",
                "quiet": True,
            },
        ],
        # None is named: it can be.
        "language": {},
    }
    # The opened document stands before the samples.
    assert listed.documents[0].id == "opened"
    assert listed.documents[0].pages == 2
    assert len(listed.documents) == 6


def test_its_pages_hold_what_its_result_holds(tmp_path: Path) -> None:
    elements = [element(1, text="Rent for $x$"), element(1, 2, status="failed")]
    with running(opened=files(tmp_path, plain_pages(2), elements)) as app:
        _document(app)
        first = Page.model_validate(_json(app, "/api/documents/opened/pages/1"))
        second = Page.model_validate(_json(app, "/api/documents/opened/pages/2"))
        missing = app.call("/api/documents/opened/pages/3")

    assert first.elements[0].blocks[0].model_dump(exclude_none=True) == {
        "kind": "text",
        "runs": [{"text": "Rent for "}, {"math": "x"}],
    }
    assert second.elements[0].status == "failed"
    assert missing.status == 404


def test_its_pictures_are_the_pipeline_s_own_at_the_width_asked_for(
    tmp_path: Path,
) -> None:
    with running(opened=files(tmp_path, plain_pages(2), [])) as app:
        _document(app)
        full = app.call("/api/documents/opened/pages/1/image")
        narrow = app.call("/api/documents/opened/pages/2/image?width=200")
        wide = app.call("/api/documents/opened/pages/1/image?width=9000")
        missing = app.call("/api/documents/opened/pages/3/image")

    assert full.status == narrow.status == 200
    assert full.headers["content-type"] == ["image/jpeg"]
    # 595 x 842 points at the pipeline's 200 DPI.
    assert picture(full.body).size == (1653, 2339)
    assert picture(narrow.body).size == (200, 283)
    # No wider than the pipeline draws it.
    assert picture(wide.body).size == (1653, 2339)
    assert missing.status == 404


def test_an_image_is_opened_as_a_page_of_pixels(tmp_path: Path) -> None:
    document = (ROOT / "core/tests/documents/exif-orientation-6.jpg").read_bytes()
    with running(opened=files(tmp_path, document, [], name="photo.jpg")) as app:
        (page,) = _document(app).pages
        shown = picture(app.call("/api/documents/opened/pages/1/image").body)

    assert page.unit == "pixel"
    assert shown.size == (page.width, page.height)


@pytest.mark.parametrize("change", ["gone", "changed"])
def test_a_file_that_is_gone_or_another_is_said_to_be(
    tmp_path: Path, change: str
) -> None:
    document, result = files(tmp_path, plain_pages(1), [element(1)])
    with running(opened=(document, result)) as app:
        _document(app)
        assert app.call("/api/documents/opened/pages/1/image").status == 200
        if change == "gone":
            document.unlink()
        else:
            document.write_bytes(plain_pages(1, width=600))
        answered = app.call("/api/documents/opened/pages/1/image")
        # What was read is kept.
        assert app.call("/api/documents/opened/pages/1").status == 200

    assert answered.status == 410
    assert json.loads(answered.body) == {"error": change}


def _refused(tmp_path: Path, document: bytes, result: bytes) -> tuple[str, str]:
    """The code and message of a document that is not opened."""
    (tmp_path / "statement.pdf").write_bytes(document)
    (tmp_path / "result.json").write_bytes(result)
    opened = (tmp_path / "statement.pdf", tmp_path / "result.json")
    with running(opened=opened) as app:
        found = _document(app)
        listed = Documents.model_validate(_json(app, "/api/documents"))
        assert app.call("/api/documents/opened/pages/1").status == 404
        assert app.call("/api/documents/opened/pages/1/image").status == 404
    assert found.state == "failed"
    assert found.pages == []
    assert found.error
    assert listed.documents[0].error == found.error
    return found.error.code, found.error.message


@pytest.mark.parametrize(
    ("document", "code", "said"),
    [
        (b"a,b\n1,2\n", "unsupported_document_type", "PDF, PNG and JPEG"),
        (b"", "unsupported_document_type", "PDF, PNG and JPEG"),
        (b"%PDF-1.7\nnothing more", "unreadable_document", "password"),
        (plain_pages(501), "too_many_pages", "more than 500 pages"),
    ],
    ids=["text", "empty", "broken", "too many pages"],
)
def test_a_document_that_cannot_be_opened_is_refused(
    tmp_path: Path, document: bytes, code: str, said: str
) -> None:
    result = result_of(plain_pages(1), [])

    found, message = _refused(tmp_path, document, result)

    assert found == code
    assert said in message


@pytest.mark.parametrize(
    ("name", "code", "size", "said"),
    [
        ("statement.pdf", "document_too_large", 100 * 1024**2 + 1, "up to 100 MB"),
        ("result.json", "result_too_large", 64 * 1024**2 + 1, "up to 64 MB"),
    ],
)
def test_a_file_over_its_limit_is_refused_before_it_is_read(
    tmp_path: Path, name: str, code: str, size: int, said: str
) -> None:
    opened = files(tmp_path, plain_pages(1), [])
    # A file of holes, which a reader would find to be nothing it knows: only its
    # size can have it refused as too large.
    os.truncate(tmp_path / name, size)
    with running(opened=opened) as app:
        found = _document(app)

    assert found.error
    assert found.error.code == code
    assert said in found.error.message


@pytest.mark.parametrize(
    ("result", "code", "said"),
    [
        (b"not JSON", "result_invalid", "result.json"),
        (b'{"schema_version": "1.0.0"}', "result_invalid", "pages"),
        (
            result_of(plain_pages(1), [element(1, 1, bounding_box=[1, 0, 0, 1])]),
            "result_invalid",
            "x0 < x1",
        ),
        (result_of(plain_pages(2), []), "result_mismatch", "2 pages"),
        (result_of(plain_pages(1, width=612), []), "result_mismatch", "612"),
    ],
    ids=["no JSON", "no pages", "a box inside out", "pages", "sizes"],
)
def test_a_result_that_is_not_one_of_the_document_is_refused(
    tmp_path: Path, result: bytes, code: str, said: str
) -> None:
    found, message = _refused(tmp_path, plain_pages(1), result)

    assert found == code
    assert said in message


def test_no_text_of_a_result_is_quoted_in_its_refusal(tmp_path: Path) -> None:
    text = "canary: a line of the document"
    result = result_of(plain_pages(1), [element(1, status=text)])

    _, message = _refused(tmp_path, plain_pages(1), result)

    assert "canary" not in message


@pytest.mark.parametrize(
    "name", ["a'canary secret\"", "canary\\'x", "canary's", 'say "canary"']
)
@pytest.mark.parametrize("broken", ["twice", "nowhere"])
def test_no_id_of_a_result_is_quoted_in_its_refusal(
    tmp_path: Path, name: str, broken: str
) -> None:
    """A check of the result as a whole names elements by their IDs, which are
    the file's."""
    elements = [element(1, id=name), element(2, id=name)]
    if broken == "nowhere":
        elements = [element(1, id=name, page=7)]
    result = result_of(plain_pages(1), elements)

    code, message = _refused(tmp_path, plain_pages(1), result)

    assert code == "result_invalid"
    assert ("unique" if broken == "twice" else "not in the document") in message
    assert "canary" not in message, message


def test_a_file_name_that_is_no_text_does_not_stop_the_list(tmp_path: Path) -> None:
    """On Linux a name can be any bytes, which reach Python as lone surrogates."""
    named = tmp_path / "scan-\udcff.pdf"
    result = tmp_path / "result.json"
    result.write_bytes(result_of(plain_pages(1), []))

    with running(opened=(named, result)) as app:
        found = _document(app)
        listed = Documents.model_validate(_json(app, "/api/documents"))

    assert found.name == "scan-\ufffd.pdf"
    assert listed.documents[0].name == found.name
    assert len(listed.documents) > 1
    assert found.error
    assert found.error.code == "unreadable_document"


def test_naming_the_language_of_an_opened_result_replaces_its_own_marks(
    tmp_path: Path,
) -> None:
    hindi = "हमारे देश के हर गाँव में एक पुस्तकालय होना चाहिए ऐसा हम मानते हैं"
    bengali = "আমাদের দেশের প্রতিটি গ্রামে একটি করে পাঠাগার থাকা দরকার বলে মনে করি"
    document, result = files(
        tmp_path,
        plain_pages(1),
        [element(1, text=bengali), element(2, text=hindi)],
    )
    made = json.loads(result.read_bytes())
    own = {
        "check": "language_script",
        "rule": "other_script",
        "kind": "doubtful",
        "page": 1,
        "element": "p1-1",
        "reason": "This part is in Bengali, though the document was said to be in "
        "Hindi.",
    }
    made |= {
        "schema_version": "1.1.0",
        "findings": [own],
        "checks": [{"id": "language_script", "state": "done"}],
    }
    result.write_text(json.dumps(made))
    with running(opened=(document, result)) as app:
        _document(app)
        before = Page.model_validate(_json(app, "/api/documents/opened/pages/1"))
        chosen = app.call(
            "/api/documents/opened/language",
            method="PUT",
            headers=[("Origin", app.origin)],
            body=b'{"language": "bn"}',
        )
        after = _json(app, "/api/documents/opened?since=1")
        named = Page.model_validate(_json(app, "/api/documents/opened/pages/1"))

    assert [mark.element for mark in before.findings] == ["p1-1"]
    assert chosen.status == 204
    assert after["revision"] == 2
    assert after["changed"] == [1]
    assert after["findings"]["doubtful"] == 1
    assert [mark.element for mark in named.findings] == ["p1-2"]
