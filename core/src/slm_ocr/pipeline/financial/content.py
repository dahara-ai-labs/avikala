"""What a result holds, as the financial checks take it: tables and text, each
with its place, in reading order."""

from dataclasses import dataclass

from slm_ocr.pipeline.table_grid import Table
from slm_ocr.pipeline.tables import tables_of
from slm_ocr.result import ElementStatus, ElementType, Result

_HEADINGS = frozenset({ElementType.TITLE, ElementType.SECTION_HEADING})


@dataclass(frozen=True)
class Place:
    element_id: str
    page: int
    bounding_box: tuple[float, float, float, float]


@dataclass(frozen=True)
class TextBlock:
    place: Place
    text: str

    heading: bool = False
    """A title or a section's heading."""


@dataclass(frozen=True)
class TableBlock:
    place: Place
    table: Table | None
    """``None`` for a table that was not read: nothing is checked across it."""


Content = TextBlock | TableBlock


def content_of(result: Result) -> list[Content]:
    """The tables and the text of ``result``, in reading order."""
    tables = {found.element.id: found.table for found in tables_of(result)}
    content: list[Content] = []
    for element in sorted(result.elements, key=lambda element: element.reading_order):
        place = Place(element.id, element.page, element.bounding_box)
        if element.id in tables:
            content.append(TableBlock(place, tables[element.id]))
        elif element.status is ElementStatus.SUCCEEDED and element.text:
            content.append(
                TextBlock(place, element.text, heading=element.type in _HEADINGS)
            )
    return content
