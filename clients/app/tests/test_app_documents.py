"""``GET /api/documents`` and what a document's pages hold, for the samples, which
open as recordings (C302)."""

import json
from typing import Any

import pytest

from slm_ocr_app.shapes import Document, Documents, Page
from slm_ocr_app.sources.recording import SAMPLES
from webapp_support import Answer, Running, running

_SAMPLES = ["statement", "invoice", "delivery", "report", "report-whole"]


def _json(answer: Answer) -> Any:
    assert answer.status == 200, answer.body
    assert answer.headers["content-type"] == ["application/json"]
    return json.loads(answer.body)


@pytest.fixture(scope="module")
def app() -> Any:
    with running() as served:
        yield served


def test_the_samples_are_listed(app: Running) -> None:
    listed = Documents.model_validate_json(app.call("/api/documents").body)

    assert [document.id for document in listed.documents] == _SAMPLES
    statement = listed.documents[0]
    assert statement.model_dump(mode="json", exclude_none=True) == {
        "id": "statement",
        "name": "statement-march.pdf",
        "source": "recording",
        "made_up": True,
        "state": "finished",
        "read_by": {"recogniser": "none: written by hand", "shape": "two-stage"},
        "pages": 3,
        "findings": {
            "failed": 1,
            "doubtful": 1,
            "does_not_add_up": 2,
            "could_not_be_judged": 1,
        },
        "checks": [
            {"id": "reading", "name": "Every part found was read", "state": "done"},
            {
                "id": "tables",
                "name": "Shape and stated totals of tables",
                "state": "done",
            },
            {"id": "statement", "name": "Balances of a statement", "state": "done"},
        ],
    }


def test_a_sample_is_answered_as_its_file_says(app: Running) -> None:
    answered = _json(app.call("/api/documents/statement"))

    kept = json.loads((SAMPLES / "statement" / "document.json").read_text("utf-8"))
    assert answered == kept
    Document.model_validate(answered)


def test_after_the_revision_a_caller_has_nothing_has_changed(app: Running) -> None:
    assert _json(app.call("/api/documents/statement?since=1"))["changed"] == []
    assert _json(app.call("/api/documents/statement?since=0"))["changed"] == [1, 2, 3]


def test_a_page_of_a_sample_is_answered_as_its_file_says(app: Running) -> None:
    answered = _json(app.call("/api/documents/statement/pages/2"))

    kept = json.loads((SAMPLES / "statement" / "pages" / "2.json").read_text("utf-8"))
    assert answered == kept
    Page.model_validate(answered)


def test_a_sample_s_picture_is_its_file(app: Running) -> None:
    answered = app.call("/api/documents/statement/pages/3/image?width=200")

    assert answered.status == 200
    assert answered.headers["content-type"] == ["image/webp"]
    assert answered.body == (SAMPLES / "statement" / "pages" / "3.webp").read_bytes()


@pytest.mark.parametrize(
    "path",
    [
        "/api/documents/nothing",
        "/api/documents/nothing/pages/1",
        "/api/documents/statement/pages/4",
        "/api/documents/statement/pages/0",
        "/api/documents/statement/pages/one",
        "/api/documents/statement/pages/4/image",
        # Longer than any file's name, and than Python reads as a number.
        "/api/documents/statement/pages/" + "9" * 300,
        "/api/documents/statement/pages/" + "9" * 300 + "/image",
        "/api/documents/statement/pages/" + "9" * 5000,
        "/api/documents/statement/pages/" + "9" * 5000 + "/image",
        "/api/documents/..%2F..%2Fpages/pages/1",
        "/api/documents/statement/pages/1/words",
    ],
)
def test_what_is_not_there_is_said_to_be_missing(app: Running, path: str) -> None:
    assert app.call(path).status == 404


@pytest.mark.parametrize(
    "path",
    [
        "/api/documents/statement?since=-1",
        "/api/documents/statement?since=now",
        "/api/documents/statement/pages/1/image?width=0",
        "/api/documents/statement/pages/1/image?width=1e9",
        "/api/documents/statement/pages/1/image?width=",
    ],
)
def test_a_parameter_that_is_no_count_is_refused(app: Running, path: str) -> None:
    assert app.call(path).status == 400


@pytest.mark.parametrize(
    "path",
    [
        "/api/documents",
        "/api/documents/statement",
        "/api/documents/statement/pages/1",
        "/api/documents/statement/pages/1/image",
    ],
)
def test_each_call_needs_the_key(app: Running, path: str) -> None:
    assert app.call(path, token=None).status == 401
