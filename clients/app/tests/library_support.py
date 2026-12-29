"""Taking documents into the app as the page does, and watching them being
read."""

import json
import time
import urllib.parse
from collections.abc import Callable, Sequence
from typing import Any

from webapp_support import Answer, Running


def answered(answer: Answer) -> Any:
    return json.loads(answer.body)


def take(
    app: Running,
    content: bytes,
    name: str = "statement.pdf",
    unsaved: Sequence[str] = (),
) -> Answer:
    """One document given to the app, as the page gives it: with the IDs of those
    of which it holds a change that is not saved."""
    holds = [("X-Document-Unsaved", ",".join(unsaved))] if unsaved else []
    return app.call(
        "/api/documents",
        method="POST",
        body=content,
        headers=[
            ("Content-Type", "application/octet-stream"),
            ("X-Document-Name", urllib.parse.quote(name, safe="")),
            ("Origin", app.origin),
            *holds,
        ],
    )


def taken(app: Running, content: bytes, name: str = "statement.pdf") -> str:
    """The ID of a document that the app took in."""
    answer = take(app, content, name)
    assert answer.status == 201, answer.body
    return answered(answer)["id"]


def post(app: Running, path: str, method: str = "POST") -> Answer:
    return app.call(path, method=method, headers=[("Origin", app.origin)])


def document(app: Running, id_: str, since: int = 0) -> dict[str, Any]:
    answer = app.call(f"/api/documents/{id_}?since={since}")
    assert answer.status == 200, answer.body
    return answered(answer)


def page(app: Running, id_: str, number: int) -> dict[str, Any]:
    answer = app.call(f"/api/documents/{id_}/pages/{number}")
    assert answer.status == 200, answer.body
    return answered(answer)


def listed(app: Running) -> list[dict[str, Any]]:
    """The documents that are not samples."""
    found = answered(app.call("/api/documents"))["documents"]
    return [one for one in found if one["source"] != "recording"]


def until(
    app: Running,
    id_: str,
    holds: Callable[[dict[str, Any]], bool],
    seconds: float = 120,
) -> dict[str, Any]:
    """The document, once that satisfies ``holds``."""
    stops = time.monotonic() + seconds
    while not holds(found := document(app, id_)):
        assert time.monotonic() < stops, found
        time.sleep(0.02)
    return found


def read(app: Running, id_: str, seconds: float = 120) -> dict[str, Any]:
    """The document, once its reading has ended."""
    return until(
        app,
        id_,
        lambda one: one["state"] in ("finished", "stopped", "failed"),
        seconds,
    )


def page_states(found: dict[str, Any]) -> list[str]:
    return [one["state"] for one in found["pages"]]
