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
