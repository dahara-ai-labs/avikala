"""Documents are opened, and their pages drawn, in a process of their own (C305):
the server never decodes a document. ``python -m slm_ocr_app.pictures`` is that
process; ``Pictures`` is the server's end of it.

A page's picture comes from the pipeline's own renderer, ``Document.render``, so
that it is the image layout detection saw, with rotation, crop boxes and image
orientation applied, and a box of a result lies where it was found (C306). It is
then scaled down to the width the screen needs and sent as JPEG at quality 90
with full colour resolution (docs/app.md says why not PNG).

A process serves one document, named by the SHA-256 of its content, and opens no
other content under that name. The server reads the file's bytes to hash them,
and decodes nothing of them.

Pictures are drawn one at a time, in the order asked for. The browser asks for
few at once and sends first what is on the screen. One that it has given up, as
of a page scrolled past, is dropped when its turn comes, as all are once the app
is stopping. A page whose drawing timed out or ended the process is remembered for
that document and refused at once from then on, until it is asked for again, so
that it cannot hold up the others again and again.
"""

import asyncio
import hashlib
import io
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from slm_ocr.pipeline.documents import (
    Document,
    DocumentConfig,
    DocumentError,
    open_document,
)
from slm_ocr_app.processes import (
    Answer,
    DocumentProcess,
    DocumentProcessError,
    serve,
)
from slm_ocr_app.shapes import DocumentPage
from slm_ocr_app.sources import PictureError, Wanted

COMMAND = (sys.executable, "-m", "slm_ocr_app.pictures")

# The most one request may take: a page is drawn in well under a second, and the
# largest document is opened in a few.
_TIME_LIMIT = 30.0

# FPDF_ERR_PASSWORD of PDFium's fpdfview.h.
_PDFIUM_WANTS_PASSWORD = 4

# Why a page's drawing failed that would likely fail so again, at the cost of the
# process and of the time of whatever waits.
_COSTLY = frozenset({"timed_out", "crashed", "flooded", "no_memory"})

# Of a JPEG of a page: visibly the same as PNG at 200 %, and several times smaller
# and faster on a scan.
_JPEG = {"format": "JPEG", "quality": 90, "subsampling": 0}


@dataclass(frozen=True)
class Opened:
    """A document that can be shown: its pages, and the hash of its content."""

    pages: list[DocumentPage]
    sha256: str


class NotOpenedError(Exception):
    """A document that is not opened: ``code`` is the contract's."""

    def __init__(
        self,
        code: str,
        message: str,
        size: int | None = None,
        *,
        password: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.size = size
        """Of a document that is too large, in bytes."""
        self.password = password
        """Whether a PDF cannot be opened for want of its password."""


class Pictures:
    """The server's end of the process. One for the app; ``close`` it."""

    def __init__(
        self,
        command: Sequence[str] = COMMAND,
        *,
        max_bytes: int,
        max_pages: int,
        time_limit: float = _TIME_LIMIT,
        stopping: Callable[[], bool] = lambda: False,
    ) -> None:
        self._process = DocumentProcess(command, time_limit=time_limit)
        self._limits = {"max_bytes": max_bytes, "max_pages": max_pages}
        self._stopping = stopping
        self._turn = asyncio.Lock()
        self._failed: set[tuple[str, int]] = set()
        """The pages not to be drawn again, by document and number."""

    async def _ask(
        self, path: Path, sha256: str, request: Mapping[str, object]
    ) -> Answer:
        """The one place the process is asked, always about one document: the
        content of ``path`` that has the hash ``sha256``."""
        return await self._process.ask(
            {**request, "path": str(path), "sha256": sha256, **self._limits},
            document=sha256,
        )

    async def open(self, path: Path) -> Opened:
        """What the document at ``path`` is; ``NotOpenedError``."""
        sha256 = await asyncio.to_thread(_digest, path, self._limits["max_bytes"])
        try:
            answer = await self._ask(path, sha256, {"do": "open"})
        except DocumentProcessError:
            raise NotOpenedError(
                "processing_failed",
                "Opening it took too long, or needed more than the app allows. "
                "The app itself is not affected.",
            ) from None
        found = answer.data
        if "refused" in found:
            raise NotOpenedError(
                found["refused"],
                found["message"],
                found.get("size"),
                password=found.get("password", False),
            )
        return Opened(
            [DocumentPage.model_validate(page) for page in found["pages"]],
            found["sha256"],
        )

    async def draw(
        self,
        path: Path,
        sha256: str,
        number: int,
        width: int | None,
        wanted: Wanted | None = None,
        *,
        again: bool = False,
    ) -> bytes:
        """The JPEG of page ``number`` of the document at ``path``, whose content
        has the hash ``sha256``, at most ``width`` pixels wide; ``PictureError``.
        A page that failed the process before is asked for only if ``again``."""
        request = {"do": "picture", "number": number, "width": width}
        page = (sha256, number)
        if again:
            self._failed.discard(page)
        if page in self._failed:
            raise PictureError("failed")
        async with self._turn:
            if self._stopping() or (wanted is not None and not await wanted()):
                raise PictureError("dropped")
            # It may have failed while this one waited.
            if page in self._failed:
                raise PictureError("failed")
            try:
                answer = await self._ask(path, sha256, request)
            except DocumentProcessError as error:
                if error.reason in _COSTLY:
                    self._failed.add(page)
                raise PictureError("failed") from None
        if "refused" in answer.data:
            raise PictureError(answer.data["refused"])
        return answer.body

    async def close(self) -> None:
        """End the process, and with it whatever of a document it holds. A new one
        is started if it is asked again."""
        await self._process.close()


def _digest(path: Path, limit: int) -> str:
    """The SHA-256 of what the file holds, or ``""`` where the process is to say
    why it cannot be had: it cannot be read, or is over the limit."""
    try:
        if path.stat().st_size > limit:
            return ""
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()
    except OSError:
        return ""


# --- The process's end ---


@dataclass
class _Held:
    """The last document opened, kept so that a page is drawn without reading the
    whole file again."""

    key: tuple[str, int, int]
    document: Document
    sha256: str


_held: list[_Held] = []


def _load(request: Mapping[str, Any]) -> _Held:
    """The document at the request's path; ``OSError`` or ``DocumentError``. A
    file over the limit is refused by its size, before it is read, and one whose
    content is not what the request names before it is opened."""
    path, limit = Path(request["path"]), int(request["max_bytes"])
    stat = path.stat()
    if stat.st_size > limit:
        raise _TooLargeError(stat.st_size)
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if _held and _held[0].key == key and _held[0].sha256 == request["sha256"]:
        return _held[0]
    _held.clear()
    with path.open("rb") as file:
        data = file.read(limit + 1)
    if len(data) > limit:
        raise _TooLargeError(len(data))
    sha256 = hashlib.sha256(data).hexdigest()
    if sha256 != request["sha256"]:
        raise _ChangedError
    config = DocumentConfig(max_document_bytes=limit, max_pages=request["max_pages"])
    held = _Held(key, open_document(data, config), sha256)
    _held.append(held)
    return held


class _ChangedError(Exception):
    pass


class _TooLargeError(Exception):
    def __init__(self, size: int) -> None:
        super().__init__(size)
        self.size = size


def _jpeg(document: Document, number: int, width: int | None) -> bytes:
    image = document.render(number).image
    if width is not None and width < image.width:
        height = max(1, round(image.height * width / image.width))
        image = image.resize((width, height), Image.Resampling.LANCZOS)
    written = io.BytesIO()
    image.save(written, **_JPEG)  # pyright: ignore[reportArgumentType]
    return written.getvalue()


def _wants_password(error: DocumentError) -> bool:
    """Whether PDFium, under the pipeline's error, wanted a password."""
    return getattr(error.__cause__, "err_code", None) == _PDFIUM_WANTS_PASSWORD


def handle(request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """One request of the server's: to open a document, or to draw a page."""
    try:
        held = _load(request)
        if request["do"] == "open":
            pages = [
                {
                    "number": page.number,
                    "width": page.width,
                    "height": page.height,
                    "unit": page.unit.value,
                    "state": "done",
                }
                for page in held.document.pages
            ]
            return {"pages": pages, "sha256": held.sha256}, b""
        return {}, _jpeg(held.document, request["number"], request["width"])
    # A message of the pipeline's holds sizes and counts, and nothing of the
    # document.
    except DocumentError as error:
        code = error.code.value if request["do"] == "open" else "failed"
        refused = {"refused": code, "message": str(error)}
        return refused | {"password": _wants_password(error)}, b""
    except _ChangedError:
        if request["do"] == "open":
            message = "The file changed while it was being opened. Start the app again."
            return {"refused": "processing_failed", "message": message}, b""
        return {"refused": "changed"}, b""
    except _TooLargeError as error:
        code = "document_too_large" if request["do"] == "open" else "changed"
        return {"refused": code, "message": "", "size": error.size}, b""
    except OSError:
        code = "unreadable_document" if request["do"] == "open" else "gone"
        return {"refused": code, "message": "the file cannot be read"}, b""


if __name__ == "__main__":
    serve(handle)
