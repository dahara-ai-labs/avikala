"""No test of the app opens a browser of this computer, whatever goes wrong in
it: one that needs a browser starts its own."""

import os
import webbrowser
from pathlib import Path

import pytest

from slm_ocr.pipeline import models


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
    monkeypatch.setattr("slm_ocr.local.engine.cache_dir", lambda: nowhere)


@pytest.fixture(scope="session")
def layout_weights() -> Path:
    """The layout model's weights, without which a document is not read. A test
    that uses them is skipped where they are missing, or fails where they are
    required, as in CI. Fetch them with ``just fetch-models``."""
    try:
        return models.check_layout_model()
    except models.MissingWeightsError as error:
        if os.environ.get("SLM_OCR_REQUIRE_LAYOUT_MODEL") == "1":
            pytest.fail(f"{error} (SLM_OCR_REQUIRE_LAYOUT_MODEL=1)", pytrace=False)
        pytest.skip(str(error))
