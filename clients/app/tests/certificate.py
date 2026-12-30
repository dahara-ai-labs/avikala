"""A made-up certificate with pictures, for the tests of pictures: a logo in the
page's header, an emblem in its footer and a photograph in its body, each a plain
block of one colour drawn by code."""

from pathlib import Path
from typing import Any

from opened_support import element, files, pdf

LOGO, PHOTO, EMBLEM = (204, 34, 34), (34, 136, 68), (34, 68, 204)
# Where each stands, as fractions of the page, and in the order they are read in.
BOXES = {
    "logo": [0.75, 0.03, 0.9, 0.1],
    "photo": [0.1, 0.2, 0.35, 0.45],
    "emblem": [0.4, 0.9, 0.6, 0.97],
}
_COLOURS = {"logo": LOGO, "photo": PHOTO, "emblem": EMBLEM}
_WIDTH, _HEIGHT = 595, 842


def _page() -> str:
    drawn: list[str] = []
    for name, (x0, top, x1, bottom) in BOXES.items():
        red, green, blue = (part / 255 for part in _COLOURS[name])
        drawn.append(
            f"{red:.3f} {green:.3f} {blue:.3f} rg {x0 * _WIDTH:.1f} "
            f"{(1 - bottom) * _HEIGHT:.1f} {(x1 - x0) * _WIDTH:.1f} "
            f"{(bottom - top) * _HEIGHT:.1f} re f"
        )
    return f"/MediaBox [0 0 {_WIDTH} {_HEIGHT}]\n%%\n" + " ".join(drawn)


def parts(page: int = 1) -> list[dict[str, Any]]:
    """The elements of a page of the certificate."""
    of = [
        ("page_header", "header_image", BOXES["logo"], ""),
        ("title", "doc_title", [0.2, 0.12, 0.8, 0.16], "Specimen certificate"),
        ("figure", "image", BOXES["photo"], ""),
        ("paragraph", "text", [0.1, 0.5, 0.9, 0.55], "Awarded to nobody at all."),
        ("page_footer", "footer_image", BOXES["emblem"], ""),
    ]
    return [
        element(
            number,
            page,
            type=kind,
            layout_label=label,
            bounding_box=box,
            text=text,
        )
        for number, (kind, label, box, text) in enumerate(of, 1)
    ]


def document(pages: int = 1) -> bytes:
    """The certificate as a PDF of ``pages`` pages."""
    return pdf([_page()] * pages)


def certificate(
    folder: Path, pages: int = 1, name: str = "certificate.pdf"
) -> tuple[Path, Path]:
    """The document and its result, written in ``folder``."""
    found = [one for page in range(1, pages + 1) for one in parts(page)]
    return files(folder, document(pages), found, name)
