"""The browsers of the app's tests (C322). ``AVIKALA_APP_BROWSERS`` names those
to drive, all three if unset. A browser that is not installed skips its tests,
unless ``AVIKALA_REQUIRE_BROWSERS`` is set, as in CI."""

import os
import re
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from playwright.sync_api import (
    Browser,
    BrowserContext,
    Error,
    Page,
    Request,
    ViewportSize,
    expect,
    sync_playwright,
)

BROWSERS = os.environ.get("AVIKALA_APP_BROWSERS", "").split() or [
    "chromium",
    "webkit",
    "firefox",
]

# The screenshots and traces that CI keeps with the run.
RESULTS = Path(__file__).resolve().parents[2] / "test-results"

_VIOLATIONS = (
    "window.__violations = [];"
    "document.addEventListener('securitypolicyviolation', (event) => "
    "window.__violations.push(`${event.effectiveDirective} ${event.blockedURI}`));"
)

# Each page's text is fetched by itself, two at a time, so pages arrive in any
# order, and a test that waits for one page and then looks at another passes only
# by chance. To find such a test, run these tests with each answer for a page
# held back by up to so many milliseconds, drawn from a fixed seed:
#
#     AVIKALA_APP_LATE_PAGES_MS=400 just test-app-browsers
_LATE_MS = int(os.environ.get("AVIKALA_APP_LATE_PAGES_MS", "0"))
# How long a test waits for what is to come before it fails; one that passes waits
# no longer than that takes. Playwright's own 5 s are too few for a document that is
# read by a process of its own on a loaded machine. With late pages, a document of
# many pages is longer in coming.
expect.set_options(timeout=60_000 if _LATE_MS else 30_000)
_LATE = """((most) => {
  const real = window.fetch.bind(window);
  let seed = 1;
  const draw = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  window.fetch = async (...given) => {
    const answer = await real(...given);
    if (/\\/pages\\/\\d+$/.test(String(given[0]?.url ?? given[0])))
      await new Promise((done) => setTimeout(done, draw() * most));
    return answer;
  };
})"""


# CI runs the tests of each browser in two halves, side by side: 1 or 2, and all of
# them if unset. Every other test, so that the long files are shared out.
_HALF = os.environ.get("AVIKALA_APP_HALF", "")
if _HALF not in ("", "1", "2"):
    raise pytest.UsageError(f"AVIKALA_APP_HALF is 1 or 2, not {_HALF!r}")


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    if not _HALF:
        return
    here = [one for one in items if one.path.is_relative_to(Path(__file__).parent)]
    others = here[int(_HALF) % 2 :: 2]
    config.hook.pytest_deselected(items=others)
    left_out = set(others)
    items[:] = [one for one in items if one not in left_out]


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "browser_name" in metafunc.fixturenames:
        metafunc.parametrize("browser_name", BROWSERS, scope="module")


@pytest.fixture(scope="module")
def browser(
    browser_name: str, tmp_path_factory: pytest.TempPathFactory
) -> Generator[Browser]:
    # macOS 27 keeps a Firefox that a terminal started out of its folder of
    # application data, and it then does not start (Mozilla bug 2078511). A
    # folder of the test's own takes its place, on every system.
    data = str(tmp_path_factory.mktemp("firefox-data"))
    environment: dict[str, str | float | bool] = {
        **os.environ,
        "MOZ_APP_DATA": data,
        "MOZ_LOCAL_APP_DATA": data,
    }
    with sync_playwright() as playwright:
        kind = getattr(playwright, browser_name)
        try:
            launched: Browser = kind.launch(env=environment)
        except Error as error:
            if "Executable doesn't exist" not in error.message:
                raise
            message = f"{browser_name} is not installed: just app-browsers"
            if os.environ.get("AVIKALA_REQUIRE_BROWSERS"):
                pytest.fail(message)
            pytest.skip(message)
        yield launched
        launched.close()


@dataclass
class Tab:
    """A page, and what it asked for and complained of."""

    page: Page
    context: BrowserContext
    requests: list[Request] = field(default_factory=list[Request])
    errors: list[str] = field(default_factory=list[str])

    def violations(self) -> list[str]:
        return self.page.evaluate("window.__violations")


type Open = Callable[..., Tab]


@pytest.fixture
def open_tab(
    browser: Browser, browser_name: str, request: pytest.FixtureRequest
) -> Generator[Open]:
    """Open a tab of a browser profile of its own, traced."""
    tabs: list[Tab] = []

    def open_(
        *,
        width: int = 1440,
        height: int = 900,
        color_scheme: str = "light",
        scale: float = 1,
    ) -> Tab:
        context = browser.new_context(
            viewport=ViewportSize(width=width, height=height),
            color_scheme="dark" if color_scheme == "dark" else "light",
            device_scale_factor=scale,
        )
        context.set_default_timeout(15_000)
        context.tracing.start(snapshots=True, screenshots=True)
        context.add_init_script(_VIOLATIONS)
        if _LATE_MS:
            context.add_init_script(f"{_LATE}({_LATE_MS})")
        tab = Tab(context.new_page(), context)
        tab.page.on("request", tab.requests.append)
        tab.page.on("pageerror", lambda error: tab.errors.append(str(error)))
        tab.page.on(
            "console",
            lambda said: tab.errors.append(said.text) if said.type == "error" else None,
        )
        tabs.append(tab)
        return tab

    yield open_
    name = re.sub(r"[^A-Za-z0-9_.-]+", "-", request.node.name).strip("-")
    for number, tab in enumerate(tabs):
        try:
            tab.context.tracing.stop(path=RESULTS / "traces" / f"{name}-{number}.zip")
            tab.context.close()
        except Error:  # The browser is gone, which the test has said.
            pass
