"""The calls about documents: the list, a document, its pages and their pictures.

A document is looked up by the ID in the address among those the app holds, and a
page by its number, so that no part of a request is ever part of a path."""

import asyncio
from collections.abc import Mapping

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from slm_ocr_app.corrections import Corrections, listed_with
from slm_ocr_app.shapes import Documents, Listed, Shape
from slm_ocr_app.sources import PictureError, Source

# Wider than any page is drawn (the pipeline's long side), so any more is a mistake.
_MAX_WIDTH = 10_000


def _answer(shape: Shape) -> Response:
    # Written as JSON at once: a page of a large result is many megabytes.
    return Response(
        shape.model_dump_json(exclude_none=True), media_type="application/json"
    )


def _missing() -> Response:
    return JSONResponse({"error": "there is no such thing here"}, 404)


def _count(value: str, at_least: int) -> int | None:
    """``value`` as a whole number of at least ``at_least``, or ``None``."""
    if not (value.isascii() and value.isdigit() and len(value) <= 9):
        return None
    return int(value) if int(value) >= at_least else None


def _page_number(request: Request) -> int | None:
    """The page named in the address, or ``None`` where it names none."""
    return _count(request.path_params["number"], 1)


def routes(sources: Mapping[str, Source], corrections: Corrections) -> list[Route]:
    async def one_listed(source: Source) -> Listed:
        found = await source.listed()
        read = await source.as_read()
        if read is None:
            return found
        return await asyncio.to_thread(listed_with, found, read, corrections)

    async def listed(request: Request) -> Response:
        return _answer(
            Documents(documents=[await one_listed(one) for one in sources.values()])
        )

    async def document(request: Request) -> Response:
        source = sources.get(request.path_params["document"])
        if source is None:
            return _missing()
        since = _count(request.query_params.get("since", "0"), 0)
        if since is None:
            return JSONResponse({"error": "since is a revision"}, 400)
        return _answer(await source.document(since))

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
    ]
