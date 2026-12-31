"""The frame of the app in a real browser: how it is opened, that the key stays
out of sight, what it says of the engine, and how it looks."""

import platform
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, expect

from avikala.local import engine as local_engine
from avikala.local.engine import Local
from avikala.pipeline import models
from avikala_app.engine import EngineAddress
from browser.conftest import RESULTS, Open, Tab
from webapp_support import (
    TOKEN,
    Running,
    listening,
    nothing_listens,
    opened_with,
    private_file,
    running,
    started,
    token_in,
)

HERE = "Everything is read on this computer, and nothing leaves it."


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """The command that starts the local engine is shown on a Mac."""
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")


def _open(tab: Tab, app: Running, key: str | None = TOKEN) -> None:
    fragment = "" if key is None else f"#token={key}"
    tab.page.goto(f"{app.origin}/{fragment}")


def _typefaces_loaded(tab: Tab) -> None:
    tab.page.evaluate("document.fonts.ready.then(() => document.fonts.status)")


def test_the_command_s_file_opens_the_app_and_the_key_stays_out_of_sight(
    open_tab: Open, tmp_path: Path
) -> None:
    tab = open_tab()
    with started(tmp_path, "--engine-url", nothing_listens()) as app:
        [address] = opened_with(tmp_path)
        token = token_in(private_file(app.said))
        origin = f"http://127.0.0.1:{app.port}"

        # The refresh replaces the file's page before WebKit says it has loaded,
        # so only its start is waited for, and then the app's address.
        tab.page.goto(address, wait_until="commit")
        tab.page.wait_for_url(f"{origin}/")
        status = tab.page.get_by_role("status")
        expect(status).to_have_text("The engine does not answer.")

        assert tab.page.url == f"{origin}/"
        assert tab.page.evaluate("location.href") == f"{origin}/"
        assert tab.page.evaluate("document.referrer") == ""
        calls = [r for r in tab.requests if urlsplit(r.url).scheme == "http"]
        assert {urlsplit(r.url).netloc for r in calls} == {f"127.0.0.1:{app.port}"}
        # The fragment is the browser's own: it is not sent.
        assert not [r for r in calls if token in r.url.partition("#")[0]]

        # The tab keeps the key. Firefox reports a typeface whose loading a reload,
        # or the end of the app, cuts off, so each is waited for.
        _typefaces_loaded(tab)
        tab.page.reload()
        expect(status).to_have_text("The engine does not answer.")
        _typefaces_loaded(tab)
    assert tab.errors == []
    assert tab.violations() == []


def test_the_key_reaches_the_server_in_the_one_header_alone(open_tab: Open) -> None:
    """Not in an address, a query or a referrer, and not for the page's files."""
    tab = open_tab()
    with listening(200) as engine, running(EngineAddress(engine.url)) as app:
        _open(tab, app)
        expect(tab.page.get_by_role("status")).to_have_text(HERE)
        tab.page.reload()
        expect(tab.page.get_by_role("status")).to_have_text(HERE)

    assert [path for path, _, _ in app.received].count("/api/state") == 2
    for path, query, headers in app.received:
        assert "referer" not in headers, path
        assert TOKEN not in path + query
        with_key = {name for name, value in headers.items() if TOKEN in value}
        called = path.startswith("/api/")
        assert with_key == ({"authorization"} if called else set()), path
    assert tab.page.url == f"{app.origin}/"


# Each thing the shell can say, with its headline.
_STATES = {
    "ready": "Drop a document here.",
    "no-engine": "No engine yet.",
    "starting": "The engine is starting.",
    "not-answering": "No answer.",
    "remote": "Drop a document here.",
    "no-key": "No key here.",
    "stopped": "Stopped.",
}
_SIZES = {1440: 900, 1024: 768, 390: 844}
# Of tokens.css's --room, the page's ground, in the theme that is meant, and of its
# text: what each is, and how far apart in contrast. A probe of its own is asked, so
# that the theme that the page is in does not answer for the one that is meant.
_GROUND = """(theme) => {
  const probe = document.createElement("div");
  probe.className = "probe";
  document.body.append(probe);
  const of = (token) => {
    probe.style.colorScheme = theme;
    probe.style.color = `var(${token})`;
    return getComputedStyle(probe).color;
  };
  const light = (colour) => {
    const parts = colour.match(/[\\d.]+/g).slice(0, 3).map((part) => part / 255);
    const [r, g, b] = parts.map((c) =>
      c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const [room, ink] = [of("--room"), of("--ink")];
  probe.remove();
  const [low, high] = [light(room), light(ink)].sort((a, b) => a - b);
  return {
    room, contrast: (high + 0.05) / (low + 0.05), dark: light(room) < light(ink),
    shown: getComputedStyle(document.body).backgroundColor,
  };
}"""


# The surfaces and the ink of tokens.css, held here once: elsewhere a colour is held
# by its token's name and its contrast, and a wrong value would pass there.
_VALUES = {
    "--room": ("rgb(225, 228, 231)", "rgb(22, 22, 23)"),
    "--room-at-mark": ("rgb(210, 214, 218)", "rgb(14, 14, 15)"),
    "--room-deep": ("rgb(210, 214, 218)", "rgb(32, 32, 34)"),
    "--sheet": ("rgb(255, 255, 255)", "rgb(35, 35, 37)"),
    "--ink": ("rgb(22, 23, 24)", "rgb(243, 243, 243)"),
    "--failed": ("rgb(22, 23, 24)", "rgb(243, 243, 243)"),
    "--doubtful": ("rgb(107, 79, 0)", "rgb(255, 214, 10)"),
    "--sums": ("rgb(174, 32, 8)", "rgb(255, 122, 99)"),
    "--unjudged": ("rgb(79, 83, 88)", "rgb(189, 189, 192)"),
    "--corrected": ("rgb(27, 63, 224)", "rgb(163, 180, 255)"),
}


def test_the_tokens_have_the_values_that_were_chosen(open_tab: Open) -> None:
    tab = open_tab()
    with running() as app:
        _open(tab, app)
        found = tab.page.evaluate(
            """(tokens) => {
          const probe = document.createElement("div");
          document.body.append(probe);
          return Object.fromEntries(tokens.map((token) => {
            probe.style.color = `var(${token})`;
            return [token, ["light", "dark"].map((theme) => {
              probe.style.colorScheme = theme;
              return getComputedStyle(probe).color;
            })];
          }));
        }""",
            list(_VALUES),
        )
    assert {token: tuple(both) for token, both in found.items()} == _VALUES


def _is_in(page: Page, theme: str) -> None:
    """The page stands on this theme's ground, whose text has all the contrast that
    a page's text is to have."""
    ground = page.evaluate(_GROUND, theme)
    assert ground["shown"] == ground["room"]
    assert ground["dark"] == (theme == "dark")
    assert ground["contrast"] >= 7


@pytest.mark.parametrize("state", _STATES)
@pytest.mark.usefixtures("mac")
def test_a_state_shows_as_designed_in_both_themes(
    open_tab: Open, browser_name: str, state: str
) -> None:
    status = {"starting": 503, "not-answering": 500}.get(state, 200)
    with listening(status) as engine:
        address = EngineAddress(engine.url)
        if state == "no-engine":
            address = EngineAddress(nothing_listens())
        elif state == "remote":
            # Not a loopback address, and yet nothing leaves this computer.
            address = EngineAddress(f"http://0.0.0.0:{engine.port}", named=True)
        tab = open_tab()
        with running(address) as app:
            _open(tab, app, None if state == "no-key" else TOKEN)
            if state != "stopped":
                _look(tab, browser_name, state)
        if state == "stopped":
            # The page asks again, and there is no server any more.
            tab.page.evaluate(f"location.hash = 'token={TOKEN}x'")
            _look(tab, browser_name, state)
            tab.errors.clear()  # The browser's own word of the failed call.
    assert tab.errors == []


def _shoot(tab: Tab, path: Path) -> None:
    """A screenshot, without what taking it makes the page complain of: to take
    one, Playwright's WebKit adds a style to the page, which the policy refuses."""
    violations = len(tab.violations())
    errors = len(tab.errors)
    tab.page.screenshot(path=path)
    tab.page.evaluate(f"window.__violations.length = {violations}")
    del tab.errors[errors:]


def _look(tab: Tab, browser_name: str, state: str) -> None:
    page = tab.page
    expect(page.get_by_role("heading", name=_STATES[state])).to_be_visible()
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)  # pyright: ignore[reportArgumentType]
        for width, height in _SIZES.items():
            page.set_viewport_size({"width": width, "height": height})
            page.evaluate("document.fonts.ready")
            overflow = page.evaluate(
                "(() => { const home = document.querySelector('.home');"
                " return home.scrollWidth - home.clientWidth; })()"
            )
            assert overflow <= 0, f"sideways scrolling at {width}"
            _shoot(
                tab,
                RESULTS / "screenshots" / browser_name / f"{state}-{theme}-{width}.png",
            )
        _is_in(page, theme)
    # And at the narrowest width that has to work (DESIGN.md).
    page.set_viewport_size({"width": 320, "height": 640})
    assert page.evaluate(
        "document.querySelector('.home').scrollWidth <= window.innerWidth"
    )
    assert tab.violations() == []
    assert not [e for e in tab.errors if "Content Security Policy" in e]
    if state == "no-key":
        tab.errors.clear()


def test_the_engine_elsewhere_is_named_all_the_time_and_asked_once(
    open_tab: Open,
) -> None:
    tab = open_tab()
    with listening(503) as engine:
        address = EngineAddress(f"http://0.0.0.0:{engine.port}", named=True)
        with running(address) as app:
            _open(tab, app)
            banner = tab.page.get_by_text(
                f"Pictures of the regions of a document go to 0.0.0.0:{engine.port}."
            )
            expect(banner).to_be_visible()
            expect(tab.page.get_by_text("nothing leaves it")).to_have_count(0)
            tab.page.wait_for_timeout(4500)

        # Asking an engine elsewhere again could start a machine that costs money.
        assert len(engine.asked) == 1
        assert [c for c in app.answered if c[1] == "/api/state"] == [
            ("GET", "/api/state", 200)
        ]


def test_the_page_notices_an_engine_that_starts(open_tab: Open) -> None:
    url = nothing_listens()
    port = urlsplit(url).port
    assert port
    tab = open_tab()
    with running(EngineAddress(url)) as app:
        _open(tab, app)
        status = tab.page.get_by_role("status")
        expect(status).to_have_text("No engine is running.")
        with listening(200, port=port):
            expect(status).to_have_text(HERE)


def test_the_page_goes_on_when_an_engine_has_loaded(open_tab: Open) -> None:
    url = nothing_listens()
    port = urlsplit(url).port
    assert port
    tab = open_tab()
    heading = tab.page.get_by_role("heading", level=1)
    with running(EngineAddress(url)) as app:
        with listening(503, port=port):
            _open(tab, app)
            expect(heading).to_have_accessible_name("The engine is starting.")
        with listening(200, port=port):
            expect(heading).to_have_accessible_name("Drop a document here.")


def test_the_start_page_names_the_app_in_the_colours_of_the_theme(
    open_tab: Open,
) -> None:
    tab = open_tab(color_scheme="dark")
    with listening(200) as engine, running(EngineAddress(engine.url)) as app:
        _open(tab, app)
        page = tab.page
        logo = page.get_by_role("img", name="Avikala")
        expect(logo).to_be_visible()
        ground = "node => getComputedStyle(node).backgroundImage"
        origin = f"{app.origin}/logo"
        assert logo.evaluate(ground) == f'url("{origin}/logo-on-midnight.svg")'

        page.get_by_role("button", name="Light").click()
        assert logo.evaluate(ground) == f'url("{origin}/logo-on-white.svg")'

        # Whatever the width, it is whole and beside the switch.
        page.set_viewport_size({"width": 320, "height": 640})
        box = logo.bounding_box()
        switch = page.get_by_role("button", name="Dark").bounding_box()
        assert box
        assert switch
        assert box["x"] >= 0
        assert box["x"] + box["width"] <= switch["x"]
        assert switch["x"] + switch["width"] <= 320
    assert ("GET", "/logo/logo-on-white.svg", 200) in app.answered
    assert tab.errors == []


def test_the_theme_follows_the_system_until_it_is_switched(
    open_tab: Open, browser_name: str
) -> None:
    tab = open_tab(color_scheme="dark")
    with listening(200) as engine, running(EngineAddress(engine.url)) as app:
        _open(tab, app)
        page = tab.page
        expect(page.get_by_role("status")).to_have_text(HERE)
        _is_in(page, "dark")

        # By keyboard: the switch is the first thing to reach, and shows it. Safari
        # reaches a button with Option and Tab unless set otherwise.
        page.keyboard.press("Alt+Tab" if browser_name == "webkit" else "Tab")
        light = page.get_by_role("button", name="Light")
        expect(light).to_be_focused()
        assert light.evaluate("node => getComputedStyle(node).outlineStyle") == "solid"
        page.keyboard.press("Enter")

        _is_in(page, "light")
        expect(page.get_by_role("button", name="Dark")).to_be_focused()
        page.reload()
        expect(page.get_by_role("button", name="Dark")).to_be_visible()
        _is_in(page, "light")


def test_the_typefaces_are_the_app_s_own(open_tab: Open) -> None:
    tab = open_tab()
    with running() as app:
        _open(tab, app)
        expect(tab.page.get_by_role("heading", level=1)).to_be_visible()
        # A letter beyond the first Latin set brings in the second file.
        tab.page.evaluate("document.fonts.load('16px \"Atkinson Next\"', 'ő')")
        _typefaces_loaded(tab)
        loaded = tab.page.evaluate(
            "[...document.fonts].filter((face) => face.status === 'loaded')"
            ".map((face) => face.family.replaceAll('\"', ''))"
        )
        files = {urlsplit(r.url).path for r in tab.requests if "/fonts/" in r.url}

    assert {"Atkinson Next", "Redaction", "Redaction 70"} <= set(loaded)
    assert "/fonts/atkinson-hyperlegible-next-latin-ext-400-normal.woff2" in files


@pytest.mark.parametrize("profile", [local_engine.DEFAULT_PROFILE, "qwen3.5-4b"])
def test_the_command_to_set_up_an_engine_can_be_copied(
    profile: str,
    open_tab: Open,
    browser_name: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """With what it downloads for whichever profile is the default."""
    if browser_name != "chromium":
        pytest.skip("only Chromium lets a test grant the clipboard")
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    monkeypatch.setattr(local_engine, "physical_memory", lambda: 64 * 2**30)
    monkeypatch.setattr(local_engine, "DEFAULT_PROFILE", profile)
    monkeypatch.setenv(models.MODELS_DIR_VARIABLE, str(tmp_path / "models"))
    local = Local()
    size = sum(one.size for one, _ in local.installed(profile))
    size += sum(one.size or 0 for one in local.layout_files)
    tab = open_tab()
    tab.context.grant_permissions(["clipboard-read", "clipboard-write"])
    with running(EngineAddress(nothing_listens())) as app:
        _open(tab, app)
        expect(tab.page.get_by_text("uv run avikala setup", exact=True)).to_be_visible()
        expect(tab.page.get_by_text(f"about {size / 1e9:.1f} GB")).to_be_visible()
        tab.page.get_by_role("button", name="Copy").click()
        expect(tab.page.get_by_role("button", name="Copied")).to_be_visible()

        copied = tab.page.evaluate("navigator.clipboard.readText()")

    assert copied == "uv run avikala setup"


# What has the focus, if it is a box and nothing that can be pressed or typed in, or
# if nothing shows that it has it.
_IDLE_STOP = """() => {
  const held = document.activeElement;
  if (!held || held === document.body || held === document.documentElement) return null;
  const at = `${held.localName} ${held.className}`;
  if (!held.matches("a, button, input, textarea, [tabindex]")) return `a box: ${at}`;
  if (getComputedStyle(held).outlineStyle === "none") return `not shown: ${at}`;
  return null;
}"""


@pytest.mark.parametrize("size", [(1440, 900), (1440, 600), (390, 844)])
def test_every_stop_of_the_start_page_is_one_to_do_something_at(
    open_tab: Open, browser_name: str, size: tuple[int, int]
) -> None:
    """A box that scrolls is a stop in some browsers, one without a name."""
    tab = open_tab(width=size[0], height=size[1])
    with running(EngineAddress(nothing_listens())) as app:
        _open(tab, app)
        page = tab.page
        last = page.get_by_role("region", name="Samples").get_by_role("link").last
        expect(last).to_be_attached()
        # The page is longer than the window, which scrolls it.
        assert page.evaluate("document.documentElement.scrollHeight > innerHeight")
        reached: list[str] = []
        for _ in range(20):
            page.keyboard.press("Alt+Tab" if browser_name == "webkit" else "Tab")
            assert page.evaluate(_IDLE_STOP) is None
            reached.append(page.evaluate("document.activeElement.localName"))
            if last.evaluate("node => node === document.activeElement"):
                break
        assert reached[0] == "button"
        expect(last).to_be_focused()
        expect(last).to_be_in_viewport()
    assert tab.errors == []


def test_a_button_pressed_at_its_rim_is_pressed(open_tab: Open) -> None:
    """One that drew back from under the pointer while it is held would lose it."""
    tab = open_tab()
    with listening(200) as engine, running(EngineAddress(engine.url)) as app:
        _open(tab, app)
        page = tab.page
        choose = page.get_by_role("button", name="Dark")
        box = choose.bounding_box()
        assert box
        page.mouse.move(box["x"] + 0.4, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.wait_for_timeout(250)
        assert choose.bounding_box() == box
        page.mouse.up()
        expect(page.get_by_role("button", name="Light")).to_be_visible()
    assert tab.errors == []


@pytest.mark.parametrize("size", [(1440, 600), (1100, 500), (390, 700)])
def test_what_is_gone_to_backwards_is_clear_of_the_masthead(
    open_tab: Open, browser_name: str, size: tuple[int, int]
) -> None:
    tab = open_tab(width=size[0], height=size[1])
    with running(EngineAddress(nothing_listens())) as app:
        _open(tab, app)
        page = tab.page
        links = page.get_by_role("region", name="Samples").get_by_role("link")
        expect(links).to_have_count(5)
        page.wait_for_load_state("networkidle")
        links.last.focus()
        page.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
        for _ in range(5):
            page.keyboard.press(
                "Alt+Shift+Tab" if browser_name == "webkit" else "Shift+Tab"
            )
            page.wait_for_timeout(100)
            over = page.evaluate(
                """() => {
              const held = document.activeElement;
              if (held.closest(".masthead")) return 0;
              const bar = document.querySelector(".masthead").getBoundingClientRect();
              const at = held.getBoundingClientRect();
              // One that is higher than the room below the bar cannot be all there.
              return at.height > innerHeight - bar.bottom ? 0 : bar.bottom - at.top;
            }"""
            )
            assert over <= 0, f"{over} px of it are under the masthead"
    assert tab.errors == []
