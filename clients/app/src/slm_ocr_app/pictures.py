"""Documents are opened, and their pages drawn, in a process of their own (C305):
the server never decodes a document. ``python -m slm_ocr_app.pictures`` is that
process; ``Pictures`` is the server's end of it.

A page's picture comes from the pipeline's own renderer, ``Document.render``, so
that it is the image layout detection saw, with rotation, crop boxes and image
orientation applied, and a box of a result lies where it was found (C306). It is
then scaled down to the width the screen needs and sent as JPEG at quality 90
with full colour resolution (docs/app.md says why not PNG).
"""

import hashlib
import io
import sys
from collections.abc import Mapping, Sequence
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
from slm_ocr_app.sources import PictureError

COMMAND = (sys.executable, "-m", "slm_ocr_app.pictures")

# The most one request may take: a page is drawn in well under a second, and the
# largest document is opened in a few.
_TIME_LIMIT = 30.0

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

    def __init__(self, code: str, message: str, size: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.size = size
        """Of a document that is too large, in bytes."""


class Pictures:
    """The server's end of the process. One for the app; ``close`` it."""

    def __init__(
        self,
        command: Sequence[str] = COMMAND,
        *,
        max_bytes: int,
        max_pages: int,
        time_limit: float = _TIME_LIMIT,
    ) -> None:
        self._process = DocumentProcess(command, time_limit=time_limit)
        self._limits = {"max_bytes": max_bytes, "max_pages": max_pages}

    async def _ask(self, document: Path, request: Mapping[str, object]) -> Answer:
        """The one place the process is asked, always about one ``document``."""
        return await self._process.ask(
            {**request, "path": str(document), **self._limits}
        )

    async def open(self, path: Path) -> Opened:
        """What the document at ``path`` is; ``NotOpenedError``."""
        try:
            answer = await self._ask(path, {"do": "open"})
        except DocumentProcessError:
            raise NotOpenedError(
                "processing_failed",
                "Opening it took too long, or needed more than the app allows. "
                "The app itself is not affected.",
            ) from None
        found = answer.data
        if "refused" in found:
            raise NotOpenedError(found["refused"], found["message"], found.get("size"))
        return Opened(
            [DocumentPage.model_validate(page) for page in found["pages"]],
            found["sha256"],
        )

    async def draw(
        self, path: Path, sha256: str, number: int, width: int | None
    ) -> bytes:
        """The JPEG of page ``number`` of the document at ``path``, whose content
        has the hash ``sha256``, at most ``width`` pixels wide; ``PictureError``."""
        request = {"do": "picture", "sha256": sha256, "number": number}
        try:
            answer = await self._ask(path, {**request, "width": width})
        except DocumentProcessError:
            raise PictureError("failed") from None
        if "refused" in answer.data:
            raise PictureError(answer.data["refused"])
        return answer.body

    async def close(self) -> None:
        await self._process.close()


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
    file over the limit is refused by its size, before it is read."""
    path, limit = Path(request["path"]), int(request["max_bytes"])
    stat = path.stat()
    if stat.st_size > limit:
        raise _TooLargeError(stat.st_size)
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if _held and _held[0].key == key:
        return _held[0]
    _held.clear()
    with path.open("rb") as file:
        data = file.read(limit + 1)
    if len(data) > limit:
        raise _TooLargeError(len(data))
    config = DocumentConfig(max_document_bytes=limit, max_pages=request["max_pages"])
    held = _Held(key, open_document(data, config), hashlib.sha256(data).hexdigest())
    _held.append(held)
    return held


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
        if held.sha256 != request["sha256"]:
            return {"refused": "changed"}, b""
        return {}, _jpeg(held.document, request["number"], request["width"])
    # A message of the pipeline's holds sizes and counts, and nothing of the
    # document.
    except DocumentError as error:
        code = error.code.value if request["do"] == "open" else "failed"
        return {"refused": code, "message": str(error)}, b""
    except _TooLargeError as error:
        code = "document_too_large" if request["do"] == "open" else "changed"
        return {"refused": code, "message": "", "size": error.size}, b""
    except OSError:
        code = "unreadable_document" if request["do"] == "open" else "gone"
        return {"refused": code, "message": "the file cannot be read"}, b""


if __name__ == "__main__":
    serve(handle)
