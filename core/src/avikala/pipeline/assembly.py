"""Assembly: each page's regions and recognitions become a ``result.v1`` result.

A region whose label is configured with no recognition kind is not sent to the
recogniser, and nor is a picture the recogniser profile leaves unread. It stays
an element, ``succeeded`` with empty ``text``: it claims nothing to read,
whatever the region holds, because the result has no way to say "not read". For
a picture, the Markdown says that its content was not read.
``docs/pipeline.md`` says so.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from avikala.pipeline.documents import DocumentPage
from avikala.pipeline.layout import LabelMapping, Region
from avikala.pipeline.markdown import Written, write_markdown
from avikala.pipeline.normalisation import without_math_delimiters
from avikala.pipeline.recognition import (
    Recognition,
    RecognitionFailure,
    RecognitionKind,
)
from avikala.result import (
    SCHEMA_VERSION,
    Check,
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Finding,
    Page,
    Result,
    TextFormat,
)

Checks = Callable[[Sequence[Element]], tuple[Sequence[Finding], Sequence[Check]]]
"""What the checks say of the elements of a document: their findings, in reading
order, and which of them ran."""

# The text format a succeeded element of these types has to have, for one that
# was not read and so came with none.
_UNREAD_TEXT_FORMATS = {
    ElementType.TABLE: TextFormat.HTML,
    ElementType.FORMULA: TextFormat.LATEX,
}


@dataclass(frozen=True, kw_only=True)
class ReadRegion:
    """A region of a page, and what was read in it."""

    region: Region

    recognition: Recognition | None
    """``None`` if the region was not sent to the recogniser."""

    not_sent: bool = False
    """Whether the region was left unsent though its label has a recognition
    kind, as a picture the recogniser profile leaves unread is. Without it, such
    a region with no recognition is a fault."""

    element_type: ElementType | None = None
    """What the element is, where it is not what its label is mapped to, as a
    picture read as the page is not a figure."""


@dataclass(frozen=True, kw_only=True)
class ReadPage:
    """A page and what was read on it.

    It holds the size of the page image and not the image, which the pipeline
    lets go of once the regions are cropped.
    """

    page: DocumentPage

    size: tuple[int, int]
    """The page image's width and height, in the pixels of the regions' boxes."""

    regions: Sequence[ReadRegion]


def fractions(
    box: tuple[float, float, float, float], size: tuple[int, int]
) -> tuple[float, float, float, float]:
    """``box``, in the pixels of a page image of ``size``, as fractions of the
    page, clamped to it."""
    width, height = size
    x0, y0, x1, y1 = box

    def clamp(fraction: float) -> float:
        return min(max(fraction, 0.0), 1.0)

    return (
        clamp(x0 / width),
        clamp(y0 / height),
        clamp(x1 / width),
        clamp(y1 / height),
    )


def element_id(page_number: int, position: int) -> str:
    """The ID of the element at ``position`` in the reading order of page
    ``page_number``, both counted from 1."""
    return f"p{page_number}-{position}"


def assemble(
    pages: Iterable[ReadPage],
    label_mappings: Mapping[str, LabelMapping],
) -> Result:
    """``assembled``, without what writing the Markdown did."""
    return assembled(pages, label_mappings)[0]


def assembled(
    pages: Iterable[ReadPage],
    label_mappings: Mapping[str, LabelMapping],
    check: Checks | None = None,
) -> tuple[Result, Written]:
    """The result of a document, from what was read on each of its pages, and
    what writing its Markdown did.

    ``pages`` holds every page, in any order, and each page's regions in any
    order: the reading order is that of the regions' ``order`` within a page,
    and of page numbers between pages. ``label_mappings`` is
    ``LayoutConfig.label_mappings``, as it was when the regions were read.
    ``check`` is asked of the elements once they are made. The result holds what
    it found and which checks ran, and the Markdown says some of what was
    found.
    """
    pages = sorted(pages, key=lambda read_page: read_page.page.number)
    elements: list[Element] = []
    for read_page in pages:
        in_order = sorted(read_page.regions, key=lambda read: read.region.order)
        for position, read in enumerate(in_order, start=1):
            elements.append(
                element_of(
                    read,
                    read_page,
                    label_mappings,
                    identifier=element_id(read_page.page.number, position),
                    reading_order=len(elements),
                )
            )
    findings, checks = check(elements) if check else ((), ())
    written = write_markdown(elements, findings=findings, checks=checks)
    result = Result(
        schema_version=SCHEMA_VERSION,
        pages=tuple(
            Page(
                number=read_page.page.number,
                width=read_page.page.width,
                height=read_page.page.height,
                unit=read_page.page.unit,
            )
            for read_page in pages
        ),
        markdown=written.markdown,
        elements=tuple(elements),
        findings=tuple(findings),
        checks=tuple(checks),
    )
    return result, written


def element_of(
    read: ReadRegion,
    read_page: ReadPage,
    label_mappings: Mapping[str, LabelMapping],
    *,
    identifier: str,
    reading_order: int,
) -> Element:
    """The element that ``read`` becomes, the ``identifier`` and
    ``reading_order`` being what its place in the document gives it."""
    label = read.region.label
    if label is None:
        # A whole page, read by a single-stage recogniser.
        element_type, kind = ElementType.OTHER, RecognitionKind.PAGE
    else:
        mapping = label_mappings[label]
        element_type, kind = mapping.element_type, mapping.kind
    element_type = read.element_type or element_type
    name = f"page {read_page.page.number}, region {read.region.order}"
    recognition = read.recognition
    if recognition is None and kind is not None and not read.not_sent:
        raise ValueError(f"{name} has no recognition")
    if recognition is not None and kind is None:
        raise ValueError(f"{name} is not to be read, and has a recognition")

    error = text = text_format = None
    if recognition is None:
        # Not sent to the recogniser, as the configuration or the profile asked:
        # the element keeps its place and box, with nothing read in it.
        text, text_format = "", _UNREAD_TEXT_FORMATS.get(element_type)
    elif isinstance(recognition, RecognitionFailure):
        error = ElementError(message=recognition.message)
    else:
        text, text_format = recognition.text, recognition.text_format
        if element_type is ElementType.FORMULA:
            text = without_math_delimiters(text)
    return Element(
        id=identifier,
        type=element_type,
        layout_label=label,
        page=read_page.page.number,
        bounding_box=fractions(read.region.extent, read_page.size),
        reading_order=reading_order,
        status=ElementStatus.SUCCEEDED if error is None else ElementStatus.FAILED,
        text=text,
        text_format=text_format,
        error=error,
    )
