r"""What was read on a page, made into the blocks the browser shows (C310).

Text is data and never markup: an element's text becomes runs of text and of math,
code and LaTeX are kept as they are, and nothing of a result is parsed as HTML or
Markdown. Which text is math is the pipeline's own rule (docs/pipeline.md, "Which
text is math"): ``\(…\)``, ``\[…\]``, ``$$…$$`` and its two kinds of single-dollar
span.

A table is shown as its source for now; task 14.6 draws it. A page read whole (a
single-stage recogniser's one element for a page, C325) is one block, marked
``whole_page``; 14.6 splits it.
"""

import re
from collections.abc import Sequence

from slm_ocr.pipeline.normalisation import SPACED_SPAN, TIGHT_SPAN
from slm_ocr.result import Element as Read
from slm_ocr.result import ElementStatus, ElementType, Result
from slm_ocr_app.shapes import (
    Block,
    CodeBlock,
    Element,
    FormulaBlock,
    MathRun,
    Page,
    SourceBlock,
    TextBlock,
    TextRun,
    written,
)

# Read in this order: an escaped character opens nothing.
_SPANS = re.compile(
    rf"""
      \\\( (?P<round> (?: \\ [^()] | [^\\] )*? ) \\\)
    | \\\[ (?P<square> (?: \\ [^\[\]] | [^\\] )*? ) \\\]
    | \\.
    | \$\$ (?P<double> (?: \\. | [^\\$] | \$(?!\$) )+? ) \$\$
    | (?P<single> {TIGHT_SPAN} | {SPACED_SPAN} )
    """,
    re.VERBOSE | re.DOTALL,
)

_TABLE_SHOWN_AS_READ = "This version shows a table as it was read."
_WHOLE_SHOWN_AS_READ = "The page was read in one go, and is shown as it was read."


def runs(text: str) -> list[TextRun | MathRun]:
    """``text`` as runs of text and of math, without the math's delimiters."""
    made: list[TextRun | MathRun] = []
    written = 0
    for span in _SPANS.finditer(text):
        math = span["round"] or span["square"] or span["double"]
        if span["single"]:
            math = span["single"][1:-1]
        if math is None:
            continue
        if span.start() > written:
            made.append(TextRun(text=text[written : span.start()]))
        made.append(MathRun(math=math))
        written = span.end()
    if written < len(text):
        made.append(TextRun(text=text[written:]))
    return made


def text_block(text: str, heading: int | None = None) -> TextBlock:
    """``text`` as a block, with its source where its runs are not it."""
    parts = runs(text)
    source = None if written(parts) == text else text
    return TextBlock(kind="text", heading=heading, runs=parts, source=source)


def _whole_page(element: Read) -> bool:
    """Whether the element is a whole page read at once: it has no region, so no
    layout label, and its box is the page's."""
    return (
        element.layout_label is None
        and element.type is ElementType.OTHER
        and element.bounding_box == (0, 0, 1, 1)
    )


def _blocks(element: Read, whole: bool) -> list[Block]:
    text = element.text
    if not text:
        return []
    if whole:
        return [SourceBlock(kind="source", text=text, why=_WHOLE_SHOWN_AS_READ)]
    match element.type:
        case ElementType.TABLE:
            return [SourceBlock(kind="source", text=text, why=_TABLE_SHOWN_AS_READ)]
        case ElementType.FORMULA:
            return [FormulaBlock(kind="formula", latex=text)]
        case ElementType.CODE:
            return [CodeBlock(kind="code", text=text)]
        case _:
            return [text_block(text)]


def _element(element: Read) -> Element:
    whole = _whole_page(element)
    failed = element.status is ElementStatus.FAILED
    return Element.model_validate(
        {
            "id": element.id,
            "type": element.type.value,
            **({"label": element.layout_label} if element.layout_label else {}),
            "box": list(element.bounding_box),
            "status": "failed" if failed else "succeeded",
            **({"error": element.error.message} if element.error else {}),
            **({"whole_page": True} if whole else {}),
            "blocks": [] if failed else _blocks(element, whole),
        }
    )


def by_page(result: Result) -> list[list[Read]]:
    """The elements of each page, in reading order."""
    pages: list[list[Read]] = [[] for _ in result.pages]
    for element in sorted(result.elements, key=lambda one: one.reading_order):
        pages[element.page - 1].append(element)
    return pages


def page_of(number: int, elements: Sequence[Read]) -> Page:
    """Page ``number``, holding these elements of a result, in reading order."""
    return Page(
        number=number,
        elements=[_element(element) for element in elements],
        findings=[],
    )
