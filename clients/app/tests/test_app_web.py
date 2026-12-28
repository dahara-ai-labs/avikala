"""What the app's own browser code may not do (C312, C314): the browser refuses a
string where markup is expected, and these keep our code from asking for a way
round it, or from naming another host."""

import re
from pathlib import Path

import pytest

from avikala_app import server

# The files of the page that are ours: not the vendored libraries or the fonts.
_OURS = sorted(
    path
    for path in server.WEB.rglob("*")
    if path.suffix in {".js", ".html", ".css", ".svg"}
    and "vendor" not in path.relative_to(server.WEB).parts
)

# Each way by which a string could become markup or code.
_SINKS = re.compile(
    r"innerHTML|outerHTML|insertAdjacentHTML|createContextualFragment|DOMParser"
    r"|setHTMLUnsafe|parseHTMLUnsafe|srcdoc|document\.write|createPolicy"
    r"|unsafeHTML|unsafeSVG|unsafeMathML|unsafeStatic|unsafeCSS|static-html"
    r"|\beval\s*\(|\bFunction\s*\("
)


def _name(path: Path) -> str:
    return path.relative_to(server.WEB).as_posix()


@pytest.mark.parametrize("path", _OURS, ids=_name)
def test_a_file_of_the_page_turns_no_string_into_markup_or_code(path: Path) -> None:
    assert _SINKS.findall(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", _OURS, ids=_name)
def test_a_file_of_the_page_names_no_other_host(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for namespace in [
        "http://www.w3.org/2000/svg",
        "http://www.w3.org/1998/Math/MathML",
    ]:
        text = text.replace(namespace, "")

    assert re.findall(r"(?:https?:|wss?:)?//[a-z0-9-]+\.[a-z]{2,}\S*", text) == []


@pytest.mark.parametrize("path", sorted(server.WEB.glob("*.html")), ids=_name)
def test_a_page_has_no_inline_script_or_style(path: Path) -> None:
    text = path.read_text(encoding="utf-8")

    assert re.findall(r"<style|\sstyle=|\son[a-z]+=", text) == []
    assert re.findall(r"<script(?![^>]*\ssrc=)", text) == []


_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    ("ours", "drawn"),
    [
        ("favicon.svg", "icon-32.svg"),
        ("logo/logo-on-white.svg", "logo-on-white.svg"),
        ("logo/logo-on-midnight.svg", "logo-on-midnight.svg"),
    ],
)
def test_the_logo_is_the_one_that_is_drawn_for_the_project(
    ours: str, drawn: str
) -> None:
    """The package holds copies, so that it stands by itself."""
    source = _ROOT / "docs" / "assets" / "logo" / drawn

    assert (server.WEB / ours).read_bytes() == source.read_bytes()
