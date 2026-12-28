"""The local engine on each system it is pinned for: which build a computer
gets, what it is told where there is none, and what differs on Windows. None of
it needs that system."""

import hashlib
import io
import stat
import struct
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import BinaryIO

import httpx
import pytest

from avikala.local import engine, files, pins
from avikala.local.engine import Local
from avikala.pipeline import models

MAC = ("Darwin", "arm64")

RELEASE = "https://github.com/ggml-org/llama.cpp/releases/download/b13681/"

# The release's own names, sizes and digests.
BUILDS = {
    MAC: (
        "macos-arm64.tar.gz",
        17_906_490,
        "7394369cf68fb72757fe7308c6a0546b1f764e6f152010f68e0888e8ee02f1fd",
        "llama-b13681/llama-server",
    ),
    ("Linux", "x86_64"): (
        "ubuntu-x64.tar.gz",
        24_819_567,
        "1d016eb3f2836426cbc9460136f80ae291d3780bd240757db7f193b89773ed47",
        "llama-b13681/llama-server",
    ),
    ("Linux", "aarch64"): (
        "ubuntu-arm64.tar.gz",
        20_251_813,
        "82a4a7373a84adb813ef1f35df5a110aa9263afe8b8da3f369de04effe90febd",
        "llama-b13681/llama-server",
    ),
    ("Windows", "AMD64"): (
        "win-cpu-x64.zip",
        27_768_959,
        "786bab26212902096b83a302f2cc6b80e45ebde00129965084f0624902338d33",
        "llama-server.exe",
    ),
    ("Windows", "ARM64"): (
        "win-cpu-arm64.zip",
        15_593_423,
        "2a07c75e209f75d39fb5717523119077919053f72824400a29015f2240a1386b",
        "llama-server.exe",
    ),
}


def on(monkeypatch: pytest.MonkeyPatch, system: str, machine: str) -> None:
    monkeypatch.setattr("platform.system", lambda: system)
    monkeypatch.setattr("platform.machine", lambda: machine)


@pytest.mark.parametrize("computer", BUILDS, ids="-".join)
def test_each_computer_gets_the_build_pinned_for_it(
    monkeypatch: pytest.MonkeyPatch, computer: tuple[str, str]
) -> None:
    on(monkeypatch, *computer)
    suffix, size, sha256, server = BUILDS[computer]
    name = f"llama-b13681-bin-{suffix}"

    local = Local(cache=Path("kept"))

    assert local.pins.platform == computer
    assert local.pins.engine == pins.PinnedFile(name, RELEASE + name, size, sha256)
    assert local.pins.server == server
    # The recognisers are the same files everywhere.
    assert local.pins.recognisers == pins.PINS.recognisers


def test_no_build_is_pinned_that_is_not_listed() -> None:
    assert set(pins.BUILDS) == set(BUILDS)


def test_the_mac_s_pins_are_what_the_code_names_as_the_pins() -> None:
    assert pins.PINS.platform == MAC
    assert pins.PINS.engine == pins.BUILDS[MAC].engine


@pytest.mark.parametrize(
    "computer", [("Darwin", "x86_64"), ("FreeBSD", "amd64"), ("Linux", "riscv64")]
)
def test_a_computer_with_no_build_is_told_which_have_one(
    monkeypatch: pytest.MonkeyPatch, computer: tuple[str, str]
) -> None:
    on(monkeypatch, *computer)

    reason = engine.unsupported(Local(cache=Path("kept")), "glm-ocr")

    assert reason == (
        "there is a local engine for an Apple-silicon Mac, Windows (x64 or Arm64) "
        f"and Linux (x64 or Arm64) only, and this is {computer[0]} on {computer[1]}"
    )


@pytest.mark.parametrize(
    ("computer", "held", "refused"),
    [
        (MAC, 8, False),
        (MAC, 7.5, True),
        # Some of what is fitted is kept from the system, by the firmware and by
        # graphics that have no memory of their own.
        (("Linux", "x86_64"), 7.4, False),
        (("Linux", "x86_64"), 6.5, True),
        (("Windows", "AMD64"), 8, False),
        (("Windows", "AMD64"), 6.5, True),
    ],
)
def test_the_memory_an_8_gib_computer_reports_is_enough(
    monkeypatch: pytest.MonkeyPatch,
    computer: tuple[str, str],
    held: float,
    refused: bool,
) -> None:
    on(monkeypatch, *computer)
    monkeypatch.setattr(engine, "physical_memory", lambda: int(held * 2**30))

    reason = engine.unsupported(Local(cache=Path("kept")), "glm-ocr")

    assert (reason is not None) == refused
    if refused:
        assert "at least 8 GiB" in str(reason)


@pytest.mark.parametrize(
    ("platform", "folder"),
    [("darwin", "mac-engine"), ("linux", "engine"), ("win32", "engine")],
)
def test_the_folder_of_the_engine_is_named_for_the_system(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, platform: str, folder: str
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(engine, "sys", SimpleNamespace(platform=platform))

    assert engine.cache_dir() == tmp_path / ".cache" / "avikala" / folder


# --- A zip, which is how the Windows builds come ---


def zipped(path: Path, entries: Mapping[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as packed:
        for name, content in entries.items():
            entry = zipfile.ZipInfo()
            # As given: made with a name, Windows changes its `\\` to `/`.
            entry.filename = name
            packed.writestr(entry, content)
    return path


def test_a_zip_is_unpacked_into_an_emptied_folder(tmp_path: Path) -> None:
    archive = zipped(
        tmp_path / "engine.zip",
        {"llama-server.exe": b"server", "lib/": b"", "lib/one.dll": b"one"},
    )
    unpacked = tmp_path / "run"
    unpacked.mkdir()
    (unpacked / "left.dll").write_bytes(b"of an earlier run")

    files.unpack(archive, unpacked)

    assert sorted(
        each.relative_to(unpacked).as_posix() for each in unpacked.rglob("*")
    ) == ["lib", "lib/one.dll", "llama-server.exe"]
    assert (unpacked / "lib" / "one.dll").read_bytes() == b"one"


@pytest.mark.parametrize(
    "name",
    [
        "../outside",
        "lib/../../outside",
        "/absolute",
        "..\\outside",
        "lib\\one.dll",
        "C:outside",
        "C:/outside",
        "llama-server.exe:stream",
        "lib//one.dll",
        "./one.dll",
        "one.dll.",
        "one.dll ",
        "NUL",
        "lib/con.dll",
        "one\x01.dll",
    ],
)
def test_a_zip_that_names_a_file_outside_or_oddly_is_refused(
    tmp_path: Path, name: str
) -> None:
    archive = zipped(tmp_path / "engine.zip", {"first": b"1", name: b"2"})
    unpacked = tmp_path / "run"

    with pytest.raises(files.ArchiveError):
        files.unpack(archive, unpacked)

    # Refused before anything of it is written.
    assert list(unpacked.iterdir()) == []
    assert sorted(each.name for each in tmp_path.iterdir()) == ["engine.zip", "run"]


def test_a_zip_with_a_link_is_refused(tmp_path: Path) -> None:
    link = zipfile.ZipInfo("link")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    archive = tmp_path / "engine.zip"
    with zipfile.ZipFile(archive, "w") as packed:
        packed.writestr(link, "/etc/passwd")

    with pytest.raises(files.ArchiveError, match="link"):
        files.unpack(archive, tmp_path / "run")


def test_a_zip_with_an_encrypted_file_is_refused(tmp_path: Path) -> None:
    written = io.BytesIO()
    with zipfile.ZipFile(written, "w") as packed:
        packed.writestr("one", b"1")
    content = bytearray(written.getvalue())
    # The flags of the entry in the central directory, which is what is read.
    at = content.index(b"PK\x01\x02") + 8
    content[at : at + 2] = struct.pack("<H", 1)
    archive = tmp_path / "engine.zip"
    archive.write_bytes(content)

    with pytest.raises(files.ArchiveError, match="encrypted"):
        files.unpack(archive, tmp_path / "run")


def test_a_zip_with_two_names_that_windows_takes_for_one_is_refused(
    tmp_path: Path,
) -> None:
    archive = zipped(tmp_path / "engine.zip", {"one.dll": b"1", "One.dll": b"2"})

    with pytest.raises(files.ArchiveError, match="twice"):
        files.unpack(archive, tmp_path / "run")


@pytest.mark.parametrize(("limit", "value"), [("MOST_ENTRIES", 1), ("MOST_BYTES", 7)])
def test_a_zip_that_holds_too_much_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str, value: int
) -> None:
    archive = zipped(tmp_path / "engine.zip", {"one": b"1234", "two": b"5678"})
    monkeypatch.setattr(files, limit, value)

    with pytest.raises(files.ArchiveError, match="more"):
        files.unpack(archive, tmp_path / "run")


def test_a_file_that_is_no_zip_is_refused_as_an_archive(tmp_path: Path) -> None:
    archive = tmp_path / "engine.zip"
    archive.write_bytes(b"not a zip")

    with pytest.raises(files.ArchiveError):
        files.unpack(archive, tmp_path / "run")


def test_an_archive_error_is_one_the_command_says() -> None:
    assert issubclass(files.ArchiveError, OSError)


# --- Downloading, on Windows ---


def served(content: bytes) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=content))
    )


@pytest.mark.parametrize("right", [True, False])
def test_on_windows_the_download_is_closed_before_it_is_renamed_or_removed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, right: bool
) -> None:
    # Windows lets no file be renamed or removed while this process has it open.
    opened: list[BinaryIO] = []
    open_partial = models._open_partial  # pyright: ignore[reportPrivateUsage]

    def noted(partial: Path) -> BinaryIO:
        opened.append(open_partial(partial))
        return opened[-1]

    closed: list[bool] = []

    def watched(
        whole: Callable[..., object],
    ) -> Callable[..., object]:
        def called(path: Path, *arguments: object, **named: object) -> object:
            if path.name == "file.partial" and opened:
                closed.append(opened[-1].closed)
            return whole(path, *arguments, **named)

        return called

    monkeypatch.setattr(Path, "replace", watched(Path.replace))
    monkeypatch.setattr(Path, "unlink", watched(Path.unlink))
    monkeypatch.setattr(models, "_open_partial", noted)
    monkeypatch.setattr(models, "sys", SimpleNamespace(platform="win32"))
    content = b"the file"
    wanted = hashlib.sha256(content if right else b"another").hexdigest()

    with served(content) as client:
        if right:
            models.download(client, "http://x/file", tmp_path / "file", sha256=wanted)
        else:
            with pytest.raises(models.ChecksumError):
                models.download(
                    client, "http://x/file", tmp_path / "file", sha256=wanted
                )

    assert closed == [True]


def test_a_link_left_under_the_temporary_name_is_not_written_through(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Windows has no `O_NOFOLLOW`, which refuses it elsewhere.
    monkeypatch.delattr("os.O_NOFOLLOW", raising=False)
    target = tmp_path / "somebody-else-s"
    target.write_bytes(b"kept")
    folder = tmp_path / "folder"
    folder.mkdir()
    try:
        (folder / "file.partial").symlink_to(target)
    except OSError:
        pytest.skip("this account may make no links")
    content = b"the file"

    with served(content) as client:
        models.download(
            client,
            "http://x/file",
            folder / "file",
            sha256=hashlib.sha256(content).hexdigest(),
        )

    assert target.read_bytes() == b"kept"
    assert (folder / "file").read_bytes() == content
    assert not (folder / "file").is_symlink()


def test_the_computer_s_build_is_chosen_when_the_engine_is_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    on(monkeypatch, "Linux", "x86_64")
    assert Local().pins.platform == ("Linux", "x86_64")
    # Pins that are given are kept.
    elsewhere = replace(pins.PINS, platform=("Plan9", "vax"))
    assert Local(pins=elsewhere).pins is elsewhere
