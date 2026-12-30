"""What the README tells a reader to type is tried, and what it shows is there.

Every command of its ``sh`` blocks is of a known kind and is tried in the way of
that kind: the product's own commands run with a stand-in engine that loads no
model, and the others are held to the files they name. An unknown command fails,
so that a new one gets its way of being tried. Python blocks and the MCP client's
entry are run, sizes are held to the code's pins, and pictures to their stills
and themes. Links and anchors are the generator's to check
(``docs/assets/readme_assets.py``).

The product's names come from ``docs/assets/showcase.toml``.
"""

import contextlib
import io
import itertools
import json
import os
import re
import shlex
import shutil
import sys
import tomllib
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from packaging.specifiers import SpecifierSet

from avikala.local.engine import Local
from avikala.local.pins import PINS
from avikala.local.setup import sized
from avikala.pipeline import cli, models
from avikala.result import Result
from engine_server_support import engine_server, reads
from layout_model_support import REQUIRE_LAYOUT_MODEL_VARIABLE
from local_engine_support import file_server, standin_pins

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text(encoding="utf-8")
PRODUCT: dict[str, str] = tomllib.loads(
    (ROOT / "docs" / "assets" / "showcase.toml").read_text(encoding="utf-8")
)["product"]
COMMAND = PRODUCT["command"]
MCP_COMMAND = PRODUCT["mcp_command"]
REPOSITORY = f"https://github.com/{PRODUCT['repository']}"
EXAMPLES = ROOT / "contracts" / "examples"
DOCUMENT = EXAMPLES / "documents" / "two-page-text.pdf"
RESULT = EXAMPLES / "valid" / "two-stage-pdf.json"

# The published packages' own folders, by the name each is installed by.
PACKAGES = {
    PRODUCT["package"]: "core",
    f"{PRODUCT['package']}-app": "clients/app",
    MCP_COMMAND: "clients/mcp",
    f"langchain-{PRODUCT['package']}": "clients/langchain",
}


# --------------------------------------------------------------------------
# Reading the README


def blocks(markdown: str, language: str) -> list[str]:
    """The text of the fenced blocks of ``language``."""
    found = re.findall(
        rf"^```{language}\n(.*?)^```$", markdown, flags=re.MULTILINE | re.DOTALL
    )
    return [str(block) for block in found]


def commands(markdown: str) -> list[str]:
    """Each command of the ``sh`` blocks, on one line and without its comment."""
    found: list[str] = []
    for block in blocks(markdown, "sh"):
        joined = re.sub(r"\\\n\s*", "", block)
        for line in joined.splitlines():
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            words = list(lexer)
            if words:
                found.append(shlex.join(words).replace("'&&'", "&&"))
    return found


def kind_of(command: str) -> str | None:
    """By which way ``command`` is tried; ``None`` for one that is not known."""
    words = shlex.split(command)
    match words:
        case [first, *_] if first == COMMAND:
            return "product"
        case ["uv", "run", first, *_] if first == COMMAND:
            return "product"
        case ["uv", "tool", "install" | "upgrade" | "uninstall" | "update-shell", *_]:
            return "install"
        case ["uv", "add", _]:
            return "install"
        case ["uv", "init", "--python", _]:
            return "project"
        case ["just", _, *_]:
            return "just"
        case ["git", "clone", _] | ["cd", _] | ["rustup", "install"]:
            return "checkout"
        case ["uv", "sync", "--locked"]:
            return "checkout"
        case ["docker", "compose", "up" | "down", *_]:
            return "compose"
        case ["which", _]:
            return "which"
        case ["claude", "mcp", "add", *_]:
            return "mcp-entry"
        case ["curl" | "kubectl", *_]:
            return "documented"
        case _:
            return None


def tried(kind: str) -> list[str]:
    return [c for c in commands(README) if kind_of(c) == kind]


def test_every_command_is_of_a_known_kind() -> None:
    unknown = [c for c in commands(README) if kind_of(c) is None]

    assert commands(README)
    assert unknown == [], "give each a way of being tried in this file"


@pytest.mark.parametrize(
    "command",
    ["brew install ocr", "rm -rf ~/.cache", "pip install thing", "just", "uv sync"],
)
def test_an_unknown_command_is_refused(command: str) -> None:
    assert kind_of(command) is None


def test_a_command_is_read_over_its_lines_and_without_its_comment() -> None:
    markdown = "```sh\nuv tool list \\\n  --show  # why\n```\n"

    assert commands(markdown) == ["uv tool list --show"]


# --------------------------------------------------------------------------
# The commands that are held to the files they name


def pyproject(folder: str) -> dict[str, Any]:
    return tomllib.loads((ROOT / folder / "pyproject.toml").read_text(encoding="utf-8"))


def check_install(command: str) -> None:
    words = shlex.split(command)
    verb = words[2] if words[1] == "tool" else words[1]
    if verb == "update-shell":
        return
    named = words[-1]
    if verb in ("upgrade", "uninstall"):
        assert named in PACKAGES, command
        return
    if named.startswith("git+"):
        address, _, folder = named[4:].partition("#subdirectory=")
        assert address == f"{REPOSITORY}.git", command
        assert folder in PACKAGES.values(), command
        return
    found = re.fullmatch(r"([a-z0-9-]+)(?:\[([a-z0-9,_-]+)\])?", named)
    assert found, command
    name, extras = found[1], found[2]
    assert name in PACKAGES, command
    project = pyproject(PACKAGES[name])["project"]
    assert project["name"] == name, command
    offered = project.get("optional-dependencies", {})
    for extra in (extras or "").split(","):
        assert not extra or extra in offered, f"{command}: no extra {extra}"
    if "--python" in words:
        version = words[words.index("--python") + 1]
        assert version in SpecifierSet(project["requires-python"]), command


@pytest.mark.parametrize("command", tried("install"))
def test_an_install_names_a_package_that_is_there(command: str) -> None:
    check_install(command)


@pytest.mark.parametrize(
    "command",
    [
        f"uv tool install --python 3.12 '{PRODUCT['package']}[nothing]'",
        f"uv tool install --python 2.7 {PRODUCT['package']}",
        "uv add somebody-elses",
        "uv tool install git+https://github.com/o/other.git#subdirectory=core",
    ],
)
def test_a_wrong_install_is_seen(command: str) -> None:
    with pytest.raises(AssertionError):
        check_install(command)


@pytest.mark.parametrize("command", tried("project"))
def test_a_new_project_is_of_a_python_that_the_package_takes(command: str) -> None:
    requires = pyproject("core")["project"]["requires-python"]

    assert shlex.split(command)[-1] in SpecifierSet(requires), command


def recipes() -> set[str]:
    justfile = (ROOT / "justfile").read_text(encoding="utf-8")
    return set(re.findall(r"^([a-z][\w-]*)(?: [^:=\n]*)?:(?!=)", justfile, re.M))


@pytest.mark.parametrize("command", tried("just"))
def test_a_recipe_is_in_the_justfile(command: str) -> None:
    assert shlex.split(command)[1] in recipes()


@pytest.mark.parametrize("command", tried("checkout"))
def test_a_checkout_is_of_this_repository(command: str) -> None:
    words = shlex.split(command)
    if words[0] == "git":
        assert words[2] == f"{REPOSITORY}.git"
    elif words[0] == "cd":
        assert words[1] == PRODUCT["repository"].rpartition("/")[2]


@pytest.mark.parametrize("command", tried("compose"))
def test_compose_has_the_file_it_reads(command: str) -> None:
    assert (ROOT / "compose.yaml").is_file()


@pytest.mark.parametrize("command", tried("which"))
def test_which_asks_for_the_mcp_tool(command: str) -> None:
    assert shlex.split(command)[1] == MCP_COMMAND


def settings_of_the_mcp_tool() -> set[str]:
    package = PRODUCT["package"].replace("-", "_")
    source = ROOT / "clients" / "mcp" / "src" / f"{package}_mcp" / "settings.py"
    names = re.findall(r'"([A-Z][A-Z_]+)"', source.read_text(encoding="utf-8"))
    # A credential can be given as a file too.
    names += [f"{name}_FILE" for name in names]
    return {f"{PRODUCT['env_prefix']}_MCP_{name}" for name in names}


@pytest.mark.parametrize("command", tried("mcp-entry"))
def test_the_line_that_adds_the_mcp_tool_names_it_and_its_settings(
    command: str,
) -> None:
    words = shlex.split(command)
    assert words[-1] == MCP_COMMAND
    for flag, value in itertools.pairwise(words):
        if flag == "-e":
            assert value.partition("=")[0] in settings_of_the_mcp_tool()


def written_in_the_docs() -> str:
    """The documents that CI tries by hand or by a test, each command on a
    line."""
    pages = [ROOT / "CONTRIBUTING.md", *sorted((ROOT / "docs").rglob("*.md"))]
    found: list[str] = []
    for page in pages:
        for block in blocks(page.read_text(encoding="utf-8"), "sh"):
            for line in re.sub(r"\\\n\s*", "", block).splitlines():
                # A line of a quoted text over lines is no command.
                with contextlib.suppress(ValueError):
                    found += commands(f"```sh\n{line}\n```\n")
    return "\n".join(found)


@pytest.mark.parametrize("command", tried("documented"))
def test_a_command_for_a_server_stands_in_the_docs(command: str) -> None:
    assert command in written_in_the_docs().splitlines()


# --------------------------------------------------------------------------
# The product's own commands, run with a stand-in engine


@pytest.fixture(scope="module")
def models_dir() -> Path:
    """Where the layout model's weights are, which a two-stage parse needs."""
    try:
        models.check_layout_model()
    except models.MissingWeightsError as error:
        if os.environ.get(REQUIRE_LAYOUT_MODEL_VARIABLE) == "1":
            pytest.fail(f"{error} ({REQUIRE_LAYOUT_MODEL_VARIABLE}=1)")
        pytest.skip(str(error))
    return models.models_dir()


@contextmanager
def stand_in_local(cache: Path) -> Generator[Local]:
    """A local engine of stand-in files, for every profile the real one reads."""
    with file_server() as served:
        pins = standin_pins(served)
        # A stand-in for every profile, whichever a command takes.
        every = dict.fromkeys(PINS.recognisers, next(iter(pins.recognisers.values())))
        yield Local(
            pins=replace(pins, recognisers=every | dict(pins.recognisers)),
            cache=cache,
        )


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, models_dir: Path) -> Path:
    """An empty folder to type a command in, with no setting of the user's."""
    for name in list(os.environ):
        if name.startswith(f"{PRODUCT['env_prefix']}_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv(models.MODELS_DIR_VARIABLE, str(models_dir))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def help_of(subcommand: list[str]) -> str:
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.suppress(SystemExit):
        cli.main([*subcommand, "--help"])
    return said.getvalue()


def app_help() -> str:
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.suppress(SystemExit):
        cli.main(["app", "--help"])
    return said.getvalue()


def arguments_of(command: str) -> list[str]:
    words = shlex.split(command)
    return words[words.index(COMMAND) + 1 :]


def run_product(command: str, folder: Path) -> None:
    """Try ``command`` of the product: every option is in its help, and it runs
    on files of the examples, against a stand-in where it needs an engine."""
    arguments = arguments_of(command)
    subcommand = arguments[0]
    help_text = app_help() if subcommand == "app" else help_of([subcommand])
    assert f"{COMMAND} {subcommand}" in help_text, f"{command}: no such command"
    for word in arguments[1:]:
        if word.startswith("--"):
            option = word.partition("=")[0]
            assert re.search(rf"(?<![\w-]){option}(?![\w-])", help_text), (
                f"{command}: no option {option}"
            )
    if subcommand == "app":
        return  # It serves until it is stopped.
    for word in arguments[1:]:
        path = folder / word
        if re.search(r"\.(pdf|png|jpe?g)$", word):
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DOCUMENT, path)
        elif (
            subcommand != "parse"
            and word.endswith(".json")
            and not path.exists()
            and arguments[arguments.index(word) - 1] != "--output"
        ):
            shutil.copyfile(RESULT, path)
    with stand_in_local(folder / "engine") as local:
        if subcommand == "setup":
            assert cli.main([*arguments, "--yes"], local=local) == 0, command
            return
        if subcommand == "parse" and "--engine-url" not in arguments:
            assert cli.main(["setup", "--yes"], local=local) == 0
            assert cli.main(arguments, local=local) == 0, command
            return
        with engine_server(lambda number, asked: reads("read")) as engine:
            if "--engine-url" in arguments:
                arguments[arguments.index("--engine-url") + 1] = engine.base_url
            code = cli.main(arguments, local=local)
    # A check of a result, or a table of it, may find what does not add up.
    assert code in ((0,) if subcommand == "parse" else (0, 3)), command


@pytest.mark.parametrize("command", tried("product"))
def test_a_command_of_the_product_runs(command: str, folder: Path) -> None:
    run_product(command, folder)


@pytest.mark.parametrize(
    "command",
    [
        f"{COMMAND} setup",
        f"{COMMAND} parse my.pdf --output my.json --markdown my.md",
        f"{COMMAND} check my.json",
        f"{COMMAND} app",
    ],
)
def test_the_ways_of_trying_work(command: str, folder: Path) -> None:
    run_product(command, folder)


@pytest.mark.parametrize(
    "command",
    [
        f"{COMMAND} parse my.pdf -o my.json",
        f"{COMMAND} parse my.pdf --no-such-option",
        f"{COMMAND} shout my.pdf",
        f"{COMMAND} app --nothing",
    ],
)
def test_a_command_that_does_not_exist_is_seen(command: str, folder: Path) -> None:
    with pytest.raises((AssertionError, SystemExit)):
        run_product(command, folder)


def exit_codes_told(markdown: str) -> list[set[int]]:
    """The statuses that each paragraph about exit codes names."""
    prose = re.sub(r"^```.*?^```", "", markdown, flags=re.M | re.S)
    told: list[set[int]] = []
    for paragraph in re.split(r"\n\s*\n", prose):
        found = re.search(r"exit(s with| codes?| status)", paragraph)
        if found and not paragraph.lstrip().startswith("<"):
            sentence = re.split(r"(?<=\.)\s", paragraph[found.start() :])[0]
            numbers = {
                int(n) for n in re.findall(r"(?<![\w.-])(\d)(?![\w.])", sentence)
            }
            if numbers:
                told.append(numbers)
    return told


def test_the_exit_codes_told_are_the_commands() -> None:
    # 2 is argparse's for a wrong command line; 130, for a stop, goes unsaid.
    codes = {*cli._EXIT_CODES.values(), 2}  # pyright: ignore[reportPrivateUsage]

    for told in exit_codes_told(README):
        assert {0, 1, 3} <= told <= codes, told


def test_exit_codes_are_read_from_a_sentence() -> None:
    markdown = "It exits with 0 when all was read, 3 when not and 1 else. Later 7."

    assert exit_codes_told(markdown) == [{0, 1, 3}]


# --------------------------------------------------------------------------
# Python and the MCP client's entry


@pytest.fixture(scope="module", autouse=True)
def no_loader_thread_is_left() -> Generator[None]:
    """End the thread that the LangChain loader keeps between loads: with
    coverage it slows every later test, as its own tests' conftest.py says."""
    from langchain_support import end_the_kept_thread

    yield
    end_the_kept_thread()


def stand_in_loader(monkeypatch: pytest.MonkeyPatch) -> None:
    """The LangChain loader reads the contract's example, whatever it is given:
    it has tests of its own with a stand-in engine."""
    from langchain_avikala import _ways

    async def read(self: object, *given: object) -> Result:
        return Result.model_validate_json(RESULT.read_bytes())

    async def prepare(self: object) -> None:
        return None

    monkeypatch.setattr(_ways.Here, "read", read)
    monkeypatch.setattr(_ways.Here, "prepare", prepare)


def run_python(block: str, folder: Path) -> None:
    """Run a block on files of the examples, its engine a stand-in."""
    shutil.copyfile(DOCUMENT, folder / "my.pdf")
    shutil.copyfile(RESULT, folder / "my.json")
    with engine_server(lambda number, asked: reads("read")) as engine:
        given = block.replace("http://HOST:PORT", engine.base_url)
        code = compile(given, "README", "exec")
        exec(code, {"__name__": "__readme__"})  # noqa: S102 - our own README


@pytest.mark.parametrize("block", blocks(README, "python"))
def test_a_python_block_runs(
    block: str, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_in_loader(monkeypatch)
    run_python(block, folder)


def test_a_python_block_is_run_against_the_stand_in(folder: Path) -> None:
    run_python(
        "from pathlib import Path\n"
        "import httpx\n"
        "answer = httpx.post('http://HOST:PORT/v1/chat/completions', json={})\n"
        "assert answer.status_code == 200\n"
        "assert Path('my.pdf').read_bytes().startswith(b'%PDF')\n",
        folder,
    )


def mcp_entries(markdown: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for block in blocks(markdown, "json"):
        if "mcpServers" in block:
            found.extend(json.loads(block)["mcpServers"].values())
    return found


def start_the_entry(entry: dict[str, Any], folder: Path) -> None:
    """Start the server as an MCP client would from ``entry``, with a folder of
    ours for its paths, and ask for its tools."""
    command: str = entry["command"]
    assert Path(command).name == MCP_COMMAND, command
    env: dict[str, str] = entry.get("env", {})
    assert set(env) <= settings_of_the_mcp_tool(), env
    given = {
        name: str(folder) if name.endswith("_WORKSPACE") else value
        for name, value in env.items()
    }
    installed = shutil.which(MCP_COMMAND, path=str(Path(sys.executable).parent))
    assert installed, f"{MCP_COMMAND} is not installed: run uv sync"
    parameters = StdioServerParameters(command=installed, env=given)

    async def ask() -> list[str]:
        with (folder / "server.log").open("w") as log, anyio.fail_after(60):
            async with Client(stdio_client(parameters, errlog=log)) as client:
                return [tool.name for tool in (await client.list_tools()).tools]

    assert anyio.run(ask) == ["parse_document"]


@pytest.mark.parametrize("entry", mcp_entries(README))
def test_the_mcp_entry_starts_the_server(entry: dict[str, Any], tmp_path: Path) -> None:
    start_the_entry(entry, tmp_path)


def test_an_entry_is_started(tmp_path: Path) -> None:
    prefix = f"{PRODUCT['env_prefix']}_MCP_"
    entry: dict[str, Any] = {
        "command": f"/somewhere/{MCP_COMMAND}",
        "env": {
            f"{prefix}WORKSPACE": "x",
            f"{prefix}URL": "http://127.0.0.1:9",
            f"{prefix}AUTH": "none",
        },
    }

    start_the_entry(entry, tmp_path)


# --------------------------------------------------------------------------
# Sizes, pictures and what a draft leaves behind


def pinned_sizes() -> set[int]:
    """The bytes of every download that the pins give."""
    layout = sum(file.size or 0 for file in models.LAYOUT_FILES)
    found = {layout, PINS.engine.size}
    for recogniser in PINS.recognisers.values():
        weights = recogniser.weights.size + recogniser.projector.size
        found |= {weights, weights + layout + PINS.engine.size}
    return found


def is_pinned(size: str) -> bool:
    """Whether ``size``, as "1.97 GB", is that of a pin; "about 2.4 GB" may be
    out by two parts in a hundred."""
    number, unit = size.removeprefix("about ").split()
    if size.startswith("about "):
        given = float(number) * {"MB": 1e6, "GB": 1e9}[unit]
        return any(abs(given - pinned) <= 0.02 * pinned for pinned in pinned_sizes())
    return size in {sized(pinned) for pinned in pinned_sizes()}


def wrong_download_sizes(markdown: str) -> list[str]:
    """The sizes that a paragraph or table about a download states and no pin
    gives. A size of memory is not one."""
    wrong: list[str] = []
    for paragraph in re.split(r"\n\s*\n", markdown):
        if "download" not in paragraph.lower() or paragraph.startswith("<"):
            continue
        for found in re.finditer(
            r"(about )?\d+(?:\.\d+)? [GM]B(?! of memory)", paragraph
        ):
            if not is_pinned(found[0]):
                wrong.append(found[0])
    return wrong


def test_the_sizes_of_downloads_are_the_pins() -> None:
    assert wrong_download_sizes(README) == []


def test_a_size_that_no_pin_gives_is_seen() -> None:
    assert wrong_download_sizes("It downloads 9.99 GB.") == ["9.99 GB"]
    assert wrong_download_sizes("It downloads, and needs 8 GB of memory.") == []


def recordings() -> set[str]:
    """The recordings made by the scripts of docs/assets/recordings/, which each
    come with a still. A tape of docs/assets/tapes/ of the same name is the one
    that made the recording the README shows until it goes."""
    scripts = ROOT / "docs" / "assets" / "recordings"
    tapes = ROOT / "docs" / "assets" / "tapes"
    names = {path.name.removesuffix(".tape.in") for path in scripts.glob("*.tape.in")}
    return {n for n in names if not (tapes / f"{n}.tape").exists()} | {"app-reading"}


def picture_problems(markdown: str, recorded: set[str]) -> list[str]:
    """What a picture lacks: a dark source for a themed image, and for a
    recording a still for a reader who asks for less motion."""
    pictures = re.findall(r"<picture>.*?</picture>", markdown, flags=re.S)
    problems: list[str] = []
    for image in re.findall(r'<img [^>]*src="([^"]+)"', markdown):
        around = [picture for picture in pictures if f'src="{image}"' in picture]
        sources: list[tuple[str, str]] = re.findall(
            r'<source media="([^"]*)" srcset="([^"]+)"', "".join(around[:1])
        )
        stem, _, suffix = image.rpartition("/")[2].rpartition(".")
        themed = stem.endswith("-light")
        dark = image.replace("-light.", "-dark.")
        if themed and not any("dark" in m and s == dark for m, s in sources):
            problems.append(f"{image}: no source for the dark theme")
        if stem.removesuffix("-light") in recorded and suffix in ("gif", "webp"):
            stills = [(m, s) for m, s in sources if "reduced-motion" in m]
            if not any("dark" not in m for m, _ in stills):
                problems.append(f"{image}: no still for less motion")
            if themed and not any("dark" in m for m, _ in stills):
                problems.append(f"{image}: no dark still for less motion")
    return problems


def test_every_picture_has_its_themes_and_stills() -> None:
    assert picture_problems(README, recordings()) == []


@pytest.mark.parametrize(
    ("markdown", "count"),
    [
        ('<img alt="" src="a/x.gif">', 1),
        ('<img alt="" src="a/y-light.svg">', 1),
        (
            '<picture><source media="(prefers-reduced-motion: reduce)" srcset="s.png">'
            '<img alt="" src="a/x.gif"></picture>',
            0,
        ),
        (
            '<picture><source media="(prefers-color-scheme: dark)" '
            'srcset="a/x-dark.webp"><img alt="" src="a/x-light.webp"></picture>',
            2,
        ),
    ],
)
def test_a_picture_that_lacks_something_is_seen(markdown: str, count: int) -> None:
    assert len(picture_problems(markdown, {"x"})) == count


def test_nothing_of_a_draft_is_left() -> None:
    assert "waits #" not in README
    assert "<!-- picture:" not in README
