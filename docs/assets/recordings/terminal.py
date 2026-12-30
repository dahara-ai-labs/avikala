"""Records the README's terminals from the tapes beside this file, with their
stills: ``setup``, ``parse``, ``mcp`` and ``langchain``.

    # The real recordings, of the installed release, in a made-up home:
    uv run --locked python docs/assets/recordings/terminal.py setup parse mcp \\
        --bin "$(uv tool dir --bin)"

    # A dry run, with a stand-in engine, to see that the scripts work:
    uv run --locked python docs/assets/recordings/terminal.py parse \\
        --dry-run --out /some/folder/of/yours --home /some/other/folder

``setup`` downloads for real, into the made-up home, which ``parse`` and ``mcp``
then read with: record them in this order, with the same ``--home``. The mcp
recording's client is ``mcp_client.py``, run on the Python of the installed tool.

``langchain`` shows ``read.py``, the program of the README, and runs it, in each
of GitHub's two themes. Its ``--bin`` is the folder of an environment that
``langchain-avikala`` is installed in:

    uv run --locked python docs/assets/recordings/terminal.py langchain \\
        --bin /some/project/.venv/bin

The tapes (``*.tape.in``) name no product: the names come from
``showcase.toml``. Needs ``vhs`` (with ``ttyd`` and ``ffmpeg``) and
``gifsicle``. What a dry run makes is never published, and is not written into
the repository.
"""

import argparse
import os
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

import recording
import uvicorn

SCENES = ("setup", "parse", "mcp", "langchain")
# The scenes that are recorded in each of GitHub's themes, and vhs's name for each.
THEMED = {"langchain": {"light": "Github", "dark": "GitHub Dark"}}
# A made-up home, so that no name of a person or a computer is on screen.
HOME = Path("/tmp/demo-home")  # noqa: S108 - shown on screen, and holds no secret
# How many times faster than it ran each real recording is played: said in the
# README's captions.
SPEED = {"setup": 6.0, "parse": 3.0, "mcp": 3.0, "langchain": 3.0}
# The options of `parse` that the recording shows, beyond the two files.
OPTIONS = {"--tables": "--tables invoice.xlsx", "--figures": "--figures pictures"}


@dataclass(frozen=True)
class Dry:
    """What a dry run sets in the shell before the recording starts."""

    exports: dict[str, str]
    bin: Path | None = None


def parse_options(help_text: str, *, dry: bool) -> list[str]:
    """The options the parse recording shows. A real one shows all of them or
    is not made; a dry run leaves out what the command does not have yet."""
    missing = [flag for flag in OPTIONS if flag not in help_text]
    if missing and not dry:
        raise SystemExit(f"the command has no {', '.join(missing)}: nothing recorded")
    return [given for flag, given in OPTIONS.items() if flag not in missing]


def takes(scene: str) -> tuple[str | None, ...]:
    """The themes ``scene`` is recorded in; ``None`` for the one of a scene that
    looks the same in both."""
    return tuple(THEMED.get(scene, {None: ""}))


def names(scene: str, shade: str | None) -> tuple[str, str]:
    """The files of a recording and of its still."""
    end = f"-{shade}" if shade else ""
    return f"{scene}{end}.gif", f"{scene}-still{end}.png"


def tape(
    scene: str,
    *,
    dry: Dry | None,
    shade: str | None = None,
    home: Path = HOME,
    bin: Path | None = None,  # noqa: A002 - the folder of the commands
    options: Sequence[str] = tuple(OPTIONS.values()),
) -> str:
    """The tape of ``scene``, with the product's names and the shell's start."""
    product = recording.product()
    exports = {
        "PS1": "$ ",
        "BASH_SILENCE_DEPRECATION_WARNING": "1",
        "ORT_DISABLE_TELEMETRY": "1",
        "HOME": str(home),
    } | (dry.exports if dry else {})
    set_up = " ".join(f"{name}={shlex.quote(v)}" for name, v in exports.items())
    first = (dry.bin if dry else None) or bin
    path = f' PATH={shlex.quote(str(first))}:"$PATH"' if first else ""
    more = f" \\\n  {' '.join(options)}" if options else ""
    values = {
        "command": product["command"],
        "mcp_command": product["mcp_command"],
        "env_prefix": product["env_prefix"],
        "speed": "1" if dry else f"{SPEED[scene]:g}",
        # "$HOME", as a typed tilde is not expanded in a vhs shell.
        "prepare": f'export {set_up}{path}; unset VIRTUAL_ENV; cd "$HOME"/demo; clear',
    }
    if shade:
        values |= {"shade": shade, "theme": THEMED[scene][shade]}
    written = (recording.RECORDINGS / f"{scene}.tape.in").read_text(encoding="utf-8")
    # Lines typed in turn, so that a long command wraps where it should.
    written = written.replace("@more@", typed(more))
    for name, value in values.items():
        written = written.replace(
            f"@{name}@", quoted(value) if name == "prepare" else value
        )
    return written


def quoted(text: str) -> str:
    """``text`` for a ``Type`` line, which vhs ends at the quote it began with."""
    return text.replace("`", "\\`")


def typed(more: str) -> str:
    """The rest of a command's line: its end, and the lines that go on."""
    if not more:
        return '"'
    lines = more.lstrip(" \\\n")
    return f' \\"\nEnter\nType `  {lines}`'


# --------------------------------------------------------------------------
# Dry runs


def _stand_in_command(folder: Path, name: str, program: str) -> None:
    path = folder / name
    path.write_text(f"#!{sys.executable}\n{program}", encoding="utf-8")
    path.chmod(0o755)


@contextmanager
def _dry_setup(shims: Path, home: Path) -> Generator[Dry]:
    """``setup`` with the stand-in engine's files in place of the real ones."""
    from avikala.local.engine import Local
    from avikala.local.pins import PINS
    from local_engine_support import dumped, file_server, standin_pins

    with file_server() as served:
        pins = standin_pins(served)
        # A stand-in for every profile, whichever the command takes.
        every = dict.fromkeys(PINS.recognisers, next(iter(pins.recognisers.values())))
        every |= pins.recognisers
        local = Local(
            pins=replace(pins, recognisers=every),
            cache=home / ".cache" / "stand-in",
        )
        _stand_in_command(
            shims,
            recording.product()["command"],
            "import sys\nfrom dataclasses import replace\n"
            f"sys.path.append({str(recording.ROOT / 'core' / 'tests')!r})\n"
            "from local_engine_support import load\n"
            "from avikala.pipeline import cli\n"
            f"local = replace(load({dumped(local)!r}), layout_files=())\n"
            "sys.exit(cli.main(sys.argv[1:], local=local))\n",
        )
        yield Dry({}, shims)


@contextmanager
def _dry_parse(shims: Path, home: Path) -> Generator[Dry]:
    from avikala.pipeline import models

    prefix = recording.product()["env_prefix"]
    with recording.stand_in_engine(delay=0.3) as url:
        yield Dry(
            {
                f"{prefix}_ENGINE_URL": url,
                f"{prefix}_MODEL": "stand-in",
                f"{prefix}_PROFILE": "glm-ocr",
                models.MODELS_DIR_VARIABLE: str(models.models_dir()),
            }
        )


@contextmanager
def _memory_target() -> Generator[str]:
    """The contract's in-memory implementation, served on a port of its own,
    which reads nothing; its address."""
    from avikala_contract.memory.app import create_app

    listener = socket.create_server(("127.0.0.1", 0))
    server = uvicorn.Server(
        uvicorn.Config(create_app(), log_level="warning", ws="none")
    )
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [listener]}, daemon=True
    )
    thread.start()
    while not server.started:
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@contextmanager
def _dry_mcp(shims: Path, home: Path) -> Generator[Dry]:
    """The MCP server against the contract's in-memory target, which reads
    nothing; the client runs on this Python, which has the SDK."""
    prefix = recording.product()["env_prefix"]
    with _memory_target() as url:
        yield Dry(
            {f"{prefix}_MCP_URL": url, f"{prefix}_MCP_AUTH": "none"},
            Path(sys.executable).parent,
        )


@contextmanager
def _dry_langchain(shims: Path, home: Path) -> Generator[Dry]:
    """``python`` with a reading in the loader's place: the contract's example,
    whatever the document holds."""
    result = recording.ROOT / "contracts" / "examples" / "valid" / "two-stage-pdf.json"
    _stand_in_command(
        shims,
        "python",
        "import runpy, sys\n"
        "from pathlib import Path\n"
        "from avikala.result import Result\n"
        "from langchain_avikala import _ways\n"
        f"given = Path({str(result)!r}).read_bytes()\n"
        "async def read(self, *given_): return Result.model_validate_json(given)\n"
        "async def prepare(self): return None\n"
        "_ways.Here.read, _ways.Here.prepare = read, prepare\n"
        "runpy.run_path(sys.argv[1], run_name='__main__')\n",
    )
    yield Dry({}, shims)


DRY = {
    "setup": _dry_setup,
    "parse": _dry_parse,
    "mcp": _dry_mcp,
    "langchain": _dry_langchain,
}


# --------------------------------------------------------------------------


def tool_environment(folder: Path, command: str) -> Path:
    """The folder of the commands of the environment that ``command``, in
    ``folder``, is installed in: its Python has the MCP SDK, which the client of
    the mcp recording needs."""
    environment = (folder / command).resolve().parent
    if not (environment / "python").exists():
        raise SystemExit(f"no Python beside {command}: is it installed with uv tool?")
    return environment


def record(name: str, written: str, out: Path, work: Path) -> None:
    path = work / f"{Path(name).stem}.tape"
    path.write_text(written, encoding="utf-8")
    subprocess.run(["vhs", str(path)], cwd=out, check=True)  # noqa: S603, S607
    subprocess.run(  # noqa: S603
        ["gifsicle", "--batch", "-O3", "--lossy=50", "--colors", "64",  # noqa: S607
         str(out / name)],
        check=True,
    )  # fmt: skip


def command_help(command: str, *words: str, path: str | None) -> str:
    found = shutil.which(command, path=path)
    if found is None:
        raise SystemExit(f"{command} is not installed")
    return subprocess.run(  # noqa: S603 - the installed command
        [found, *words, "--help"], capture_output=True, encoding="utf-8", check=True
    ).stdout


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Record the README's terminals.")
    parser.add_argument("scenes", nargs="+", choices=SCENES)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--out", type=Path, default=recording.ASSETS / "terminal")
    parser.add_argument("--home", type=Path, default=HOME, help="the made-up home")
    parser.add_argument("--bin", type=Path, help="the folder of the installed commands")
    given = parser.parse_args(argv)
    if given.dry_run:
        out = recording.outside_the_repository(given.out)
        home = recording.outside_the_repository(given.home)
    else:
        if given.bin is None:
            parser.error("--bin: a recording is of the release as it is installed")
        out, home = given.out.resolve(), given.home
    command = recording.product()["command"]
    out.mkdir(parents=True, exist_ok=True)
    work = home / ".tapes"
    shims = work / "bin"
    shims.mkdir(parents=True, exist_ok=True)
    for scene in given.scenes:
        demo = recording.made_up_home(home)
        if scene == "mcp":
            client = recording.RECORDINGS / "mcp_client.py"
            shutil.copyfile(client, demo / client.name)
        if scene == "langchain":
            # The program of the README, and the invoice under the name it opens.
            shutil.copyfile(recording.RECORDINGS / "read.py", demo / "read.py")
            shutil.copyfile(demo / "invoice.pdf", demo / "my.pdf")
        options: list[str] = []
        if scene == "parse":
            where = None if given.dry_run else str(given.bin)
            options = parse_options(
                command_help(command, "parse", path=where), dry=given.dry_run
            )
            if len(options) < len(OPTIONS):
                left = sorted(set(OPTIONS.values()) - set(options))
                print(f"left out of this dry run: {left}")
        for shade in takes(scene):
            name, still = names(scene, shade)
            if given.dry_run:
                for shim in shims.iterdir():
                    shim.unlink()
                with DRY[scene](shims, home) as dry:
                    written = tape(
                        scene, dry=dry, shade=shade, home=home, options=options
                    )
                    record(name, written, out, work)
            else:
                first = given.bin
                if scene == "mcp":
                    first = tool_environment(
                        given.bin, recording.product()["mcp_command"]
                    )
                elif scene == "langchain" and not (given.bin / "python").exists():
                    raise SystemExit(f"no Python in {given.bin}")
                written = tape(
                    scene, dry=None, shade=shade, home=home, bin=first, options=options
                )
                record(name, written, out, work)
            print(f"{out / name}, and its still {still}")


if __name__ == "__main__":
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    main()
