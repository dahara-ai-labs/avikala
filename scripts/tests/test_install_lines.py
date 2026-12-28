"""No file says to install this project by a bare package name.

The project holds no name on a package index, so a line that installs one by
name installs whatever somebody else has put there, or puts there later. Only
the Git address may be shown, or a path in a checkout.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# A flag before the name, with its value where it takes one apart. `--from` is
# one only where it names this project too: with an address, what follows the
# address is the name of a command.
_FLAG = (
    r"(?:\s+(?:(?:--python|-p|--with)[= ]\S+|--from(?=[= ]+[\"']?slm[-_])"
    r"|-{1,2}(?!from\b)[\w-]+(?:=\S+)?))*"
)

# The command that installs from a package index, its flags, and then a name of
# this project's: not an address or a path, which begin otherwise, and not a
# name that says its address (`name[extra] @ git+…`), which is installed from
# there.
_BY_NAME = re.compile(
    r"\b(?:pipx?3?\s+(?:install|run)|uv\s+(?:tool\s+(?:install|run|upgrade)"
    r"|pip\s+install|add)|uvx)" + _FLAG + r"[\s=]+[\"']?"
    r"slm[-_]ocr(?:-(?:app|mcp|bench))?(?![\w/-])"
    r"(?!(?:\[[\w,.-]+\])?\s*@\s*(?:git\+|https:|file:))"
)


def lines_installing_by_name(text: str) -> list[str]:
    return [match.group() for match in _BY_NAME.finditer(text)]


@pytest.mark.parametrize(
    "line",
    [
        "uv tool install slm-ocr",
        "uv tool install --python 3.12 slm-ocr",
        "uv tool install 'slm-ocr==0.6.0'",
        "uv tool upgrade slm-ocr",
        "uv tool run slm_ocr setup",
        "uvx slm-ocr parse my.pdf",
        "uv add slm-ocr",
        "uv pip install slm-ocr",
        "pip install slm-ocr",
        "pip3 install --upgrade slm-ocr",
        "pipx install slm-ocr-mcp",
        "uvx --from slm-ocr slm-ocr setup",
        'uv tool install "slm-ocr-mcp[local]"',
        'uv tool install "slm-ocr-mcp[local]==0.6.0"',
    ],
)
def test_an_install_by_name_is_seen(line: str) -> None:
    assert lines_installing_by_name(f"Run `{line}`.")


@pytest.mark.parametrize(
    "line",
    [
        'uv tool install "git+https://github.com/o/slm-ocr-pipeline.git#subdirectory=core"',
        "uv tool install /path/to/slm-ocr-pipeline/clients/mcp",
        'uv tool install "slm-ocr-mcp[local] @ git+https://github.com/o/r.git"',
        'uv tool install --reinstall "slm-ocr @ git+https://github.com/o/r.git"',
        'uvx --from "git+https://github.com/o/slm-ocr-pipeline.git" slm-ocr setup',
        "uv tool uninstall slm-ocr",
        "uv run slm-ocr parse document.pdf",
        "cd slm-ocr-pipeline",
    ],
)
def test_an_install_from_elsewhere_is_not(line: str) -> None:
    assert not lines_installing_by_name(line)


def test_no_tracked_file_installs_by_name() -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],  # noqa: S607
        cwd=ROOT,
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout.split("\0")
    found: dict[str, list[str]] = {}
    for name in tracked:
        path = ROOT / name
        if not name or path == Path(__file__).resolve() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:  # A picture or another file that is not text.
            continue
        if lines := lines_installing_by_name(text):
            found[name] = lines

    assert found == {}
