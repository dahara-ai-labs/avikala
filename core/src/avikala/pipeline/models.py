"""Fetching and checking model weights.

Weights are downloaded only by an explicit command, ``avikala models fetch``,
from a URL that names the revision by commit, and are used only if their
SHA-256 is the one written here (C18, S1). A file is written under a temporary
name and renamed once it has been checked, so a partial or altered file is never
found at its place. What a stopped download left under the temporary name is
resumed from where it ends, if it is a plain file of this user's own that nobody
else can write to; nothing is written through a link, and nothing into a folder
that another user can write to. Loading the weights downloads nothing.

This covers the layout model; the recognisers' weights are the engine's, and are
downloaded by the same function, ``download``.

The worker's Dockerfile copies this file alone to fetch the weights as the image
is built, so it imports nothing else of the package.
"""

import hashlib
import os
import shlex
import stat
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

import httpx

if sys.platform != "win32":  # pragma: no branch
    import fcntl

LAYOUT_REPOSITORY = "PaddlePaddle/PP-DocLayoutV3_onnx"
LAYOUT_REVISION = "46bbdf188bb0a772c08aed74882ce7e51a8f1ea6"

MODELS_DIR_VARIABLE = "AVIKALA_MODELS_DIR"

# The folder of the cache up to 0.7.0a1, under the project's name then.
OLD_CACHE_NAME = "slm-ocr"

FETCH_COMMAND = "avikala models fetch"

_TIMEOUT = httpx.Timeout(60)

_CHUNK = 1024 * 1024

# A server that answers with one of these is asked again, this many times in all,
# after the pause it names, or a doubling one, and never a longer one than this.
_BUSY = frozenset({429, 500, 502, 503, 504})
_TRIES = 4
_LONGEST_PAUSE = 60

# Made with these, less what the user's umask takes away: nobody else can write.
_FILE_MODE = 0o644
_DIRECTORY_MODE = 0o755

_NAME_ANOTHER = "name a folder of your own with --models-dir"


@dataclass(frozen=True)
class ModelFile:
    """A file of a model, and the SHA-256 it must have."""

    name: str
    sha256: str

    size: int | None = None
    """In bytes, where it is known."""


LAYOUT_FILES = (
    ModelFile(
        "inference.onnx",
        "45bf71750b00739a41fc209f132eb104a4d6b5bb29483c9078164d8b87cf28ba",
        130_502_049,
    ),
    ModelFile(
        "inference.yml",
        "506fcfac13b3b546ae40d7886b44126420f392adb694e3f8bb6a6286a1f90fdc",
        1_482,
    ),
)


class ModelError(Exception):
    """Weights that cannot be fetched or used."""


class MissingWeightsError(ModelError):
    """The weights are not in the models directory, or are not the right ones."""


class DownloadError(ModelError):
    """A file could not be downloaded."""


class ChecksumError(ModelError):
    """A downloaded file does not have the size or SHA-256 it should."""


class UnsafeDirectoryError(ModelError):
    """A folder that another user can write to, so nothing is written in it."""


def cache_folder(name: str) -> Path:
    """``~/.cache/avikala/<name>``, or the folder of that name in the cache of
    the project's old name while only that one is there, so that nothing that was
    downloaded is downloaded again. Nothing is moved or copied, and the choice is
    made for each folder by itself. To be removed at 1.0."""
    cache = Path.home() / ".cache"
    new = cache / "avikala" / name
    old = cache / OLD_CACHE_NAME / name
    return old if old.is_dir() and not new.exists() else new


def models_dir(configured: Path | None = None) -> Path:
    """``configured``, or else ``AVIKALA_MODELS_DIR``, or else the cache in the
    home directory."""
    if configured is not None:
        return configured
    named = os.environ.get(MODELS_DIR_VARIABLE)
    if named:
        return Path(named)
    return cache_folder("models")


def layout_url(name: str) -> str:
    """Where the file ``name`` of the layout model is downloaded from."""
    return (
        f"https://huggingface.co/{LAYOUT_REPOSITORY}/resolve/{LAYOUT_REVISION}/{name}"
    )


def layout_model_dir(configured: Path | None = None) -> Path:
    """Where the layout model's files are, one directory for each revision."""
    name = LAYOUT_REPOSITORY.split("/")[1]
    return models_dir(configured) / name / LAYOUT_REVISION


def fetch_layout_model(
    configured: Path | None = None,
    *,
    files: Sequence[ModelFile] = LAYOUT_FILES,
    transport: httpx.BaseTransport | None = None,
) -> Path:
    """Download the layout model's ``files`` that are missing or wrong, and
    return their directory.

    ``transport`` takes the place of the network in tests.
    """
    directory = layout_model_dir(configured)
    with httpx.Client(
        transport=transport, timeout=_TIMEOUT, follow_redirects=True
    ) as client:
        for file in files:
            path = directory / file.name
            if not (path.is_file() and _sha256(path) == file.sha256):
                make_directory(directory, root=models_dir(configured))
                download(
                    client,
                    layout_url(file.name),
                    path,
                    sha256=file.sha256,
                    size=file.size,
                )
    return directory


def check_layout_model(
    configured: Path | None = None, *, files: Sequence[ModelFile] = LAYOUT_FILES
) -> Path:
    """The directory of the layout model, once each of its ``files`` is there
    with its SHA-256. Raises ``MissingWeightsError``."""
    directory = layout_model_dir(configured)
    for file in files:
        path = directory / file.name
        if not path.is_file():
            problem = f"{path} is missing"
        elif _sha256(path) != file.sha256:
            problem = f"{path} does not have the SHA-256 it should"
        else:
            continue
        raise MissingWeightsError(
            f"the layout model's weights are not ready: {problem}. "
            f"Run `{FETCH_COMMAND}` to download them."
        )
    return directory


@dataclass(frozen=True)
class UnsafeFolder:
    """A folder that another user owns or can write to."""

    folder: Path
    closable: bool
    """Whether it is this user's to take that access from, so that it may be
    said how: never a shared folder, or another user's."""

    instead: str
    """What to do where it is not."""


def unsafe_folders(
    directory: Path, *, root: Path, instead: str = _NAME_ANOTHER
) -> list[UnsafeFolder]:
    """The folders from ``root`` down to ``directory``, of those that are there,
    in which nothing is written: what is put in one could be replaced, or lead
    elsewhere. Where one of them is not this user's to close, only such ones are
    given, as closing the others would not do.

    Windows has no such permission bits, and nothing is found there.
    """
    if sys.platform == "win32":  # pragma: no cover - no local run on Windows
        return []
    below = directory.relative_to(root).parts
    found: list[UnsafeFolder] = []
    for depth in range(len(below) + 1):
        folder = root.joinpath(*below[:depth])
        try:
            status = folder.stat()
        except FileNotFoundError:
            break
        writable = status.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
        if status.st_uid in (os.geteuid(), 0) and not writable:
            continue
        # Shared on purpose, as `/tmp` and `/Users/Shared` are.
        shared = status.st_mode & (stat.S_ISVTX | stat.S_ISGID | stat.S_IWOTH)
        # A folder below the one named is one this package made; the one named
        # may be anybody's choice, unless it is in this package's own place.
        ours = depth > 0 or any(
            folder.is_relative_to(Path.home() / ".cache" / name)
            for name in ("avikala", OLD_CACHE_NAME)
        )
        closable = ours and not shared and status.st_uid == os.geteuid()
        found.append(UnsafeFolder(folder, closable, instead))
    return [each for each in found if not each.closable] or found


def refusal(found: Sequence[UnsafeFolder]) -> UnsafeDirectoryError:
    """One message for all of ``found``."""
    said: list[str] = []
    left = [each for each in found if not each.closable]
    for instead in dict.fromkeys(each.instead for each in left):
        folders = ", ".join(str(e.folder) for e in left if e.instead == instead)
        said.append(
            f"nothing is written into {folders}: a shared folder, or one of another "
            f"user. Its permissions are best left as they are; {instead}."
        )
    if own := [str(each.folder) for each in found if each.closable]:
        said.append(
            f"nothing is written into {', '.join(own)}: other users can write "
            f"there. Take that away with `chmod go-w {shlex.join(own)}`, then run "
            "the command again."
        )
    return UnsafeDirectoryError(" ".join(said))


def check_directory(directory: Path, *, root: Path) -> None:
    """Raise ``UnsafeDirectoryError`` if a folder from ``root`` down to
    ``directory`` is in ``unsafe_folders``."""
    if found := unsafe_folders(directory, root=root):
        raise refusal(found)


def make_directory(directory: Path, *, root: Path) -> None:
    """``directory``, made if it is not there, and checked from ``root`` down
    (``check_directory``)."""
    check_directory(directory, root=root)
    missing = [each for each in (directory, *directory.parents) if not each.exists()]
    for each in reversed(missing):
        each.mkdir(mode=_DIRECTORY_MODE, exist_ok=True)
    check_directory(directory, root=root)


def download(
    client: httpx.Client,
    url: str,
    path: Path,
    *,
    sha256: str,
    size: int | None = None,
    progress: Callable[[int], None] | None = None,
) -> None:
    """``url`` at ``path``, if what it holds has the ``sha256``, and the ``size``
    where one is given.

    It is written to ``<name>.partial`` beside ``path``, which is resumed if it
    is there, and renamed once it has been checked. ``progress`` is told how many
    bytes of the file there are, as they arrive. Raises ``DownloadError`` if it
    cannot be downloaded, and keeps what arrived, ``ChecksumError`` if it is not
    the file that was asked for, and removes it, and ``UnsafeDirectoryError``.
    """
    check_directory(path.parent, root=path.parent)
    # What an earlier version of this download left, under names of their own.
    for left in path.parent.glob(f"{path.name}.*.partial"):
        left.unlink(missing_ok=True)
    partial = path.with_name(f"{path.name}.partial")
    with _open_partial(partial) as stream:
        _lock(stream, path.name)
        try:
            found = _fetched(
                client,
                url,
                stream,
                sha256=sha256,
                size=size,
                progress=progress,
            )
        except httpx.HTTPError as error:
            kept = stream.tell()
            if not kept:
                _release(stream)
                partial.unlink()
            again = "; run the command again to go on where it stopped" if kept else ""
            raise DownloadError(f"cannot download {url}: {error}{again}") from error
        if size is not None and stream.tell() != size:
            _release(stream)
            partial.unlink()
            raise ChecksumError(
                f"{path.name} from {url} does not have the size it should; "
                "nothing was written"
            )
        if found != sha256:
            _release(stream)
            partial.unlink()
            raise ChecksumError(
                f"{path.name} from {url} does not have the SHA-256 it should "
                f"({found}); nothing was written"
            )
        _release(stream)
        partial.replace(path)


def _release(stream: BinaryIO) -> None:
    """On Windows, which lets no file be renamed or removed while it is open
    here, close ``stream``. Elsewhere it stays open, and its lock held."""
    if sys.platform == "win32":
        stream.close()


def _open_partial(partial: Path) -> BinaryIO:
    """The file at ``partial``, to read and append to: what a stopped download
    left there, if it is a plain file of this user's own with no other name that
    nobody else can write to, and otherwise a new one. Never through a link."""
    flags = os.O_RDWR | os.O_APPEND
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    # Windows has no `O_NOFOLLOW` to refuse a link with.
    if partial.is_symlink():
        partial.unlink()
    try:
        descriptor = os.open(partial, flags)
    except FileNotFoundError:
        pass
    except OSError:  # A link, which `O_NOFOLLOW` does not open.
        partial.unlink()
    else:
        if _own_plain_file(os.fstat(descriptor)):
            return os.fdopen(descriptor, "a+b")
        os.close(descriptor)
        partial.unlink()
    # Made here and now: it fails if anything has appeared under the name.
    return os.fdopen(
        os.open(partial, flags | os.O_CREAT | os.O_EXCL, _FILE_MODE), "a+b"
    )


def _own_plain_file(status: os.stat_result) -> bool:
    if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1:
        return False
    if sys.platform == "win32":  # pragma: no cover - no owner or mode to read
        return True
    others = status.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
    return status.st_uid == os.geteuid() and not others


def _fetched(
    client: httpx.Client,
    url: str,
    stream: BinaryIO,
    *,
    sha256: str,
    size: int | None,
    progress: Callable[[int], None] | None,
) -> str:
    """``_receive``, asked again while the server is busy."""
    tries = 1
    while True:
        try:
            return _receive(
                client, url, stream, sha256=sha256, size=size, progress=progress
            )
        except httpx.HTTPStatusError as error:
            if error.response.status_code not in _BUSY or tries == _TRIES:
                raise
            time.sleep(_pause(error.response, tries))
            tries += 1


def _pause(response: httpx.Response, tries: int) -> int:
    named = response.headers.get("Retry-After", "")
    return min(int(named) if named.isdigit() else 2 ** (tries - 1), _LONGEST_PAUSE)


def _lock(stream: BinaryIO, name: str) -> None:
    """Keep two processes from writing one file. Windows has no ``flock``."""
    if sys.platform != "win32":  # pragma: no branch
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DownloadError(
                f"another process is downloading {name}; wait for it to end"
            ) from None


def _receive(
    client: httpx.Client,
    url: str,
    stream: BinaryIO,
    *,
    sha256: str,
    size: int | None,
    progress: Callable[[int], None] | None,
) -> str:
    """Write what is missing of ``url`` to ``stream``, and return the SHA-256 of
    all that is in it.

    Nothing that is there is removed until the server has sent something in its
    place.
    """
    stream.seek(0)
    digest = hashlib.sha256()
    have = 0
    while chunk := stream.read(_CHUNK):
        digest.update(chunk)
        have += len(chunk)
    if have == size and digest.hexdigest() == sha256:
        return sha256  # It was all there.
    if have and (size is None or have < size):
        headers = {"Range": f"bytes={have}-", "Accept-Encoding": "identity"}
        with client.stream("GET", url, headers=headers) as got:
            if got.status_code == 206:
                if got.headers.get("Content-Range", "").startswith(f"bytes {have}-"):
                    return _append(got, stream, digest, have, size, progress)
            elif got.status_code != 416:  # 416: nothing begins there.
                got.raise_for_status()
                return _replace(got, stream, size, progress)
    with client.stream("GET", url) as got:
        got.raise_for_status()
        return _replace(got, stream, size, progress)


def _replace(
    got: httpx.Response,
    stream: BinaryIO,
    size: int | None,
    progress: Callable[[int], None] | None,
) -> str:
    """The whole file that ``got`` sends, in place of what ``stream`` holds."""
    stream.seek(0)
    stream.truncate()
    return _append(got, stream, hashlib.sha256(), 0, size, progress)


class _Digest(Protocol):
    def update(self, data: bytes, /) -> None: ...

    def hexdigest(self) -> str: ...


def _append(
    got: httpx.Response,
    stream: BinaryIO,
    digest: _Digest,
    have: int,
    size: int | None,
    progress: Callable[[int], None] | None,
) -> str:
    stream.seek(0, os.SEEK_END)
    try:
        for chunk in got.iter_bytes():
            have += len(chunk)
            digest.update(chunk)
            stream.write(chunk)
            if progress is not None:
                progress(have)
            # No more than the file can hold is written to the disk.
            if size is not None and have > size:
                break
    finally:
        stream.flush()
    return digest.hexdigest()


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
