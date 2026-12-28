"""Documents that the layout model finds parts on, made from the pipeline's own
test page."""

import hashlib
import json
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium

CORE = Path(__file__).resolve().parents[3] / "core/tests/documents"

TEXT_PAGE = CORE / "text-page.pdf"
"""One page with a title, a table and text."""

PICTURE = CORE / "text-page.png"
PHOTOGRAPH = CORE / "exif-orientation-6.jpg"


def text_pages(count: int) -> bytes:
    """A PDF of ``count`` pages, each the text page."""
    made = pdfium.PdfDocument.new()
    page = pdfium.PdfDocument(TEXT_PAGE.read_bytes())
    for _ in range(count):
        made.import_pages(page)  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    written = BytesIO()
    made.save(written)  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    made.close()
    page.close()
    return written.getvalue()


# The padding of the standard security handler (PDF 1.7, 7.6.3.3).
_PADDING = bytes.fromhex(
    "28bf4e5e4e758a4164004e56fffa01082e2e00b6d0683e802f0ca9fe6453697a"
)


def _rc4(key: bytes, data: bytes) -> bytes:
    box = list(range(256))
    j = 0
    for i in range(256):
        j = (j + box[i] + key[i % len(key)]) % 256
        box[i], box[j] = box[j], box[i]
    i = j = 0
    out = bytearray()
    for byte in data:
        i = (i + 1) % 256
        j = (j + box[i]) % 256
        box[i], box[j] = box[j], box[i]
        out.append(byte ^ box[(box[i] + box[j]) % 256])
    return bytes(out)


def locked_pdf(password: bytes = b"secret") -> bytes:
    """A PDF of one page that opens only with ``password``: version 1, revision 2
    of the standard security handler, with 40-bit RC4."""
    padded = (password + _PADDING)[:32]
    identifier = hashlib.md5(b"avikala test").digest()  # noqa: S324 - as PDF asks
    permissions = -4
    owner = _rc4(hashlib.md5(padded).digest()[:5], padded)  # noqa: S324
    key = hashlib.md5(  # noqa: S324
        padded + owner + permissions.to_bytes(4, "little", signed=True) + identifier
    ).digest()[:5]
    user = _rc4(key, _PADDING)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
        b"<< /Filter /Standard /V 1 /R 2 /P -4 /O <%s> /U <%s> >>"
        % (owner.hex().encode(), user.hex().encode()),
    ]
    written = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(written))
        written += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(written)
    written += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    written += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    written += (
        b"trailer\n<< /Size %d /Root 1 0 R /Encrypt 4 0 R /ID [<%s><%s>] >>\n"
        b"startxref\n%d\n%%%%EOF\n"
    ) % (len(objects) + 1, identifier.hex().encode(), identifier.hex().encode(), start)
    return bytes(written)


STANDIN_READING = str(Path(__file__).with_name("standin_reading.py"))


def scripted(steps: Sequence[object], pages: bytes | None = None) -> bytes:
    """A document that the stand-in reading process reads by doing ``steps``:
    one page unless ``pages`` is another PDF."""
    content = pages if pages is not None else text_pages(1)
    return content + b"\n%STANDIN:" + json.dumps(steps).encode()


def a_page(number: int, parts: int = 2) -> list[dict[str, object]]:
    """The steps that read page ``number`` of ``parts`` parts."""
    return [
        {"lay": number, "parts": parts},
        *({"read": number, "part": part} for part in range(1, parts + 1)),
        {"done": number},
    ]
