"""Outputs written from a case's answer, as a reader that reads every page right
would write them, for the tests of the failure set's scorer to plant faults in.
"""

from functools import cache
from html import escape
from itertools import groupby
from string import punctuation

from slm_ocr.result import (
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Page,
    PageUnit,
    Result,
    TextFormat,
)
from slm_ocr_bench.failures.answers import (
    Answer,
    Expectation,
    Header,
    Nesting,
    Outline,
    Row,
    Text,
    Unread,
)
from slm_ocr_bench.failures.cases import CASES

FAILED = "<!-- element e failed -->"


@cache
def answer(name: str) -> Answer:
    return CASES[name].answer()


def expectation(name: str, holding: str) -> Expectation:
    """The case's first expectation whose text or cells hold ``holding``."""
    for one in answer(name).expectations:
        if isinstance(one, Text) and holding in one.text:
            return one
        if isinstance(one, Header | Row) and holding in one.cells:
            return one
    raise LookupError(f"{name} expects no {holding!r}")


def literal(text: str) -> str:
    """``text`` as Markdown that shows it as it is."""
    return "".join(f"\\{char}" if char in punctuation else char for char in text)


def _table(rows: list[Header | Row]) -> str:
    written = "".join(
        "<tr>"
        + "".join(
            "<td></td>" if position in row.covered else f"<td>{escape(cell)}</td>"
            for position, cell in enumerate(row.cells)
        )
        + "</tr>\n"
        for row in rows
    )
    return f"<table>\n{written}</table>"


def _table_of(one: Expectation) -> str | None:
    return one.table if isinstance(one, Header | Row) else None


def blocks(name: str) -> list[str]:
    """The blocks of a right Markdown reading of the case, in reading order."""
    expectations = answer(name).expectations
    headings = {
        part.text: part.depth
        for one in expectations
        if isinstance(one, Outline)
        for part in one.parts
    }
    items = {
        part.text: part.depth
        for one in expectations
        if isinstance(one, Nesting)
        for part in one.parts
    }
    written: list[str] = []
    listed: list[str] = []
    for table, group in groupby(expectations, key=_table_of):
        if table is not None:
            written.append(
                _table([one for one in group if isinstance(one, Row | Header)])
            )
            continue
        for one in group:
            if isinstance(one, Unread):
                written.append(FAILED)
            if not isinstance(one, Text):
                continue
            if one.text in items:
                listed.append(f"{'  ' * (items[one.text] - 1)}- {literal(one.text)}")
                continue
            prefix = "#" * headings.get(one.text, 0)
            written += [f"{prefix} {literal(one.text)}".lstrip()] * one.times
    if listed:
        written.append("\n".join(listed))
    return written


def markdown(name: str) -> str:
    return "\n\n".join(blocks(name)) + "\n"


def result(name: str, *, failed: tuple[str, ...] = ()) -> Result:
    """A right ``result.v1`` of the case. The expectations named in ``failed``
    are failed elements in its place, as for a part that was not read."""
    expectations = answer(name).expectations
    pages = max(
        (one.page for one in expectations if isinstance(one, Text | Row | Unread)),
        default=1,
    )
    elements: list[Element] = []

    def add(
        page: int,
        box: tuple[float, float, float, float],
        text: str | None,
        kind: ElementType = ElementType.PARAGRAPH,
    ) -> None:
        elements.append(
            Element(
                id=f"e{len(elements)}",
                type=kind,
                page=page,
                bounding_box=box,
                reading_order=len(elements),
                status=ElementStatus.FAILED
                if text is None
                else ElementStatus.SUCCEEDED,
                text=text,
                text_format=TextFormat.HTML
                if kind is ElementType.TABLE and text is not None
                else None,
                error=ElementError(message="not read") if text is None else None,
            )
        )

    done: set[tuple[str, int]] = set()
    for one in expectations:
        if one.id in failed or isinstance(one, Unread):
            assert isinstance(one, Text | Row | Unread)
            add(one.page, one.box, None)
        elif isinstance(one, Text):
            for _ in range(one.times):
                add(one.page, one.box, one.text)
        elif isinstance(one, Header | Row) and (one.table, one.page) not in done:
            done.add((one.table, one.page))
            rows = [
                row
                for row in expectations
                if isinstance(row, Header | Row)
                and (row.table, row.page) == (one.table, one.page)
                and row.id not in failed
            ]
            add(one.page, one.box, _table(rows), ElementType.TABLE)
    return Result(
        schema_version="1.0.0",
        pages=tuple(
            Page(number=number, width=595, height=842, unit=PageUnit.POINT)
            for number in range(1, pages + 1)
        ),
        markdown=markdown(name),
        elements=tuple(elements),
    )
