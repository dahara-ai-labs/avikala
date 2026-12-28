"""``avikala-mcp``: the server over stdio, and no other transport.

Standard output carries the protocol alone; logs go to standard error. While it
serves, the SDK keeps everything else off standard output: what a library or a
process of the server writes there goes to standard error.
"""

import logging
import os
import signal
import sys
from collections.abc import Sequence

from avikala_mcp.local import OpenReader, open_reader
from avikala_mcp.old_settings import old_settings_line
from avikala_mcp.redaction import RedactingFormatter
from avikala_mcp.server import build_server
from avikala_mcp.settings import SettingsError, load_settings


def _configure_logging(secrets: Sequence[str]) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(RedactingFormatter(secrets))
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
    logging.getLogger("avikala_mcp").setLevel(logging.INFO)


def _end_at_once_on_a_signal() -> None:
    """Have SIGINT and SIGTERM end the process where it stands. In the local mode
    an orderly end can wait on the SDK's reading of standard input, with the
    engine still running; the engine's supervisor sees the process go."""
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, signal.SIG_DFL)


def main(open_reader: OpenReader = open_reader) -> None:
    """``open_reader`` is what the local mode reads with, in tests."""
    if line := old_settings_line(os.environ):
        print(f"avikala-mcp: {line}", file=sys.stderr)
    try:
        settings = load_settings(os.environ)
    except SettingsError as error:
        print(f"avikala-mcp: {error}", file=sys.stderr)
        raise SystemExit(2) from None
    _configure_logging(settings.secrets)
    if settings.url is None:
        _end_at_once_on_a_signal()
    build_server(settings, open_reader=open_reader).run("stdio")
