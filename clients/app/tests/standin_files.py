"""The process that makes the app's files, in which every page after the first
takes for ever to draw: for the tests of the app's limit on it."""

import time
from typing import Any

from avikala.pipeline.documents import Document
from avikala_app import files

_render = Document.render


def _slow(self: Document, number: int, *args: Any, **kwargs: Any) -> Any:
    if number > 1:
        time.sleep(600)
    return _render(self, number, *args, **kwargs)


Document.render = _slow
files.main()
