"""A command the app tells a person to run is the one that works where they are:
behind ``uv run`` in a checkout of the repository, by its name where the package
is installed."""

import shlex
from pathlib import Path

import pytest

from avikala.local.engine import Local
from avikala.pipeline import cli as pipeline_cli
from avikala_app import cli as app_cli
from avikala_app.commands import as_run
from opened_support import element, files, plain_pages
from webapp_support import running

_PACKAGE = "avikala_app/commands.py"


def _module(root: Path, path: str, *, lock: bool) -> Path:
    module = root / path / _PACKAGE
    module.parent.mkdir(parents=True)
    module.touch()
    if lock:
        (root / "uv.lock").touch()
    return module


def test_in_a_checkout_a_command_is_run_with_uv(tmp_path: Path) -> None:
    module = _module(tmp_path, "clients/app/src", lock=True)

    assert as_run("avikala setup", module) == "uv run avikala setup"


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

    assert as_run("avikala setup", module) == "avikala setup"


def test_these_tests_run_from_a_checkout() -> None:
    assert as_run("avikala setup") == "uv run avikala setup"


def test_the_page_says_how_the_app_is_started_where_it_is(tmp_path: Path) -> None:
    with running(folder=tmp_path / "kept") as app:
        served = app.call("/", token=None).body

    assert b'<meta name="avikala-app-command" content="uv run avikala app">' in served


_DOCS = Path(__file__).resolve().parents[3] / "docs/app.md"


def _documented() -> list[str]:
    """The ``avikala`` command lines of the code blocks of docs/app.md."""
    blocks = _DOCS.read_text(encoding="utf-8").split("```")[1::2]
    return [
        line.strip()
        for block in blocks
        for line in block.splitlines()
        if line.strip().startswith("uv run avikala ")
    ]


def test_docs_give_commands_to_run() -> None:
    assert len(_documented()) > 4


@pytest.mark.parametrize("line", _documented())
def test_a_documented_command_line_is_one_its_command_takes(line: str) -> None:
    words = shlex.split(line, comments=True)[3:]  # After `uv run avikala`.
    if words[0] == "app":
        app_cli._parser().parse_args(words[1:])  # pyright: ignore[reportPrivateUsage]
    else:
        pipeline_cli._parser(Local()).parse_args(words)  # pyright: ignore[reportPrivateUsage]


def test_the_page_says_the_command_with_the_document_that_was_given(
    tmp_path: Path,
) -> None:
    opened = files(tmp_path, plain_pages(1), [element(1)])
    with running(opened=opened, folder=tmp_path / "kept") as app:
        served = app.call("/", token=None).body

    command = b"uv run avikala app DOCUMENT --result RESULT.json"
    assert b'<meta name="avikala-app-command" content="%s">' % command in served


@pytest.mark.parametrize(
    ("forget", "keeps"), [(False, b"until_deleted"), (True, b"until_stopped")]
)
def test_the_page_says_how_long_what_it_takes_in_is_kept(
    tmp_path: Path, forget: bool, keeps: bytes
) -> None:
    with running(folder=tmp_path / "kept", forget=forget) as app:
        served = app.call("/", token=None).body

    assert b'<meta name="avikala-app-keeps" content="%s">' % keeps in served
