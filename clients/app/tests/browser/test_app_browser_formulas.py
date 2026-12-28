"""What a formula draws, and that it draws nowhere but in its own place."""

import io
from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from PIL import Image, ImageChops
from playwright.sync_api import FloatRect, Page, expect

from browser.conftest import Open, Tab
from browser.viewer_support import open_document, part
from opened_support import element, files, plain_pages
from webapp_support import Running, running

Show = Callable[[Sequence[dict[str, object]]], Page]


def _clean(tab: Tab) -> None:
    assert tab.errors == []
    assert tab.violations() == []


@pytest.fixture
def show(open_tab: Open, tmp_path: Path) -> Generator[Show]:
    """Opens a document of these elements, in a tab that must end with nothing
    amiss."""
    servers: list[AbstractContextManager[Running]] = []
    tabs: list[Tab] = []

    def shown(elements: Sequence[dict[str, object]]) -> Page:
        tab = open_tab(height=1600)
        opened = files(tmp_path, plain_pages(1), list(elements))
        servers.append(running(opened=opened))
        page = open_document(tab, servers[-1].__enter__(), "opened")
        expect(page.locator(".part").first).to_be_visible()
        tabs.append(tab)
        return page

    yield shown
    for server in servers:
        server.__exit__(None, None, None)
    for tab in tabs:
        _clean(tab)


def _formula(number: int, latex: str) -> dict[str, object]:
    return element(
        number, type="formula", text=latex, text_format="latex", id=f"f{number}"
    )


_NUMBERED = [
    r"\begin{equation} a=b \end{equation}",
    r"\begin{align} a&=1 \\ b&=2 \end{align}",
    r"\begin{gather} a \\ b \end{gather}",
    r"\begin{alignat}{2} a&=1 &\quad b&=2 \end{alignat}",
    r"\begin{multline} a+b \\ +c \end{multline}",
    r"\begin{align*} a&=1 \end{align*}",
    r"\begin{equation} E=mc^2 \tag{1} \end{equation}",
]


def test_numbered_environments_are_drawn(show: Show) -> None:
    page = show([_formula(n, latex) for n, latex in enumerate(_NUMBERED)])

    expect(page.locator(".tex.is-drawn")).to_have_count(len(_NUMBERED))
    expect(page.locator(".tex .why")).to_have_count(0)


# The reviewer's: each drew over words that were not its own, or hid some.
_REACHING = [
    r"\smash{\raisebox{2.3em}{\rule{26em}{1.1em}}}",
    r"\smash[b]{\raisebox{-1.6em}{\kern2em 999}}",
    r"\kern-7em\rule{7em}{1.1em}",
    r"100\mathrlap{\kern-1.5em 9}",
    r"1\llap{9}",
    r"\phantom{secret}y",
    r"a \\[-3em] b",
    r"\genfrac{}{}{4em}{}{a}{b}",
    r"\begin{array}{c} x \\[-2em] y \end{array}",
]


def test_what_would_reach_out_or_hide_is_shown_as_its_source(show: Show) -> None:
    page = show([element(n, text=f"Rent ${latex}$ due.") for n, latex in
                 enumerate(_REACHING)])  # fmt: skip

    for number, latex in enumerate(_REACHING):
        found = page.locator(part(page, 1, number))
        expect(found).to_contain_text(latex)
        expect(found.locator("math")).to_have_count(0)
        # One with a word in it is not taken for math between dollars at all, and
        # is shown as read.
        if "secret" not in latex:
            expect(found.locator(".tex .why")).to_contain_text("could not be drawn")


# Formulas with what stands furthest out of a line: accents, limits, roots,
# large operators and fences.
_HONEST = [
    r"\hat{y} = \vec{w} \cdot \bar{x} + \tilde{b} + \ddot{Z}",
    r"\int_{0}^{\infty} e^{-x^2}\,dx = \sum_{n=1}^{\infty} \frac{1}{n^2}",
    r"\left( \sqrt[3]{1+\cfrac{1}{1+\cfrac{1}{x}}} \right)^{2}",
    r"\underbrace{a+b}_{\text{sum}} \overbrace{c}^{k} \overline{AB} \underline{fg}",
    r"\LaTeX \quad f'(x) \quad \mathcal{L} \quad y_j \quad |g|",
    r"\int\!\!\int f",
]

# Each formula's box in the page, a little larger than the clip's.
_BOXES = """() => [...document.querySelectorAll('.tex.is-drawn')].map((tex) => {
  const box = tex.getBoundingClientRect();
  return { x: box.x - 12, y: box.y - 12, width: box.width + 24,
    height: box.height + 24 }; })"""


def _differ(one: bytes, other: bytes) -> bool:
    """Whether two pictures differ by more than the smoothing of an edge."""
    first, second = (Image.open(io.BytesIO(data)).convert("L") for data in (one, other))
    changed = ImageChops.difference(first, second).histogram()
    return first.size != second.size or sum(changed[97:]) > 4


def _pictures(page: Page) -> list[bytes]:
    boxes = page.evaluate(_BOXES)
    return [page.screenshot(clip=box) for box in boxes]


def test_nothing_of_an_honest_formula_is_cut_by_its_box(
    open_tab: Open, tmp_path: Path
) -> None:
    elements: list[dict[str, object]] = [
        _formula(n, latex) for n, latex in enumerate(_HONEST)
    ]
    elements += [
        element(20 + n, text=f"Words before ${latex}$ and words after.", id=f"i{n}")
        for n, latex in enumerate(_HONEST)
    ]
    tab = open_tab(height=2000)
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".tex.is-drawn")).to_have_count(len(elements))
        page.wait_for_timeout(300)
        # Before the screenshots: to take one, Playwright's WebKit adds a style
        # to the page, which the policy refuses.
        _clean(tab)
        confined = _pictures(page)
        page.evaluate(
            "document.querySelectorAll('.tex').forEach((tex) => {"
            " for (const node of [tex, tex.querySelector('math')])"
            " node.style.clipPath = 'none' })"
        )
        page.wait_for_timeout(200)

        cut = [
            number
            for number, (now, before) in enumerate(
                zip(_pictures(page), confined, strict=True)
            )
            if _differ(now, before)
        ]
        assert cut == []


def test_nothing_in_a_formula_paints_outside_its_box(
    open_tab: Open, tmp_path: Path
) -> None:
    """What no command is known to do is confined all the same: here the drawn
    formula is pushed about by the test itself."""
    elements = [
        element(0, text="Amount due: 1,000.00 by the end of March."),
        element(1, text="Rent $x = 1$ and no more."),
        _formula(2, "y = 2"),
        element(3, text="Total: 2,000.00, to be paid by April."),
    ]
    tab = open_tab()
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".tex.is-drawn")).to_have_count(2)
        page.wait_for_timeout(300)
        _clean(tab)
        others = [page.locator(part(page, 1, at)) for at in (0, 3)]
        before = [other.screenshot() for other in others]

        page.evaluate(
            """(() => { for (const tex of document.querySelectorAll('.tex')) {
              const mark = tex.querySelector('math mi');
              // Painted far out on every side, with the layout left as it is.
              mark.style.boxShadow = '0 0 0 300px currentColor';
              mark.style.transform = 'translate(-3em, 2em) scale(9)';
            } })()"""
        )
        page.wait_for_timeout(200)

        after = [other.screenshot() for other in others]
        assert not any(_differ(*pair) for pair in zip(after, before, strict=True))


def test_a_line_over_or_under_is_drawn_once(open_tab: Open, tmp_path: Path) -> None:
    """One line, not Temml's mark and a border beside it."""
    elements = [_formula(0, r"\overline{AB}"), _formula(1, r"\underline{AB}")]
    tab = open_tab()
    with running(opened=files(tmp_path, plain_pages(1), elements)) as app:
        page = open_document(tab, app, "opened")
        formulas = page.locator(
            ".tex .tml-overline > :first-child, .tex .tml-underline > :first-child"
        )
        expect(formulas).to_have_count(2)
        page.wait_for_timeout(300)
        _clean(tab)

        for formula in formulas.all():
            box = formula.bounding_box()
            assert box
            # Of the middle of it, across its letters: the rows of pixels that
            # are dark from side to side are lines.
            around: FloatRect = {
                "x": box["x"],
                "y": box["y"] - 4,
                "width": box["width"],
                "height": box["height"] + 8,
            }
            picture = Image.open(io.BytesIO(page.screenshot(clip=around))).convert("L")
            picture = picture.point([255 * (shade >= 160) for shade in range(256)])
            width, height = picture.size
            lines = [
                all(picture.getpixel((x, y)) == 0 for x in range(3, width - 3))
                for y in range(height)
            ]
            starts = [y for y in range(height) if lines[y] and not (y and lines[y - 1])]
            assert len(starts) == 1, starts


def test_a_formula_in_brackets_stands_apart_from_the_text(show: Show) -> None:
    text = "Above.\n\n\\[x^2 + 1\\]\n\nBelow."
    page = show([
        element(0, type="other", bounding_box=[0, 0, 1, 1], text=text,
                text_format="markdown"),
    ])  # fmt: skip

    expect(page.locator("div.tex.display.is-drawn")).to_have_count(1)
