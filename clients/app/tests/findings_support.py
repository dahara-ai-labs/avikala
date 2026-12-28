"""What the tests of findings and corrections share: the app over a document and a
result written here, and the calls about them."""

import json
import time
from typing import Any

from slm_ocr_app.shapes import Document, Page
from webapp_support import Running


def answered(app: Running, path: str) -> Any:
    answer = app.call(path)
    assert answer.status == 200, (answer.status, answer.body)
    return json.loads(answer.body)


def opened_document(app: Running) -> Document:
    """The opened document, once it is no longer being opened."""
    until = time.monotonic() + 60
    while True:
        found = Document.model_validate(answered(app, "/api/documents/opened"))
        if found.state != "opening":
            return found
        assert time.monotonic() < until, "still opening"
        time.sleep(0.02)


def opened_page(app: Running, number: int = 1) -> Page:
    path = f"/api/documents/opened/pages/{number}"
    return Page.model_validate(answered(app, path))


def kept(app: Running, document: str = "opened") -> Any:
    """The corrections of a document, as the app answers them."""
    return answered(app, f"/api/documents/{document}/corrections")


def put(app: Running, body: Any, document: str = "opened") -> tuple[int, Any]:
    """Save these corrections: the status of the answer, and what it holds."""
    answer = app.call(
        f"/api/documents/{document}/corrections",
        method="PUT",
        headers=[("Content-Type", "application/json")],
        body=body if isinstance(body, bytes) else json.dumps(body).encode(),
    )
    return answer.status, json.loads(answer.body)


def corrected(app: Running, *entries: Any, document: str = "opened") -> dict[str, Any]:
    """The kept corrections with these in place of its entries, as a browser
    sends them: with the revision it last saw."""
    return {**kept(app, document), "corrections": list(entries)}


def change(element: str, read: str, now: str, **place: int) -> dict[str, Any]:
    """A correction of what was read at a place."""
    return {
        "place": {"element": element, "block": 1, **place},
        "read": read,
        "now": now,
        "at": "2027-01-05T10:12:00Z",
    }


def added(identifier: str, element: str, before: int, *now: str) -> dict[str, Any]:
    """A row that was lost, added to a table."""
    return {
        "row_added": {
            "id": identifier,
            "element": element,
            "block": 1,
            "before": before,
        },
        "now": list(now),
        "at": "2027-01-05T10:12:40Z",
    }


def looked_at(finding: str) -> dict[str, Any]:
    return {"finding": finding, "looked_at": True, "at": "2027-01-05T10:13:10Z"}
