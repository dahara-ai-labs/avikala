"""Documents and results for the tests of an opened result: our own PDFs and
pictures, written here, and results that describe them."""

import json
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image

from slm_ocr.pipeline.documents import open_document


def pdf(pages: Sequence[str]) -> bytes:
    """A PDF with a page for each entry of ``pages``: what its page dictionary
    holds besides its type and parent, then a line ``%%``, then its content
    stream."""
    objects: list[bytes] = []
    kids: list[str] = []
    for page in pages:
        entries, _, content = page.partition("\n%%\n")
        stream = content.encode()
        number = 3 + len(objects)
        kids.append(f"{number} 0 R")
        described = f"<< /Type /Page /Parent 2 0 R {entries} "
        objects.append(f"{described}/Contents {number + 1} 0 R >>".encode())
        objects.append(
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode(),
        *objects,
    ]
    out = BytesIO(b"%PDF-1.7\n")
    out.seek(0, 2)
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    start = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{start}\n%%EOF\n".encode()
    )
    return out.getvalue()


def plain_pages(count: int, width: int = 595, height: int = 842) -> bytes:
    """A PDF of ``count`` pages, each with a grey bar to see it by."""
    page = f"/MediaBox [0 0 {width} {height}]\n%%\n0.6 g 60 {height - 90} 200 12 re f"
    return pdf([page] * count)


def element(number: int, page: int = 1, /, **fields: Any) -> dict[str, Any]:
    """An element of a result, read unless ``fields`` say otherwise."""
    made = {
        "id": f"p{page}-{number}",
        "type": "paragraph",
        "page": page,
        "bounding_box": [0.1, 0.05 + 0.1 * (number % 9), 0.9, 0.1 + 0.1 * (number % 9)],
        "reading_order": page * 1000 + number,
        "status": "succeeded",
        "text": f"Paragraph {number} of page {page}.",
        **fields,
    }
    if made["status"] == "failed":
        made.pop("text")
        made.setdefault("error", {"message": "the engine did not answer in time"})
    return made


def result_of(document: bytes, elements: Sequence[dict[str, Any]]) -> bytes:
    """A ``result.v1`` of ``document``, with these elements."""
    pages = [
        {
            "number": page.number,
            "width": page.width,
            "height": page.height,
            "unit": page.unit.value,
        }
        for page in open_document(document).pages
    ]
    return json.dumps(
        {
            "schema_version": "1.0.0",
            "pages": pages,
            "markdown": "",
            "elements": list(elements),
        }
    ).encode()


def files(
    folder: Path,
    document: bytes,
    elements: Sequence[dict[str, Any]],
    name: str = "statement.pdf",
) -> tuple[Path, Path]:
    """The document and its result, written in ``folder``."""
    written = folder / name
    written.write_bytes(document)
    result = folder / "result.json"
    result.write_bytes(result_of(document, elements))
    return written, result


def picture(content: bytes) -> Image.Image:
    return Image.open(BytesIO(content))
