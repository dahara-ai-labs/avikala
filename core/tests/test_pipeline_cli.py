"""The ``avikala`` command."""

import importlib
import importlib.util
import subprocess
import sys
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from typing import NoReturn

import httpx
import pytest

from avikala.pipeline import cli, models
from avikala_app import cli as app_cli


def _refuse(request: httpx.Request) -> httpx.Response:
    return httpx.Response(404)


def test_models_fetch_exits_1_and_says_why_when_a_download_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(
        ["models", "fetch", "--models-dir", str(tmp_path)],
        transport=httpx.MockTransport(_refuse),
    )

    out = capsys.readouterr()
    assert code == 1
    assert "404" in out.err
    assert out.out == ""


def test_models_fetch_exits_1_and_says_why_when_the_files_cannot_be_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    models_dir = tmp_path / "a-file"
    models_dir.write_text("not a directory")

    code = cli.main(
        ["models", "fetch", "--models-dir", str(models_dir)],
        transport=httpx.MockTransport(_refuse),
    )

    out = capsys.readouterr()
    assert code == 1
    [line] = out.err.splitlines()
    assert line.startswith("avikala: ")
    assert str(models_dir) in line
    assert out.out == ""


def test_models_fetch_reads_the_directory_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AVIKALA_MODELS_DIR", str(tmp_path))
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(404)

    cli.main(["models", "fetch"], transport=httpx.MockTransport(answer))

    assert asked
    assert models.layout_model_dir(tmp_path).is_dir()


@pytest.mark.parametrize(
    "arguments",
    [[], ["models"], ["models", "fetch", "--unknown"], ["unknown"]],
    ids=["no command", "no subcommand", "unknown option", "unknown command"],
)
def test_a_wrong_command_line_is_a_usage_error(
    arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(arguments)

    out = capsys.readouterr()
    assert exit_info.value.code == 2
    assert "usage: avikala" in out.err
    assert out.out == ""


def test_the_console_script_is_installed() -> None:
    script = Path(sys.executable).with_name("avikala")

    run = subprocess.run(  # noqa: S603 - the project's own script
        [str(script), "models", "fetch", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert run.returncode == 0, run.stderr
    assert "--models-dir" in run.stdout


def test_app_hands_its_arguments_to_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[list[str]] = []

    def app_main(arguments: Sequence[str]) -> int:
        given.append(list(arguments))
        return 7

    monkeypatch.setattr(app_cli, "main", app_main)

    assert cli.main(["app", "--port", "8000", "--help"]) == 7
    assert given == [["--port", "8000", "--help"]]


def _missing(monkeypatch: pytest.MonkeyPatch, module: str) -> None:
    """Make every import find that ``module`` is not installed."""

    def not_found(name: str) -> NoReturn:
        raise ModuleNotFoundError(f"No module named {module!r}", name=module)

    monkeypatch.setattr(importlib, "import_module", not_found)


def test_app_says_how_to_install_the_app_where_it_is_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An installation of ``avikala`` alone, such as an image, has no app."""
    _missing(monkeypatch, "avikala_app")

    code = cli.main(["app"])

    out = capsys.readouterr()
    assert code == 1
    assert out.out == ""
    # From the package index, at the version that answers and no other.
    assert out.err == (
        "avikala: the app is not installed. It is this package's extra `app`: "
        "`uv tool install --reinstall --python 3.12 "
        f'"avikala[app]=={version("avikala")}"` installs it. From a checkout of '
        "the repository, `uv run avikala app` runs it.\n"
    )


def test_a_module_the_app_lacks_is_not_put_down_to_the_app_s_absence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _missing(monkeypatch, "starlette")

    with pytest.raises(ModuleNotFoundError):
        cli.main(["app"])


def test_the_help_lists_the_app(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--help"])

    assert exit_info.value.code == 0
    assert "open the app in a browser" in capsys.readouterr().out


def test_the_help_leaves_the_app_out_where_it_is_not_installed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    found = importlib.util.find_spec

    def without_the_app(name: str, package: str | None = None) -> object:
        return None if name == "avikala_app" else found(name, package)

    monkeypatch.setattr(importlib.util, "find_spec", without_the_app)

    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--help"])

    listed = capsys.readouterr().out
    assert exit_info.value.code == 0
    assert "parse" in listed
    assert "app" not in listed.split()
    assert "open the app in a browser" not in listed
