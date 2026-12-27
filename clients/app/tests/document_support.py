"""Documents that the layout model finds parts on, made from the pipeline's own
test page."""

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
