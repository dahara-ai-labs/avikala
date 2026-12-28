"""``slm-ocr-mcp``: the server over stdio, and no other transport.

Standard output carries the protocol alone; logs go to standard error. While it
serves, the SDK keeps everything else off standard output: what a library or a
process of the server writes there goes to standard error.
"""

import logging
import os
import sys
from collections.abc import Callable, Sequence

from slm_ocr_mcp.local import Session, open_session
from slm_ocr_mcp.redaction import RedactingFormatter
from slm_ocr_mcp.server import build_server
from slm_ocr_mcp.settings import SettingsError, load_settings


def _configure_logging(secrets: Sequence[str]) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(RedactingFormatter(secrets))
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
    logging.getLogger("slm_ocr_mcp").setLevel(logging.INFO)


def main(open_session: Callable[[], Session] = open_session) -> None:
    """``open_session`` is what the local mode reads with, in tests."""
    try:
        settings = load_settings(os.environ)
    except SettingsError as error:
        print(f"slm-ocr-mcp: {error}", file=sys.stderr)
        raise SystemExit(2) from None
    _configure_logging(settings.secrets)
    build_server(settings, open_session=open_session).run("stdio")
