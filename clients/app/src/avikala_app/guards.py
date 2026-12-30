"""What every request passes, and what every answer carries (C312, C313).

The server listens on this computer alone, but a web page can ask a browser to
call it: a page of another site, one that points its own name at this computer,
or one served on another port. So each request names the app's own address in
``Host``, and each call but for the page's own files comes from the app's own
page, if from a browser, and carries the token of this start of the app.
"""

import secrets
from collections.abc import Collection

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
    "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'; require-trusted-types-for 'script'; "
    "trusted-types lit-html"
)
"""The content security policy. lit-html's is the one policy by which a string
may become markup, and only its own templates pass through it."""

ANSWER_HEADERS = {
    "Content-Security-Policy": POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    # No document is left in the browser's cache.
    "Cache-Control": "no-store",
}


class AnswerHeaders:
    """Puts ``ANSWER_HEADERS`` on every answer, a refusal and an error too."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in ANSWER_HEADERS.items():
                    headers[name] = value
            await send(message)

        await self._app(scope, receive, with_headers)


class Guard:
    """Refuses a request before it reaches the app.

    ``public`` holds the paths of the page's own files, which anybody on the
    computer may read: they hold nothing. Everything else needs the token.
    """

    def __init__(
        self, app: ASGIApp, *, port: int, token: str, public: Collection[str]
    ) -> None:
        self._app = app
        self._host = f"127.0.0.1:{port}"
        self._origin = f"http://{self._host}"
        self._authorization = f"Bearer {token}".encode()
        self._public = frozenset(public)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)  # The server's own start and end.
            return
        if scope["type"] != "http":
            return  # There is no web socket.
        refused = self._refused(scope)
        if refused is None:
            await self._app(scope, receive, send)
            return
        status, why = refused
        await JSONResponse({"error": why}, status)(scope, receive, send)

    def _refused(self, scope: Scope) -> tuple[int, str] | None:
        headers = Headers(scope=scope)
        if headers.getlist("host") != [self._host]:
            return 421, "not the app's address"
        if scope["method"] in ("GET", "HEAD") and scope["path"] in self._public:
            return None
        if any(origin != self._origin for origin in headers.getlist("origin")):
            return 403, "not from the app's own page"
        sites = headers.getlist("sec-fetch-site")
        if any(site != "same-origin" for site in sites):
            return 403, "not from the app's own page"
        given = headers.getlist("authorization")
        # Compared in a time that says nothing about where they differ. Headers
        # are read as latin-1, and so are written back here.
        if len(given) != 1 or not secrets.compare_digest(
            given[0].encode("latin-1"), self._authorization
        ):
            return 401, (
                "This page has no key of this run of the app, as after it was "
                "started again. Paste the address that the app printed into this tab."
            )
        return None
