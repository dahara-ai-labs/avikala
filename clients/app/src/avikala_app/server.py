"""The app's local server: the page's files and the app's interface, on
127.0.0.1 alone and behind the guards of ``guards.py``."""

import asyncio
import contextlib
import socket
from collections.abc import AsyncGenerator, Callable, Iterator, Mapping, Sequence
from importlib.metadata import version
from pathlib import Path
from typing import Literal

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp
from uvicorn.protocols.http.h11_impl import H11Protocol

from avikala.local.engine import Local
from avikala_app import (
    corrections,
    documents,
    downloads,
    files,
    findings,
    language,
    reading,
)
from avikala_app import engine as engines
from avikala_app.commands import as_run
from avikala_app.guards import AnswerHeaders, Guard
from avikala_app.keep import Keep
from avikala_app.pictures import Pictures
from avikala_app.shapes import Engine, EngineAt, Limits, State
from avikala_app.sources import Source
from avikala_app.sources.library import Kept, Library
from avikala_app.sources.library import Limits as ReadLimits
from avikala_app.sources.opened import Files, Opened
from avikala_app.sources.recording import SAMPLES, recordings

HOST = "127.0.0.1"
"""The one address the server listens on; there is no option for another."""

WEB = Path(__file__).resolve().parent / "web"

# Of a result that is opened from a file.
MAX_RESULT_BYTES = 64 * 1024**2

# The type of each kind of file the page is made of. No other is served.
_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
}
_LICENCE = "LICENSE"


def page_files(
    web: Path, *, opened: bool = False, forget: bool = False
) -> dict[str, tuple[bytes, str]]:
    """The page's files by the path each is served at, read once, so that no path
    of a request is ever looked up on the disk."""
    files: dict[str, tuple[bytes, str]] = {}
    for path in sorted(web.rglob("*")):
        kind = _TYPES[".txt"] if path.name == _LICENCE else _TYPES.get(path.suffix)
        if kind is None or not path.is_file():
            continue
        files[f"/{path.relative_to(web).as_posix()}"] = (path.read_bytes(), kind)
    # The page says how the app is started again, also once it no longer answers,
    # with the document that it was given, and whether it kept anything.
    page, kind = files["/index.html"]
    started = as_run("avikala app")
    if opened:
        started += " DOCUMENT --result RESULT.json"
    page = page.replace(b'content="avikala app"', b'content="%s"' % started.encode())
    if forget:
        page = page.replace(b'content="until_deleted"', b'content="until_stopped"')
    files["/index.html"] = files["/"] = (page, kind)
    return files


_LIMITS = ReadLimits()


class _Sources(Mapping[str, Source]):
    """Every document the app holds, in the order they are listed: the one opened
    with its result, those it took in, and the samples."""

    def __init__(
        self, opened: Source | None, library: Library, samples: Sequence[Source]
    ) -> None:
        self._opened = {opened.id: opened} if opened is not None else {}
        self._library = library
        self._samples = {one.id: one for one in samples}

    def __getitem__(self, id_: str) -> Source:
        found = self._opened.get(id_) or self._samples.get(id_)
        found = found or self._library.get(id_)
        if found is None:
            raise KeyError(id_)
        return found

    def __iter__(self) -> Iterator[str]:
        yield from self._opened
        yield from self._library.ids()
        yield from self._samples

    def __len__(self) -> int:
        return sum(1 for _ in self)


def create_app(
    *,
    port: int,
    token: str,
    engine: engines.EngineAddress,
    folder: Path,
    settings: engines.ReadSettings | None = None,
    given: Path | None = None,
    forget: bool = False,
    reading_command: Sequence[str] = reading.COMMAND,
    limits: ReadLimits = _LIMITS,
    checks: findings.Checks | None = None,
    check_time_limit: float = findings.TIME_LIMIT,
    language_command: tuple[str, ...] = language.COMMAND,
    language_time_limit: float = language.TIME_LIMIT,
    language_wait: float = language.WAIT,
    how_sure: bool | None = None,
    files_command: tuple[str, ...] = files.COMMAND,
    files_time_limit: float = downloads.TIME_LIMIT,
    web: Path = WEB,
    samples: Path = SAMPLES,
    opened: Files | None = None,
    say: Callable[[str], None] = lambda line: None,
    stopping: Callable[[], bool] = lambda: False,
    local: Local | None = None,
) -> ASGIApp:
    """The server of one start of the app, at ``port``, whose key is ``token``,
    holding the samples, the documents kept under ``folder``, and the document and
    result of ``opened``, if given. What a person puts in is kept there too.

    A document that is taken in is read with ``settings``, or else with the
    defaults for ``engine``; ``given`` is one to take in as it starts. ``forget``
    says that ``folder`` is removed when the app stops. ``local`` is the local
    engine that the app may start, the one of ``avikala setup`` by default.
    ``say`` is told why a document was not opened, and why a check did not run.
    Once ``stopping`` answers true, pictures still waiting to be drawn are not.
    ``checks`` are the app's own unless given."""
    page_of_app = page_files(web, opened=opened is not None, forget=forget)
    settings = settings or engines.read_settings(engine, {}, {})
    config = settings.config
    max_bytes = config.documents.max_document_bytes
    max_pages = config.documents.max_pages
    pictures = Pictures(max_bytes=max_bytes, max_pages=max_pages, stopping=stopping)
    own = engines.LocalEngine(engine, settings, local)
    checker = findings.Checker(
        checks or findings.checks(), time_limit=check_time_limit, say=say
    )
    letters = language.LanguageCheck(
        version=version("avikala-app"),
        command=language_command,
        time_limit=language_time_limit,
        wait=language_wait,
        how_sure=findings.asks_how_sure(config.recognition.profile)
        if how_sure is None
        else how_sure,
        say=say,
    )
    library = Library(
        Keep(folder),
        pictures,
        settings,
        engine,
        own,
        say=say,
        checker=checker,
        letters=letters,
        version=version("avikala-app"),
        command=reading_command,
        limits=limits,
    )
    if given is not None:
        library.expect(given)
    result: Opened | None = None
    if opened is not None:
        result = Opened(
            opened,
            pictures,
            checker,
            letters,
            max_document_bytes=max_bytes,
            max_pages=max_pages,
            max_result_bytes=MAX_RESULT_BYTES,
            say=say,
        )
    sources = _Sources(result, library, recordings(samples))
    page_limits = Limits(
        document_bytes=max_bytes, pages=max_pages, result_bytes=MAX_RESULT_BYTES
    )
    app_version = version("avikala-app")

    async def answers() -> tuple[engines.Readiness, Literal[True] | None]:
        """Whether an engine is there, and whether the app is to start one."""
        if own.state == "starting":
            return "starting", None
        if (running := own.address()) is not None:
            return await engines.probe(running), None
        found = await engines.probe(engine, settings.config.engine.model)
        if own.installed and found not in ("ready", "starting"):
            return "none", True
        return found, None

    async def state(request: Request) -> Response:
        engine_state, starts_itself = await answers()
        found = State(
            version=app_version,
            limits=page_limits,
            keeps="until_stopped" if forget else "until_deleted",
            engine=Engine(
                state=engine_state,
                starts_itself=starts_itself,
                host=engine.host,
                on_this_computer=engine.on_this_computer,
                command=own.command(),
                command_download_bytes=own.download_bytes(),
            ),
        )
        return JSONResponse(found.model_dump(mode="json", exclude_none=True))

    async def where(request: Request) -> Response:
        # Said from what the app was started with: nothing is asked of an engine
        # as a document is looked at.
        found = EngineAt(host=engine.host, on_this_computer=engine.on_this_computer)
        return JSONResponse(found.model_dump(mode="json"))

    async def page(request: Request) -> Response:
        # The path the guard decided on, not one read out of the URL again.
        found = page_of_app.get(request.scope["path"])
        if found is None:
            return JSONResponse({"error": "there is no such thing here"}, 404)
        content, kind = found
        return Response(content, media_type=kind)

    changes = corrections.Corrections(Keep(folder))
    taking = downloads.Downloads(
        sources,
        changes,
        say=say,
        document_bytes=max_bytes,
        pages=max_pages,
        time_limit=files_time_limit,
        command=files_command,
    )

    async def holds_changes(document: Kept) -> bool:
        return await corrections.held_back(document, changes) is not None

    library.holds_changes = holds_changes
    routes = [
        Route("/api/state", state),
        Route("/api/engine", where),
        *documents.routes(sources, library, changes),
        *corrections.routes(
            sources, changes, deleted=library.deleted.__contains__, say=say
        ),
        *downloads.routes(taking),
        Route("/{path:path}", page),
    ]

    @contextlib.asynccontextmanager
    async def lifespan(started: Starlette) -> AsyncGenerator[None]:
        # Opened as the server starts, so that it is ready when the page asks.
        opening = None if result is None else result.start()
        await library.start()
        try:
            yield
        finally:
            if opening is not None:
                opening.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await opening
            if result is not None:
                await result.close()
            await library.close()
            await own.close()
            await pictures.close()
            await checker.close()
            await letters.close()
            await taking.close()

    made = Starlette(routes=routes, lifespan=lifespan)
    return AnswerHeaders(Guard(made, port=port, token=token, public=page_of_app))


def listen(port: int) -> socket.socket:
    """A socket listening on this computer's loopback at ``port``, or at a free
    one if 0; ``OSError`` if it cannot be had."""
    return socket.create_server((HOST, port))


class _Protocol(H11Protocol):
    """Keeps the idle time running for what arrives after an answer.

    A request that is refused is answered before its body is read. uvicorn stops
    the idle time of a connection when bytes arrive and starts it again only when
    an answer ends, so more of that body left the connection open for as long as
    the client said nothing, and for good where its going did not arrive.
    """

    def data_received(self, data: bytes) -> None:
        super().data_received(data)
        # There is no cycle before the first request.
        answered = bool(self.cycle) and self.cycle.response_complete
        if (
            answered
            and self.timeout_keep_alive_task is None
            and not self.transport.is_closing()
        ):
            self.timeout_keep_alive_task = self.loop.call_later(
                self.timeout_keep_alive, self.timeout_keep_alive_handler
            )


def config(app: ASGIApp) -> uvicorn.Config:
    return uvicorn.Config(
        app,
        # No line for each request: nothing of a request is logged.
        access_log=False,
        log_level="warning",
        server_header=False,
        http=_Protocol,
        # Nothing stands between the browser and the server whose word to take.
        proxy_headers=False,
        ws="none",
        lifespan="on",
        # Requests that are still open at Ctrl-C are not waited for long.
        timeout_graceful_shutdown=2,
    )
