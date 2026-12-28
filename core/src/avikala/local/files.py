"""The local engine's files: checking, downloading and unpacking them."""

import hashlib
import shutil
import stat
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path

import httpx

from avikala.local.pins import PinnedFile
from avikala.pipeline import models

# What a zip of the engine may hold, well above what the pinned builds do (some
# 50 files and 80 MB).
MOST_ENTRIES = 1_000
MOST_BYTES = 1024**3

# Names that Windows takes for a device, whatever follows a dot.
_DEVICES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"{port}{number}" for port in ("com", "lpt") for number in range(10)}
)
# Characters that no name of a file may hold on Windows, the separators of its
# paths and of its streams among them.
_NOT_IN_A_NAME = frozenset('\\:<>"|?*') | frozenset(map(chr, range(32)))


class ArchiveError(OSError):
    """An archive that is not unpacked, for what it holds."""


def matches(path: Path, pinned: PinnedFile) -> bool:
    """Whether the file at ``path`` is ``pinned``."""
    if not path.is_file() or path.stat().st_size != pinned.size:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == pinned.sha256


def fetch(
    client: httpx.Client,
    pinned: PinnedFile,
    directory: Path,
    *,
    root: Path,
    progress: Callable[[int], None] | None = None,
) -> Path:
    """Download ``pinned`` into ``directory``, resuming what a stopped download
    left. ``root`` is the folder of the engine or of the models, above it or the
    same, which nobody else may write to. Raises ``models.ModelError``."""
    path = directory / pinned.name
    models.make_directory(directory, root=root)
    # A wrong file does not stay under the name, whatever comes of the download.
    path.unlink(missing_ok=True)
    models.download(
        client,
        pinned.url,
        path,
        sha256=pinned.sha256,
        size=pinned.size,
        progress=progress,
    )
    return path


def unpack(archive: Path, directory: Path) -> None:
    """``archive`` unpacked into ``directory``, which is emptied first, so that
    nothing of an earlier run is left in it. Nobody else can write into what is
    unpacked, whatever the umask is."""
    if directory.exists():
        shutil.rmtree(directory)
    # Closed to everyone else while it is filled.
    directory.mkdir(parents=True, mode=0o700)
    if archive.suffix == ".zip":
        _unzip(archive, directory)
    else:
        with tarfile.open(archive) as tar:
            # Refuses a member that would be written, or point, outside the
            # directory.
            tar.extractall(directory, filter="data")
    # The folders are made with what the umask allows, which can be a group's
    # write.
    for each in directory.rglob("*"):
        if not each.is_symlink():
            mode = stat.S_IMODE(each.stat().st_mode)
            each.chmod(mode & ~(stat.S_IWGRP | stat.S_IWOTH))


def _unzip(archive: Path, directory: Path) -> None:
    """The zip ``archive`` unpacked into ``directory``. Everything it names is
    judged before anything is written: plain files and folders only, none
    outside ``directory``, and no more than the bounds above. ``zipfile`` itself
    writes no more of a file than the size that was judged."""
    try:
        with zipfile.ZipFile(archive) as packed:
            for entry, parts in _judged(packed.infolist()):
                target = directory.joinpath(*parts)
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with packed.open(entry) as held, target.open("xb") as written:
                    shutil.copyfileobj(held, written)
    except zipfile.BadZipFile as error:
        raise ArchiveError(f"{archive.name} cannot be unpacked: {error}") from error


def _judged(
    entries: list[zipfile.ZipInfo],
) -> list[tuple[zipfile.ZipInfo, list[str]]]:
    """Each of ``entries`` with the parts of its name, or ``ArchiveError``."""
    if len(entries) > MOST_ENTRIES:
        raise ArchiveError(f"the zip holds more than {MOST_ENTRIES} entries")
    if sum(entry.file_size for entry in entries) > MOST_BYTES:
        raise ArchiveError(f"the zip holds more than {MOST_BYTES} bytes")
    judged: list[tuple[zipfile.ZipInfo, list[str]]] = []
    seen: set[str] = set()
    for entry in entries:
        # As the zip has it: `filename` has had a separator of this system's
        # changed, and what follows a null byte cut off.
        name = entry.orig_filename
        parts = name.removesuffix("/").split("/")
        if not all(_plain(part) for part in parts):
            raise ArchiveError(f"the zip names a file outside its folder: {name!r}")
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise ArchiveError(f"the zip holds a link or a special file: {name!r}")
        if entry.flag_bits & 0x1:
            raise ArchiveError(f"the zip holds an encrypted file: {name!r}")
        # Windows takes names that differ in case alone for one.
        taken = "/".join(parts).casefold()
        if taken in seen:
            raise ArchiveError(f"the zip names a file twice: {name!r}")
        seen.add(taken)
        judged.append((entry, parts))
    return judged


def _plain(part: str) -> bool:
    """Whether ``part`` of a path names one file or folder, on any system."""
    return (
        part != ""
        # `.` and `..` among them, and what Windows cuts off a name.
        and not part.endswith((".", " "))
        and _NOT_IN_A_NAME.isdisjoint(part)
        and part.split(".")[0].rstrip().casefold() not in _DEVICES
    )
