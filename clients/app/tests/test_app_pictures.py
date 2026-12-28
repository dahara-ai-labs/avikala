"""The process that opens documents and draws their pages (C305, C306): what it
answers, here in the test's own process, and what the server makes of a process
that does not answer."""

import asyncio
import hashlib
import os
import sys
import time
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from avikala.pipeline.documents import open_document
from avikala_app.pictures import NotOpenedError, Pictures, handle
from avikala_app.sources import PictureError
from opened_support import plain_pages


def _named(path: Path) -> str:
    """The SHA-256 of what the file holds, by which the server names a document."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _ask(do: str, path: Path, **more: Any) -> tuple[dict[str, Any], bytes]:
    request = {"do": do, "path": str(path), "max_bytes": 10**7, "max_pages": 500}
    return handle({"sha256": _named(path), **request, **more})


@pytest.fixture
def document(tmp_path: Path) -> Path:
    path = tmp_path / "document.pdf"
    path.write_bytes(plain_pages(2))
    return path


def test_it_opens_a_document_and_draws_its_pages(document: Path) -> None:
    opened, _ = _ask("open", document)
    answer, jpeg = _ask(
        "picture", document, sha256=opened["sha256"], number=2, width=400
    )

    assert [page["width"] for page in opened["pages"]] == [595, 595]
    assert answer == {}
    drawn = Image.open(BytesIO(jpeg))
    assert (drawn.format, drawn.size) == ("JPEG", (400, 566))


def test_at_full_width_it_is_the_picture_that_layout_detection_saw(
    document: Path,
) -> None:
    opened, _ = _ask("open", document)
    _, jpeg = _ask("picture", document, sha256=opened["sha256"], number=1, width=None)

    seen = open_document(document.read_bytes()).render(1).image
    written = BytesIO()
    seen.save(written, "JPEG", quality=90, subsampling=0)
    assert jpeg == written.getvalue()


def test_a_file_that_is_another_or_gone_is_not_drawn(document: Path) -> None:
    opened, _ = _ask("open", document)
    request = {"sha256": opened["sha256"], "number": 1, "width": None}

    document.write_bytes(plain_pages(1))
    assert _ask("picture", document, **request)[0] == {"refused": "changed"}
    os.truncate(document, 10**7 + 1)
    assert _ask("picture", document, **request)[0]["refused"] == "changed"
    document.unlink()
    assert _ask("picture", document, **request)[0]["refused"] == "gone"
    assert _ask("open", document)[0]["refused"] == "unreadable_document"


def test_it_opens_only_the_content_it_is_named_for(document: Path) -> None:
    """A file replaced since it was named is not opened at all, by a process that
    has served the content before it."""
    named = _named(document)
    document.write_bytes(b"words")

    for do in ("open", "picture"):
        answer, _ = _ask(do, document, sha256=named, number=1, width=None)

        assert answer["refused"] == ("processing_failed" if do == "open" else "changed")


def test_what_it_refuses_it_names(tmp_path: Path) -> None:
    large = tmp_path / "large.pdf"
    large.write_bytes(b"")
    os.truncate(large, 10**7 + 1)
    text = tmp_path / "text.pdf"
    text.write_bytes(b"words")

    assert _ask("open", large)[0] == {
        "refused": "document_too_large",
        "message": "",
        "size": 10**7 + 1,
    }
    assert _ask("open", text)[0]["refused"] == "unsupported_document_type"


def test_a_process_that_cannot_be_asked_refuses_the_document_alone(
    document: Path, tmp_path: Path
) -> None:
    async def asked() -> tuple[str, str]:
        program = str(tmp_path / "no-such-program")
        pictures = Pictures([program], max_bytes=1, max_pages=1)
        with pytest.raises(NotOpenedError) as refused:
            await pictures.open(document)
        with pytest.raises(PictureError) as failed:
            await pictures.draw(document, "0" * 64, 1, None)
        await pictures.close()
        return refused.value.code, failed.value.reason

    assert asyncio.run(asked()) == ("processing_failed", "failed")


# A drawing process that notes each page it is asked to draw, hangs on page 2 and
# dies on page 3.
_FAILING = """
import os
import time

from avikala_app.pictures import handle
from avikala_app.processes import serve


def noting(request):
    if request["do"] == "picture":
        with open({log!r}, "a", encoding="ascii") as log:
            log.write(f"{{request['number']}}\\n")
        if request["number"] == 2:
            time.sleep(60)
        if request["number"] == 3:
            os._exit(9)
    return handle(request)


serve(noting)
"""


def test_a_page_that_failed_the_process_is_refused_at_once_from_then_on(
    tmp_path: Path,
) -> None:
    program = tmp_path / "failing.py"
    log = tmp_path / "asked"
    program.write_text(_FAILING.format(log=str(log)), encoding="utf-8")
    first, other = tmp_path / "first.pdf", tmp_path / "other.pdf"
    first.write_bytes(plain_pages(3))
    other.write_bytes(plain_pages(4))

    async def asked() -> list[str]:
        pictures = Pictures(
            [sys.executable, str(program)],
            max_bytes=10**7,
            max_pages=500,
            time_limit=4,
        )
        hashes = {path: (await pictures.open(path)).sha256 for path in (first, other)}

        async def draw(path: Path, number: int, *, again: bool = False) -> str:
            try:
                await pictures.draw(path, hashes[path], number, 100, again=again)
            except PictureError as error:
                return error.reason
            return "drawn"

        said = [await draw(first, 2), await draw(first, 3)]
        began = time.monotonic()
        said += [await draw(first, 2), await draw(first, 3)]
        assert time.monotonic() - began < 0.5
        said += [await draw(first, 1), await draw(first, 3, again=True)]
        # It is remembered of this document alone.
        said += [await draw(other, 3)]
        await pictures.close()
        return said

    said = asyncio.run(asked())

    assert said == ["failed", "failed", "failed", "failed", "drawn", "failed", "failed"]
    assert log.read_text(encoding="ascii").split() == ["2", "3", "1", "3", "3"]


def test_two_waiting_for_a_page_that_fails_ask_for_it_once(tmp_path: Path) -> None:
    program = tmp_path / "failing.py"
    log = tmp_path / "asked"
    program.write_text(_FAILING.format(log=str(log)), encoding="utf-8")
    document = tmp_path / "document.pdf"
    document.write_bytes(plain_pages(3))

    async def asked() -> None:
        pictures = Pictures(
            [sys.executable, str(program)], max_bytes=10**7, max_pages=500
        )
        sha256 = (await pictures.open(document)).sha256
        both = [pictures.draw(document, sha256, 3, width) for width in (100, 800)]
        failed = await asyncio.gather(*both, return_exceptions=True)
        assert [type(one) for one in failed] == [PictureError, PictureError]
        await pictures.close()

    asyncio.run(asked())

    assert log.read_text(encoding="ascii").split() == ["3"]
