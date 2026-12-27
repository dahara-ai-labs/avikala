"""An opened result (C302): a document and the ``result.v1`` that ``slm-ocr parse``
or a target produced for it.

The document is opened in its own process, which is how its pages are known; the
result is read here. Both are checked before anything is shown, and a result that
is not the document's is refused. The files are read where they are; nothing of
them is copied or kept.
"""

import asyncio
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from slm_ocr.result import Result
from slm_ocr_app import findings
from slm_ocr_app.content import by_page, page_of, uncollected
from slm_ocr_app.pictures import NotOpenedError, Pictures
from slm_ocr_app.pictures import Opened as OpenedDocument
from slm_ocr_app.shapes import (
    Document,
    DocumentState,
    Error,
    ErrorCode,
    Listed,
    MathRun,
    Page,
    TextBlock,
)
from slm_ocr_app.sources import AsRead, Picture, PictureError

_MIB = 1024**2

# How long a call waits for a document that is still being opened, before it
# answers that it is.
_PATIENCE = 0.3

# How far a page's size may differ between the result and the document, in points
# or pixels: another build of PDFium may round otherwise.
_SIZE_TOLERANCE = 0.5


@dataclass(frozen=True)
class Files:
    """The two files of an opened result."""

    document: Path
    result: Path


class _RefusedError(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.error = Error(code=code, message=message)


@dataclass(frozen=True)
class _Ready:
    document: OpenedDocument
    pages: list[Page]
    """What was read on each, without its findings."""
    marked: findings.Marked
    result: str
    """``sha256:`` and the hash of the result."""
    sources: dict[tuple[str, int], str]
    """See ``AsRead``."""


def _mib(size: int) -> str:
    return f"{size / _MIB:,.1f} MiB"


def _too_large(size: int | None, limit: int, what: str) -> str:
    has = "It is too large" if size is None else f"It has {_mib(size)}"
    return f"{has}, and the app takes {what} of up to {limit // _MIB} MiB."


def _refusal(refused: NotOpenedError, max_bytes: int, max_pages: int) -> _RefusedError:
    """A refusal of the document in the app's words."""
    match refused.code:
        case "document_too_large":
            return _RefusedError(
                "document_too_large",
                f"{_too_large(refused.size, max_bytes, 'documents')} A copy saved "
                "with smaller pictures, or in parts, may fit.",
            )
        case "unsupported_document_type":
            return _RefusedError(
                "unsupported_document_type",
                "The app reads PDF, PNG and JPEG. Save it as a PDF, for example by "
                "printing to one.",
            )
        case "too_many_pages":
            return _RefusedError(
                "too_many_pages",
                f"It has more than {max_pages} pages, the most the app takes. Split "
                "it, and open one part at a time.",
            )
        case "unreadable_document":
            return _RefusedError(
                "unreadable_document",
                f"The app cannot open it: {refused}. If it has a password, save a "
                "copy without it.",
            )
        case _:
            return _RefusedError("processing_failed", str(refused))


def _invalid(name: str, error: ValidationError) -> str:
    """Why a file is not a result, without a word of what the file holds."""
    first = error.errors(include_url=False, include_input=False)[0]
    said = first["msg"]
    if first["type"] == "value_error":
        # The semantic check names elements by their IDs, which the file holds.
        said = re.sub(r"(['\"]).*?\1", "…", said.removeprefix("Value error, "))
    where = ".".join(str(part) for part in first["loc"])
    said = f"{where}: {said}" if where else said
    return f"{name} is not a result of this project (result.v1). {said[:300]}."


def _result(path: Path, limit: int) -> tuple[Result, str, int]:
    """The result in the file at ``path``, whose size is judged before it is
    read, with the hash and the size of the file's content."""
    try:
        size = path.stat().st_size
        if size > limit:
            raise _RefusedError("result_too_large", _too_large(size, limit, "results"))
        with path.open("rb") as file:
            data = file.read(limit + 1)
    except OSError as error:
        raise _RefusedError(
            "result_invalid", f"{path.name} cannot be read: {error.strerror}."
        ) from None
    if len(data) > limit:
        raise _RefusedError("result_too_large", _too_large(None, limit, "results"))
    try:
        with uncollected():
            result = Result.model_validate_json(data)
        return result, hashlib.sha256(data).hexdigest(), len(data)
    except ValidationError as error:
        raise _RefusedError("result_invalid", _invalid(path.name, error)) from None


def _same_document(result: Result, document: OpenedDocument) -> None:
    """Refuse a result whose pages are not the document's."""
    if len(result.pages) != len(document.pages):
        raise _RefusedError(
            "result_mismatch",
            f"The result describes {_pages(len(result.pages))}, and the document "
            f"has {_pages(len(document.pages))}.",
        )
    for page, found in zip(result.pages, document.pages, strict=True):
        if (
            page.unit.value != found.unit
            or abs(page.width - found.width) > _SIZE_TOLERANCE
            or abs(page.height - found.height) > _SIZE_TOLERANCE
        ):
            raise _RefusedError(
                "result_mismatch",
                f"Page {page.number} is {found.width:g} by {found.height:g} "
                f"{found.unit}s in the document, and {page.width:g} by "
                f"{page.height:g} {page.unit.value}s in the result.",
            )


def _read_pages(result: Result) -> list[Page]:
    return [page_of(number, one) for number, one in enumerate(by_page(result), 1)]


def _sources(result: Result, pages: list[Page]) -> dict[tuple[str, int], str]:
    """The text of each element whose block of runs does not give it: one with
    math, whose delimiters the runs leave out. An element's text is that of its
    block only where it has one."""
    texts = {element.id: element.text for element in result.elements}
    return {
        (element.id, 1): text
        for page in pages
        for element in page.elements
        if len(element.blocks) == 1
        and isinstance(block := element.blocks[0], TextBlock)
        and any(isinstance(run, MathRun) for run in block.runs)
        and (text := texts[element.id]) is not None
    }


def _pages(count: int) -> str:
    return f"{count} page" if count == 1 else f"{count} pages"


class Opened:
    """The one document and result that the app was started with."""

    id = "opened"

    def __init__(
        self,
        files: Files,
        pictures: Pictures,
        checker: findings.Checker,
        *,
        max_document_bytes: int,
        max_pages: int,
        max_result_bytes: int,
        say: Callable[[str], None],
    ) -> None:
        self._files = files
        self._pictures = pictures
        self._checker = checker
        self._max_document_bytes = max_document_bytes
        self._max_pages = max_pages
        self._max_result_bytes = max_result_bytes
        self._say = say
        self._task: asyncio.Task[_Ready | Error] | None = None

    def start(self) -> asyncio.Task[_Ready | Error]:
        """Begin to open it, once."""
        if self._task is None:
            self._task = asyncio.create_task(self._open())
        return self._task

    async def _open(self) -> _Ready | Error:
        try:
            try:
                document = await self._pictures.open(self._files.document)
            except NotOpenedError as refused:
                raise _refusal(
                    refused, self._max_document_bytes, self._max_pages
                ) from None
            result, sha256, size = await asyncio.to_thread(
                _result, self._files.result, self._max_result_bytes
            )
            _same_document(result, document)
            pages = await asyncio.to_thread(_read_pages, result)
        except _RefusedError as refused:
            # To the terminal as well, without what would move its cursor.
            said = "".join(
                letter if letter.isprintable() else "?"
                for letter in refused.error.message
            )
            self._say(f"slm-ocr app: not opened: {said}")
            return refused.error
        marked = await self._checker.run(self._files.result, sha256, size, pages)
        return _Ready(
            document, pages, marked, f"sha256:{sha256}", _sources(result, pages)
        )

    async def _found(self, patience: float | None = None) -> _Ready | Error | None:
        """What opening it came to, or ``None`` if it has not yet."""
        task = self.start()
        await asyncio.wait({task}, timeout=patience)
        return task.result() if task.done() else None

    async def _summary(self) -> tuple[DocumentState, _Ready | None, Error | None]:
        found = await self._found(_PATIENCE)
        match found:
            case None:
                return "opening", None, None
            case Error():
                return "failed", None, found
            case _:
                return "finished", found, None

    async def listed(self) -> Listed:
        state, ready, error = await self._summary()
        return Listed(
            id=self.id,
            name=self._files.document.name,
            source="opened",
            state=state,
            error=error,
            pages=len(ready.document.pages) if ready else 0,
            findings=_marked(ready).counts(),
            checks=list(_marked(ready).checks),
        )

    async def document(self, since: int) -> Document:
        state, ready, error = await self._summary()
        pages = ready.document.pages if ready else []
        return Document(
            id=self.id,
            name=self._files.document.name,
            source="opened",
            state=state,
            error=error,
            revision=1,
            changed=[page.number for page in pages] if since < 1 else [],
            pages=pages,
            findings=_marked(ready).counts(),
            checks=list(_marked(ready).checks),
        )

    async def page(self, number: int) -> Page | None:
        found = await self._found()
        if not isinstance(found, _Ready) or not 1 <= number <= len(found.pages):
            return None
        marked = found.marked.of_page(number)
        return found.pages[number - 1].model_copy(update={"findings": marked})

    async def as_read(self) -> AsRead | None:
        found = await self._found()
        if not isinstance(found, _Ready):
            return None
        pages = [
            page.model_copy(update={"findings": found.marked.of_page(page.number)})
            for page in found.pages
        ]
        return AsRead(
            f"sha256:{found.document.sha256}", found.result, pages, found.sources
        )

    async def picture(self, number: int, width: int | None) -> Picture | None:
        found = await self._found()
        if not isinstance(found, _Ready) or not 1 <= number <= len(found.pages):
            return None
        if not self._files.document.is_file():
            raise PictureError("gone")
        content = await self._pictures.draw(
            self._files.document, found.document.sha256, number, width
        )
        return Picture(content, "image/jpeg")


def _marked(ready: _Ready | None) -> findings.Marked:
    return ready.marked if ready else findings.Marked()
