"""``avikala setup``, with stand-in files served by a server on this machine."""

import hashlib
import os
import re
import shlex
import shutil
import sys
from collections.abc import Generator, Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from avikala.local import engine, setup
from avikala.local.engine import Local
from avikala.local.pins import PinnedFile
from avikala.pipeline import cli, models
from local_engine_support import (
    ENGINE_PATH,
    PROJECTOR_PATH,
    WEIGHTS_PATH,
    FileServer,
    file_server,
    standin_pins,
)


@pytest.fixture
def served() -> Generator[FileServer]:
    with file_server() as server:
        yield server


UNIX_MODES = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows has no such permission bits"
)


@pytest.fixture(autouse=True)
def usual_umask() -> Iterator[None]:
    before = os.umask(0o022)
    yield
    os.umask(before)


LAYOUT = b"the layout model"
LAYOUT_PATH = "/layout/inference.onnx"


@pytest.fixture
def local(served: FileServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Local:
    served.files[LAYOUT_PATH] = LAYOUT

    def layout_url(name: str) -> str:
        return f"{served.base_url}/layout/{name}"

    monkeypatch.setattr(models, "layout_url", layout_url)
    monkeypatch.delenv("AVIKALA_MODELS_DIR", raising=False)
    layout = models.ModelFile(
        "inference.onnx", hashlib.sha256(LAYOUT).hexdigest(), len(LAYOUT)
    )
    return Local(
        pins=standin_pins(served), cache=tmp_path / "engine", layout_files=(layout,)
    )


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    return tmp_path / "models"


def answer(monkeypatch: pytest.MonkeyPatch, given: str | None) -> list[str]:
    """What is typed at the question; ``None`` for no standard input. Returns
    the questions asked."""
    asked: list[str] = []

    def ask(prompt: str = "") -> str:
        asked.append(prompt)
        if given is None:
            raise EOFError
        return given

    monkeypatch.setattr("builtins.input", ask)
    return asked


def run(local: Local, models_dir: Path, *arguments: str) -> int:
    return cli.main(["setup", "--models-dir", str(models_dir), *arguments], local=local)


def downloaded(local: Local, models_dir: Path) -> dict[str, bytes]:
    return {
        path.name: path.read_bytes()
        for root in (local.directory, models_dir)
        for path in root.rglob("*")
        if path.is_file()
    }


def test_each_file_is_listed_with_its_source_size_and_licence_and_then_asked_for(
    served: FileServer,
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    asked = answer(monkeypatch, "y")

    assert run(local, models_dir) == 0

    said = capsys.readouterr().out
    before = said[: said.index("downloading")]
    for path in (ENGINE_PATH, WEIGHTS_PATH, PROJECTOR_PATH, LAYOUT_PATH):
        assert f"{served.base_url}{path}" in before
    assert "Apache-2.0" in before  # The layout model.
    assert "MIT" in before
    assert "11 B" in before  # The weights, in bytes.
    assert "127.0.0.1" in before  # The hosts it will contact.
    assert len(asked) == 1
    assert "[y/N]" in asked[0]
    assert sorted(served.asked) == sorted(
        [ENGINE_PATH, WEIGHTS_PATH, PROJECTOR_PATH, LAYOUT_PATH]
    )
    assert downloaded(local, models_dir) == {
        local.pins.engine.name: served.files[ENGINE_PATH],
        "model.gguf": b"the weights",
        "mmproj.gguf": b"the projector",
        "inference.onnx": LAYOUT,
    }
    # Where things are, how to remove them, and what to do next.
    assert removed_by(said)[0] == str(local.directory)
    assert str(models_dir / "PP-DocLayoutV3_onnx") in said
    assert "avikala parse FILE" in said
    engine.check_installed(local, "glm-ocr")


@pytest.mark.parametrize("typed", ["", "n", "no", "maybe", None])
def test_nothing_is_downloaded_unless_the_answer_is_yes(
    served: FileServer,
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    typed: str | None,
) -> None:
    answer(monkeypatch, typed)

    assert run(local, models_dir) == 1

    assert served.asked == []
    assert "nothing was downloaded" in capsys.readouterr().err
    assert downloaded(local, models_dir) == {}


@pytest.mark.parametrize("flag", ["--yes", "-y"])
def test_yes_on_the_command_line_asks_nothing(
    local: Local, models_dir: Path, monkeypatch: pytest.MonkeyPatch, flag: str
) -> None:
    asked = answer(monkeypatch, "n")

    assert run(local, models_dir, flag) == 0
    assert asked == []


def test_what_is_there_is_not_downloaded_again_and_nothing_is_asked(
    served: FileServer,
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run(local, models_dir, "--yes")
    served.asked.clear()
    capsys.readouterr()
    asked = answer(monkeypatch, "n")

    assert run(local, models_dir) == 0

    assert (served.asked, asked) == ([], [])
    assert "nothing to download" in capsys.readouterr().out


def test_a_stopped_setup_fetches_only_what_is_missing(
    served: FileServer, local: Local, models_dir: Path
) -> None:
    del served.files[PROJECTOR_PATH]
    assert run(local, models_dir, "--yes") == 1
    served.files[PROJECTOR_PATH] = b"the projector"
    served.asked.clear()

    assert run(local, models_dir, "--yes") == 0

    assert PROJECTOR_PATH in served.asked
    assert WEIGHTS_PATH not in served.asked


def test_a_file_that_is_not_the_pinned_one_is_refused(
    served: FileServer,
    local: Local,
    models_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    served.files[WEIGHTS_PATH] = b"the WEIGHTS"

    assert run(local, models_dir, "--yes") == 1

    assert "SHA-256" in capsys.readouterr().err
    assert "model.gguf" not in downloaded(local, models_dir)


def test_the_progress_of_a_download_is_told(
    served: FileServer,
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(setup, "_PROGRESS_FROM", 1)

    run(local, models_dir, "--yes")

    assert "100 %" in capsys.readouterr().out


def test_a_disk_with_too_little_room_is_said_before_anything_is_asked(
    served: FileServer,
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    usage = shutil.disk_usage("/")

    def full(path: Path) -> object:
        return usage._replace(free=10)

    monkeypatch.setattr("shutil.disk_usage", full)
    asked = answer(monkeypatch, "y")

    assert run(local, models_dir) == 1

    assert "not enough room" in capsys.readouterr().err
    assert (served.asked, asked) == ([], [])


def test_on_a_computer_with_no_local_engine_only_the_layout_model_is_fetched(
    served: FileServer,
    local: Local,
    models_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    elsewhere = replace(local, pins=replace(local.pins, platform=("Plan9", "vax")))

    assert run(elsewhere, models_dir, "--yes") == 0

    assert served.asked == [LAYOUT_PATH]
    said = capsys.readouterr().out
    assert "Plan9" in said
    assert "--engine-url" in said
    assert "--model" in said


def test_a_profile_with_no_recogniser_is_a_usage_error(
    local: Local, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        run(local, models_dir, "--profile", "qwen3.5-4b")

    assert stopped.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_a_directory_that_cannot_be_written_is_an_error(
    local: Local, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    taken = tmp_path / "taken"
    taken.write_bytes(b"a file")

    assert run(local, taken, "--yes") == 1
    assert "avikala:" in capsys.readouterr().err


def test_ctrl_c_during_a_download_says_how_to_go_on(
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def interrupt(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(models, "download", interrupt)

    assert run(local, models_dir, "--yes") == 130
    assert "will go on where it stopped" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("size", "said"),
    [
        (11, "11 B"),
        (1_482, "1.5 kB"),
        (484_403_648, "484 MB"),
        (1_785_771_648, "1.79 GB"),
    ],
)
def test_a_size_is_said_in_the_unit_that_reads(size: int, said: str) -> None:
    assert setup.sized(size) == said


def test_progress_is_told_once_for_each_tenth(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(setup, "_PROGRESS_FROM", 1)
    pinned = PinnedFile("model.gguf", "u", 100, "s")
    tell = setup._progress(pinned)  # pyright: ignore[reportPrivateUsage]
    assert tell is not None

    for have in (5, 10, 12, 20, 101):
        tell(have)

    assert capsys.readouterr().out.split("\n")[:-1] == [
        "  10 % of model.gguf",
        "  20 % of model.gguf",
        "  100 % of model.gguf",
    ]


def command_after(said: str, label: str) -> list[str]:
    """The words of the command that the line beginning ``label`` gives, as a
    shell reads them."""
    line = next(line for line in said.splitlines() if line.startswith(label))
    words = line.removeprefix(label)
    if sys.platform == "win32":  # Whose paths a Unix shell would take apart.
        return [word.strip('"') for word in re.findall(r'"[^"]*"|\S+', words)]
    return shlex.split(words)


def removed_by(said: str) -> list[str]:
    """The folders that setup says to delete to remove everything."""
    if sys.platform == "win32":
        lines = said.splitlines()
        at = lines.index("To remove them, delete these folders:")
        return [line.strip() for line in lines[at + 1 : at + 3]]
    command = command_after(said, "To remove them:")
    assert command[:2] == ["rm", "-rf"]
    return command[2:]


def test_the_commands_it_ends_with_name_the_folder_that_was_given(
    local: Local, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A path that a shell has to have quoted.
    models_dir = tmp_path / "it's here"
    elsewhere = replace(local, cache=tmp_path / "user's engine")

    assert run(elsewhere, models_dir, "--yes") == 0

    said = capsys.readouterr().out
    assert command_after(said, "Read a document with:") == [
        "avikala", "parse", "FILE", "--models-dir", str(models_dir),
    ]  # fmt: skip
    assert removed_by(said) == [
        str(elsewhere.directory),
        str(models_dir / "PP-DocLayoutV3_onnx"),
    ]


def test_with_no_folder_given_the_command_names_none(
    local: Local,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("AVIKALA_MODELS_DIR", str(tmp_path / "from-variable"))

    assert cli.main(["setup", "--yes"], local=local) == 0

    said = capsys.readouterr().out
    assert command_after(said, "Read a document with:") == ["avikala", "parse", "FILE"]


def test_the_command_to_resume_is_the_one_that_was_stopped(
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def interrupt(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(models, "download", interrupt)
    two = replace(
        local,
        pins=replace(
            local.pins,
            recognisers={
                "glm-ocr": local.pins.recognisers["glm-ocr"],
                "qwen3.5-4b": local.pins.recognisers["glm-ocr"],
            },
        ),
    )

    assert run(two, models_dir, "--yes", "--profile", "qwen3.5-4b") == 130

    assert (
        f"`avikala setup --profile qwen3.5-4b --models-dir {models_dir}`"
        in capsys.readouterr().err
    )


def test_with_standard_input_closed_nothing_is_downloaded(
    served: FileServer,
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("sys.stdin", None)

    assert run(local, models_dir) == 1

    assert "nothing was downloaded" in capsys.readouterr().err
    assert served.asked == []


@UNIX_MODES
@pytest.mark.parametrize("which", ["engine", "models"])
def test_a_folder_others_can_write_to_is_refused_before_anything_is_asked(
    served: FileServer,
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    which: str,
) -> None:
    folder = local.directory if which == "engine" else models_dir
    folder.mkdir()
    folder.chmod(0o777)
    asked = answer(monkeypatch, "y")

    assert run(local, models_dir) == 1

    said = capsys.readouterr().err
    # Each was named by the user here, so neither is told to be changed.
    assert f"{folder}: " in said
    assert "chmod" not in said
    other = "--engine-url" if which == "engine" else "--models-dir"
    assert other in said
    assert (served.asked, asked) == ([], [])


@UNIX_MODES
def test_models_fetch_says_why_it_will_not_write(
    local: Local, models_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    models_dir.mkdir()
    models_dir.chmod(0o777)

    assert cli.main(["models", "fetch", "--models-dir", str(models_dir)]) == 1

    said = capsys.readouterr().err
    assert "is written into" in said
    assert "Traceback" not in said


@UNIX_MODES
def test_the_folders_of_an_older_layout_are_all_named_in_one_message(
    served: FileServer,
    local: Local,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Empty folders that an earlier version made under umask 002, where the
    # defaults put them.
    monkeypatch.setenv("HOME", str(tmp_path))
    at_home = replace(local, cache=None)
    os.umask(0o002)
    layout = models.layout_model_dir()
    weights = at_home.weights_directory(at_home.pins.recognisers["glm-ocr"])
    layout.mkdir(parents=True)
    weights.mkdir(parents=True)
    os.umask(0o022)
    expected = {
        layout, layout.parent, layout.parent.parent,
        weights, weights.parent, weights.parent.parent,
    }  # fmt: skip
    asked = answer(monkeypatch, "y")

    assert cli.main(["setup"], local=at_home) == 1

    said = capsys.readouterr().err
    advised = shlex.split(said.split("`")[1])
    assert advised[:2] == ["chmod", "go-w"]
    assert sorted(advised[2:]) == sorted(str(folder) for folder in expected)
    assert "run the command again" in said
    assert (served.asked, asked) == ([], [])

    # Doing as it says is enough.
    for folder in advised[2:]:
        Path(folder).chmod(0o755)
    assert cli.main(["setup", "--yes"], local=at_home) == 0


def test_on_windows_the_folders_to_delete_are_named_and_no_unix_command(
    local: Local,
    models_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(setup, "sys", SimpleNamespace(platform="win32"))

    setup._finished(  # pyright: ignore[reportPrivateUsage]
        local, "glm-ocr", models_dir, None
    )

    said = capsys.readouterr().out
    layout = models_dir / "PP-DocLayoutV3_onnx"
    assert (
        f"To remove them, delete these folders:\n  {local.directory}\n  {layout}\n"
        in (said)
    )
    assert "rm -rf" not in said
    assert "avikala parse FILE" in said
