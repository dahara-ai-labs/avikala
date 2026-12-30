"""Hostile documents and results, each shown in a real browser: nothing of a
document becomes markup, an attribute, a link or a request, its text stays
readable as text, and no case stops the web page answering.

Every string that a document could have written holds ``zq7``, so that one that
became anything but text is found wherever it went.
"""

import json
import os
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, expect

from browser.conftest import RESULTS, Open, Tab
from browser.viewer_support import screenshots, shoot
from marks_support import finding, paragraph, recording, table
from opened_support import element, files, plain_pages
from webapp_support import TOKEN, Running, running

# The most a case may take to be shown, and the next key press to be answered. The
# app is held to 5 s. CI's runners are shared and have a few slower cores: the same
# case took over twice as long on a busy developer's machine as on an idle one, so
# there the limit is twice as much.
_SECONDS = 10.0 if os.environ.get("CI") else 5.0

_RLO = "\u202e"

# Markup, links, bare addresses and reversing characters.
_TEXTS = [
    "<script>window.zq7=1</script>",
    '<img src=x onerror="window.zq7=2">',
    '<a href="javascript:window.zq7=3">zq7 link</a>',
    '<iframe src="http://zq7.invalid/"></iframe>',
    "[zq7](javascript:alert(1)) ![zq7](http://zq7.invalid/p.png)",
    "http://zq7.invalid/bare www.zq7.invalid mailto:zq7@zq7.invalid +44 20 7946 0958",
    '"><svg onload="window.zq7=4">',
    "</pre></div></main><style>*{display:none}</style><!-- zq7",
    "zq7 abc\u202e321\u2066x\u2069 <b>zq7</b> &lt;i&gt; {{zq7}} ${zq7}",
]

# What LaTeX could ask a formula's drawing for. Each is either drawn without any
# of it, or shows its source.
_REFUSED = [
    r"\href{javascript:window.zq7=1}{x}",
    r"\url{http://zq7.invalid}",
    r"\includegraphics{http://zq7.invalid/a.png}",
    r"\class{zq7}{x}",
    r"\id{zq7}{x}",
    r"\style{background:url(http://zq7.invalid)}{x}",
    r"\data{zq7=1}{x}",
    r"\def\zq{\zq\zq}\zq",
    r"\newcommand{\zq}{\zq\zq}\zq",
    r"\gdef\zq{zq7}\zq",
    r"x\label{zq7}",
    r"\ref{zq7}",
    r"\eqref{zq7}",
    r"\cancelto{0}{zq7}",
    r"\sideset{_a}{_b}\sum zq7",
    r"a\hspace{-1000000em}zq7",
    r"a\kern-100000em zq7",
    '\\char"202E zq7',
    "\\text{zq7 \u202e 321}",
    r"zq7 = 50% of it",
    # What would draw over other words, or leave some unseen.
    r"\smash{\raisebox{2.3em}{\rule{26em}{1.1em}}} zq7",
    r"\smash[b]{\raisebox{-1.6em}{\kern2em zq7}}",
    r"\kern-7em\rule{7em}{1.1em} zq7",
    r"100\mathrlap{\kern-1.5em 9} zq7",
    r"1\llap{9} zq7",
    r"\phantom{zq7}y",
    r"\colorbox{black}{zq7}",
    r"\rule{1000000em}{1000000em} zq7",
    r"\hspace{1000000em} zq7",
]

# Nested about and far past what is drawn, each with what is said of it. The last
# two are within what reaches Temml: one just drawn, one that it gives up on.
_DEEP = [
    ("{" * 2000 + "zq7" + "}" * 2000, "nested too deeply"),
    (r"\sqrt{" * 500 + "zq7" + "}" * 500, "nested too deeply"),
    (r"\left(" * 3000 + "zq7", "too long"),
    (r"\sqrt{" * 39 + "zq7" + "}" * 39, "drawn"),
    (r"\left(" * 700 + "zq7", "could not be drawn"),
]
_DRAWN = [
    r"\pmb{zq7}",
    r"\text{<img src=x onerror=zq7>}",
    r"\verb|<script>zq7</script>|",
    r"\color{white}{zq7}",
]

_KINDS = [
    "title",
    "section_heading",
    "paragraph",
    "list_item",
    "caption",
    "footnote",
    "page_header",
    "page_footer",
    "page_number",
    "code",
    "figure",
    "other",
]


def _readable(said: str) -> str:
    """A string as the page shows it: the characters that reorder it by name."""
    for character, name in [(_RLO, "RLO"), ("\u2066", "LRI"), ("\u2069", "PDI")]:
        said = said.replace(character, name)
    return said


def _numbered(made: Sequence[dict[str, Any]], page: int = 1) -> list[dict[str, Any]]:
    return [
        {
            **one,
            "page": page,
            "id": f"{one['id']}~{at}",
            "reading_order": page * 1000 + at,
        }
        for at, one in enumerate(made)
    ]


def _matrix() -> list[dict[str, Any]]:
    """Every text through each kind of element, through a table's cell and a
    Markdown table, and every formula through a formula and math in text."""
    made: list[dict[str, Any]] = []
    for text in _TEXTS:
        made += [element(0, type=kind, text=text) for kind in _KINDS]
        cell = f"<table><tr><th>zq7</th></tr><tr><td>{text}</td></tr></table>"
        made.append(element(0, type="table", text=cell, text_format="html"))
        made.append(element(0, type="table", text=text, text_format="html"))
        made.append(
            element(
                0,
                type="table",
                text=f"| zq7 |\n|---|\n| {text} |",
                text_format="markdown",
            )
        )
    for latex in [*_REFUSED, *_DRAWN]:
        made.append(element(0, type="formula", text=latex, text_format="latex"))
        made.append(element(0, text=f"Inline ${latex}$ math."))
    return _numbered(made)


def _whole() -> dict[str, Any]:
    """A page read whole, holding all of it."""
    parts: list[str] = []
    for text in _TEXTS:
        parts += [
            f"## {text}",
            text,
            f"<table><tr><td>{text}</td></tr></table>",
            f"| zq7 |\n|---|\n| {text} |",
            f"```\n{text}\n```",
        ]
    parts += [f"$${latex}$$" for latex in [*_REFUSED, *_DRAWN]]
    return element(
        0,
        2,
        type="other",
        text="\n\n".join(parts),
        text_format="markdown",
        bounding_box=[0, 0, 1, 1],
    )


def _free_strings() -> list[dict[str, Any]]:
    """An element's ID, its layout label and its error message."""
    made: list[dict[str, Any]] = []
    for at, text in enumerate(_TEXTS):
        made.append(element(at, id=text, layout_label=text, text="read"))
        made.append(
            element(at, id=f"failed {text}", status="failed", error={"message": text})
        )
    return _numbered(made, page=3)


# The elements and attributes that the app's own code makes, and MathML's.
_AUDIT = """() => {
  const tags = new Set(("html head meta title link script body noscript div header "
    + "main nav section aside footer span p h1 h2 h3 ul li a button img input svg "
    + "path rect circle g defs pattern bdi strong code pre table caption thead tbody "
    + "tr th td math mi mo mn mtext ms mspace mrow mfrac msqrt mroot mstyle msub msup "
    + "msubsup munder mover munderover mmultiscripts mprescripts none mtable mtr mtd "
    + "mpadded mphantom menclose semantics dialog label kbd ol br").split(" "));
  const sheets = [...document.querySelectorAll("head link")];
  const found = [];
  // The app's own links: back to the list, and to a view of the document.
  const own = /^#(doc=[a-z-]+(&view=one)?(&at=\\d+\\.\\d+)?)?$/;
  // The app's own menus, each there once, which its buttons open by their names.
  const menus = ["about-document", "others-side", "others-one"];
  const menu = (node) => node.matches("div.menu[popover]") && menus.includes(node.id)
    && document.querySelectorAll(`[id="${node.id}"]`).length === 1;
  for (const node of document.querySelectorAll("*")) {
    if (!tags.has(node.localName)) found.push(`element ${node.localName}`);
    if (node.localName === "script" && node.getAttribute("src") !== "shell.js")
      found.push("a script");
    if (node.localName === "a" && !own.test(node.getAttribute("href")))
      found.push(`a link ${node.getAttribute("href")}`);
    for (const { name, value } of node.attributes) {
      const where = `${node.localName} ${name}=${value.slice(0, 80)}`;
      if (name.startsWith("on")) found.push(where);
      if (value.includes("zq7")) found.push(`document text in ${where}`);
      if (name === "id" && !/^hatch-\\d+$/.test(value) && !menu(node))
        found.push(where);
      if (name === "style" && value.includes("url(")) found.push(where);
      if (name === "href" && !(own.test(value) || sheets.includes(node)))
        found.push(where);
      if (name === "src" && !(value === "shell.js" || value.startsWith("blob:")))
        found.push(where);
      if (["action", "formaction", "srcset", "data", "poster", "ping", "background",
          "xlink:href", "srcdoc"].includes(name)) found.push(where);
    }
  }
  if (window.zq7 !== undefined) found.push("a script of the document ran");
  return found.slice(0, 20);
}"""


def _assert_nothing_came_of_it(tab: Tab, app: Running) -> None:
    assert tab.page.evaluate(_AUDIT) == []
    assert tab.violations() == []
    assert tab.errors == []
    asked = [r.url for r in tab.requests if r.url.startswith("http")]
    assert {urlsplit(url).netloc for url in asked} == {f"127.0.0.1:{app.port}"}
    assert not [url for url in asked if "zq7" in url or "invalid" in url]


def _record(browser_name: str, case: str, shown: float, answered: float) -> None:
    said = (
        f"{browser_name}: {case}: shown in {shown:.2f} s, "
        f"next key answered in {answered:.2f} s"
    )
    print(said)
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "hostile-times.txt").open("a", encoding="utf-8") as file:
        file.write(said + "\n")


def _shown_and_answering(
    page: Page, app: Running, browser_name: str, case: str
) -> None:
    """Open the document, and press a key: both within the limit."""
    start = time.perf_counter()
    page.goto(f"{app.origin}/#token={TOKEN}&doc=opened")
    expect(page.locator(".part").first).to_be_visible(timeout=_SECONDS * 4000)
    expect(page.locator(".page[data-page='1'] .part").first).to_be_attached()
    # Painted, and the page's own work done.
    page.evaluate(
        "new Promise((done) => requestAnimationFrame(() => setTimeout(done)))"
    )
    shown = time.perf_counter() - start
    start = time.perf_counter()
    page.keyboard.press("ArrowDown")
    expect(page.locator(".part.chosen")).to_have_count(1, timeout=_SECONDS * 4000)
    page.evaluate(
        "new Promise((done) => requestAnimationFrame(() => setTimeout(done)))"
    )
    answered = time.perf_counter() - start
    _record(browser_name, case, shown, answered)
    assert shown <= _SECONDS, f"{case}: shown in {shown:.1f} s"
    assert answered <= _SECONDS, f"{case}: answered in {answered:.1f} s"


@pytest.fixture(scope="module")
def hostile(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    return files(
        tmp_path_factory.mktemp("hostile"),
        plain_pages(3),
        [*_matrix(), _whole(), *_free_strings()],
        name='<img src=x onerror="zq7">\'&\u202egpj.pdf',
    )


def test_every_hostile_string_is_shown_as_text(
    open_tab: Open, browser_name: str, hostile: tuple[Path, Path]
) -> None:
    tab = open_tab()
    with running(opened=hostile) as app:
        page = tab.page
        _shown_and_answering(page, app, browser_name, "the matrix, page 1")
        expect(page.get_by_role("heading", level=1)).to_have_text(
            '<img src=x onerror="zq7">\'&RLOgpj.pdf'
        )
        first = page.locator('.page[data-page="1"]')
        said = first.text_content() or ""
        for text in _TEXTS:
            assert _readable(text) in said, text
        _assert_nothing_came_of_it(tab, app)
        shoot(tab, screenshots(browser_name, "hostile-matrix"))

        for latex in _REFUSED:
            shown = _readable(latex)
            formula = first.locator(".part.formula").filter(has_text=shown).first
            expect(formula.locator(".source").first).to_be_visible()
            expect(formula).to_contain_text("This formula could not be drawn.")
            expect(formula.locator("math")).to_have_count(0)
            # In a line of text it is not drawn either: where it holds words it
            # is not taken for math at all, and stands as read.
            line = first.locator(".part.paragraph").filter(has_text=shown).first
            expect(line).to_be_visible()
            expect(line.locator("math")).to_have_count(0)
        expect(first.locator(".tex.is-drawn").first).to_be_attached()
        # A formula's own colours do not hide a part of it.
        assert page.evaluate(
            "[...document.querySelectorAll('.tex math [style*=color]')].every("
            "(node) => getComputedStyle(node).color ==="
            " getComputedStyle(node.closest('.part')).color)"
        )

        page.locator('.thumb[data-page="2"]').dispatch_event("click")
        second = page.locator('.page[data-page="2"]')
        expect(second.locator(".part")).to_have_count(1)
        said = second.text_content() or ""
        for text in _TEXTS:
            assert _readable(text) in said, text
        _assert_nothing_came_of_it(tab, app)
        second.locator(".part").first.scroll_into_view_if_needed()
        shoot(tab, screenshots(browser_name, "hostile-whole"))

        page.locator('.thumb[data-page="3"]').dispatch_event("click")
        third = page.locator('.page[data-page="3"]')
        expect(third.locator(".part")).to_have_count(2 * len(_TEXTS))
        for at, text in enumerate(_TEXTS):
            third.locator(f'.part[data-at="{2 * at + 1}"]').click()
            reason = page.locator(".dock .reason")
            expect(reason).to_contain_text(_readable(text))
            third.locator(f'.part[data-at="{2 * at}"]').click()
        _assert_nothing_came_of_it(tab, app)


def _one(**fields: Any) -> list[dict[str, Any]]:
    return [element(0, **fields), element(1, text="After it.")]


_MILLION = 1_000_000


def _stress() -> dict[str, tuple[list[dict[str, Any]], str]]:
    """Each case's elements, and words that say what was cut."""
    cut = "Cut for its size"
    return {
        "a million characters": (_one(text="a" * _MILLION), cut),
        "a million characters in words": (_one(text="zq7 " * 250_000), cut),
        "a million reversing characters": (_one(text=_RLO * _MILLION), cut),
        "a million characters of code": (_one(type="code", text="<" * _MILLION), cut),
        "a million characters of formula": (
            _one(type="formula", text="x" * _MILLION, text_format="latex"),
            cut,
        ),
        "a million characters read whole": (
            [
                element(
                    0,
                    type="other",
                    text="# zq7\n\n" + "zq7 words\n\n" * 90_000,
                    text_format="markdown",
                    bounding_box=[0, 0, 1, 1],
                )
            ],
            cut,
        ),
        "a hundred thousand math spans": (_one(text="$x$ " * 100_000), cut),
        "a table with a million spans": (
            _one(
                type="table",
                text="<table><tr>" + '<td colspan="2">x</td>' * _MILLION,
                text_format="html",
            ),
            "This table is too large to be drawn as a grid",
        ),
        "a table with a million span elements": (
            _one(
                type="table",
                text="<table><tr><td>" + "<span>x</span>" * _MILLION,
                text_format="html",
            ),
            "This table is too large to be drawn as a grid",
        ),
        "a table of the most places": (
            _one(
                type="table",
                text="<table>" + "<tr>" + "<td>1</td>" * 190 + "</tr><tr></tr>" * 100,
                text_format="html",
            ),
            "This table is cut for its size",
        ),
        "very many tables": (
            [
                element(
                    number,
                    type="table",
                    text="<table>" + "<tr><td>1</td><td>2</td></tr>" * 100,
                    text_format="html",
                    id=f"t{number}",
                    reading_order=number,
                )
                for number in range(400)
            ],
            "A table is not drawn here",
        ),
        "very many formulas": (
            [
                element(
                    number,
                    text=r"$\frac{a}{b}$ and $\sum_{i=1}^{n} x_i$ " * 20,
                    id=f"f{number}",
                    reading_order=number,
                )
                for number in range(400)
            ],
            cut,
        ),
        "a long error message": (
            _one(status="failed", error={"message": "zq7 " * 250_000}),
            "",
        ),
        "a long id and label": (
            _one(id="zq7" * 300_000, layout_label="zq7" * 300_000),
            "",
        ),
        "a hundred thousand elements on a page": (
            [
                element(number % 9, id=f"e{number}", reading_order=number)
                for number in range(100_000)
            ],
            "Cut for its size",
        ),
    }


@pytest.mark.parametrize("case", sorted(_stress()))
def test_no_size_stops_the_page_answering(
    open_tab: Open, browser_name: str, tmp_path: Path, case: str
) -> None:
    elements, says = _stress()[case]
    document, result = files(tmp_path, plain_pages(1), elements)
    before = result.read_bytes()
    tab = open_tab()
    with running(opened=(document, result)) as app:
        page = tab.page
        _shown_and_answering(page, app, browser_name, case)
        if says:
            expect(page.locator(".texts")).to_contain_text(says)
        _assert_nothing_came_of_it(tab, app)
        # What is cut stays whole where it came from.
        assert result.read_bytes() == before


def test_a_hundred_thousand_elements_of_five_hundred_pages(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    elements = [
        element(
            number % 9, page, id=f"{page}.{number}", reading_order=page * 1000 + number
        )
        for page in range(1, 501)
        for number in range(200)
    ]
    opened = files(tmp_path, plain_pages(500), elements)
    tab = open_tab()
    with running(opened=opened) as app:
        page = tab.page
        _shown_and_answering(
            page, app, browser_name, "a hundred thousand elements on 500 pages"
        )
        start = time.perf_counter()
        page.locator('.thumb[data-page="400"]').dispatch_event("click")
        expect(page.locator('.part[data-page="400"]').first).to_be_visible()
        assert time.perf_counter() - start <= _SECONDS
        _assert_nothing_came_of_it(tab, app)


def test_the_matrix_is_what_it_says() -> None:
    """Every text through every kind, so that a payload cannot go missing."""
    made = json.dumps([*_matrix(), _whole(), *_free_strings()])

    for text in _TEXTS:
        assert made.count(json.dumps(text)[1:-1]) >= len(_KINDS) + 3
    # Each formula as a formula, in text and on the page read whole.
    for latex in [*_REFUSED, *_DRAWN]:
        assert made.count(json.dumps(latex)[1:-1]) >= 3, latex


def test_nesting_past_what_is_drawn_is_said(
    open_tab: Open, browser_name: str, tmp_path: Path
) -> None:
    elements = [
        element(at, type="formula", text=latex, text_format="latex", id=f"d{at}")
        for at, (latex, _) in enumerate(_DEEP)
    ]
    tab = open_tab()
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = tab.page
        _shown_and_answering(page, app, browser_name, "deeply nested formulas")
        for at, (latex, said) in enumerate(_DEEP):
            found = page.locator(f'.page[data-page="1"] .part[data-at="{at}"]')
            if said == "drawn":
                expect(found.locator(".tex.is-drawn")).to_have_count(1)
                continue
            expect(found.locator(".why")).to_contain_text(said)
            expect(found.locator(".source, pre.formula")).to_have_text(latex)
        _assert_nothing_came_of_it(tab, app)


def _hostile_marks(folder: Path) -> Path:
    """A recording whose findings and checks hold every hostile text: in a
    reason, in what was found and expected, in a check's name and why, and in the
    words that name a row."""
    elements = [paragraph("p1-0", 0, blocks=[])]
    cells = [{"row": 1, "column": 1, "text": "zq7", "header": True}]
    found = [finding("page", "doubtful", reason=_TEXTS[0])]
    for at, text in enumerate(_TEXTS):
        cells.append({"row": at + 2, "column": 1, "text": text})
        found.append(
            finding(
                f"f{at}",
                "does_not_add_up",
                element="p1-1",
                block=1,
                rows=[at + 2],
                columns=[1],
                reason=text,
                found=text,
                expected=text,
            )
        )
    hostile_table = table("p1-1")
    hostile_table["blocks"][0]["table"] = {
        "rows": len(_TEXTS) + 1,
        "columns": 1,
        "header_rows": 1,
        "cells": cells,
    }
    missed = [
        {"id": "x", "name": text, "state": "could_not_run", "why": text}
        for text in _TEXTS
    ]
    return recording(folder, [([*elements, hostile_table], found)], missed)


def test_every_hostile_string_of_a_mark_is_shown_as_text(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with running(samples=_hostile_marks(tmp_path)) as app:
        page = tab.page
        page.goto(f"{app.origin}/#token={TOKEN}&doc=written")
        expect(page.locator(".part").first).to_be_visible()
        total = len(_TEXTS) + 1
        for at in range(total):
            page.keyboard.press("j")
            expect(page.locator(".dock .walk .at")).to_have_text(f"{at + 1} of {total}")
            text = _TEXTS[max(0, at - 1)]
            expect(page.locator(".dock .reason")).to_have_text(_readable(text))
            _assert_nothing_came_of_it(tab, app)
        page.keyboard.press("o")
        panel = page.get_by_role("region", name="What was found")
        said = panel.text_content() or ""
        for text in _TEXTS:
            assert _readable(text) in said, text
        _assert_nothing_came_of_it(tab, app)
        page.keyboard.press("Escape")
        page.keyboard.press("v")
        for _ in range(total):
            expect(page.locator(".stage .why")).to_be_visible()
            _assert_nothing_came_of_it(tab, app)
            page.keyboard.press("j")
