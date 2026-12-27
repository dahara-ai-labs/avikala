"""Serves the app's clickable design to this computer alone, and opens it.

    just app-design

It listens on 127.0.0.1 and nowhere else, and sends the policy the app itself will
have (C312), so that the design cannot lean on anything the app may not do. It
differs in one thing: the start page may show the screens in frames of its own.
"""

import argparse
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast

APP = Path(__file__).resolve().parents[1]
"""The design, and the samples beside it."""

HOST = "127.0.0.1"

HEADERS = {
    "Content-Security-Policy": "; ".join(
        [
            "default-src 'none'",
            "script-src 'self'",
            "style-src 'self'",
            "img-src 'self' blob:",
            "font-src 'self'",
            "connect-src 'self'",
            "frame-src 'self'",
            "base-uri 'none'",
            "form-action 'none'",
            "frame-ancestors 'self'",
            "require-trusted-types-for 'script'",
            "trusted-types lit-html",
        ]
    ),
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class Handler(SimpleHTTPRequestHandler):
    """The files of the design and the samples, and no listing of a folder."""

    extensions_map = {  # noqa: RUF012 - as the class it extends has it
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".woff2": "font/woff2",
        ".webp": "image/webp",
    }

    def end_headers(self) -> None:
        for name, value in HEADERS.items():
            self.send_header(name, value)
        super().end_headers()

    def list_directory(self, path: object) -> None:
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Says nothing: the terminal holds the address alone."""


class Server(ThreadingHTTPServer):
    """Takes the calls of the start page, whose four screens all load at once."""

    request_queue_size = 128


def server(port: int = 0) -> Server:
    """The server, bound and not yet serving."""
    return Server((HOST, port), partial(Handler, directory=str(APP)))


def main() -> None:
    parser = argparse.ArgumentParser(description="Open the app's clickable design.")
    parser.add_argument("--port", type=int, default=0, help="any free one if not given")
    parser.add_argument("--no-open", action="store_true", help="only print the address")
    arguments = parser.parse_args()
    with server(cast(int, arguments.port)) as serving:
        address = f"http://{HOST}:{serving.server_port}/design/"
        print(f"{address}  (Ctrl-C to stop)", flush=True)
        if not arguments.no_open:
            webbrowser.open(address)
        try:
            serving.serve_forever()
        except KeyboardInterrupt:
            print()


if __name__ == "__main__":
    main()
