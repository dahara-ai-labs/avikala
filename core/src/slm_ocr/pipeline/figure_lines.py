"""The lines that say in the Markdown where a figure stands.

A reader of the Markdown alone, a person or a program that passes it to a
language model, would not know that a picture was there. So each figure has a
line in its place in the reading order, which says that its content was not read.
Where lettering was read in it, a line before the lettering says so and a line
after it ends it.

Every word of the lines is here, and the pattern that finds them is made of the
same words. A line holds nothing of the document: its kind is the layout label's,
and its ID and page are the element's. ``docs/pipeline.md`` says what each means.
"""

import re
from collections.abc import Iterable

from slm_ocr.result import Element, ElementType

NOT_READ = "content not read"
LETTERING_FOLLOWS = "content not read, the text that follows is its lettering"
READING_FAILED = "content not read, reading it failed"
END_OF_LETTERING = "end of its lettering"

# What a figure is called by its layout label; any other is a figure.
_KINDS = {"chart": "Chart", "seal": "Seal"}
_OTHER_KIND = "Figure"
_EVERY_KIND = "|".join((_OTHER_KIND, *_KINDS.values()))
_STATES = "|".join((NOT_READ, LETTERING_FOLLOWS, READING_FAILED, END_OF_LETTERING))

FIGURE_LINE = (
    rf"^\[({_EVERY_KIND}) (p([0-9]+)-[0-9]+) on page \3: ({_STATES})\]"
    r"(?:\([^()\s]*\))?$"
)
"""What finds the lines, with ``re.MULTILINE``: the kind, the element's ID, the
page and what the line says. The part in parentheses is for a link."""

SMALLEST_NAMED_IMAGE = 0.0025
"""The share of the page under which an ``image`` with no lettering and no caption
is taken for a decoration and not named."""

# The bracket that opens what a reader could take for a line, or a character
# reference for it, anywhere in recognised text.
_LOOKALIKE = re.compile(
    r"(\[|&#0*91;|&#[xX]0*5[bB];|&lsqb;|&lbrack;)"
    rf"(?=(?:{_EVERY_KIND})\s+p[0-9]+-[0-9]+\s+on\s+page\s+[0-9])"
)


def figure_line(element: Element, state: str) -> str:
    """The line of the figure ``element`` that says ``state``."""
    kind = _KINDS.get(element.layout_label or "", _OTHER_KIND)
    return f"[{kind} {element.id} on page {element.page}: {state}]"


def defused(markdown: str) -> tuple[str, int]:
    """``markdown`` of recognised text with a space after the bracket of anything
    that could be taken for a figure line, and how many got one."""
    return _LOOKALIKE.subn(r"\1 ", markdown)


def is_decoration(element: Element, neighbours: Iterable[Element]) -> bool:
    """Whether a figure with no lettering that was read is left unnamed: a small
    ``image``, such as a bullet or an icon, with no caption beside it.
    ``neighbours`` are the elements before and after it in the reading order.

    In doubt it is named: a chart and a seal always are.
    """
    x0, y0, x1, y1 = element.bounding_box
    return (
        element.layout_label == "image"
        and (x1 - x0) * (y1 - y0) < SMALLEST_NAMED_IMAGE
        and not any(
            other.page == element.page and _is_caption(other) for other in neighbours
        )
    )


def _is_caption(element: Element) -> bool:
    return (
        element.type is ElementType.CAPTION or element.layout_label == "vision_footnote"
    )
