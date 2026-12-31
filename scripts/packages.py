"""The four packages that are published: build them, check what they hold, and
install and run them outside the workspace.

    python3 scripts/packages.py build DIR     each wheel and sdist, then `check`
    python3 scripts/packages.py check DIR     every file in them is accounted for
    python3 scripts/packages.py unpublished DIR
                                              the index holds no other build of
                                              their versions
    python3 scripts/packages.py install DIR   install the wheels in environments
                                              of their own and run them
    python3 scripts/packages.py licences      copy LICENSE and NOTICE to each

It uploads nothing. `.github/workflows/publish.yml` publishes what `build` made
and `install` ran; CI runs both on a change to the packaging.

``install`` takes everything but the four wheels from the package index, needs
uv, and reads a page with the layout model's weights, from
``AVIKALA_MODELS_DIR`` or ``~/.cache/avikala/models``, downloading them, about
130 MB, if they are not there (``scripts/install_smoke.py``). The LangChain
loader reads through the in-memory implementation of the contract, which it runs
from the workspace (``uv run``). It runs on Linux and macOS.

Only the standard library is used, so that no environment is needed to run it.
"""

import argparse
import contextlib
import hashlib
import json
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Generator, Mapping, Sequence
from email.parser import BytesParser
from pathlib import Path
from typing import IO, Any

ROOT = Path(__file__).resolve().parents[1]

# Each package that is published, and its folder, in the order in which they are
# uploaded: each after those of ours that it needs.
PUBLISHED = {
    "avikala": "core",
    "avikala-app": "clients/app",
    "avikala-mcp": "clients/mcp",
    "langchain-avikala": "clients/langchain",
}

# The repository's own, copied into each package's folder: a build takes no file
# from outside it.
LICENCE_FILES = ("LICENSE", "NOTICE")

# What other people made and the app's wheel holds, by its folder under web/,
# and its licence. The app's `license` expression names each.
VENDORED = {
    "fonts": "OFL-1.1",
    "vendor/lit-html": "BSD-3-Clause",
    "vendor/temml": "MIT",
}

_FONTS = "web/fonts/"
_SAMPLES = ROOT / "clients/app/src/avikala_app/samples"

# Folders whose files are taken by their kind, not named one by one: the app's
# sample documents, which are made and changed with the app
# (clients/app/scripts/make_samples.py).
FOLDERS = {"avikala-app": {"samples/": (".json", ".pdf", ".webp")}}

# Every file of a package that is not Python source and is in no folder of
# FOLDERS, by its path in the package. A new one is added here by hand, so that
# no test data, model weights or generated file is published by being left in a
# source folder.
DATA = {
    "avikala": frozenset(
        {
            "py.typed",
            "pipeline/recogniser_profiles/glm-ocr.toml",
            "pipeline/recogniser_profiles/paddleocr-vl-1.8.toml",
            "pipeline/recogniser_profiles/qwen3.5-4b.toml",
        }
    ),
    "avikala-app": frozenset(
        {
            "py.typed",
            # The published shape of the corrections file, and an example.
            "corrections.example.json",
            "corrections.schema.json",
            "web/api.js",
            "web/corrections/actions.js",
            "web/corrections/checked.js",
            "web/corrections/controller.js",
            "web/corrections/corrections.css",
            "web/corrections/dealt.js",
            "web/corrections/earlier.js",
            "web/corrections/editor.js",
            "web/corrections/gone.js",
            "web/corrections/held.js",
            "web/corrections/model.js",
            "web/corrections/offers.js",
            "web/corrections/save.js",
            "web/corrections/session.js",
            "web/dock.js",
            "web/downloads/downloads.css",
            "web/downloads/downloads.js",
            "web/downloads/failed.js",
            "web/downloads/fit.js",
            "web/downloads/model.js",
            "web/downloads/paper.js",
            "web/favicon.svg",
            "web/figure/figure.css",
            "web/figure/figure.js",
            "web/figure/take.js",
            "web/figure/words.js",
            "web/formula/formula.css",
            "web/formula/formula.js",
            "web/formula/rules.js",
            "web/home.js",
            "web/index.html",
            "web/language/chosen.js",
            "web/language/language.css",
            "web/language/language.js",
            "web/language/model.js",
            "web/logo/logo-on-midnight.svg",
            "web/logo/logo-on-white.svg",
            "web/marks/desk.js",
            "web/marks/keys.js",
            "web/marks/marks.css",
            "web/marks/masthead.js",
            "web/marks/model.js",
            "web/marks/near.js",
            "web/marks/one.css",
            "web/marks/one.js",
            "web/marks/overview.js",
            "web/marks/where.js",
            "web/page/boxes.js",
            "web/page/page.css",
            "web/page/pictures.js",
            "web/page/ribbon.js",
            "web/places.js",
            "web/press.js",
            "web/print.css",
            "web/reading/acts.js",
            "web/reading/announce.js",
            "web/reading/confirm.js",
            "web/reading/follow.js",
            "web/reading/intake.js",
            "web/reading/panel.js",
            "web/reading/reading.css",
            "web/reading/take.js",
            "web/reading/words.js",
            "web/shell.css",
            "web/shell.js",
            "web/signs.js",
            "web/state.js",
            "web/table/grid.js",
            "web/table/table.css",
            "web/table/table.js",
            "web/text/controls.js",
            "web/text/limits.js",
            "web/text/marked.js",
            "web/text/scroll.js",
            "web/text/text.css",
            "web/text/text.js",
            "web/theme.js",
            "web/tokens.css",
            "web/types.js",
            "web/viewer.css",
            "web/viewer.js",
            "web/vendor/lit-html/LICENSE",
            "web/vendor/lit-html/lit-html.d.ts",
            "web/vendor/lit-html/lit-html.js",
            "web/vendor/temml/LICENSE",
            "web/vendor/temml/temml.d.mts",
            "web/vendor/temml/temml.mjs",
            f"{_FONTS}LICENSE-Atkinson-Hyperlegible-Next.txt",
            f"{_FONTS}LICENSE-Redaction.txt",
            *(
                f"{_FONTS}atkinson-hyperlegible-next-{subset}-{weight}-normal.woff2"
                for subset in ("latin", "latin-ext")
                for weight in (400, 500, 600)
            ),
            *(
                f"{_FONTS}redaction{cut}-{subset}-400-normal.woff2"
                for cut in ("", "-35", "-50", "-70")
                for subset in ("latin", "latin-ext")
            ),
        }
    ),
    "avikala-mcp": frozenset({"py.typed"}),
    "langchain-avikala": frozenset({"py.typed"}),
}

# A home folder in a file says whose machine it was made on. `/Users/Shared` is
# nobody's.
HOME_PATH = re.compile(rb"(?:/Users/|/home/|[A-Z]:\\Users\\)(?!Shared\b)[A-Za-z0-9_-]+")

# Only an sdist has these, and uv writes them.
_SDIST_ONLY = {"PKG-INFO", "pyproject.toml.orig"}

INDEX = "https://pypi.org"

_READ_PAGE = ROOT / "scripts" / "install_smoke.py"
_STARTED = "Ctrl-C stops it."


def module(name: str) -> str:
    """The import name of the package ``name``, which its files are named by."""
    return name.replace("-", "_")


def by_folder(name: str, path: str) -> bool:
    """Whether ``path``, in the package ``name``, is taken as a folder's."""
    return any(
        path.startswith(folder) and path.endswith(kinds)
        for folder, kinds in FOLDERS.get(name, {}).items()
    )


def samples() -> list[str]:
    """The app's sample documents, each a folder of the package."""
    return sorted(path.name for path in _SAMPLES.iterdir() if path.is_dir())


def vendored_licences(folder: Path) -> set[str]:
    """The licence files of what is vendored in the package in ``folder``, by
    their paths in it."""
    return {
        path.relative_to(folder).as_posix()
        for pattern in (
            "src/*/web/vendor/*/LICENSE*",
            "src/*/web/fonts/LICENSE*",
        )
        for path in folder.glob(pattern)
    }


def readme_problems(text: str) -> list[str]:
    """What in a README would not work on the package index's page: a picture, or
    a link that is not a full address."""
    found = re.findall(r"!\[[^\]]*\]\([^)]*\)|<(?:img|picture|source)\b[^>]*>", text)
    links = [
        *re.findall(r"\]\(\s*<?([^)\s>]+)", text),
        *re.findall(r"^\s*\[[^\]]+\]:\s*(\S+)", text, flags=re.MULTILINE),
        *re.findall(r"""\b(?:href|src)=["']([^"']*)""", text),
    ]
    return found + [link for link in links if not link.startswith("https://")]


def licences() -> None:
    for folder in PUBLISHED.values():
        for name in LICENCE_FILES:
            shutil.copyfile(ROOT / name, ROOT / folder / name)


def build(dist: Path) -> None:
    """A wheel and an sdist of each package in ``dist``, the wheel built from the
    sdist, as uv does it."""
    for name in PUBLISHED:
        subprocess.run(  # noqa: S603 - a fixed command
            [  # noqa: S607 - whichever uv is installed
                "uv",
                "build",
                "--package",
                name,
                "--out-dir",
                str(dist),
                "--no-create-gitignore",
            ],
            cwd=ROOT,
            check=True,
        )


def _tracked(folder: Path) -> list[str]:
    """What Git tracks under ``folder``, by paths from it."""
    listed = subprocess.run(
        ["git", "ls-files", "-z"],  # noqa: S607 - whichever git is installed
        cwd=folder,
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout
    return [path for path in listed.split("\0") if path]


def _wheel(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {
            entry.filename: archive.read(entry)
            for entry in archive.infolist()
            if not entry.is_dir()
        }


def _sdist(path: Path) -> dict[str, bytes]:
    """By paths from the folder that the sdist unpacks to."""
    found: dict[str, bytes] = {}
    with tarfile.open(path) as archive:
        for entry in archive.getmembers():
            content = archive.extractfile(entry) if not entry.isdir() else None
            if content is not None:
                found[entry.name.partition("/")[2]] = content.read()
            elif not entry.isdir():
                found[entry.name.partition("/")[2]] = b""
    return found


def _compare(
    where: str, held: Mapping[str, bytes], expected: Mapping[str, Path | None]
) -> list[str]:
    """``expected`` gives each file that must be there the source it must equal,
    or nothing for one that the build writes."""
    found = [f"{where}: {path} is missing" for path in expected.keys() - held.keys()]
    found += [
        f"{where}: {path} is not a tracked source or a named file"
        for path in held.keys() - expected.keys()
    ]
    for path in held.keys() & expected.keys():
        source = expected[path]
        if source is not None and held[path] != source.read_bytes():
            found.append(f"{where}: {path} differs from its source")
    found += [
        f"{where}: {path} holds a home path"
        for path, content in held.items()
        if HOME_PATH.search(content)
    ]
    return found


def _check_package(dist: Path, name: str) -> list[str]:
    folder = ROOT / PUBLISHED[name]
    wheels = list(dist.glob(f"{module(name)}-*.whl"))
    sdists = list(dist.glob(f"{module(name)}-*.tar.gz"))
    found = [
        f"{name}: {len(files)} {kind} in {dist}, not one"
        for kind, files in (("wheels", wheels), ("sdists", sdists))
        if len(files) != 1
    ]
    if found:
        return found

    sources = {path: folder / "src" / path for path in _tracked(folder / "src")}
    prefix = f"{module(name)}/"
    data = {
        path.removeprefix(prefix)
        for path in sources
        if not path.endswith(".py") and not by_folder(name, path.removeprefix(prefix))
    }
    found = [
        f"{name}: {prefix}{path} is not named in DATA of scripts/packages.py"
        for path in data - DATA[name]
    ]
    found += [
        f"{name}: {prefix}{path} is named in DATA and is not there"
        for path in DATA[name] - data
    ]

    info = f"{wheels[0].name.removesuffix('-py3-none-any.whl')}.dist-info/"
    licensed = {*LICENCE_FILES, *vendored_licences(folder)}
    held = _wheel(wheels[0])
    expected: dict[str, Path | None] = dict(sources)
    expected |= {f"{info}licenses/{path}": folder / path for path in licensed}
    expected |= {info + path: None for path in ("METADATA", "RECORD", "WHEEL")}
    # There for a package with commands.
    if info + "entry_points.txt" in held:
        expected[info + "entry_points.txt"] = None
    found += _compare(f"{name} wheel", held, expected)

    expected = {f"src/{path}": source for path, source in sources.items()}
    expected |= {path: folder / path for path in {"README.md", *licensed}}
    expected |= dict.fromkeys({"pyproject.toml", *_SDIST_ONLY})
    found += _compare(f"{name} sdist", _sdist(sdists[0]), expected)
    return found


def check(dist: Path) -> list[str]:
    """What is wrong with the wheels and sdists in ``dist``."""
    return sorted(
        problem for name in PUBLISHED for problem in _check_package(dist, name)
    )


def conflicts(dist: Path, index: str = INDEX) -> list[str]:
    """Each file that ``index`` holds under the version of a package in ``dist``
    and that is not the file of this build. An index that cannot be asked raises
    ``OSError``: it is not known to hold nothing."""
    found: list[str] = []
    for name in PUBLISHED:
        (wheel,) = dist.glob(f"{module(name)}-*.whl")
        version = wheel.name.split("-")[1]
        try:
            with urllib.request.urlopen(  # noqa: S310 - the index's address
                f"{index}/pypi/{name}/{version}/json", timeout=30
            ) as response:
                there = json.load(response)["urls"]
        except urllib.error.HTTPError as error:
            if error.code == 404:
                continue
            raise
        for file in there:
            built = dist / file["filename"]
            if (
                not built.is_file()
                or hashlib.sha256(built.read_bytes()).hexdigest()
                != file["digests"]["sha256"]
            ):
                found.append(
                    f"{name} {version}: {index} holds another {file['filename']}. "
                    "A version with a file there is finished: publish the next one."
                )
    return found


# Installing and running them.


def _clean_environment(home: Path) -> dict[str, str]:
    """As somebody without a checkout has it: nothing points at one."""
    kept = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("AVIKALA_", "UV_PROJECT", "PYTHON"))
        and name != "VIRTUAL_ENV"
    }
    if "AVIKALA_MODELS_DIR" in os.environ:
        kept["AVIKALA_MODELS_DIR"] = os.environ["AVIKALA_MODELS_DIR"]
    else:
        kept["AVIKALA_MODELS_DIR"] = str(Path.home() / ".cache/avikala/models")
    return kept | {"ORT_DISABLE_TELEMETRY": "1", "TMPDIR": str(home)}


def _say(what: str) -> None:
    print(f"packages: {what}", flush=True)


def _require(passed: bool, what: str) -> None:
    if not passed:
        raise SystemExit(f"packages: failed: {what}")
    _say(what)


def _run(arguments: Sequence[str | Path], env: Mapping[str, str], cwd: Path) -> str:
    done = subprocess.run(  # noqa: S603 - commands of this file
        [str(argument) for argument in arguments],
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=600,
    )
    if done.returncode != 0:
        print(done.stdout + done.stderr, file=sys.stderr)
        raise SystemExit(f"packages: failed: {arguments[0]} {arguments[1:]}")
    return done.stdout


def _installed(python: Path, env: Mapping[str, str], cwd: Path) -> dict[str, Any]:
    """Each installed distribution's name, and where it was installed from, if
    it was not the index."""
    program = (
        "import importlib.metadata as m, json;"
        "print(json.dumps({d.name: json.loads(d.read_text('direct_url.json') or "
        "'null') for d in m.distributions()}))"
    )
    return json.loads(_run([python, "-c", program], env, cwd))


def _environment(
    work: Path,
    name: str,
    requirements: Sequence[str],
    ours: set[str],
    env: Mapping[str, str],
) -> Path:
    """A new environment that holds ``requirements`` and what they need. Returns
    its folder of programs."""
    venv = work / name
    _run(["uv", "venv", "--no-config", "--python", "3.12", venv], env, work)
    python = venv / "bin" / "python"
    _run(
        ["uv", "pip", "install", "--no-config", "--python", python, *requirements],
        env,
        work,
    )
    installed = _installed(python, env, work)
    from_files = {
        distribution
        for distribution, origin in installed.items()
        if origin is not None and origin["url"].startswith("file:")
    }
    _require(
        from_files == ours
        and ours == {name for name in PUBLISHED if name in installed},
        f"{name}: {', '.join(sorted(ours))} from the wheels, the rest from the "
        "package index",
    )
    return venv / "bin"


def _lines(stream: IO[str]) -> "queue.Queue[str]":
    """The lines of ``stream`` as they come, so that waiting for one can end."""
    found: queue.Queue[str] = queue.Queue()

    def read() -> None:
        for line in stream:
            found.put(line)
        found.put("")

    threading.Thread(target=read, daemon=True).start()
    return found


def _pipe(stream: IO[str] | None) -> IO[str]:
    """``stream``, which a process started with a pipe has."""
    if stream is None:
        raise SystemExit("packages: failed: the process has no pipe")
    return stream


def _found(pattern: str, text: str, what: str) -> str:
    """The first group of ``pattern`` in ``text``, which must be there."""
    found = re.search(pattern, text)
    if found is None:
        raise SystemExit(f"packages: failed: {what}")
    return found.group(1)


def _next_line(lines: "queue.Queue[str]", what: str) -> str:
    try:
        line = lines.get(timeout=60)
    except queue.Empty:
        line = ""
    if not line:
        raise SystemExit(f"packages: failed: {what} said nothing more")
    return line


def _get(url: str, token: str = "") -> str:
    request = urllib.request.Request(url)  # noqa: S310 - an address of this machine
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    # No proxy of the environment stands between this and the app.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=30) as response:
        return response.read().decode()


def _check_app(programs: Path, env: Mapping[str, str], cwd: Path) -> None:
    app = subprocess.Popen(  # noqa: S603 - the command just installed
        [str(programs / "avikala"), "app", "--no-open"],
        cwd=cwd,
        env=dict(env),
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    try:
        lines = _lines(_pipe(app.stdout))
        said = ""
        while _STARTED not in said:
            said += _next_line(lines, "the app")
        base = _found(
            r"The app is at (http://127\.0\.0\.1:\d+)/", said, "where is the app?"
        )
        opener = _found(
            r"open this file in a browser: (.+)", said, "which file opens the app?"
        )
        token = _found(
            r"#token=([\w-]+)",
            Path(opener).read_text(encoding="utf-8"),
            "what is the app's key?",
        )
        _say("avikala app starts without a browser")
        _require("<html" in _get(f"{base}/").lower(), "it serves its page")
        _require(
            bool(_get(f"{base}/vendor/lit-html/lit-html.js")),
            "and the files the page needs",
        )
        listed = _get(f"{base}/api/documents", token)
        _require(
            bool(samples()) and all(f'"{name}"' in listed for name in samples()),
            "and lists the samples",
        )
        app.send_signal(signal.SIGINT)
        _require(app.wait(timeout=30) == 0, "and stops on Ctrl-C")
    finally:
        app.kill()


def _check_mcp(programs: Path, env: Mapping[str, str], cwd: Path) -> None:
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "packages", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    server = subprocess.Popen(  # noqa: S603 - the command just installed
        [str(programs / "avikala-mcp")],
        cwd=cwd,
        # A target on this machine, which is not asked anything.
        env=dict(env)
        | {
            "AVIKALA_MCP_WORKSPACE": str(cwd),
            "AVIKALA_MCP_URL": "http://127.0.0.1:9",
            "AVIKALA_MCP_AUTH": "none",
        },
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    try:
        requests = _pipe(server.stdin)
        lines = _lines(_pipe(server.stdout))
        for message in messages:
            requests.write(json.dumps(message) + "\n")
        requests.flush()
        answer: dict[str, Any] = {}
        while answer.get("id") != 2:
            answer = json.loads(_next_line(lines, "avikala-mcp"))
        tools = [tool["name"] for tool in answer["result"]["tools"]]
        _require("parse_document" in tools, "avikala-mcp starts and offers its tool")
        requests.close()
        _require(server.wait(timeout=30) == 0, "and ends with its input")
    finally:
        server.kill()


def _check_excel(programs: Path, env: Mapping[str, str], work: Path) -> None:
    """A workbook written by the installed wheels, which the extra ``excel`` is
    for, from the tables of one of the contract's example results."""
    workbook = work / "tables.xlsx"
    result = ROOT / "contracts/examples/valid/two-stage-pdf.json"
    _run([programs / "avikala", "tables", result, "--tables", workbook], env, work)
    with zipfile.ZipFile(workbook) as book:
        sheets = [name for name in book.namelist() if name.startswith("xl/worksheets/")]
    _require(bool(sheets), "avikala tables writes an Excel file")


# The loader as somebody has it who sends to a server, and whose result has a
# part that failed: each mode gives its pieces and says what was not read. The
# modules that read on this computer are imported too.
_LOAD = """
import sys
import langchain_avikala._engine
from langchain_avikala import AvikalaLoader

address, document = sys.argv[1:]
for mode in ("document", "page", "element"):
    loader = AvikalaLoader(document, mode=mode, server=address, auth="none")
    pieces = loader.load()
    assert pieces and all(p.page_content and p.id for p in pieces), mode
    assert {p.metadata["mode"] for p in pieces} == {mode}
    assert "partial" in {p.metadata["status"] for p in pieces}, mode
    assert any("not read" in p.metadata.get("remarks", "") for p in pieces), mode
    print(f"a {mode} load gives {len(pieces)}")
"""


@contextlib.contextmanager
def _in_memory(env: Mapping[str, str]) -> Generator[str]:
    """The address of the in-memory implementation of the contract, run from the
    workspace, every job of which ends partial."""
    python = _run(
        [
            "uv",
            "run",
            "--locked",
            "--no-dev",
            "--package",
            "avikala-contract",
            "python",
            "-c",
            "import sys; print(sys.executable)",
        ],
        env,
        ROOT,
    ).strip()
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = subprocess.Popen(  # noqa: S603 - the workspace's Python
        [
            python,
            "-m",
            "avikala_contract.memory",
            "--port",
            str(port),
            "--outcome",
            "partial",
        ],
        cwd=ROOT,
        env=dict(env),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 60
        while True:
            if server.poll() is not None or time.monotonic() > deadline:
                raise SystemExit(
                    "packages: failed: the in-memory implementation did not start"
                )
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.kill()
        server.wait()


def _check_loader(programs: Path, env: Mapping[str, str], cwd: Path) -> None:
    document = ROOT / "contracts/examples/documents/two-page-text.pdf"
    with _in_memory(env) as address:
        said = _run([programs / "python", "-c", _LOAD, address, document], env, cwd)
    _require(
        said.count(" load gives ") == 3,
        "the LangChain loader loads a document in each mode through a server",
    )


def _extras(wheel: Path) -> list[str]:
    files = _wheel(wheel)
    (path,) = [name for name in files if name.endswith(".dist-info/METADATA")]
    return BytesParser().parsebytes(files[path]).get_all("Provides-Extra", [])


def install(dist: Path) -> None:
    wheels: dict[str, Path] = {}
    for name in PUBLISHED:
        (wheels[name],) = dist.resolve().glob(f"{module(name)}-*.whl")
    with tempfile.TemporaryDirectory(prefix="avikala-packages-") as temporary:
        work = Path(temporary).resolve()
        empty = work / "empty"
        empty.mkdir()
        env = _clean_environment(work)

        # The pipeline with its extras, the app being one. Each wheel of ours is
        # named, so that none is taken from the index.
        programs = _environment(
            work,
            "pipeline",
            [f"{wheels['avikala']}[app,excel]", str(wheels["avikala-app"])],
            {"avikala", "avikala-app"},
            env,
        )
        with_path = env | {"PATH": f"{programs}{os.pathsep}{env['PATH']}"}
        _require(
            "parse" in _run([programs / "avikala", "--help"], with_path, empty),
            "avikala --help",
        )
        # A small document of the repository, read by a stand-in engine.
        print(_run([programs / "python", _READ_PAGE], with_path, empty), end="")
        _check_app(programs, with_path, empty)
        _check_excel(programs, with_path, work)

        # The MCP tool alone, which brings no pipeline.
        programs = _environment(
            work, "mcp", [str(wheels["avikala-mcp"])], {"avikala-mcp"}, env
        )
        _check_mcp(programs, env, empty)

        if "local" in _extras(wheels["avikala-mcp"]):
            programs = _environment(
                work,
                "mcp-local",
                [f"{wheels['avikala-mcp']}[local]", str(wheels["avikala"])],
                {"avikala-mcp", "avikala"},
                env,
            )
            _run([programs / "python", "-c", "import avikala.pipeline.cli"], env, empty)
            _check_mcp(programs, env, empty)

        # The LangChain loader, which brings the pipeline.
        programs = _environment(
            work,
            "langchain",
            [str(wheels["langchain-avikala"]), str(wheels["avikala"])],
            {"langchain-avikala", "avikala"},
            env,
        )
        _check_loader(programs, env, empty)
    _say("the wheels install and run")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and check the packages.")
    parser.add_argument(
        "command", choices=("build", "check", "unpublished", "install", "licences")
    )
    parser.add_argument("dist", type=Path, nargs="?", metavar="DIR")
    arguments = parser.parse_args(argv)
    if arguments.command == "licences":
        licences()
        return 0
    if arguments.dist is None:
        parser.error(f"{arguments.command} needs a folder")
    dist: Path = arguments.dist.resolve()
    if arguments.command == "install":
        install(dist)
        return 0
    if arguments.command == "unpublished":
        problems = conflicts(dist)
        for problem in problems:
            print(f"::error::{problem}")
        return 1 if problems else 0
    if arguments.command == "build":
        build(dist)
    problems = check(dist)
    for problem in problems:
        print(f"::error::{problem}")
    if not problems:
        _say(f"every file in {dist.name}/ is accounted for")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
