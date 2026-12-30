"""The package itself: its version, its licence files, and what importing it and
loading with it reach."""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from avikala.local.engine import Local
from langchain_support import pdf
from local_engine_support import dumped

PACKAGE = Path(__file__).resolve().parents[1]
ROOT = PACKAGE.parents[1]
TESTS = PACKAGE / "tests"


def project(folder: Path) -> dict[str, object]:
    text = (folder / "pyproject.toml").read_text(encoding="utf-8")
    return tomllib.loads(text)["project"]


def test_the_version_is_in_step_with_the_reader_it_is_pinned_to() -> None:
    ours, core = project(PACKAGE), project(ROOT / "core")

    assert ours["version"] == core["version"]
    assert f"avikala=={core['version']}" in ours["dependencies"]  # pyright: ignore[reportOperatorIssue]


@pytest.mark.parametrize("name", ["LICENSE", "NOTICE"])
def test_the_licence_files_are_the_repository_s(name: str) -> None:
    assert (PACKAGE / name).read_bytes() == (ROOT / name).read_bytes(), (
        "run `just licences`"
    )


def run(code: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    """``code`` in an interpreter of its own."""
    paths = os.pathsep.join(str(path) for path in (TESTS, ROOT / "core" / "tests"))
    return subprocess.run(  # noqa: S603 - this interpreter, on this program
        [sys.executable, "-c", code, *arguments],
        env={**os.environ, "PYTHONPATH": paths},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_importing_the_package_loads_no_reader() -> None:
    done = run(
        "import sys, langchain_avikala\n"
        "print([name for name in ('onnxruntime', 'pypdfium2', 'avikala.local')"
        " if name in sys.modules])"
    )

    assert done.stdout.strip() == "[]", done.stderr


# Every socket but the loopback interface's is refused, and what asks for one is
# written down.
_REFUSED = """
import socket, sys
asked = []
_connect, _connect_ex = socket.socket.connect, socket.socket.connect_ex
_getaddrinfo = socket.getaddrinfo

def allowed(address):
    return not isinstance(address, tuple) or address[0] in ("127.0.0.1", "::1")

def refuse(what):
    asked.append(what)
    raise OSError("network refused")

def connect(self, address):
    return _connect(self, address) if allowed(address) else refuse(address)

def connect_ex(self, address):
    return _connect_ex(self, address) if allowed(address) else refuse(address)

def getaddrinfo(host, *arguments, **named):
    if host in ("127.0.0.1", "::1"):
        return _getaddrinfo(host, *arguments, **named)
    return refuse(host)

def sendto(self, *arguments):
    return refuse(arguments[-1])

socket.socket.connect = connect
socket.socket.connect_ex = connect_ex
socket.socket.sendto = sendto
socket.getaddrinfo = getaddrinfo
try:
    socket.create_connection(("192.0.2.1", 9), timeout=1)
except OSError:
    pass
assert asked, "the refusal itself does not work"
asked.clear()

import asyncio
from avikala.local import engine
from langchain_avikala import AvikalaLoader, _engine
from langchain_support import everywhere
from local_engine_support import load

local = load(sys.argv[1])
_engine.installed = lambda: (local, everywhere())
loader = AvikalaLoader(sys.argv[2])
assert loader.load() == asyncio.run(loader.aload())
print(asked)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="there is no local engine")
def test_importing_and_loading_contact_nothing(local: Local, tmp_path: Path) -> None:
    done = run(_REFUSED, dumped(local), pdf(tmp_path, "a.pdf"))

    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"
