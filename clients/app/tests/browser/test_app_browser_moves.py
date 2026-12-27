"""Every way of moving through a long, dense document, in any order (C321).

After each move the budgets hold, only what is near its pane or holds the chosen
part is filled, and every page on the screen has its picture. The moves are drawn
from a seeded generator, so a failure can be run again.
"""

import random
from collections.abc import Callable
from pathlib import Path

import pytest
from playwright.sync_api import Page, ViewportSize, expect

from browser.conftest import Open
from browser.viewer_support import COUNT_PICTURES, NODES, open_document
from opened_support import element, files, pdf
from webapp_support import running

_PAGES = 120
_PARTS = 40
_WIDE_SCREEN = ViewportSize(width=1440, height=900)
_PHONE = ViewportSize(width=390, height=844)

# What is wrong on the screen as it stands: nothing, once it has settled.
_WRONG = (
    """() => {
  const wrong = [];
  const nodes = """
    + NODES
    + """;
  if (nodes > 8000) wrong.push(`${nodes} nodes`);
  if (window.__held.size > 12) wrong.push(`${window.__held.size} pictures`);
  const shown = (pane) => pane.getBoundingClientRect().width > 0
    && getComputedStyle(pane).visibility !== "hidden";
  for (const [selector, items, chosen] of [
    [".pages", ".paper", "g.chosen"],
    [".texts", ".texts > .page", ".part.chosen"],
  ]) {
    const pane = document.querySelector(selector);
    if (!shown(pane)) continue;
    const view = pane.getBoundingClientRect();
    const margin = Math.max(view.width, view.height) / 2 + 2;
    for (const node of document.querySelectorAll(items)) {
      const box = node.getBoundingClientRect();
      const onScreen = box.bottom > view.top + 2 && box.top < view.bottom - 2;
      const near = box.bottom >= view.top - margin && box.top <= view.bottom + margin;
      if (node.firstElementChild && !near && !node.querySelector(chosen))
        wrong.push(`${items} ${node.dataset.page} is filled, far off`);
      if (selector !== ".pages" || !onScreen) continue;
      const image = node.querySelector("img");
      if (!image || image.hidden || !image.complete || !image.naturalWidth)
        wrong.push(`page ${node.dataset.page} is on screen with no picture`);
    }
  }
  return wrong;
}"""
)


def _document(folder: Path) -> tuple[Path, Path]:
    """Pages as dense as a real one's, every ninth short and wide, so that many
    are near at once."""
    sizes = ["595 200" if at % 9 == 0 else "595 842" for at in range(1, _PAGES + 1)]
    pages = [f"/MediaBox [0 0 {size}]\n%%\n0.6 g 60 60 200 12 re f" for size in sizes]
    elements = [
        element(
            number,
            at,
            **({"status": "failed"} if (at + number) % 97 == 0 else {}),
        )
        for at in range(1, _PAGES + 1)
        for number in range(_PARTS)
    ]
    return files(folder, pdf(pages), elements)


def _click_one(page: Page, selector: str, pick: float) -> None:
    page.evaluate(
        """([selector, pick]) => {
          const all = [...document.querySelectorAll(selector)];
          all[Math.floor(pick * all.length)]?.dispatchEvent(
            new MouseEvent("click", { bubbles: true }));
        }""",
        [selector, pick],
    )


def _moves(page: Page, chance: random.Random) -> dict[str, Callable[[], object]]:
    def strip() -> str:
        number = chance.randint(1, _PAGES)
        page.locator(f'.thumb[data-page="{number}"]').dispatch_event("click")
        return str(number)

    def keys() -> str:
        key, times = chance.choice(["ArrowDown", "ArrowUp"]), chance.randint(1, 4)
        page.locator(".texts").dispatch_event("keydown", {"key": "Shift"})
        for _ in range(times):
            page.locator("body").press(key)
        return f"{key} x{times}"

    def wheel() -> str:
        # Over whichever pane is in front.
        width = page.viewport_size["width"] if page.viewport_size else 0
        x = width // 2 if width < 900 else chance.choice([width // 4, width * 3 // 4])
        by = chance.choice([-1, 1]) * chance.randint(100, 3000)
        page.mouse.move(x, 400)
        page.mouse.wheel(0, by)
        return str(by)

    def zoom() -> str:
        name = chance.choice(["Smaller", "Larger", "Fit"])
        button = (
            page.locator(".zoom .fit")
            if name == "Fit"
            else page.get_by_role("button", name=name, exact=True)
        )
        if button.is_visible() and button.is_enabled():
            button.click()
        return name

    def view() -> str:
        phone = (page.viewport_size or _WIDE_SCREEN)["width"] < 900
        if phone and chance.random() < 0.5:
            name = chance.choice(["Text", "Page"])
            page.get_by_role("button", name=name, exact=True).click()
            return name
        page.set_viewport_size(_WIDE_SCREEN if phone else _PHONE)
        return "wide" if phone else "phone"

    return {
        "choose in the text": lambda: _click_one(page, ".texts .part", chance.random()),
        "choose on the page": lambda: _click_one(page, ".boxes .hit", chance.random()),
        "escape": lambda: page.keyboard.press("Escape"),
        "strip": strip,
        "keys": keys,
        "wheel": wheel,
        "zoom": zoom,
        "view": view,
    }


# Two frames, so that what a move changed has been seen and drawn.
_FRAMES = (
    "new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"
)


def _settle(page: Page, history: list[str]) -> None:
    """Wait until nothing is wrong, and stays so."""
    clean = 0
    wrong: list[str] = []
    for _ in range(100):
        page.evaluate(_FRAMES)
        wrong = page.evaluate(_WRONG)
        clean = 0 if wrong else clean + 1
        if clean == 2:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"{wrong[:8]} after {len(history)} moves: {history[-12:]}")


@pytest.mark.parametrize("seed", [1, 2])
def test_any_moves_keep_the_budgets_and_the_page_on_screen(
    open_tab: Open, tmp_path: Path, seed: int
) -> None:
    chance = random.Random(seed)  # noqa: S311 - which moves, not a secret
    tab = open_tab()
    tab.context.add_init_script(COUNT_PICTURES)
    with running(opened=_document(tmp_path)) as app:
        page = open_document(tab, app, "opened")
        expect(page.locator(".part").first).to_be_visible()
        moves = _moves(page, chance)
        history: list[str] = []
        _settle(page, history)
        for _ in range(80):
            # Choosing, going far and letting go are the ones that hold pages.
            (name,) = chance.choices(list(moves), [2, 2, 3, 3, 1, 2, 1, 1])
            detail = moves[name]()
            history.append(f"{name} {detail}" if isinstance(detail, str) else name)
            _settle(page, history)

    assert tab.errors == []
    assert tab.violations() == []
