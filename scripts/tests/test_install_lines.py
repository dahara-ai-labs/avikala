"""No file says to install this project by a bare package name, but the pages
of the packages on the index.

Until a release is on the package index, a line that installs by name gets a
pre-release, which holds the name and no more. So the repository's files show
the Git address, or a path in a checkout. A package's readme is its page on the
index, which is there only once that version is.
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
    r"(?:\s+(?:(?:--python|-p|--with)[= ]\S+|--from(?=[= ]+[\"']?avikala)"
    r"|-{1,2}(?!from\b)[\w-]+(?:=\S+)?))*"
)

# The command that installs from a package index, its flags, and then a name of
# this project's: not an address or a path, which begin otherwise, and not a
# name that says its address (`name[extra] @ git+…`), which is installed from
# there.
_BY_NAME = re.compile(
    r"\b(?:pipx?3?\s+(?:install|run)|uv\s+(?:tool\s+(?:install|run|upgrade)"
    r"|pip\s+install|add)|uvx)" + _FLAG + r"[\s=]+[\"']?"
    r"avikala(?:-(?:app|mcp|bench))?(?![\w/-])"
    r"(?!(?:\[[\w,.-]+\])?\s*@\s*(?:git\+|https:|file:))"
)


# The pages of the published packages (scripts/packages.py).
_PAGES = ("core/README.md", "clients/app/README.md", "clients/mcp/README.md")


def lines_installing_by_name(text: str) -> list[str]:
    return [match.group() for match in _BY_NAME.finditer(text)]


@pytest.mark.parametrize(
    "line",
    [
        "uv tool install avikala",
        "uv tool install --python 3.12 avikala",
        "uv tool install 'avikala==0.6.0'",
        "uv tool upgrade avikala",
        "uv tool run avikala setup",
        "uvx avikala parse my.pdf",
        "uv add avikala",
        "uv tool install 'avikala[app]'",
        "uv pip install avikala",
        "pip install avikala",
        "pip3 install --upgrade avikala",
        "pipx install avikala-mcp",
        "uvx --from avikala avikala setup",
        'uv tool install "avikala-mcp[local]"',
        'uv tool install "avikala-mcp[local]==0.6.0"',
    ],
)
def test_an_install_by_name_is_seen(line: str) -> None:
    assert lines_installing_by_name(f"Run `{line}`.")


@pytest.mark.parametrize(
    "line",
    [
        'uv tool install "git+https://github.com/o/avikala.git#subdirectory=core"',
        "uv tool install /path/to/avikala/clients/mcp",
        'uv tool install "avikala-mcp[local] @ git+https://github.com/o/r.git"',
        'uv tool install --reinstall "avikala @ git+https://github.com/o/r.git"',
        'uvx --from "git+https://github.com/o/avikala.git" avikala setup',
        "uv tool uninstall avikala",
        # An extra, from an address: the name installs nothing from an index.
        'uv tool install "avikala[app] @ git+https://github.com/o/r.git#subdirectory=core"',
        "uv run avikala parse document.pdf",
        "cd avikala",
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
        if (
            not name
            or name in _PAGES
            or path == Path(__file__).resolve()
            or not path.is_file()
        ):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:  # A picture or another file that is not text.
            continue
        if lines := lines_installing_by_name(text):
            found[name] = lines

    assert found == {}


# Python 3.12 is what is tested, and uv ignores the upper bound that the
# packages give it, so a line without the flag can install on a newer one.
_FROM_GIT = re.compile(r"uv tool install\b.*git\+.*")


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "docs/pipeline.md",
        "docs/app.md",
        "docs/mcp.md",
        ".github/workflows/ci.yml",
        "scripts/install_smoke.py",
    ],
)
def test_an_install_from_git_asks_for_the_tested_python(path: str) -> None:
    lines = _FROM_GIT.findall((ROOT / path).read_text(encoding="utf-8"))

    assert lines
    assert [line for line in lines if "--python 3.12" not in line] == []


@pytest.mark.parametrize("page", _PAGES)
def test_a_package_page_names_the_python(page: str) -> None:
    text = (ROOT / page).read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.startswith("uv tool install")]

    assert lines
    assert all("--python 3.12" in line for line in lines)
