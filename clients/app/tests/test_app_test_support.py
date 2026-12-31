"""What the tests of the app say when they fail: the lines of the console that
were left over, with their addresses, and what the test's server had received and
answered."""

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest

from browser.conftest import Tab
from browser.viewer_support import deleting
from webapp_support import running

_ID = "a" * 64
_OTHER = "b" * 64


class _Page:
    """A page that hears what a test tells it."""

    def __init__(self) -> None:
        self.heard: dict[str, Callable[[Any], None]] = {}

    def on(self, event: str, hear: Callable[[Any], None]) -> None:
        self.heard[event] = hear


def _watched() -> tuple[_Page, Tab, Callable[[], None]]:
    page = _Page()
    tab = cast("Tab", SimpleNamespace(page=page, errors=[]))
    return page, tab, deleting(tab, "webkit", _ID)


def _delete(page: _Page) -> None:
    request = SimpleNamespace(method="DELETE", url=f"http://h/api/documents/{_ID}")
    page.heard["request"](request)
    page.heard["response"](SimpleNamespace(request=request, ok=True))


def _complain(page: _Page, tab: Tab, status: str, address: str) -> None:
    text = f"Failed to load resource: the server responded with a status of {status}"
    tab.errors.append(text)
    page.heard["console"](SimpleNamespace(text=text, location={"url": address}))


@pytest.mark.parametrize("status", ["404 (Not Found)", "410 (Gone)"])
def test_a_picture_asked_for_as_its_document_goes_is_let_be(status: str) -> None:
    page, tab, only = _watched()

    _delete(page)
    _complain(page, tab, status, f"http://h/api/documents/{_ID}/pages/1/image?width=4")

    only()


@pytest.mark.parametrize(
    ("status", "path"),
    [
        ("410 (Gone)", f"documents/{_OTHER}/pages/1/image"),
        ("410 (Gone)", f"documents/{_ID}/corrections"),
        ("500 (Internal Server Error)", f"documents/{_ID}/pages/1/image"),
    ],
)
def test_any_other_line_is_said_with_its_address(status: str, path: str) -> None:
    page, tab, only = _watched()

    _delete(page)
    _complain(page, tab, status, f"http://h/api/{path}")

    with pytest.raises(AssertionError) as raised:
        only()
    assert status in str(raised.value)
    assert f"http://h/api/{path}" in str(raised.value)


def test_a_failure_says_what_the_server_had_received_and_answered(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail() -> None:
        with running() as app:
            app.call("/api/state?first=1")
            raise AssertionError("the page was not up")

    with pytest.raises(AssertionError, match="the page was not up"):
        fail()

    said = capsys.readouterr().out
    assert "received: /api/state?first=1" in said
    assert "answered: GET /api/state 200" in said


def test_a_test_that_passes_says_nothing_of_the_server(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with running() as app:
        app.call("/api/state")

    assert "received:" not in capsys.readouterr().out
