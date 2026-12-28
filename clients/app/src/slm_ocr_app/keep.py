"""What the app keeps on this computer, in a folder of the user's own that they
alone can read (C315): ``SLM_OCR_APP_DIR``, or ``~/.local/share/slm-ocr/app``.

    <folder>/<hash of the document>/<hash of the result>/<file>

A document that is read again has another result, so what was kept beside the
old one stays beside it. Hashes are the only names that come from anywhere: no
name of a file or string of a document is ever part of a path.

Only what corrections need is here. Task 14.5 takes this module over, and keeps
the document, its result and its report in the same folders.

A file is written whole beside the old one, flushed to the disk, and then put in
its place, so that at every moment there is either the old file or the new one,
and what was answered as saved is still there if the app or the computer stops.
"""

import contextlib
import errno
import os
import re
import sys
import tempfile
from collections.abc import Generator, Mapping
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows, where the app is not tested
    fcntl = None

FOLDER_VARIABLE = "SLM_OCR_APP_DIR"

_HASH = re.compile(r"sha256:([0-9a-f]{64})")

# What a filesystem that cannot flush a folder says.
_CANNOT_FLUSH = (errno.EINVAL, errno.ENOTSUP, errno.EBADF)


def folder_of(environment: Mapping[str, str]) -> Path:
    """The folder the app keeps in: the variable's, unless it is empty or not
    set, or else the user's."""
    named = environment.get(FOLDER_VARIABLE)
    if named:
        return Path(named).expanduser().resolve()
    return Path.home() / ".local" / "share" / "slm-ocr" / "app"


class NotKeptError(Exception):
    """A file that could not be written, or read. ``str`` says why, in words the
    screen can show."""


def _why(error: OSError, folder: Path) -> str:
    match error.errno:
        case errno.ENOSPC | errno.EDQUOT:
            return f"there is no room left on the disk that holds {folder}."
        case errno.EACCES | errno.EPERM | errno.EROFS:
            return f"{folder} cannot be written."
        case errno.ENOTDIR | errno.EEXIST:
            return f"{folder} is not a folder that can be written."
        case _:
            return f"{folder} cannot be written: {error.strerror}."


def _flush(file: int) -> None:
    """To the disk itself: on macOS ``fsync`` stops at the drive's own cache."""
    # The platform is asked, so that a type checker knows where the name is.
    if sys.platform == "darwin" and fcntl is not None:
        with contextlib.suppress(OSError):
            fcntl.fcntl(file, fcntl.F_FULLFSYNC)
            return
    os.fsync(file)


def _flush_folder(folder: Path) -> None:
    """So that a name put in ``folder`` is there after the computer stops."""
    opened = os.open(folder, os.O_RDONLY)
    try:
        _flush(opened)
    except OSError as error:
        if error.errno not in _CANNOT_FLUSH:
            raise
    finally:
        os.close(opened)


def _private(folder: Path) -> None:
    """``folder``, made if it is not there, for its user alone."""
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        if not folder.is_dir():
            raise
        return
    folder.chmod(0o700)  # Whatever the umask took away or left.
    _flush_folder(folder.parent)


class Keep:
    """The files kept under ``folder``, which is made when first written to. A
    folder that is there already keeps its own permissions; every folder and file
    made in it is its user's alone."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def path(self, document: str, result: str, name: str) -> Path:
        """Where the file ``name`` of this result of this document is."""
        parts: list[str] = []
        for hashed in (document, result):
            found = _HASH.fullmatch(hashed)
            if found is None:
                raise ValueError("a document and a result are named by their hashes")
            parts.append(found[1])
        return self.folder.joinpath(*parts, name)

    def stands(self, document: str) -> int | None:
        """Which folder holds what is kept of the document, or ``None``: one that
        was removed, and one made again after it, are not the one that stood."""
        folder = self.path(document, document, "").parent
        try:
            return folder.stat().st_ino
        except OSError:
            return None

    @contextlib.contextmanager
    def changing(self) -> Generator[None]:
        """Keep a save and the removal of a document apart, another app's process
        too: both hold this, so that a folder does not go while it is written to,
        and is not made again by a save that was under way; ``NotKeptError``.

        What is locked is the folder the app keeps in, which makes no file. Where
        a folder cannot be locked, as on Windows, nothing is."""
        if fcntl is None:
            yield
            return
        try:
            self._made(self.folder)
            lock = os.open(self.folder, os.O_RDONLY)
        except OSError as error:
            raise NotKeptError(_why(error, self.folder)) from None
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield
        finally:
            os.close(lock)

    def read(self, document: str, result: str, name: str, limit: int) -> bytes | None:
        """The file's content, ``None`` if there is none, or ``NotKeptError``. At
        most one byte more than ``limit`` is read."""
        try:
            with self.path(document, result, name).open("rb") as file:
                return file.read(limit + 1)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise NotKeptError(
                f"What is kept in {self.folder} cannot be read: {error.strerror}."
            ) from None

    def _made(self, folder: Path) -> None:
        """``folder``, under the one the app keeps in, and each above it."""
        self.folder.parent.mkdir(parents=True, exist_ok=True)
        above = self.folder
        _private(above)
        for part in folder.relative_to(self.folder).parts:
            above = above / part
            _private(above)

    @contextlib.contextmanager
    def locked(self, document: str, result: str) -> Generator[None]:
        """Keep every other writer of this result's files waiting, another app's
        process too, for as long as the block runs; ``NotKeptError``."""
        lock = self.path(document, result, ".lock")
        try:
            self._made(lock.parent)
            opened = os.open(lock, os.O_WRONLY | os.O_CREAT, 0o600)
        except OSError as error:
            raise NotKeptError(_why(error, self.folder)) from None
        try:
            if fcntl is not None:
                fcntl.flock(opened, fcntl.LOCK_EX)
            yield
        finally:
            os.close(opened)  # Which lets the lock go.

    def write(
        self, document: str, result: str, name: str, content: bytes
    ) -> str | None:
        """Put ``content`` in place of the file, on the disk before this returns;
        ``NotKeptError``, and then the old file is as it was. Where the new file
        is in place and only its folder cannot be flushed, it returns why in
        words: the change is made, and may not survive a power cut."""
        path = self.path(document, result, name)
        try:
            self._made(path.parent)
            made, named = tempfile.mkstemp(  # Its user's alone.
                dir=path.parent, prefix=f".{name}.", suffix=".new"
            )
            temporary = Path(named)
            try:
                with os.fdopen(made, "wb") as file:
                    file.write(content)
                    file.flush()
                    _flush(file.fileno())
                temporary.replace(path)
            except BaseException:
                with contextlib.suppress(OSError):
                    temporary.unlink()
                raise
        except OSError as error:
            raise NotKeptError(_why(error, self.folder)) from None
        try:
            _flush_folder(path.parent)
        except OSError as error:
            return f"{path.parent} could not be flushed to the disk: {error.strerror}"
        return None
