"""No test of the app opens a browser of this computer, whatever goes wrong in
it: one that needs a browser starts its own."""

import webbrowser

import pytest


@pytest.fixture(autouse=True)
def no_browser(monkeypatch: pytest.MonkeyPatch) -> None:

    def refuse(url: str) -> bool:
        return False

    monkeypatch.setattr(webbrowser, "open", refuse)
