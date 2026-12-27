"""The app's local server: the page's files and the app's interface, on
127.0.0.1 alone and behind the guards of ``guards.py``."""

import socket
from importlib.metadata import version
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp

from slm_ocr.pipeline.documents import DocumentConfig
from slm_ocr_app import documents
from slm_ocr_app import engine as engines
from slm_ocr_app.guards import AnswerHeaders, Guard
from slm_ocr_app.shapes import Engine, Limits, State
from slm_ocr_app.sources import Source
from slm_ocr_app.sources.recording import SAMPLES, recordings

HOST = "127.0.0.1"
"""The one address the server listens on; there is no option for another."""

WEB = Path(__file__).resolve().parent / "web"

# Of a document that is read here: the contract's 10 MiB is the job store's, and
# a scanned report is often larger (question 4 of the milestone 14 breakdown).
MAX_DOCUMENT_BYTES = 100 * 1024**2
# Of a result that is opened from a file.
MAX_RESULT_BYTES = 64 * 1024**2

# The type of each kind of file the page is made of. No other is served.
_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
}
_LICENCE = "LICENSE"


def page_files(web: Path) -> dict[str, tuple[bytes, str]]:
    """The page's files by the path each is served at, read once, so that no path
    of a request is ever looked up on the disk."""
    files: dict[str, tuple[bytes, str]] = {}
    for path in sorted(web.rglob("*")):
        kind = _TYPES[".txt"] if path.name == _LICENCE else _TYPES.get(path.suffix)
        if kind is None or not path.is_file():
            continue
        files[f"/{path.relative_to(web).as_posix()}"] = (path.read_bytes(), kind)
    files["/"] = files["/index.html"]
    return files


def create_app(
    *,
    port: int,
    token: str,
    engine: engines.EngineAddress,
    web: Path = WEB,
    samples: Path = SAMPLES,
) -> ASGIApp:
    """The server of one start of the app, at ``port``, whose key is ``token``."""
    files = page_files(web)
    sources: dict[str, Source] = {one.id: one for one in recordings(samples)}
    limits = Limits(
        document_bytes=MAX_DOCUMENT_BYTES,
        pages=DocumentConfig().max_pages,
        result_bytes=MAX_RESULT_BYTES,
    )
    app_version = version("slm-ocr-app")

    async def state(request: Request) -> Response:
        found = State(
            version=app_version,
            limits=limits,
            engine=Engine(
                state=await engines.probe(engine),
                host=engine.host,
                on_this_computer=engine.on_this_computer,
                command=engines.command(engine),
            ),
        )
        return JSONResponse(found.model_dump(mode="json", exclude_none=True))

    async def page(request: Request) -> Response:
        # The path the guard decided on, not one read out of the URL again.
        found = files.get(request.scope["path"])
        if found is None:
            return JSONResponse({"error": "there is no such thing here"}, 404)
        content, kind = found
        return Response(content, media_type=kind)

    routes = [
        Route("/api/state", state),
        *documents.routes(sources),
        Route("/{path:path}", page),
    ]
    made = Starlette(routes=routes)
    return AnswerHeaders(Guard(made, port=port, token=token, public=files))


def listen(port: int) -> socket.socket:
    """A socket listening on this computer's loopback at ``port``, or at a free
    one if 0; ``OSError`` if it cannot be had."""
    return socket.create_server((HOST, port))


def config(app: ASGIApp) -> uvicorn.Config:
    return uvicorn.Config(
        app,
        # No line for each request: nothing of a request is logged.
        access_log=False,
        log_level="warning",
        server_header=False,
        # Nothing stands between the browser and the server whose word to take.
        proxy_headers=False,
        ws="none",
        lifespan="off",
        # Requests that are still open at Ctrl-C are not waited for long.
        timeout_graceful_shutdown=2,
    )
