"""The calls by which a document is taken away (C318, task 14.9), and the check of
its corrected figures.

The server reads no result for them: each file but the plain JSON, what the
files would say of themselves, and the check of tables again are made in a
process of their own (``files``), which is ended where it takes too long. So a
large document holds nothing else up and cannot stop the app (C305)."""

import asyncio
import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import unicodedata
import urllib.parse
from collections.abc import AsyncGenerator, Callable, Generator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from avikala.pipeline.figure_files import MANIFEST
from avikala.pipeline.figure_lines import LANGUAGE_CHECK
from avikala_app import files, language, taken_pictures
from avikala_app.corrected import Entry
from avikala_app.corrections import Corrections, RefusedError
from avikala_app.processes import Answer, DocumentProcess, DocumentProcessError
from avikala_app.shapes import (
    Checked,
    Correction,
    CorrectionsFile,
    DownloadKind,
    Finding,
    Gaps,
    LookedAt,
    Offer,
    RowAdded,
)
from avikala_app.sources import AsRead, Held, Source

# How long the files of one document, and one check of its tables, may take.
TIME_LIMIT = 120.0
CHECK_TIME_LIMIT = 30.0
# The most a file may be.
MAX_FILE = files.MOST_BYTES
# Of that, and of the time, what the pictures of one zip may take, which leaves
# room for the rest of it: what goes past either is named in the zip and said.
PICTURE_BYTES = MAX_FILE - 20 * 1024**2
PICTURE_TIME = 0.75
# How many of a zip's pictures it holds, and why not all, as the screen says it.
PICTURES_HEADER = "Avikala-Pictures"
# The folder that the pictures of one request are cut into, in the temporary
# folder: the ID of the app that made it, then eight letters of ``mkdtemp``'s.
_PREFIX = "avikala-pictures-"
_CUTTING = re.compile(r"avikala-pictures-([1-9][0-9]*)-[a-z0-9_]{8}")
# So long written last, a folder is of no request: one is ended after two minutes.
_LEFT_AFTER = 3600.0
# What is written into one, beside the folder of the pictures by their Markdown.
_WRITTEN = re.compile(rf"p[1-9][0-9]*-[0-9]+\.png|{re.escape(MANIFEST)}")
# Of a file's name before its ending, in bytes: every system takes it, with what
# is added to it.
MAX_STEM = 150

_TYPES: Mapping[DownloadKind, str] = {
    "markdown": "text/markdown; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "html": "text/html; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "application/zip",
    "json": "application/json",
    "corrections": "application/json",
    "pictures": "application/zip",
    "markdown_pictures": "application/zip",
}
_ENDINGS: Mapping[DownloadKind, str] = {
    "markdown": ".md",
    "docx": ".docx",
    "html": ".html",
    "xlsx": ".xlsx",
    "csv": " (CSV).zip",
    "json": ".json",
    "corrections": " corrections.json",
    "pictures": " (pictures).zip",
    "markdown_pictures": " (with pictures).zip",
}
_OF_DOCUMENTS = ("pdf", "png", "jpg", "jpeg")
# Names that Windows keeps for itself, with or without an ending.
_RESERVED = re.compile(r"(CON|PRN|AUX|NUL|(COM|LPT)[0-9¹²³])", re.IGNORECASE)
# What no file name of Windows may hold, and the parts of a path.
_FORBIDDEN = str.maketrans(dict.fromkeys('<>:"|?*', "-"))
# Joiners that scripts such as Bengali and Persian, and emoji, are written with.
_JOINERS = "\u200c\u200d"


def stem_of(name: str) -> str:
    """The document's name as the start of a file's: without its ending, the
    parts of a path, control characters and characters that reorder text, and
    short enough; letters of every script are kept."""
    last = re.split(r"[/\\]", unicodedata.normalize("NFC", name))[-1]
    root, dot, ending = last.rpartition(".")
    if dot and ending.lower() in _OF_DOCUMENTS:
        last = root
    kept: list[str] = []
    for letter in last:
        category = unicodedata.category(letter)
        if category in ("Zs", "Zl", "Zp") or letter in "\t\n\r":
            kept.append(" ")
        elif category not in ("Cc", "Cs", "Cf") or letter in _JOINERS:
            kept.append(letter)
    said = " ".join("".join(kept).translate(_FORBIDDEN).split())
    held = said.encode()[:MAX_STEM].decode(errors="ignore")
    held = held.strip(" ." + _JOINERS)
    if not held:
        return "document"
    if _RESERVED.fullmatch(held.partition(".")[0].rstrip()):
        return f"_{held}"
    return held


def _said_in_name(as_read: bool, partly: bool) -> str:
    said = ((" (as read)", as_read), (" (partly read)", partly))
    return "".join(words for words, holds in said if holds)


def file_name(
    name: str, kind: DownloadKind, *, as_read: bool, partly: bool, unsaved: bool
) -> str:
    """What a file is called: the document's name, what a person should know of
    the file before opening it, and its kind."""
    said = _said_in_name(as_read, partly)
    if unsaved and kind == "corrections":
        said += " (saved changes only)"
    return f"{stem_of(name)}{said}{_ENDINGS[kind]}"


def disposition(name: str) -> str:
    """The header by which a file is saved under ``name``."""
    plain = re.sub(r'[^ -~]|["\\%;]', "_", name)
    encoded = urllib.parse.quote(name, safe="")
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{encoded}"


def _alive(process: int) -> bool:
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return False
    except (OSError, OverflowError):  # Another user's, or no ID: left alone.
        return True
    return True


def _left_by_us(folder: Path, before: float, *, top: bool = True) -> bool:
    """Whether ``folder`` holds nothing but what is written where pictures are
    cut, none of it written since ``before``."""
    with os.scandir(folder) as entries:
        for one in entries:
            state = one.stat(follow_symlinks=False)
            if state.st_mtime > before:
                return False
            if (
                top
                and one.name == taken_pictures.FOLDER
                and stat.S_ISDIR(state.st_mode)
            ):
                if not _left_by_us(Path(one.path), before, top=False):
                    return False
            elif not (stat.S_ISREG(state.st_mode) and _WRITTEN.fullmatch(one.name)):
                return False
    return True


def sweep() -> None:
    """Remove what an earlier run of this user's left in the temporary folder:
    an app that is killed while pictures are cut cannot remove them itself.

    As it removes, it takes a folder only where nothing speaks against it: named
    as ``_cutting`` names them, a folder and no link to one, of this user's and
    open to no other, as it is made, written last over an hour ago, holding
    nothing but what is written there, and of no process that runs. Its process
    alone would not tell: where a temporary folder is shared by containers, one
    that is not here may run in another. Not on Windows, where no signal asks
    whether a process runs without ending it."""
    if sys.platform == "win32":
        return
    try:
        with os.scandir(tempfile.gettempdir()) as entries:
            found = list(entries)
    except OSError:
        return
    before = time.time() - _LEFT_AFTER
    for one in found:
        named = _CUTTING.fullmatch(one.name)
        if named is None:
            continue
        try:
            state = one.stat(follow_symlinks=False)
            left = (
                stat.S_ISDIR(state.st_mode)
                and state.st_uid == os.getuid()
                and stat.S_IMODE(state.st_mode) == stat.S_IRWXU
                and state.st_mtime < before
                and not _alive(int(named[1]))
                and _left_by_us(Path(one.path), before)
            )
        except OSError:
            continue
        if left:
            shutil.rmtree(one.path, ignore_errors=True)


def _partly(gaps: Gaps) -> bool:
    return bool(gaps.parts or gaps.pages or gaps.in_part)


class _RefusedError(Exception):
    def __init__(self, status: int, error: str) -> None:
        super().__init__(error)
        self.status = status


@dataclass(frozen=True)
class _Wanted:
    """A document that was read, as it is to be taken."""

    read: AsRead
    held: Held
    kept: CorrectionsFile | None
    """``None`` where the file of its changes cannot be read."""
    asked: dict[str, Any]
    """What the process is told of it, but for what is asked."""

    @property
    def changes(self) -> bool:
        return self.kept is not None and any(
            not isinstance(one, LookedAt) for one in self.kept.corrections
        )


class Downloads:
    """What makes the files and checks again, for one app; ``close`` it."""

    def __init__(
        self,
        sources: Mapping[str, Source],
        corrections: Corrections,
        *,
        say: Callable[[str], None] = lambda line: None,
        document_bytes: int,
        pages: int,
        time_limit: float = TIME_LIMIT,
        check_time_limit: float = CHECK_TIME_LIMIT,
        command: tuple[str, ...] = files.COMMAND,
    ) -> None:
        self._sources = sources
        self._corrections = corrections
        self._say = say
        self._limits = {
            "max_document_bytes": document_bytes,
            "max_pages": pages,
            "max_seconds": time_limit * PICTURE_TIME,
        }
        self._files = DocumentProcess(
            command, time_limit=time_limit, max_answer=MAX_FILE
        )
        self._checks = DocumentProcess(command, time_limit=check_time_limit)
        sweep()

    async def close(self) -> None:
        await self._files.close()
        await self._checks.close()

    @contextlib.contextmanager
    def _cutting(
        self, wanted: _Wanted, asked: Mapping[str, object]
    ) -> Generator[dict[str, Any]]:
        """For a request that cuts pictures, a folder of its own to cut them
        into. It is made now, as a system may clear old temporary files while the
        app runs, and removed however the process ends, as what it holds is the
        person's."""
        pictures = wanted.asked.get("pictures")
        cuts = asked.get("do") == "picture" or asked.get("kind") in (
            "pictures",
            "markdown_pictures",
            "docx",
            "html",
        )
        if pictures is None or not cuts:
            yield {}
            return
        try:
            made = tempfile.TemporaryDirectory(
                prefix=f"{_PREFIX}{os.getpid()}-", ignore_cleanup_errors=True
            )
        except OSError:
            raise _RefusedError(
                503,
                "It could not be made: there is no temporary folder to cut the "
                "pictures in.",
            ) from None
        with made as folder:
            yield {"pictures": {**pictures, "folder": folder}}

    async def _wanted(self, request: Request) -> _Wanted:
        source = self._sources.get(request.path_params["document"])
        if source is None:
            raise _RefusedError(404, "there is no such thing here")
        listed = await source.listed()
        if listed.state in ("opening", "waiting", "reading"):
            raise _RefusedError(409, "This document is still being read.")
        read = await source.as_read()
        held = await source.held()
        if read is None or held is None:
            raise _RefusedError(404, "Nothing of this document was read.")
        try:
            kept = await asyncio.to_thread(self._corrections.kept, read)
        except RefusedError as refused:
            self._say(f"avikala app: {refused}")
            kept = None
        earlier = await asyncio.to_thread(
            self._corrections.behind, read.document, read.result
        )
        findings: list[Finding] = [one for page in read.pages for one in page.findings]
        # With the places that a check says under itself, which the list of
        # documents leaves out.
        checks = (await source.document(0)).checks
        asked: dict[str, Any] = {
            "document": read.document,
            "name": held.name,
            "made_up": held.made_up,
            "revision": kept.revision if kept else 1,
            "entries": [
                one.model_dump(mode="json", exclude_none=True)
                for one in (kept.corrections if kept else [])
            ],
            "findings": [
                one.model_dump(mode="json", exclude_none=True) for one in findings
            ],
            "checks": [
                one.model_dump(mode="json", exclude_none=True) for one in checks
            ],
            "gaps": held.gaps.model_dump(mode="json", exclude_none=True),
            "unsaved": request.query_params.get("unsaved") == "1",
            "paper": request.query_params.get("paper") == "1",
            "earlier": earlier,
            "unreadable": kept is None,
        }
        if read.language is not None:
            asked["language"] = read.language
        if held.document is not None:
            asked["pictures"] = {
                **self._limits,
                "path": str(held.document),
                "sha256": read.document.removeprefix("sha256:"),
                "max_bytes": PICTURE_BYTES,
            }
        return _Wanted(read, held, kept, asked)

    @contextlib.asynccontextmanager
    async def _result(self, held: Held) -> AsyncGenerator[tuple[str, int]]:
        """The file of the result and its size, for as long as it is read."""
        if isinstance(held.result, Path):
            try:
                size = held.result.stat().st_size
            except OSError:
                raise _RefusedError(
                    503, "What was read cannot be had just now."
                ) from None
            yield str(held.result), size
            return
        with tempfile.NamedTemporaryFile(suffix=".json") as made:
            made.write(held.result)
            made.flush()
            yield made.name, len(held.result)

    async def _ask(
        self, process: DocumentProcess, wanted: _Wanted, **more: object
    ) -> Answer:
        try:
            async with self._result(wanted.held) as (path, size):
                with self._cutting(wanted, more) as pictures:
                    answer = await process.ask(
                        {
                            **wanted.asked,
                            **pictures,
                            "result": path,
                            "sha256": wanted.held.sha256,
                            "size": size,
                            **more,
                        },
                        document=path,
                    )
        except DocumentProcessError as error:
            # It holds nothing of the document.
            self._say(f"avikala app: the files were not made: {error}")
            status = 503 if error.reason in ("timed_out", "no_memory") else 500
            why = {
                "timed_out": "it took too long",
                "no_memory": "it needs more memory than the app gives it",
            }.get(error.reason, "something went wrong")
            raise _RefusedError(status, f"It could not be made: {why}.") from None
        if answer.data.get("changed"):
            raise _RefusedError(409, "What was read has changed. Try again.")
        if refused := answer.data.get("refused"):
            raise _RefusedError(422, f"It could not be made: {refused}.")
        return answer

    async def offer(self, request: Request) -> Response:
        wanted = await self._wanted(request)
        answer = await self._ask(self._files, wanted, do="offer")
        # A browser names a PDF by the window's title, which is given this.
        partly = _partly(wanted.held.gaps)
        paper = stem_of(wanted.held.name) + _said_in_name(False, partly)
        # And of which moment it speaks, so that what goes on paper is of one.
        found = Offer.model_validate(
            {
                **answer.data["offer"],
                "paper": paper,
                "result": wanted.read.result,
                "revision": wanted.asked["revision"],
                "language": wanted.read.language,
            }
        )
        return JSONResponse(found.model_dump(mode="json", exclude_none=True))

    async def download(self, request: Request) -> Response:
        kind = request.path_params["kind"]
        if kind not in _TYPES:
            raise _RefusedError(404, "there is no such thing here")
        source = self._sources.get(request.path_params["document"])
        # A file is kept: it says what was found, not that it is being looked for.
        if source:
            await source.counted()
        wanted = await self._wanted(request)
        for _ in range(2):
            # Another language was named between the two.
            if not (source and language.still_counting(wanted.asked["checks"])):
                break
            await source.counted()
            wanted = await self._wanted(request)
        if kind in ("pictures", "markdown_pictures") and wanted.held.document is None:
            raise _RefusedError(404, "there is no such thing here")
        if kind == "corrections" and wanted.kept is None:
            raise _RefusedError(409, "The file of your changes cannot be read.")
        # As read differs only where something was changed; JSON is always so.
        as_read = (
            kind not in ("json", "corrections")
            and request.query_params.get("as_read") == "1"
            and wanted.changes
        )
        gaps = wanted.held.gaps
        partly = _partly(gaps)

        def named(as_kind: DownloadKind) -> str:
            return file_name(
                wanted.held.name,
                as_kind,
                as_read=as_read,
                partly=partly,
                unsaved=wanted.asked["unsaved"],
            )

        headers = {"Content-Disposition": disposition(named(kind))}
        # Of a reading that ended early the JSON says what was not read, which
        # the file makes; else it is the file as it is.
        if kind == "json" and not (gaps.parts or gaps.pages):
            content = await self._plain(wanted)
        else:
            answer = await self._ask(
                self._files,
                wanted,
                do="file",
                kind=kind,
                as_read=as_read,
                markdown_name=named("markdown"),
            )
            content = answer.body
            if told := answer.data.get("pictures"):
                headers[PICTURES_HEADER] = urllib.parse.quote(json.dumps(told), safe="")
        return Response(content, media_type=_TYPES[kind], headers=headers)

    async def picture(self, request: Request) -> Response:
        """One picture of a document, as a PNG (#372)."""
        wanted = await self._wanted(request)
        nothing = _RefusedError(404, "there is no such thing here")
        if wanted.held.document is None:
            raise nothing
        answer = await self._ask(
            self._files,
            wanted,
            do="picture",
            element=request.path_params["element"],
        )
        if answer.data.get("missing"):
            raise nothing
        place = f"page {answer.data['page']}, picture {answer.data['number']}"
        name = f"{stem_of(wanted.held.name)} ({place}).png"
        return Response(
            answer.body,
            media_type="image/png",
            headers={"Content-Disposition": disposition(name)},
        )

    async def _plain(self, wanted: _Wanted) -> bytes:
        """The result as read, byte for byte."""

        def read(path: str, size: int) -> bytes:
            with Path(path).open("rb") as file:
                return file.read(size + 1)

        async with self._result(wanted.held) as (path, size):
            try:
                content = await asyncio.to_thread(read, path, size)
            except OSError:
                raise _RefusedError(
                    503, "What was read cannot be had just now."
                ) from None
        if await asyncio.to_thread(_hash, content) != wanted.held.sha256:
            raise _RefusedError(409, "What was read has changed. Try again.")
        return content

    async def checked(self, request: Request) -> Response:
        """The tables that were changed, checked again; no content where nothing
        of the document can be checked."""
        try:
            wanted = await self._wanted(request)
        except _RefusedError as refused:
            if refused.status == 404 and request.path_params["document"] in (
                self._sources
            ):
                return Response(status_code=204)
            raise
        if wanted.kept is None:
            raise _RefusedError(409, "The file of your changes cannot be read.")
        values = wanted.kept.corrections
        stood = self._corrections.stands(wanted.read)
        # Only a cell or a row can change what the check of a table finds.
        if not any(
            isinstance(one, RowAdded)
            or (isinstance(one, Correction) and one.place.row is not None)
            for one in values
        ):
            found = Checked(revision=wanted.kept.revision, tables=[], findings=[])
        else:
            answer = await self._ask(self._checks, wanted, do="check")
            found = Checked.model_validate(
                {"revision": wanted.kept.revision, **answer.data["checked"]}
            )
            new = {
                one.finding.id: one.finding.page
                for one in found.findings
                if one.outcome == "new" and one.finding is not None
            }
            if new:
                await asyncio.to_thread(
                    self._corrections.place, wanted.read, new, stood
                )
        if gone := _gone(wanted.read, values, found):
            found = found.model_copy(update={"gone": sorted(gone)})
        self._corrections.note_gone(wanted.read, found.revision, gone)
        return JSONResponse(found.model_dump(mode="json", exclude_none=True))


def _gone(read: AsRead, entries: Sequence[Entry], found: Checked) -> frozenset[str]:
    """The answered marks that are no more: neither one of what was read that
    still stands, nor one that the check gives now. One of the language is not
    among them: it comes back where that language is named again."""
    answered = {
        one.finding
        for one in entries
        if isinstance(one, LookedAt)
        and not one.finding.startswith(f"{LANGUAGE_CHECK}-")
    }
    if not answered:
        return frozenset()
    replaced = {one.replaces for one in found.findings}
    stand = {
        mark.id
        for page in read.pages
        for mark in page.findings
        if mark.id not in replaced
    }
    stand |= {one.finding.id for one in found.findings if one.finding is not None}
    return frozenset(answered - stand)


def _hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def routes(downloads: Downloads) -> list[Route]:
    def answering(
        call: Callable[[Request], Any],
    ) -> Callable[[Request], Any]:
        async def answered(request: Request) -> Response:
            try:
                return await call(request)
            except _RefusedError as refused:
                return JSONResponse({"error": str(refused)}, refused.status)

        return answered

    one = "/api/documents/{document}"
    return [
        Route(one + "/downloads", answering(downloads.offer)),
        Route(one + "/downloads/{kind}", answering(downloads.download)),
        Route(one + "/corrections/checked", answering(downloads.checked)),
        Route(one + "/pictures/{element}", answering(downloads.picture)),
    ]
