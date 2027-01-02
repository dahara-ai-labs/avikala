"""What the app keeps on this computer, in a folder of the user's own that they
alone can read (C315): ``AVIKALA_APP_DIR``, or ``~/.local/share/avikala/app``.

    <folder>/<hash of the document>/<file>
    <folder>/<hash of the document>/<hash of the result>/<file>

The first holds a document that the app took in: the document itself, what the
app says of it, and what was read of it while it is not finished. The second holds
a result and its report, and the corrections of that result. A document that is
read again has another result, so what was kept beside the old one stays beside
it. Hashes are the only names that come from anywhere: no name of a file or
string of a document is ever part of a path.

A file is written whole beside the old one, flushed to the disk, and then put in
its place, so that at every moment there is either the old file or the new one,
and what was answered as saved is still there if the app or the computer stops.
"""

import contextlib
import errno
import hashlib
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Generator, Mapping
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows, where the app is not tested
    fcntl = None

FOLDER_VARIABLE = "AVIKALA_APP_DIR"

_HASH = re.compile(r"sha256:([0-9a-f]{64})")
_HASHED = re.compile(r"[0-9a-f]{64}")

# Where a document that is being taken in is written, and what a folder that is
# being removed is renamed to; neither is the name of a document.
_INCOMING = ".incoming"
_DELETED = ".deleted-"

# The document that was taken in, and what says of its folder that the document
# is there to be listed.
DOCUMENT = "document"
ABOUT = "about.json"

# What is locked while the app reads a document, or means to.
_READING = "reading.lock"

# What the person said of a document's language, which is nothing kept of it
# where the document itself is not.
LANGUAGE = "language.json"

# What a filesystem that cannot flush a folder says.
_CANNOT_FLUSH = (errno.EINVAL, errno.ENOTSUP, errno.EBADF)


def folder_of(environment: Mapping[str, str]) -> Path:
    """The folder the app keeps in: the variable's, unless it is empty or not
    set, or else the user's."""
    named = environment.get(FOLDER_VARIABLE)
    if named:
        return Path(named).expanduser().resolve()
    return Path.home() / ".local" / "share" / "avikala" / "app"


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


class Claim:
    """A hold on a document, which no other app has at the same time."""

    def __init__(self, opened: int) -> None:
        self._opened = opened

    def release(self) -> None:
        if self._opened >= 0:
            os.close(self._opened)  # Which lets the lock go.
            self._opened = -1


class Journal:
    """A file that is added to a line at a time. A line that was added is there
    if the app is killed; ``to_disk`` makes it there if the computer stops."""

    def __init__(self, opened: int, folder: Path) -> None:
        self._opened = opened
        self._folder = folder

    def add(self, line: bytes) -> None:
        """``line``, which holds no newline; ``NotKeptError``."""
        left = memoryview(line + b"\n")
        try:
            while left:
                left = left[os.write(self._opened, left) :]
        except OSError as error:
            raise NotKeptError(_why(error, self._folder)) from None

    def to_disk(self) -> None:
        try:
            _flush(self._opened)
        except OSError as error:
            raise NotKeptError(_why(error, self._folder)) from None

    def close(self) -> None:
        if self._opened >= 0:
            os.close(self._opened)
            self._opened = -1


class Incoming:
    """A document that is being taken in: written to a file of its own as its
    bytes come, and hashed. ``keep_as`` puts it where it belongs; a document
    that is not kept leaves nothing."""

    def __init__(self, keep: "Keep", opened: int, path: Path) -> None:
        self._keep = keep
        self._opened = opened
        self._hash = hashlib.sha256()
        self.path = path
        """Where it is until it is kept."""
        self.size = 0

    @property
    def sha256(self) -> str:
        """``sha256:`` and the hash of what has come."""
        return f"sha256:{self._hash.hexdigest()}"

    def write(self, chunk: bytes) -> None:
        """``NotKeptError`` if it cannot be written."""
        left = memoryview(chunk)
        try:
            while left:
                left = left[os.write(self._opened, left) :]
        except OSError as error:
            raise NotKeptError(_why(error, self._keep.folder)) from None
        self._hash.update(chunk)
        self.size += len(chunk)

    def keep_as(self, name: str) -> None:
        """Put it in the folder of the document it is, under ``name``."""
        target = self._keep.file(self.sha256, name)
        try:
            _flush(self._opened)
            self._keep.make_folder(target.parent)
            self.path.replace(target)
            _flush_folder(target.parent)
        except OSError as error:
            raise NotKeptError(_why(error, self._keep.folder)) from None
        self.path = target

    def close(self) -> None:
        if self.path.parent.name == _INCOMING:
            with contextlib.suppress(OSError):
                self.path.unlink()
        os.close(self._opened)


class Keep:
    """The files kept under ``folder``, which is made when first written to. A
    folder that is there already keeps its own permissions; every folder and file
    made in it is its user's alone."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def path(self, document: str, result: str, name: str) -> Path:
        """Where the file ``name`` of this result of this document is."""
        return self.file(document, _named(result)) / name

    def file(self, document: str, name: str) -> Path:
        """Where the file ``name`` of this document is."""
        return self.folder / _named(document) / name

    def results(self, document: str, name: str) -> list[str]:
        """The readings of the document for which a file ``name`` is kept, the
        one written longest ago first; ``NotKeptError``."""
        folder = self.folder / _named(document)
        try:
            found = [
                (path.stat().st_mtime_ns, path.parent.name)
                for path in folder.glob(f"*/{name}")
                if _HASHED.fullmatch(path.parent.name)
            ]
        except OSError as error:
            raise NotKeptError(_why(error, self.folder)) from None
        return [f"sha256:{result}" for _, result in sorted(found)]

    def remove_result_file(self, document: str, result: str, name: str) -> None:
        with contextlib.suppress(OSError):
            self.path(document, result, name).unlink()

    def holds(self, document: str, name: str) -> bool:
        """Whether a file ``name`` is kept for any reading of the document."""
        folder = self.folder / _named(document)
        try:
            return next(folder.glob(f"*/{name}"), None) is not None
        except OSError:
            return True  # So that whoever asks reads it, and says why it cannot.

    def stands(self, document: str) -> int | None:
        """Which folder holds what is kept of the document, or ``None``: one that
        was removed, and one made again after it, are not the one that stood."""
        folder = self.folder / _named(document)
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
            self.make_folder(self.folder)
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
        return self._read(self.path(document, result, name), limit)

    def read_file(self, document: str, name: str, limit: int) -> bytes | None:
        """As ``read``, of a file of the document."""
        return self._read(self.file(document, name), limit)

    def _read(self, path: Path, limit: int) -> bytes | None:
        try:
            with path.open("rb") as file:
                return file.read(limit + 1)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise NotKeptError(
                f"What is kept in {self.folder} cannot be read: {error.strerror}."
            ) from None

    def read_own(self, name: str, limit: int) -> bytes | None:
        """As ``read``, of a file of the app's folder that is of no document."""
        return self._read(self.folder / name, limit)

    def write_own(self, name: str, content: bytes) -> str | None:
        """As ``write``, of such a file."""
        return self._replace(self.folder / name, content)

    def make_folder(self, folder: Path) -> None:
        """Make ``folder``, under the one the app keeps in, and each above it, for
        their user alone."""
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
            self.make_folder(lock.parent)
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
        return self._replace(self.path(document, result, name), content)

    def write_file(self, document: str, name: str, content: bytes) -> str | None:
        """As ``write``, of a file of the document."""
        return self._replace(self.file(document, name), content)

    def _replace(self, path: Path, content: bytes) -> str | None:
        try:
            self.make_folder(path.parent)
            made, named = tempfile.mkstemp(  # Its user's alone.
                dir=path.parent, prefix=f".{path.name}.", suffix=".new"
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

    @contextlib.contextmanager
    def incoming(self) -> Generator[Incoming]:
        """A place for a document that is coming in; ``NotKeptError``."""
        folder = self.folder / _INCOMING
        try:
            self.make_folder(folder)
            opened, named = tempfile.mkstemp(dir=folder)  # Its user's alone.
        except OSError as error:
            raise NotKeptError(_why(error, self.folder)) from None
        incoming = Incoming(self, opened, Path(named))
        try:
            if fcntl is not None:  # So that `tidy` leaves it, while this runs.
                fcntl.flock(opened, fcntl.LOCK_EX)
            yield incoming
        finally:
            incoming.close()

    def journal(self, document: str, name: str) -> Journal:
        """A new journal of the document, in place of one of the same name."""
        path = self.file(document, name)
        try:
            self.make_folder(path.parent)
            path.unlink(missing_ok=True)
            opened = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            _flush_folder(path.parent)
        except OSError as error:
            raise NotKeptError(_why(error, self.folder)) from None
        return Journal(opened, self.folder)

    def lines(self, document: str, name: str) -> list[bytes]:
        """The whole lines of a journal; none if there is no such journal."""
        try:
            content = self.file(document, name).read_bytes()
        except FileNotFoundError:
            return []
        except OSError as error:
            raise NotKeptError(
                f"What is kept in {self.folder} cannot be read: {error.strerror}."
            ) from None
        # What follows the last newline was being written when the app stopped.
        return content.split(b"\n")[:-1]

    def remove_file(self, document: str, name: str) -> None:
        with contextlib.suppress(OSError):
            self.file(document, name).unlink()

    def claim(self, document: str) -> Claim | None:
        """Hold the document, or ``None`` if somebody does."""
        path = self.file(document, _READING)
        try:
            self.make_folder(path.parent)
            opened = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
        except OSError as error:
            raise NotKeptError(_why(error, self.folder)) from None
        if fcntl is not None:
            try:
                fcntl.flock(opened, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(opened)
                return None
        return Claim(opened)

    def hashes(self) -> list[str]:
        """The documents that anything is kept of."""
        try:
            entries = list(self.folder.iterdir())
        except FileNotFoundError:
            return []
        except OSError as error:
            raise NotKeptError(
                f"What is kept in {self.folder} cannot be read: {error.strerror}."
            ) from None
        return [
            f"sha256:{entry.name}"
            for entry in entries
            if _HASHED.fullmatch(entry.name)
            and entry.is_dir()
            and not entry.is_symlink()
        ]

    def stamp(self, document: str, name: str) -> tuple[int, int, int] | None:
        """What tells one writing of a file of the document from the next;
        ``None`` if it is not there."""
        try:
            found = self.file(document, name).stat()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise NotKeptError(
                f"What is kept in {self.folder} cannot be read: {error.strerror}."
            ) from None
        return found.st_ino, found.st_mtime_ns, found.st_size

    def withdraw(self, document: str) -> None:
        """Remove a document that was not taken in to the end, and its folder
        where nothing else is kept in it. The caller holds the document."""
        folder = self.folder / _named(document)
        with contextlib.suppress(OSError, NotKeptError):
            (folder / DOCUMENT).unlink(missing_ok=True)
            # What a write that did not end leaves is nothing kept.
            if all(
                entry.name in (_READING, LANGUAGE)
                or entry.name.startswith((f".{ABOUT}.", f".{LANGUAGE}."))
                for entry in folder.iterdir()
            ):
                self.remove(document)

    def documents(self) -> list[str]:
        """The documents that the app took in."""
        return [one for one in self.hashes() if self.file(one, ABOUT).is_file()]

    def remove(self, document: str) -> None:
        """Remove everything kept of the document; ``NotKeptError``.

        Its folder is renamed first, so that at every moment the document is
        there whole or not there."""
        folder = self.folder / _named(document)
        try:
            if not folder.is_dir():
                return
            # No save is writing while the folder goes, and one that comes after
            # finds it gone.
            with self.changing():
                removed = Path(tempfile.mkdtemp(dir=self.folder, prefix=_DELETED))
                folder.rename(removed)
                _flush_folder(self.folder)
            shutil.rmtree(removed)
        except OSError as error:
            raise NotKeptError(_why(error, self.folder)) from None

    def tidy(self) -> None:
        """Remove what an app that was killed left of a document it was taking in
        or removing."""
        with contextlib.suppress(NotKeptError):
            for document in self.hashes():
                self._tidy_document(document)
        with contextlib.suppress(OSError):
            for left in self.folder.glob(f"{_DELETED}*"):
                shutil.rmtree(left, ignore_errors=True)
        with contextlib.suppress(OSError):
            for left in (self.folder / _INCOMING).iterdir():
                self._tidy_incoming(left)

    def _tidy_document(self, document: str) -> None:
        """A document that is there with nothing said of it cannot be listed."""
        taken_in = self.file(document, DOCUMENT)
        if not taken_in.is_file() or self.file(document, ABOUT).is_file():
            return
        claim = self.claim(document)
        if claim is not None:  # No app is taking it in at this moment.
            try:
                if not self.file(document, ABOUT).is_file():
                    self.withdraw(document)
            finally:
                claim.release()

    def _tidy_incoming(self, path: Path) -> None:
        with contextlib.suppress(OSError):
            opened = os.open(path, os.O_RDONLY)
            try:
                if fcntl is not None:
                    # Held by the app that is writing it, if one is.
                    fcntl.flock(opened, fcntl.LOCK_EX | fcntl.LOCK_NB)
                path.unlink()
            finally:
                os.close(opened)


def _named(hashed: str) -> str:
    """The name of the folder of a document or a result, from its hash."""
    found = _HASH.fullmatch(hashed)
    if found is None:
        raise ValueError("a document and a result are named by their hashes")
    return found[1]
