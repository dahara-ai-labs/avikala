"""No test of the app opens a browser of this computer, whatever goes wrong in
it: one that needs a browser starts its own."""

import gc
import os
import tracemalloc
import webbrowser
from collections.abc import Generator
from pathlib import Path

import pytest

from avikala.pipeline import models

# Set to have the warning of a socket left open say where it was made. It slows
# everything down, so that the tests that hold a time fail with it.
if os.environ.get("AVIKALA_TEST_TRACEMALLOC"):
    tracemalloc.start(8)


@pytest.fixture(autouse=True)
def what_is_left_open_is_told_of_its_test() -> Generator[None]:
    """A socket that is dropped unclosed is warned of when it is collected, which
    can be many tests later. Collected after each test, the warning is that of the
    test that left it."""
    yield
    gc.collect()


@pytest.fixture(autouse=True)
def no_browser(monkeypatch: pytest.MonkeyPatch) -> None:

    def refuse(url: str) -> bool:
        return False

    monkeypatch.setattr(webbrowser, "open", refuse)


@pytest.fixture(autouse=True)
def no_engine_of_this_computer_s(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """A test never finds, and so never starts, a local engine that was set up on
    this computer. What a test starts in a process of its own has a ``HOME`` of
    its own."""
    nowhere = tmp_path_factory.getbasetemp() / "no-local-engine"
    monkeypatch.setattr("avikala.local.engine.cache_dir", lambda: nowhere)


@pytest.fixture(scope="session")
def layout_weights() -> Path:
    """The layout model's weights, without which a document is not read. A test
    that uses them is skipped where they are missing, or fails where they are
    required, as in CI. Fetch them with ``just fetch-models``."""
    try:
        return models.check_layout_model()
    except models.MissingWeightsError as error:
        if os.environ.get("AVIKALA_REQUIRE_LAYOUT_MODEL") == "1":
            pytest.fail(f"{error} (AVIKALA_REQUIRE_LAYOUT_MODEL=1)", pytrace=False)
        pytest.skip(str(error))
