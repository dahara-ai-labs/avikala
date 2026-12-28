"""``avikala-mcp`` in the local mode with a stand-in engine, to start as a
process of its own, and the layout detector that takes the model's place in
tests."""

import os
from collections.abc import Sequence
from functools import partial

from avikala.pipeline.documents import PageImage
from avikala.pipeline.layout import LayoutDetector, Region
from avikala_mcp.cli import main
from local_engine_support import load

# What `dumped` writes of the stand-in engine, and the kind of layout detector.
LOCAL_VARIABLE = "AVIKALA_TEST_LOCAL"
LAYOUT_VARIABLE = "AVIKALA_TEST_LAYOUT"


class _Layout:
    """One paragraph over each page; with ``kind`` ``"noisy"`` it writes to
    standard output as it detects."""

    def __init__(self, kind: str) -> None:
        self._kind = kind

    def detect(self, page_image: PageImage) -> Sequence[Region]:
        if self._kind == "noisy":
            print("noise of Python", flush=True)
            os.write(1, b"noise of a library\n")
        width, height = page_image.image.size
        return [Region(label="text", box=(0, 0, width, height), score=0.9, order=0)]


def stand_in_layout(kind: str) -> LayoutDetector:
    return _Layout(kind)


if __name__ == "__main__":
    from avikala_mcp._reader_posix import open_engine_reader

    local = load(os.environ[LOCAL_VARIABLE])
    layout = stand_in_layout(os.environ.get(LAYOUT_VARIABLE, ""))
    main(open_reader=partial(open_engine_reader, local, layout))
