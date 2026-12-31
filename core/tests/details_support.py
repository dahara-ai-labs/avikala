"""Results made up for the tests of details."""

from collections.abc import Sequence
from typing import cast

from avikala.pipeline.details import Detail, Details, find_details
from avikala.result import Result

Block = str | tuple[str, str]
"""The text of a paragraph, or the type of an element and its text."""

FAILED = ("failed", "")


def result_of(*blocks: Block | Sequence[Block], version: str = "1.1.0") -> Result:
    """A result with a page for each argument: one block, or a list of them. A
    ``failed`` element was not read, a ``chart`` is a figure, a table is HTML
    and a formula is LaTeX."""
    pages: list[dict[str, object]] = []
    elements: list[dict[str, object]] = []
    for number, page in enumerate(blocks, start=1):
        pages.append({"number": number, "width": 9, "height": 9, "unit": "pixel"})
        held: Sequence[Block] = (
            page if isinstance(page, list) else [cast("Block", page)]
        )
        for place, block in enumerate(held, start=1):
            kind, text = ("paragraph", block) if isinstance(block, str) else block
            element: dict[str, object] = {
                "id": f"p{number}-{place}",
                "type": kind,
                "page": number,
                "bounding_box": (0.1, 0.1, 0.9, 0.2),
                "reading_order": len(elements),
                "status": "succeeded",
                "text": text,
            }
            if kind == "table":
                element["text_format"] = "html"
            if kind == "formula":
                element["text_format"] = "latex"
            if kind == "failed":
                del element["text"]
                element |= {
                    "type": "paragraph",
                    "status": "failed",
                    "error": {"message": "not read"},
                }
            if kind == "chart":
                element |= {"type": "figure", "layout_label": "chart"}
            if kind == "header_image":
                element |= {"type": "page_header", "layout_label": "header_image"}
            elements.append(element)
    return Result.model_validate(
        {
            "schema_version": version,
            "pages": pages,
            "markdown": "",
            "elements": elements,
        },
        strict=False,
    )


# The kinds that are facts of the text as a whole, not things it states.
def stated(found: Details) -> list[Detail]:
    """The details that the document states, the script of each part apart."""
    return [one for one in found.details if one.kind != "script"]


def details_of(*blocks: Block | Sequence[Block]) -> list[Detail]:
    return stated(find_details(result_of(*blocks)))


def said(text: str) -> list[tuple[str, str, str | int | None]]:
    """The kind, mark and value of each detail of a paragraph of ``text``."""
    return [(one.kind, one.mark.value, one.value) for one in details_of(text)]


def dates_said(text: str) -> list[str | tuple[str, ...]]:
    """The value of each date of ``text``, or its readings."""
    return [
        one.value if isinstance(one.value, str) else one.readings
        for one in details_of(text)
        if one.kind == "date"
    ]


def fits(check: str, digits: str) -> str:
    """``digits`` with the one that ``check`` takes added."""
    from avikala.pipeline import check_digits

    taken = getattr(check_digits, f"{check}_fits")
    return next(digits + d for d in "0123456789" if taken(digits + d))
