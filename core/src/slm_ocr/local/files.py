"""The local engine's files: checking, downloading and unpacking them."""

import hashlib
import shutil
import stat
import tarfile
from collections.abc import Callable
from pathlib import Path

import httpx

from slm_ocr.local.pins import PinnedFile
from slm_ocr.pipeline import models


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
    with tarfile.open(archive) as tar:
        # Refuses a member that would be written, or point, outside the directory.
        tar.extractall(directory, filter="data")
    # The folders are made with what the umask allows, which can be a group's
    # write.
    for each in directory.rglob("*"):
        if not each.is_symlink():
            mode = stat.S_IMODE(each.stat().st_mode)
            each.chmod(mode & ~(stat.S_IWGRP | stat.S_IWOTH))
