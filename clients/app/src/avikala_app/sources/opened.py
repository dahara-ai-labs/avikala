"""An opened result (C302): a document and the ``result.v1`` that ``avikala parse``
or a target produced for it.

The document is opened in its own process, which is how its pages are known; the
result is read here. Both are checked before anything is shown, and a result that
is not the document's is refused. The files are read where they are; nothing of
them is copied or kept.
"""

import asyncio
import hashlib
import math
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from avikala.pipeline.figure_lines import LANGUAGE_CHECK
from avikala.result import Result
from avikala_app import findings, language
from avikala_app.content import by_page, page_of, uncollected
from avikala_app.pictures import NotOpenedError, Pictures
from avikala_app.pictures import Opened as OpenedDocument
from avikala_app.shapes import (
    Document,
    DocumentState,
    Error,
    ErrorCode,
    Listed,
    Page,
)
from avikala_app.sources import AsRead, Held, Picture, PictureError, Wanted

# A limit is said as the round number it was chosen as, "100 MB", and is that
# many MiB, a little more. A size is said in millions of bytes, rounded up, so
# that what is refused never reads as under the limit.
_MIB = 1024**2
_TENTH_OF_A_MB = 100_000

# A string as ``repr`` writes it, its own quotes and backslashes escaped.
_QUOTED = re.compile(r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*\"""", re.DOTALL)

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
    """What the checks said, without what a language adds."""
    result: str
    """``sha256:`` and the hash of the result."""
    size: int


def _name(path: Path) -> str:
    """The file's name as text. A name need not be any: on Linux it is bytes."""
    return os.fsencode(path.name).decode("utf-8", "replace")


def _mb(size: int) -> str:
    return f"{math.ceil(size / _TENTH_OF_A_MB) / 10:,.1f} MB"


def too_large(size: int | None, limit: int, what: str) -> str:
    """Why ``what`` of ``size`` bytes, if that is known, is not taken."""
    has = "It is too large" if size is None else f"It has {_mb(size)}"
    return f"{has}, and the app takes {what} of up to {limit // _MIB} MB."


def refusal_of(refused: NotOpenedError, max_bytes: int, max_pages: int) -> Error:
    """A refusal of the document in the app's words."""
    return _refusal(refused, max_bytes, max_pages).error


def _refusal(refused: NotOpenedError, max_bytes: int, max_pages: int) -> _RefusedError:
    if refused.password:
        return _RefusedError(
            "unreadable_document",
            "It needs a password, and the app cannot open it as it is. Save a copy "
            "without the password, and open that.",
        )
    match refused.code:
        case "document_too_large":
            return _RefusedError(
                "document_too_large",
                f"{too_large(refused.size, max_bytes, 'documents')} A copy saved "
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
        said = _QUOTED.sub("…", said.removeprefix("Value error, "))
    where = ".".join(str(part) for part in first["loc"])
    said = f"{where}: {said}" if where else said
    return f"{name} is not a result of this project (result.v1). {said[:300]}."


def _result(path: Path, limit: int) -> tuple[Result, str, int]:
    """The result in the file at ``path``, whose size is judged before it is
    read, with the hash and the size of the file's content."""
    try:
        size = path.stat().st_size
        if size > limit:
            raise _RefusedError("result_too_large", too_large(size, limit, "results"))
        with path.open("rb") as file:
            data = file.read(limit + 1)
    except OSError as error:
        raise _RefusedError(
            "result_invalid", f"{_name(path)} cannot be read: {error.strerror}."
        ) from None
    if len(data) > limit:
        raise _RefusedError("result_too_large", too_large(None, limit, "results"))
    try:
        with uncollected():
            result = Result.model_validate_json(data)
        return result, hashlib.sha256(data).hexdigest(), len(data)
    except ValidationError as error:
        raise _RefusedError("result_invalid", _invalid(_name(path), error)) from None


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
        letters: language.LanguageCheck,
        *,
        max_document_bytes: int,
        max_pages: int,
        max_result_bytes: int,
        say: Callable[[str], None],
    ) -> None:
        self._files = files
        self._pictures = pictures
        self._checker = checker
        self._letters = letters
        # What a person said of its language, which holds until the app stops.
        self._choice: language.Choice | None = None
        self._told: language.Told | None = None
        self._count: asyncio.Task[language.Facts | None] | None = None
        self._changing = asyncio.Lock()
        # Of what is shown: it is another once another language is named.
        self._revision = 1
        self._changed: dict[int, int] = {}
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
        except _RefusedError as refused:
            # To the terminal as well, without what would move its cursor.
            said = "".join(
                letter if letter.isprintable() else "?"
                for letter in refused.error.message
            )
            self._say(f"avikala app: not opened: {said}")
            return refused.error
        # The pages are made while the checks run.
        pages = asyncio.ensure_future(asyncio.to_thread(_read_pages, result))
        marked = await self._checker.run(self._files.result, sha256, size, pages)
        ready = _Ready(document, await pages, marked, f"sha256:{sha256}", size)
        self._told = await self._say_in(ready)
        return ready

    async def _say_in(self, ready: _Ready) -> language.Told:
        """The marks with what the language adds; without it where the letters are
        not counted soon, and then it follows."""
        code = self._choice.language if self._choice else None
        sha256 = ready.result.removeprefix("sha256:")
        self._uncount()
        count = self._count = asyncio.create_task(
            self._letters.run(self._files.result, sha256, ready.size, code)
        )
        done, _ = await asyncio.wait({count}, timeout=self._letters.wait)
        if count in done:
            return self._with(ready, code, count.result())
        count.add_done_callback(lambda late: self._counted_late(ready, code, late))
        facts = language.pending(code, self._letters.version)
        return self._tell(ready, facts, counting=True)

    def _with(
        self, ready: _Ready, code: str | None, facts: language.Facts | None
    ) -> language.Told:
        ran = facts is not None
        facts = facts or language.failed(code, self._letters.version)
        return self._tell(ready, facts, ran=ran)

    def _tell(
        self,
        ready: _Ready,
        facts: language.Facts,
        *,
        ran: bool = True,
        counting: bool = False,
    ) -> language.Told:
        # A result that is opened cannot be read again here.
        return language.told(
            ready.marked,
            facts,
            self._choice,
            ran=ran,
            counting=counting,
            pages=len(ready.pages),
            asked=self._letters.how_sure,
        )

    def _counted_late(
        self,
        ready: _Ready,
        code: str | None,
        count: "asyncio.Task[language.Facts | None]",
    ) -> None:
        if count.cancelled() or count is not self._count:
            return
        self._show(ready, self._with(ready, code, count.result()))

    def _show(self, ready: _Ready, told: language.Told) -> None:
        """Another reading of the marks: the pages that had or have one of the
        language are asked for again."""
        before = self._marked(ready)
        self._told = told
        self._revision += 1
        for one in (*before.findings, *told.marked.findings):
            if one.check == LANGUAGE_CHECK:
                self._changed[one.page] = self._revision

    def _uncount(self) -> None:
        if self._count is not None:
            self._count.cancel()

    async def close(self) -> None:
        if self._count is not None:
            self._uncount()
            await asyncio.gather(self._count, return_exceptions=True)

    async def choose(self, choice: language.Choice) -> None:
        """What a person said of the language of the result."""
        found = await self._found()
        if not isinstance(found, _Ready):
            return
        async with self._changing:
            self._choice = choice
            self._show(found, await self._say_in(found))

    def _marked(self, ready: _Ready | None) -> findings.Marked:
        if ready is None or self._told is None:
            return findings.Marked()
        return self._told.marked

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
            name=_name(self._files.document),
            source="opened",
            state=state,
            error=error,
            pages=len(ready.document.pages) if ready else 0,
            findings=self._marked(ready).counts(),
            checks=list(self._marked(ready).checks),
            caution=self._told.caution if ready and self._told else None,
            unsure=self._told.unsure if ready and self._told else None,
        )

    async def document(self, since: int) -> Document:
        state, ready, error = await self._summary()
        pages = ready.document.pages if ready else []
        return Document(
            id=self.id,
            name=_name(self._files.document),
            source="opened",
            state=state,
            error=error,
            revision=self._revision,
            changed=[
                page.number
                for page in pages
                if since < 1 or since < self._changed.get(page.number, 0)
            ],
            pages=pages,
            findings=self._marked(ready).counts(),
            checks=list(self._marked(ready).checks),
            language=self._told.line if ready and self._told else None,
            asks=self._told.asks if ready and self._told else None,
            caution=self._told.caution if ready and self._told else None,
            unsure=self._told.unsure if ready and self._told else None,
        )

    async def page(self, number: int) -> Page | None:
        found = await self._found()
        if not isinstance(found, _Ready) or not 1 <= number <= len(found.pages):
            return None
        marked = self._marked(found).of_page(number)
        return found.pages[number - 1].model_copy(update={"findings": marked})

    async def counted(self) -> None:
        await self._found()
        # Another language named meanwhile starts another count, in place of the
        # one waited for.
        for _ in range(4):
            async with self._changing:
                count = self._count
            if count is None or count.done():
                return
            await asyncio.wait({count})

    async def as_read(self) -> AsRead | None:
        found = await self._found()
        if not isinstance(found, _Ready):
            return None
        marked = self._marked(found)
        pages = [
            page.model_copy(update={"findings": marked.of_page(page.number)})
            for page in found.pages
        ]
        code = None if self._told is None else self._told.code
        return AsRead(f"sha256:{found.document.sha256}", found.result, pages, code)

    async def held(self) -> Held | None:
        found = await self._found()
        if not isinstance(found, _Ready):
            return None
        return Held(
            self._files.result,
            found.result.removeprefix("sha256:"),
            _name(self._files.document),
            document=self._files.document,
        )

    async def picture(
        self, number: int, width: int | None, wanted: Wanted, again: bool
    ) -> Picture | None:
        found = await self._found()
        if not isinstance(found, _Ready) or not 1 <= number <= len(found.pages):
            return None
        if not self._files.document.is_file():
            raise PictureError("gone")
        content = await self._pictures.draw(
            self._files.document,
            found.document.sha256,
            number,
            width,
            wanted,
            again=again,
        )
        return Picture(content, "image/jpeg")
