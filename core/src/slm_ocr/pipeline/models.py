"""Fetching and checking model weights.

Weights are downloaded only by an explicit command, ``slm-ocr models fetch``,
from a URL that names the revision by commit, and are used only if their
SHA-256 is the one written here (C18, S1). A file is written under a temporary
name and renamed once it has been checked, so a partial or altered file is never
found at its place. What a stopped download left under the temporary name is
resumed from where it ends. Loading the weights downloads nothing.

This covers the layout model; the recognisers' weights are the engine's, and are
downloaded by the same function, ``download``.

The worker's Dockerfile copies this file alone to fetch the weights as the image
is built, so it imports nothing else of the package.
"""

import hashlib
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

import httpx

if sys.platform != "win32":  # pragma: no branch
    import fcntl

LAYOUT_REPOSITORY = "PaddlePaddle/PP-DocLayoutV3_onnx"
LAYOUT_REVISION = "46bbdf188bb0a772c08aed74882ce7e51a8f1ea6"

MODELS_DIR_VARIABLE = "SLM_OCR_MODELS_DIR"

FETCH_COMMAND = "slm-ocr models fetch"

_TIMEOUT = httpx.Timeout(60)

_CHUNK = 1024 * 1024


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


def models_dir(configured: Path | None = None) -> Path:
    """``configured``, or else ``SLM_OCR_MODELS_DIR``, or else the cache in the
    home directory."""
    if configured is not None:
        return configured
    named = os.environ.get(MODELS_DIR_VARIABLE)
    if named:
        return Path(named)
    return Path.home() / ".cache" / "slm-ocr" / "models"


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
    directory.mkdir(parents=True, exist_ok=True)
    with httpx.Client(
        transport=transport, timeout=_TIMEOUT, follow_redirects=True
    ) as client:
        for file in files:
            path = directory / file.name
            if not (path.is_file() and _sha256(path) == file.sha256):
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
    cannot be downloaded, and keeps what arrived, and ``ChecksumError`` if it is
    not the file that was asked for, and removes it.
    """
    # What an earlier version of this download left, under names of their own.
    for left in path.parent.glob(f"{path.name}.*.partial"):
        left.unlink(missing_ok=True)
    partial = path.with_name(f"{path.name}.partial")
    # Appends, so that what is there stays until the server's answer is known.
    with partial.open("a+b") as stream:
        _lock(stream, path.name)
        try:
            found = _receive(client, url, stream, size=size, progress=progress)
        except httpx.HTTPError as error:
            if not stream.tell():
                partial.unlink()
            raise DownloadError(f"cannot download {url}: {error}") from error
        if size is not None and stream.tell() != size:
            partial.unlink()
            raise ChecksumError(
                f"{path.name} from {url} does not have the size it should; "
                "nothing was written"
            )
        if found != sha256:
            partial.unlink()
            raise ChecksumError(
                f"{path.name} from {url} does not have the SHA-256 it should "
                f"({found}); nothing was written"
            )
        # Readable by others, as an ordinary file is.
        partial.chmod(0o644)
        partial.replace(path)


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
    size: int | None,
    progress: Callable[[int], None] | None,
) -> str:
    """Write what is missing of ``url`` to ``stream``, and return the SHA-256 of
    all that is in it."""
    stream.seek(0)
    digest = hashlib.sha256()
    have = 0
    while chunk := stream.read(_CHUNK):
        digest.update(chunk)
        have += len(chunk)
    if have and (size is None or have < size):
        headers = {"Range": f"bytes={have}-", "Accept-Encoding": "identity"}
        with client.stream("GET", url, headers=headers) as got:
            wanted = f"bytes {have}-"
            if got.status_code == 206 and got.headers.get(
                "Content-Range", ""
            ).startswith(wanted):
                return _append(got, stream, digest, have, size, progress)
    # Nothing to resume, or a server that does not: the whole file.
    stream.seek(0)
    stream.truncate()
    with client.stream("GET", url) as got:
        got.raise_for_status()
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
