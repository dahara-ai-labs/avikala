"""The calls about documents: the list, a document, its pages and their pictures;
and those that take one in, stop its reading, read it again and delete it.

A document is looked up by the ID in the address among those the app holds, and a
page by its number, so that no part of a request is ever part of a path."""

import asyncio
import urllib.parse
from collections.abc import Awaitable, Callable, Mapping

from pydantic import ValidationError
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from avikala_app import language
from avikala_app.corrections import Corrections, held_back, listed_with
from avikala_app.keep import NotKeptError
from avikala_app.shapes import (
    Chosen,
    Documents,
    Error,
    HeldBack,
    Languages,
    Listed,
    Shape,
    Taken,
)
from avikala_app.sources import PictureError, Source
from avikala_app.sources.library import (
    MAX_NAME,
    ElsewhereError,
    Kept,
    Library,
    RefusedError,
    StaleError,
)
from avikala_app.sources.opened import Opened

# Wider than any page is drawn (the pipeline's long side), so any more is a mistake.
_MAX_WIDTH = 10_000
# A choice of a language is a few characters.
_MAX_CHOSEN = 1024


def _answer(shape: Shape) -> Response:
    # Written as JSON at once: a page of a large result is many megabytes.
    return Response(
        shape.model_dump_json(exclude_none=True), media_type="application/json"
    )


def _missing() -> Response:
    return JSONResponse({"error": "there is no such thing here"}, 404)


def _count(value: str, at_least: int, digits: int = 9) -> int | None:
    """``value`` as a whole number of at least ``at_least`` and at most ``digits``
    digits, or ``None``."""
    if not (value.isascii() and value.isdigit() and len(value) <= digits):
        return None
    return int(value) if int(value) >= at_least else None


def _page_number(request: Request) -> int | None:
    """The page named in the address, or ``None`` where it names none."""
    return _count(request.path_params["number"], 1)


def _not_taken(status: int, error: Error) -> Response:
    said = error.model_dump(mode="json", exclude_none=True)
    return JSONResponse({"error": said}, status)


def _length(request: Request) -> int | None:
    """What the request says its body holds."""
    value = request.headers.get("content-length", "")
    return int(value) if value.isascii() and value.isdigit() else None


async def _chosen(request: Request) -> language.Choice | None:
    """What the request says of a language; ``None`` where it is not that."""
    received = bytearray()
    async for chunk in request.stream():
        received += chunk
        if len(received) > _MAX_CHOSEN:
            return None
    try:
        said = Chosen.model_validate_json(bytes(received), strict=True)
        return language.made_at_the_document(said)
    except (ValidationError, ValueError):
        return None


def _not_chosen() -> Response:
    return JSONResponse({"error": "that names no language"}, 422)


def _languages(sources: Mapping[str, Source], library: Library) -> list[Route]:
    """The calls about languages: what can be named, and what is named."""

    async def listed(request: Request) -> Response:
        last = library.last_chosen()
        chosen = None
        if last is not None:
            chosen = Chosen(
                language=last.language, several=True if last.several else None
            )
        return _answer(Languages(languages=language.entries(), last=chosen))

    async def keep_last(request: Request) -> Response:
        choice = await _chosen(request)
        if choice is None:
            return _not_chosen()
        try:
            library.keep_last(choice)
        except NotKeptError as error:
            return JSONResponse({"error": str(error)}, 507)
        return Response(status_code=204)

    async def choose(request: Request) -> Response:
        source = sources.get(request.path_params["document"])
        if not isinstance(source, Kept | Opened):
            return _missing()
        choice = await _chosen(request)
        if choice is None:
            return _not_chosen()
        try:
            if isinstance(source, Opened):
                await source.choose(choice)
            else:
                await library.choose(source, choice)
        except KeyError:
            return _missing()
        except ElsewhereError:
            return _elsewhere()
        except NotKeptError as error:
            return JSONResponse({"error": str(error)}, 507)
        return Response(status_code=204)

    return [
        Route("/api/languages", listed),
        Route("/api/languages", keep_last, methods=["PUT"]),
        Route("/api/documents/{document}/language", choose, methods=["PUT"]),
    ]


def _changes(library: Library, corrections: Corrections) -> list[Route]:
    """The calls that change what is kept."""

    async def take(request: Request) -> Response:
        given = request.headers.get("x-document-name", "")
        name = urllib.parse.unquote(given, errors="replace")[:MAX_NAME] or "document"
        said = language.as_given(
            request.headers.get("x-document-language"),
            request.headers.get("x-document-language-remembered") == "1",
        )
        # The documents of which the page holds a change that is not saved.
        unsaved = frozenset(request.headers.get("x-document-unsaved", "").split(","))
        try:
            id_ = await library.take(
                request.stream(), name, _length(request), unsaved=unsaved, said=said
            )
        except RefusedError as refused:
            return _not_taken(refused.status, refused.error)
        except ClientDisconnect:
            return JSONResponse({"error": "the document did not arrive"}, 400)
        # Said where the app waits with a new reading until the person says so.
        found = library.get(id_)
        held = None
        if (
            isinstance(found, Kept)
            and found.state in ("stopped", "failed")
            and not found.kept_whole()
        ):
            held = await held_back(found, corrections)
            if held is None and id_ in unsaved:
                held = HeldBack(changed=0, left=0)
        taken = Taken(id=id_, held=held)
        return JSONResponse(taken.model_dump(mode="json", exclude_none=True), 201)

    def change(
        done: Callable[[Kept], Awaitable[None]], status: int
    ) -> Callable[[Request], Awaitable[Response]]:
        async def call(request: Request) -> Response:
            found = library.get(request.path_params["document"])
            if not isinstance(found, Kept):
                return _missing()
            try:
                await done(found)
            except ElsewhereError:
                return _elsewhere()
            except StaleError:
                return JSONResponse({"error": "it was read anew since"}, 412)
            except NotKeptError as error:
                return JSONResponse({"error": str(error)}, 507)
            return Response(status_code=status)

        return call

    deleted = change(library.delete, 204)

    async def delete(request: Request) -> Response:
        found = library.get(request.path_params["document"])
        if found is not None and not isinstance(found, Kept) and library.dismiss():
            return Response(status_code=204)
        return await deleted(request)

    async def delete_all(request: Request) -> Response:
        try:
            await library.delete_all()
        except ElsewhereError:
            return _elsewhere()
        except NotKeptError as error:
            return JSONResponse({"error": str(error)}, 507)
        return Response(status_code=204)

    async def read_again(request: Request) -> Response:
        meant = request.query_params.get("reading")
        again = change(lambda found: library.read_again(found, meant), 202)
        return await again(request)

    one = "/api/documents/{document}"
    return [
        Route("/api/documents", take, methods=["POST"]),
        Route("/api/documents", delete_all, methods=["DELETE"]),
        Route(one, delete, methods=["DELETE"]),
        Route(one + "/stop", change(library.stop, 200), methods=["POST"]),
        Route(one + "/read", read_again, methods=["POST"]),
    ]


def _elsewhere() -> Response:
    said = "another copy of the app on this computer is reading it"
    return JSONResponse({"error": said}, 409)


def routes(
    sources: Mapping[str, Source], library: Library, corrections: Corrections
) -> list[Route]:
    async def one_listed(source: Source) -> Listed:
        found = await source.listed()
        # What is being read is of a reading that nothing was changed in yet.
        if found.state in ("opening", "waiting", "reading"):
            return found
        # As it was read is made up of every page: of a document of the app's own,
        # only where something is kept that is to be told of it.
        if isinstance(source, Kept) and not corrections.any_of(source.key):
            return found
        read = await source.as_read()
        if read is not None:
            return await asyncio.to_thread(listed_with, found, read, corrections)
        if not isinstance(source, Kept) or not source.nothing_read():
            return found
        # A reading with no result has none of what was changed of an earlier one.
        behind = await asyncio.to_thread(corrections.behind, source.key, None)
        return found.model_copy(update={"earlier": True}) if behind else found

    async def listed(request: Request) -> Response:
        # Together, so that the list waits for checks no longer than for one.
        all_listed = await asyncio.gather(
            *(one_listed(one) for one in [*sources.values()])
        )
        # One that was taken in again is there.
        gone = sorted(library.deleted - set(sources))
        return _answer(Documents(documents=list(all_listed), deleted=gone or None))

    async def document(request: Request) -> Response:
        source = sources.get(request.path_params["document"])
        if source is None:
            return _missing()
        # A revision of a document read here counts from the milliseconds of a
        # clock.
        since = _count(request.query_params.get("since", "0"), 0, 15)
        if since is None:
            return JSONResponse({"error": "since is a revision"}, 400)
        found = await source.document(since)
        if found.given_again and isinstance(source, Kept):
            # Said once: opened again, it is a document like any other.
            source.given_again = False
        return _answer(found)

    async def page(request: Request) -> Response:
        source = sources.get(request.path_params["document"])
        number = _page_number(request)
        found = None
        if source is not None and number is not None:
            found = await source.page(number)
        return _missing() if found is None else _answer(found)

    async def picture(request: Request) -> Response:
        source = sources.get(request.path_params["document"])
        number = _page_number(request)
        if source is None or number is None:
            return _missing()
        width = None
        if "width" in request.query_params:
            width = _count(request.query_params["width"], 1)
            if width is None or width > _MAX_WIDTH:
                return JSONResponse({"error": "width is a number of pixels"}, 400)

        async def wanted() -> bool:
            return not await request.is_disconnected()

        again = request.query_params.get("again") == "1"
        try:
            found = await source.picture(number, width, wanted, again)
        except PictureError as error:
            status = {"failed": 500, "dropped": 503}.get(error.reason, 410)
            return JSONResponse({"error": error.reason}, status)
        if found is None:
            return _missing()
        return Response(found.content, media_type=found.media_type)

    one = "/api/documents/{document}"
    return [
        Route("/api/documents", listed),
        Route(one, document),
        Route(one + "/pages/{number}", page),
        Route(one + "/pages/{number}/image", picture),
        *_changes(library, corrections),
        *_languages(sources, library),
    ]
