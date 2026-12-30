"""What a load is given to read, looked at before anything is read (C401,
C413, C417)."""

import errno
import hashlib
import os
import re
import stat
from collections.abc import Iterable
from dataclasses import dataclass, field
from io import BufferedReader, BytesIO
from typing import cast

from langchain_core.document_loaders import Blob

from langchain_avikala._errors import NotRead

MAX_DOCUMENT_BYTES = 100 * 1024 * 1024
"""The most bytes of a document that is read on this computer, as in the app. A
server takes less."""

# Each at the start of the file, and nowhere else: PDF, PNG and JPEG.
_SIGNATURES = (b"%PDF-", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")

# An address, also as it comes out of a message: after space, a quote or a
# bracket. `pathlib` leaves one slash of the two, or on Windows a backslash, so
# the schemes whose addresses can hold a secret are known by one. Two letters at
# least, so that a drive is no scheme.
_ADDRESS = re.compile(
    r"""[\s\ufeff"'<]*(?:
        [A-Za-z][A-Za-z0-9+.-]+://
      | (?:https?|ftps?|sftp|wss?|file|s3|gs|az|abfss?):[/\\]
    )""",
    re.IGNORECASE | re.VERBOSE,
)

Given = str | os.PathLike[str] | Blob
"""A document as it is given: a path, or a ``Blob``."""


@dataclass(frozen=True)
class Source:
    """One document to read."""

    name: str
    """The piece's ``source``: the path as it was given, or the blob's."""

    path: str | None = None
    data: bytes | None = field(default=None, repr=False)
    """The bytes of a blob that holds them; left out of the representation."""


def as_sources(sources: object) -> tuple[Source, ...]:
    """``sources``, one or several, checked for what can be told without opening
    anything. Raises ``TypeError`` or ``ValueError``."""
    if isinstance(sources, str | os.PathLike | Blob):
        return (_source(cast("object", sources)),)
    if isinstance(sources, bytes) or not isinstance(sources, Iterable):
        raise _not_a_source(sources)
    found = tuple(_source(each) for each in cast("Iterable[object]", sources))
    names: set[str] = set()
    for source in found:
        if source.name in names:
            raise ValueError(
                f"{source.name!r} is given twice, and its pieces would have the "
                "same IDs"
            )
        names.add(source.name)
    return found


def _not_a_source(given: object) -> TypeError:
    return TypeError(
        f"a source is a path or a Blob, not {type(given).__name__}; bytes that are "
        "in no file go into a Blob that names its source"
    )


def _source(given: object) -> Source:
    if isinstance(given, Blob):
        return _from_blob(given)
    if isinstance(given, str | os.PathLike):
        # A path of bytes is no source.
        path = cast("object", os.fspath(cast("str | os.PathLike[str]", given)))
        if isinstance(path, str):
            return Source(path, path=_local(path))
    raise _not_a_source(cast("object", given))


def _local(path: str) -> str:
    if _ADDRESS.match(path):
        raise ValueError(
            f"{_without_secrets(path)} is an address, and the loader downloads "
            "nothing: give a path, or a Blob with the bytes"
        )
    return path


def _without_secrets(address: str) -> str:
    """``address`` without a user name, password, query or fragment, so that an
    error can be logged."""
    # A password may itself hold a "?" or a "/", so with an "@" anywhere only
    # the scheme is said.
    if "@" in address:
        return f"{address.partition(':')[0]}://..."
    return re.split(r"[?#]", address, maxsplit=1)[0]


def _from_blob(blob: Blob) -> Source:
    name = cast("object", blob.source)
    if not isinstance(name, str) or not name:
        raise ValueError(
            'a Blob that is not of a file has to name its source, in metadata["source"]'
        )
    if blob.data is not None:
        return Source(name, data=blob.as_bytes())
    return Source(name, path=_local(str(blob.path)))


def _open(source: Source) -> BytesIO | BufferedReader:
    """The bytes of ``source``, to be read. Raises ``OSError`` or ``ValueError``."""
    if source.path is None:
        assert source.data is not None  # noqa: S101 - a source has one or the other
        return BytesIO(source.data)
    # Not waited for: to open a pipe would wait for someone who writes to it.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    descriptor = os.open(source.path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(errno.EINVAL, "it is not a regular file")
        return os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise


def _refused(start: bytes, size: int, limit: int) -> NotRead | None:
    if size > limit:
        return NotRead(
            "document_too_large",
            f"the document is more than {limit // (1024 * 1024)} MiB",
        )
    if not start.startswith(_SIGNATURES):
        return NotRead(
            "unsupported_document_type", "the document is not a PDF, PNG or JPEG"
        )
    return None


def _cannot_open(error: OSError | ValueError) -> NotRead:
    # Without the path, which the source names already.
    why = error.strerror if isinstance(error, OSError) else None
    return NotRead(
        "cannot_open", f"the file cannot be opened: {why or type(error).__name__}"
    )


def looked_at(source: Source, limit: int) -> NotRead | None:
    """Why ``source`` cannot be read by what takes ``limit`` bytes at most, as
    far as its size and its first bytes tell, or ``None``."""
    try:
        with _open(source) as opened:
            start = opened.read(8)
            size = opened.seek(0, os.SEEK_END)
    except (OSError, ValueError) as error:
        return _cannot_open(error)
    return _refused(start, size, limit)


def read(source: Source, limit: int) -> bytes | NotRead:
    """The document's bytes, checked once more, as the file may have changed."""
    try:
        with _open(source) as opened:
            data = opened.read(limit + 1)
    except (OSError, ValueError) as error:
        return _cannot_open(error)
    return _refused(data[:8], len(data), limit) or data


def digest(source: Source) -> str | None:
    """The SHA-256 of the document's bytes, or ``None`` if it cannot be
    opened."""
    try:
        with _open(source) as opened:
            return hashlib.file_digest(opened, "sha256").hexdigest()
    except (OSError, ValueError):
        return None
