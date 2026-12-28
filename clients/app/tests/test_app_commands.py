"""A command the app tells a person to run is the one that works where they are:
behind ``uv run`` in a checkout of the repository, by its name where the package
is installed."""

from pathlib import Path

import pytest

from slm_ocr_app.commands import as_run
from webapp_support import running

_PACKAGE = "slm_ocr_app/commands.py"


def _module(root: Path, path: str, *, lock: bool) -> Path:
    module = root / path / _PACKAGE
    module.parent.mkdir(parents=True)
    module.touch()
    if lock:
        (root / "uv.lock").touch()
    return module


def test_in_a_checkout_a_command_is_run_with_uv(tmp_path: Path) -> None:
    module = _module(tmp_path, "clients/app/src", lock=True)

    assert as_run("slm-ocr setup", module) == "uv run slm-ocr setup"


@pytest.mark.parametrize(
    ("path", "lock"),
    [
        (".venv/lib/python3.12/site-packages", True),
        ("lib/python3.12/site-packages", False),
        ("clients/app/src", False),
    ],
    ids=["installed beside a checkout", "installed", "sources without a workspace"],
)
def test_where_it_is_installed_a_command_is_run_by_its_name(
    path: str, lock: bool, tmp_path: Path
) -> None:
    module = _module(tmp_path, path, lock=lock)

    assert as_run("slm-ocr setup", module) == "slm-ocr setup"


def test_these_tests_run_from_a_checkout() -> None:
    assert as_run("slm-ocr setup") == "uv run slm-ocr setup"


def test_the_page_says_how_the_app_is_started_where_it_is(tmp_path: Path) -> None:
    with running(folder=tmp_path / "kept") as app:
        served = app.call("/", token=None).body

    assert b'<meta name="slm-ocr-app-command" content="uv run slm-ocr app">' in served
