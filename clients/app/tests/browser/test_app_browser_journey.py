"""The whole journey with the app's own reading process and the real layout model,
against the stand-in engine (C314, C322): drop a document, watch it being read,
stop it, read it again and delete it. Nothing but the app is asked for anything.

`just test-app-loopback` runs it on Linux in a network namespace that has only a
loopback interface, with the app, the engine and the browser inside it."""

import errno
import os
import re
import socket
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

pytest.importorskip("termios", reason="documents are read in processes of POSIX means")

from avikala_app.engine import EngineAddress
from browser.conftest import Open
from browser.test_app_browser_reading import (
    STATEMENT,
    dock_heading,
    drop,
    home,
    pictures_drawn,
)
from browser.viewer_support import in_menu
from engine_support import standin_engine
from webapp_support import running

# Room for the layout model on a slow, shared machine.
_WHILE_IT_READS = 120_000
# The stand-in's tables state no total, so that not everything is checked.
_READ = re.compile("Not everything was checked|One part was not read")


def test_a_document_is_read_watched_stopped_and_deleted(
    open_tab: Open, layout_weights: Path, tmp_path: Path
) -> None:
    del layout_weights
    folder = tmp_path / "kept"
    tab = open_tab()
    with (
        standin_engine("--gate") as engine,
        running(EngineAddress(engine.url), folder=folder) as app,
    ):
        page = home(tab, app)
        drop(page, ("statement.pdf", STATEMENT))

        # Its regions are on the page before any of them is read.
        expect(page.locator(".thumb")).to_have_count(3)
        expect(page.locator('.paper[data-page="1"] g.waiting').first).to_be_attached(
            timeout=_WHILE_IT_READS
        )
        expect(dock_heading(page)).to_contain_text("Reading page")
        engine.wait_until(lambda asked: asked["held"] >= 1)
        engine.release(6)
        expect(page.locator('.page[data-page="1"] .part p').first).to_be_visible(
            timeout=_WHILE_IT_READS
        )

        page.get_by_role("button", name="Stop").click()
        expect(dock_heading(page)).to_have_text("You stopped the reading")
        # What was found stays where it stands, on both sides, read or not.
        boxes = page.locator('.paper[data-page="1"] g[data-at]').count()
        expect(page.locator('.page[data-page="1"] .part')).to_have_count(boxes)
        expect(page.locator(".dock")).to_contain_text("found w")
        sent = len(engine.completions())

        page.get_by_role("button", name="Read it again").click()
        expect(dock_heading(page)).to_contain_text("Reading page")
        # It is read from the start, so the engine is asked again.
        stops = time.monotonic() + 60
        while len(engine.completions()) <= sent:
            assert time.monotonic() < stops, "the engine was not asked again"
            page.wait_for_timeout(50)
        engine.release()
        expect(page.get_by_role("progressbar")).to_have_count(
            0, timeout=_WHILE_IT_READS
        )
        # Which part the stand-in cuts off depends on which request came first.
        expect(dock_heading(page)).to_have_text(_READ)

        in_menu(page, "Delete").click()
        page.get_by_role("dialog").get_by_role(
            "button", name="Delete", exact=True
        ).click()
        expect(
            page.get_by_role("heading", name="Drop a document here.")
        ).to_be_visible()
        expect(page.get_by_role("region", name="Your documents")).to_have_count(0)
        pictures_drawn(page)

    assert [one.name for one in folder.iterdir() if not one.name.startswith(".")] == []
    elsewhere = [
        request.url
        for request in tab.requests
        if not request.url.startswith((app.origin, "blob:", "data:"))
    ]
    assert elsewhere == []
    assert tab.violations() == []
    assert tab.errors == []


@pytest.mark.skipif(
    os.environ.get("AVIKALA_REQUIRE_LOOPBACK_ONLY") != "1",
    reason="run by just test-app-loopback, in a network namespace of its own",
)
def test_there_is_no_way_out_of_this_network() -> None:
    """That the journey above ran where nothing but this computer can be reached."""
    with socket.socket() as probe:
        probe.settimeout(5)
        # An address kept for documentation: no route leads to it from here.
        assert probe.connect_ex(("192.0.2.1", 80)) == errno.ENETUNREACH
