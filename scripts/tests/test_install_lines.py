"""No file says to install a package of this project's name that is not one of
its published packages.

The project publishes four packages (scripts/packages.py), and holds no other
name on the package index. A line that installs any other by name, as a member
of the workspace that is not published, installs whatever somebody else has put
there, or puts there later.
"""

import re
import subprocess
from pathlib import Path

import pytest

from packages import PUBLISHED

ROOT = Path(__file__).resolve().parents[2]

# A flag before the name, with its value where it takes one apart. `--from` is
# one only where it names this project too: with an address, what follows the
# address is the name of a command.
_FLAG = (
    r"(?:\s+(?:(?:--python|-p|--with)[= ]\S+|--from(?=[= ]+[\"']?avikala)"
    r"|-{1,2}(?!from\b)[\w-]+(?:=\S+)?))*"
)

# The command that installs from a package index, its flags, and then a name that
# is or looks like one of this project's: not an address or a path, which begin
# otherwise, and not a name that says its address (`name[extra] @ git+…`), which
# is installed from there.
_BY_NAME = re.compile(
    r"\b(?:pipx?3?\s+(?:install|run)|uv\s+(?:tool\s+(?:install|run|upgrade)"
    r"|pip\s+install|add)|uvx)" + _FLAG + r"[\s=]+[\"']?"
    r"(?P<name>(?:langchain[-_.]+)?avikala(?:[-_.]+[A-Za-z0-9]+)*)(?![\w/-])"
    r"(?!(?:\[[\w,.-]+\])?\s*@\s*(?:git\+|https:|file:))"
)


def lines_installing_another_name(text: str) -> list[str]:
    """The lines that install, by name, one the project does not publish."""
    return [
        match.group()
        for match in _BY_NAME.finditer(text)
        if re.sub(r"[-_.]+", "-", match["name"]).lower() not in PUBLISHED
    ]


@pytest.mark.parametrize(
    "line",
    [
        "uv tool install avikala-bench",
        "uv tool install --python 3.12 avikala_worker",
        "uv tool install 'avikala-modal==0.6.0'",
        "uv tool upgrade avikala-contract",
        "uv tool run avikala-cli setup",
        "uvx avikala-bench",
        "uv add avikala-core",
        "uv tool install 'avikala-server[app]'",
        "uv pip install avikala.bench",
        "pip install avikala-ocr",
        "pip3 install --upgrade avikala-bench",
        "pipx install avikala-mcp-server",
        "uvx --from avikala-bench avikala setup",
        "pip install langchain-avikala-loader",
        "uv add langchain_avikala_server",
    ],
)
def test_an_install_of_another_name_is_refused(line: str) -> None:
    assert lines_installing_another_name(f"Run `{line}`.")


@pytest.mark.parametrize(
    "line",
    [
        "uv tool install avikala",
        "uv tool install --python 3.12 avikala",
        "uv tool install 'avikala==0.6.0'",
        "uv tool upgrade avikala avikala-mcp",
        "uvx --from avikala avikala setup",
        'uv tool install --python 3.12 "avikala[app,excel]"',
        "pipx install avikala-mcp",
        "pip install avikala_app",
        'uv tool install "avikala-mcp[local]==0.6.0"',
        'uv tool install "git+https://github.com/o/avikala.git#subdirectory=core"',
        "uv tool install /path/to/avikala/clients/mcp",
        'uv tool install "avikala-bench @ git+https://github.com/o/r.git"',
        'uvx --from "git+https://github.com/o/avikala.git" avikala setup',
        "uv tool uninstall avikala-bench",
        "uv run avikala parse document.pdf",
        "cd avikala",
        "uv add langchain-avikala",
        "pip install 'langchain_avikala==0.8.0'",
    ],
)
def test_one_of_the_published_names_is_not(line: str) -> None:
    assert not lines_installing_another_name(f"Run `{line}`.")


def test_no_tracked_file_installs_another_name() -> None:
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
        if lines := lines_installing_another_name(text):
            found[name] = lines

    assert found == {}


# Python 3.12 is what is tested, and uv ignores the upper bound that the
# packages give it, so a line without the flag can install on a newer one.
_TOOL_INSTALL = re.compile(r"uv tool install\b[^`\n]*(?:git\+|avikala)[^`\n]*")


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "docs/pipeline.md",
        "docs/app.md",
        "docs/mcp.md",
        "core/README.md",
        "clients/app/README.md",
        "clients/mcp/README.md",
        ".github/workflows/ci.yml",
        "scripts/install_smoke.py",
    ],
)
def test_a_line_that_installs_a_tool_asks_for_the_tested_python(path: str) -> None:
    lines = _TOOL_INSTALL.findall((ROOT / path).read_text(encoding="utf-8"))

    assert lines
    assert [line for line in lines if "--python 3.12" not in line] == []
