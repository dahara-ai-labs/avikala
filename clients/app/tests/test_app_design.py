"""The server of the app's clickable design."""

import socket
import threading
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

import serve_design


@pytest.fixture
def address() -> Iterator[str]:
    with serve_design.server() as serving:
        thread = threading.Thread(target=serving.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{serving.server_port}"
        finally:
            serving.shutdown()
            thread.join()


def test_the_design_is_served_with_the_apps_policy(address: str) -> None:
    with closing(urlopen(f"{address}/design/side.html")) as answer:  # noqa: S310
        sent = answer.headers
    # C312, but for the two lines on frames: the start page shows screens in frames.
    assert sent["Content-Security-Policy"].split("; ") == [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        "img-src 'self' blob:",
        "font-src 'self'",
        "connect-src 'self'",
        "frame-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'self'",
        "require-trusted-types-for 'script'",
        "trusted-types lit-html",
    ]
    assert sent["X-Content-Type-Options"] == "nosniff"
    assert sent["Referrer-Policy"] == "no-referrer"
    assert sent["Cross-Origin-Opener-Policy"] == "same-origin"
    assert sent["Cross-Origin-Resource-Policy"] == "same-origin"


def test_the_design_lists_no_folder(address: str) -> None:
    with pytest.raises(HTTPError) as refused:
        urlopen(f"{address}/samples/")  # noqa: S310
    refused.value.close()
    assert refused.value.code == 404


def test_the_design_listens_on_this_computer_alone() -> None:
    with serve_design.server() as serving:
        assert serving.socket.getsockname()[0] == "127.0.0.1"
        assert serving.socket.family == socket.AF_INET


def test_no_page_of_the_design_names_another_host() -> None:
    folder = Path(serve_design.__file__).parent
    allowed = {"http://www.w3.org/2000/svg", "http://www.w3.org/1998/Math/MathML"}
    for path in folder.rglob("*"):
        if path.suffix in {".html", ".css", ".js", ".svg"}:
            text = path.read_text(encoding="utf-8")
            for name in allowed:
                text = text.replace(name, "")
            assert "http://" not in text, path.name
            assert "https://" not in text, path.name
