"""The files a person takes away (C318, task 14.9): Markdown, Excel, CSV and
JSON of a document, and their corrections.

``JSON`` is the result as read, byte for byte where the document was read to its
end, and the corrections are a second file: what a machine read and what a person
wrote are never mixed. Markdown, Excel and CSV have the corrections in them, or
are as read where that is asked for, and say which. The writers are the
pipeline's own (``markdown``, ``export_xlsx``, ``export_csv``).

A file never looks complete where it is not. Each says what was not read, what is
still marked and what was not checked, and the screen says the same before a file
is taken, from the same lines (``offer``). Of a reading that ended early, what was
found and not read, and each page not read, stands in the result as a part that
failed.

``python -m avikala_app.files`` makes them, and checks tables again, in a process
of its own (C305).
"""

import hashlib
import io
import json
import sys
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from avikala.pipeline.export import (
    AddedRow as SheetRow,
)
from avikala.pipeline.export import (
    Correction as SheetCorrection,
)
from avikala.pipeline.export import (
    ExportError,
    ExportFinding,
    Kind,
    SheetTable,
)
from avikala.pipeline.export_csv import to_csv
from avikala.pipeline.export_xlsx import to_xlsx
from avikala.pipeline.markdown import shown_elements, to_markdown
from avikala.pipeline.table_changes import to_html
from avikala.pipeline.table_grid import Table, read_table
from avikala.result import (
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Result,
    TextFormat,
)
from avikala_app import corrected, corrections
from avikala_app.content import (
    by_page,
    drawn,
    made_of,
    page_of,
    uncollected,
)
from avikala_app.processes import serve
from avikala_app.shapes import (
    Block,
    Check,
    CheckedFinding,
    CheckedTable,
    CodeBlock,
    Correction,
    CorrectionsFile,
    DownloadKind,
    Finding,
    FormulaBlock,
    Gaps,
    Line,
    LookedAt,
    Offer,
    Page,
    RowAdded,
    Shape,
    SourceBlock,
    TableBlock,
    TextBlock,
)
from avikala_app.shapes import Element as Shown
from avikala_app.sources import AsRead
from avikala_app.split import split

COMMAND = (sys.executable, "-m", "avikala_app.files")

_NOT_READ_PART = "not read: the reading ended before this part was read"
_NOT_READ_PAGE = "not read: the reading ended before this page was read"
# So many pages are named, and the rest counted.
_NAMED_PAGES = 12

type Entry = Correction | RowAdded | LookedAt


class Asked(Shape):
    """What the server asks of the process."""

    do: Literal["offer", "file", "check"]
    result: str
    """The file of the result as read."""
    sha256: str
    size: int
    document: str
    """``sha256:`` and the hash of the document."""
    name: str
    made_up: bool = False
    revision: int = 1
    entries: list[Entry] = Field(default_factory=list[Entry])
    findings: list[Finding] = Field(default_factory=list[Finding])
    """Those of the result as read."""
    checks: list[Check] = Field(default_factory=list[Check])
    gaps: Gaps = Field(default_factory=Gaps)
    unsaved: bool = False
    """Changes made on the screen are not saved, and so are in no file."""
    earlier: bool = False
    """Changes of an earlier reading are not on this one."""
    unreadable: bool = False
    """The file of the corrections cannot be read."""
    kind: DownloadKind | None = None
    as_read: bool = False


def completed(result: Result, gaps: Gaps) -> Result:
    """``result`` with a failed element for each part that was found and not
    read, and for each page of which nothing was found; itself where nothing is
    missing."""
    if not gaps.parts and not gaps.pages:
        return result
    pages = by_page(result)
    taken = {element.id for element in result.elements}
    for part in gaps.parts:
        if part.id not in taken:
            taken.add(part.id)
            pages[part.page - 1].append(
                _failed(part.id, part.type, part.label, part.page, part.box, part=True)
            )
    for number in gaps.pages:
        if not pages[number - 1]:
            whole = (0.0, 0.0, 1.0, 1.0)
            pages[number - 1].append(
                _failed(f"p{number}-0", "other", None, number, whole, part=False)
            )
    elements: list[Element] = []
    for page in pages:
        for element in sorted(page, key=_position):
            elements.append(element.model_copy(update={"reading_order": len(elements)}))
    return result.model_copy(update={"elements": tuple(elements)})


def _position(element: Element) -> int:
    """Where an element stands among those of its page: the number its ID ends
    in, which the pipeline gives in reading order."""
    number = element.id.rpartition("-")[2]
    return int(number) if number.isdigit() else 0


def _failed(
    identifier: str,
    kind: str,
    label: str | None,
    page: int,
    box: tuple[float, float, float, float],
    *,
    part: bool,
) -> Element:
    return Element(
        id=identifier,
        type=ElementType(kind),
        layout_label=label,
        page=page,
        bounding_box=box,
        reading_order=0,
        status=ElementStatus.FAILED,
        error=ElementError(message=_NOT_READ_PART if part else _NOT_READ_PAGE),
    )


# --- The document as it is taken ---


@dataclass(frozen=True)
class Taken:
    """A document with all that goes into its files."""

    asked: Asked
    result: Result
    """With what was not read standing in it as failed."""
    content: bytes
    """The JSON of it: the file as it was read, byte for byte."""

    @cached_property
    def pages(self) -> list[Page]:
        """As the app shows them, with the findings of what was read."""
        by_number: dict[int, list[Finding]] = {}
        for finding in self.asked.findings:
            by_number.setdefault(finding.page, []).append(finding)
        return [
            page_of(number, elements).model_copy(
                update={"findings": by_number.get(number, [])}
            )
            for number, elements in enumerate(by_page(self.result), 1)
        ]

    @property
    def values(self) -> list[Correction | RowAdded]:
        return [one for one in self.asked.entries if not isinstance(one, LookedAt)]

    @property
    def left(self) -> list[LookedAt]:
        return [one for one in self.asked.entries if isinstance(one, LookedAt)]

    @cached_property
    def applied(self) -> corrections.Corrected:
        read = self.asked
        return corrections.apply(
            AsRead(read.document, read.result, self.pages), read.entries
        )

    @cached_property
    def checked(self) -> corrected.Checked:
        return corrected.check_again(
            self.result.elements, self.asked.entries, self.asked.findings
        )

    def standing(self, *, as_read: bool) -> list[corrected.Standing]:
        """Where each finding stands in a version. As read, only an answer of
        "right as read" is one."""
        entries: Sequence[Entry] = self.left if as_read else self.asked.entries
        checked = corrected.Checked([]) if as_read else self.checked
        return corrected.stands(
            self.asked.findings, entries, checked, corrected.table_of(self.pages)
        )


def taken(asked: Asked) -> Taken | None:
    """The document that ``asked`` is of, or ``None`` if the result's file is
    another now."""
    try:
        with Path(asked.result).open("rb") as file:
            data = file.read(asked.size + 1)
    except OSError:
        return None
    if hashlib.sha256(data).hexdigest() != asked.sha256:
        return None
    read = Result.model_validate_json(data)
    return Taken(asked, completed(read, asked.gaps), data)


# --- What a file says of itself ---


def _pages_said(numbers: Iterable[int]) -> str:
    """``page 3``, ``pages 1 and 2``, ``pages 1, 2 and 3``; past a dozen, the
    rest counted."""
    held = sorted(set(numbers))
    if len(held) == 1:
        return f"page {held[0]}"
    named = [str(number) for number in held[:_NAMED_PAGES]]
    if more := len(held) - len(named):
        return f"pages {', '.join(named)} and {more} more"
    return f"pages {', '.join(named[:-1])} and {named[-1]}"


def _count(number: int, one: str, more: str) -> str:
    return f"{number:,} {one if number == 1 else more}"


def _not_read(taken: Taken, *, as_read: bool) -> list[Line]:
    pages = (
        [page.elements for page in taken.pages]
        if as_read
        else [page.elements for page in taken.applied.pages]
    )
    whole: set[int] = set(taken.asked.gaps.pages)
    parts: list[int] = []
    for number, elements in enumerate(pages, 1):
        for element in elements:
            if element.status != "failed":
                continue
            if _whole_page_failed(element):
                whole.add(number)
            else:
                parts.append(number)
    made: list[Line] = []
    if whole:
        were = "was" if len(whole) == 1 else "were"
        said = _pages_said(whole)
        made.append(Line(kind="failed", text=f"{said.capitalize()} {were} not read."))
    if in_part := set(taken.asked.gaps.in_part) - whole:
        were = "was" if len(in_part) == 1 else "were"
        said = _pages_said(in_part)
        made.append(
            Line(kind="failed", text=f"{said.capitalize()} {were} read only in part.")
        )
    if parts:
        what = _count(len(parts), "part was", "parts were")
        where = _pages_said(parts)
        made.append(Line(kind="failed", text=f"{what} not read, on {where}."))
    return made


def _whole_page_failed(element: Shown) -> bool:
    """Whether it stands for a page of which nothing was read."""
    return (
        element.type == "other"
        and element.label is None
        and element.box
        == [
            0,
            0,
            1,
            1,
        ]
    )


def _marked(taken: Taken, *, as_read: bool) -> list[Line]:
    still = [one for one in taken.standing(as_read=as_read) if one.state == "open"]
    made: list[Line] = []
    judged = [
        one.finding
        for one in still
        if one.finding.kind in ("does_not_add_up", "doubtful")
    ]
    if judged:
        sums = any(one.kind == "does_not_add_up" for one in judged)
        what = _count(len(judged), "place is", "places are")
        where = _pages_said(one.page for one in judged)
        made.append(
            Line(
                kind="does_not_add_up" if sums else "doubtful",
                text=f"{what} still marked, on {where}: something there does not add "
                "up or is doubtful.",
            )
        )
    if unjudged := [one for one in still if one.finding.kind == "could_not_be_judged"]:
        what = _count(len(unjudged), "place", "places")
        made.append(
            Line(kind="could_not_be_judged", text=f"{what} could not be judged.")
        )
    return made


def _unchecked(taken: Taken, *, as_read: bool) -> list[Line]:
    made = [
        Line(
            kind="could_not_be_judged",
            text=f"Not checked: {check.name.lower()}. {check.why or ''}".strip(),
        )
        for check in taken.asked.checks
        if check.state != "done"
    ]
    if as_read or not taken.values:
        return made
    covered = set(taken.checked.tables)
    others = sum(
        1
        for one in taken.values
        if isinstance(one, Correction)
        and (
            one.place.row is None or (one.place.element, one.place.block) not in covered
        )
    )
    others += sum(
        1
        for one in taken.values
        if isinstance(one, RowAdded)
        and (one.row_added.element, one.row_added.block) not in covered
    )
    if covered:
        made.append(
            Line(kind="corrected", text="Each table you changed was checked again.")
        )
    if others:
        what = _count(others, "change of yours was", "changes of yours were")
        made.append(Line(kind="corrected", text=f"{what} not checked."))
    return made


def lines(taken: Taken, *, as_read: bool) -> list[Line]:
    """What a file of this version says of itself, the most pressing first."""
    asked = taken.asked
    made: list[Line] = []
    changes = len(taken.values)
    if asked.made_up:
        said = "A sample written by hand, not read by a recogniser."
        made.append(Line(kind="none", text=said))
    if asked.unreadable:
        said = "The file of your changes cannot be read, so none of them is in it."
        made.append(Line(kind="failed", text=said))
    elif as_read and changes:
        what = "change is" if changes == 1 else f"{changes:,} changes are"
        made.append(Line(kind="corrected", text=f"As read: your {what} not in it."))
    elif changes:
        what = _count(changes, "change", "changes")
        made.append(Line(kind="corrected", text=f"With your {what}."))
    else:
        made.append(Line(kind="none", text="As read, with no changes of yours."))
    if asked.unsaved:
        said = "Changes made on the screen that are not saved are not in it."
        made.append(Line(kind="failed", text=said))
    made += _not_read(taken, as_read=as_read)
    made += _marked(taken, as_read=as_read)
    made += _unchecked(taken, as_read=as_read)
    if not as_read and taken.applied.not_applied:
        count = len(taken.applied.not_applied)
        what = _count(count, "change does", "changes do")
        said = f"{what} not fit what was read, and is not in it."
        made.append(Line(kind="failed", text=said))
    if asked.earlier:
        said = "Changes of an earlier reading of the document are not in it."
        made.append(Line(kind="corrected", text=said))
    return made


def offer(taken: Taken) -> Offer:
    tables = sum(one.table is not None for one in _sheets(taken, as_read=True))
    return Offer(
        changes=len(taken.values),
        left=len(taken.left),
        changed=lines(taken, as_read=False),
        read=lines(taken, as_read=True),
        tables=tables,
    )


def _notes(taken: Taken, *, as_read: bool) -> list[str]:
    return [
        f"From {taken.asked.name}, read by Avikala.",
        *(line.text for line in lines(taken, as_read=as_read)),
    ]


# --- Markdown ---


def _paragraph(text: str) -> str:
    """``text`` as the pipeline writes a paragraph of it, so that nothing in it
    is taken for markup."""
    element = Element(
        id="p1-1",
        type=ElementType.PARAGRAPH,
        page=1,
        bounding_box=(0.0, 0.0, 1.0, 1.0),
        reading_order=0,
        status=ElementStatus.SUCCEEDED,
        text=text,
    )
    return to_markdown([element]).rstrip("\n")


def _written(element: Element) -> str:
    """One element as core's Markdown writer gives it. All the Markdown of a
    file's elements comes through here: where the writer comes to say something
    of a finding, the findings are handed to it here."""
    return to_markdown([element]).rstrip("\n")


def markdown(taken: Taken, *, as_read: bool) -> bytes:
    """The text of every page, in reading order, under what the file says of
    itself. A part that was not read is said in its place."""
    elements = list(taken.result.elements) if as_read else list(_written_back(taken))
    ordered = [
        one.model_copy(update={"reading_order": order})
        for order, one in enumerate(elements)
    ]
    blocks: list[str] = []
    for element in shown_elements(ordered):
        written = _written(element)
        if element.status is ElementStatus.FAILED and "\n[" not in written:
            written = f"{written}\n\n*{_said_of(element)}*".lstrip()
        if written:
            blocks.append(written)
    head = [f"> {_paragraph(line)}" for line in _notes(taken, as_read=as_read)]
    body = "\n\n".join(blocks)
    return ("\n>\n".join(head) + "\n\n" + body + "\n").encode("utf-8", errors="replace")


def _said_of(element: Element) -> str:
    if element.layout_label is None and element.bounding_box == (0, 0, 1, 1):
        return f"Page {element.page} was not read."
    return f"A part of page {element.page} was not read."


# --- The elements with the corrections in them ---


def _source(block: Block) -> str:
    """A block as it stands in the text of an element."""
    match block:
        case TextBlock():
            level = block.heading
            return f"{'#' * level} {block.written()}" if level else block.written()
        case FormulaBlock():
            return f"$$\n{block.latex}\n$$"
        case CodeBlock():
            longest = block.text.count("`") + 3
            fence = "`" * (longest if "```" in block.text else 3)
            return f"{fence}\n{block.text}\n{fence}"
        case SourceBlock():
            return block.text
        case TableBlock():  # pragma: no cover - a table is written from its grid
            raise ValueError("a table is written from its grid")


def _written_back(taken: Taken) -> Iterable[Element]:
    """The elements of the result, each that was changed written with the
    changes."""
    shown = {
        element.id: element for page in taken.applied.pages for element in page.elements
    }
    read = {element.id: element for page in taken.pages for element in page.elements}
    tables = {
        (one.element, one.block): one.table
        for one in corrected.changed_tables(taken.result.elements, taken.asked.entries)
    }
    for element in taken.result.elements:
        now, was = shown[element.id], read[element.id]
        if now is was or now == was:
            yield element
        else:
            yield from _changed(element, was, now, tables)


def _typed(element: Element, now: Shown) -> Element:
    """A part that was not read, with what a person typed for it."""
    block = now.blocks[0]
    text = (
        block.written()
        if isinstance(block, TextBlock)
        else block.latex
        if isinstance(block, FormulaBlock)
        else block.text
        if isinstance(block, CodeBlock | SourceBlock)
        else ""
    )
    text_format = {
        ElementType.FORMULA: TextFormat.LATEX,
        ElementType.TABLE: TextFormat.MARKDOWN,
    }.get(element.type)
    return element.model_copy(
        update={
            "status": ElementStatus.SUCCEEDED,
            "error": None,
            "text": text,
            "text_format": text_format,
        }
    )


def _table_text(
    table: Table | None,
    block: Block,
    was: Block,
    tables: dict[tuple[str, int], Table],
    at: tuple[str, int],
) -> str | None:
    """A changed table as HTML; ``None`` where it was not changed."""
    if block == was or not isinstance(block, TableBlock) or table is None:
        return None
    changed = tables.get(at, table)
    return to_html(replace(changed, caption=block.table.caption or ""))


def _changed(
    element: Element,
    was: Shown,
    now: Shown,
    tables: dict[tuple[str, int], Table],
) -> Iterable[Element]:
    if element.status is ElementStatus.FAILED:
        yield _typed(element, now)
        return
    made = made_of(element)
    blocks = drawn(element)
    text = element.text or ""
    if made == "parts":
        parts = split(text)
        written = [part.source for part in parts]
        for number, (block, old) in enumerate(zip(now.blocks, was.blocks, strict=True)):
            if block == old:
                continue
            table = blocks[number][1]
            as_table = _table_text(table, block, old, tables, (element.id, number + 1))
            written[number] = as_table or _source(block)
        yield element.model_copy(update={"text": "\n\n".join(written)})
        return
    block, old = now.blocks[0], was.blocks[0]
    if made != "table":
        source = (
            block.latex
            if isinstance(block, FormulaBlock)
            else block.text
            if isinstance(block, CodeBlock)
            else block.written()
            if isinstance(block, TextBlock)
            else text
        )
        yield element.model_copy(update={"text": source})
        return
    if isinstance(old, SourceBlock):
        yield element.model_copy(update={"text": _source(block)})
        return
    # The table, and each part that stands after it, which is a block of its own.
    parts = split(text)
    cut = len(parts) - (len(now.blocks) - 1)
    written_table = _table_text(blocks[0][1], block, old, tables, (element.id, 1))
    if written_table is None:
        source = "\n\n".join(part.source for part in parts[:cut])
        yield element.model_copy(update={"text": source})
    else:
        yield element.model_copy(
            update={"text": written_table, "text_format": TextFormat.HTML}
        )
    for number, part in enumerate(parts[cut:], 1):
        source = (
            _source(now.blocks[number])
            if now.blocks[number] != was.blocks[number]
            else part.source
        )
        yield element.model_copy(
            update={
                "id": f"{element.id}-{number}",
                "type": ElementType.OTHER,
                "layout_label": None,
                "text": source,
                "text_format": TextFormat.MARKDOWN,
            }
        )


# --- Tables: Excel and CSV ---


def _sheets(taken: Taken, *, as_read: bool) -> list[SheetTable]:
    """The tables of the document, each grid the app shows by its block, as
    read: the corrections are put in by the export itself."""
    typed = {one.place.element for one in taken.values if isinstance(one, Correction)}
    made: list[SheetTable] = []
    for element in sorted(taken.result.elements, key=lambda one: one.reading_order):
        place = (element.id, element.page, element.bounding_box)
        a_table = element.type is ElementType.TABLE
        if element.status is ElementStatus.FAILED:
            if a_table:
                why = element.error.message if element.error else ""
                if element.id in typed and not as_read:
                    why = "what was typed for it is on the Corrections sheet"
                made.append(SheetTable(*place, None, not_read=f"not read: {why}"))
            continue
        blocks = drawn(element)
        grids = 0
        for number, (block, table) in enumerate(blocks, 1):
            if isinstance(block, TableBlock) and table is not None:
                table = replace(table, caption=block.table.caption or "")
                made.append(SheetTable(*place, table, block=number))
                grids += 1
        if grids or not (a_table or made_of(element) == "table"):
            continue
        # Shown as text: read as the pipeline reads it, as the command does.
        table = read_table(element.text or "", element.text_format or TextFormat.HTML)
        why = "" if table else "not read: it is not a table that can be read"
        made.append(SheetTable(*place, table, block=1, not_read=why))
    return made


def _sheet_changes(
    taken: Taken, sheets: Sequence[SheetTable]
) -> list[SheetCorrection | SheetRow]:
    """The corrections as the export takes them."""
    grids = {
        (one.element_id, one.block): one
        for one in sheets
        if one.table is not None and one.block is not None
    }
    pages = {element.id: element.page for element in taken.result.elements}
    made: list[SheetCorrection | SheetRow] = []
    for entry in taken.values:
        if isinstance(entry, RowAdded):
            row = entry.row_added
            made.append(
                SheetRow(
                    element_id=row.element,
                    block=row.block,
                    before=row.before,
                    texts=tuple(entry.now),
                    at=entry.at,
                    page=pages.get(row.element),
                )
            )
            continue
        place = entry.place
        # Of a grid, a cell or its caption; of anything else, no table's.
        block = place.block if (place.element, place.block) in grids else None
        made.append(
            SheetCorrection(
                element_id=place.element,
                block=block,
                row=place.row,
                column=place.column,
                read=entry.read,
                now=entry.now,
                at=entry.at,
                page=pages.get(place.element),
            )
        )
    return made


_STATUS = {
    "open": "",
    "looked_at": "Left as read by you",
    "changed": "You changed what it names",
    "holds": "Not found on your figures",
}


def _sheet_findings(
    taken: Taken, sheets: Sequence[SheetTable], *, as_read: bool
) -> list[ExportFinding]:
    """Every finding, where it stands, its rows as the tables are written."""
    rows: dict[tuple[str, int], tuple[int | str, ...]] = (
        {}
        if as_read
        else {
            (one.element, one.block): one.rows
            for one in corrected.changed_tables(
                taken.result.elements, taken.asked.entries
            )
        }
    )
    grids = {
        (one.element_id, one.block)
        for one in sheets
        if one.table is not None and one.block is not None
    }
    made: list[ExportFinding] = []
    for one in taken.standing(as_read=as_read):
        finding = one.finding
        key = (finding.element or "", finding.block or 0)
        named: list[int | str] = [*(finding.rows or []), *(finding.rows_added or [])]
        if names := rows.get(key):
            named = [names.index(row) + 1 for row in named if row in names]
        status = _STATUS[one.state]
        if one.new:
            status = "; ".join(filter(None, ("Found after your changes", status)))
        made.append(
            ExportFinding(
                kind=Kind(finding.kind),
                page=finding.page,
                element_id=finding.element or "",
                block=finding.block if key in grids else None,
                rows=tuple(row for row in named if isinstance(row, int)),
                columns=tuple(finding.columns or ()),
                check=finding.check,
                reason=finding.reason,
                found=finding.found or "",
                expected=finding.expected or "",
                status=status,
            )
        )
    return made


def _tables_of(taken: Taken, *, as_read: bool) -> dict[str, Any]:
    """What both exports are given."""
    sheets = _sheets(taken, as_read=as_read)
    changes = _sheet_changes(taken, sheets)
    return {
        "source": sheets,
        "findings": _sheet_findings(taken, sheets, as_read=as_read),
        "corrections": changes or None,
        "apply_corrections": not as_read,
        "notes": _notes(taken, as_read=as_read),
    }


def xlsx(taken: Taken, *, as_read: bool) -> bytes:
    return to_xlsx(**_tables_of(taken, as_read=as_read))


def csv_zip(taken: Taken, *, as_read: bool) -> bytes:
    """The CSV files, in one zip."""
    made = to_csv(**_tables_of(taken, as_read=as_read))
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in made.items():
            # With no time of its own, so that the same gives the same.
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, content)
    return held.getvalue()


def corrections_file(taken: Taken) -> bytes:
    """The corrections, which name the JSON they go with by its hash."""
    asked = taken.asked
    made = CorrectionsFile(
        schema_version=corrections.SCHEMA_VERSION,
        document=asked.document,
        result=f"sha256:{hashlib.sha256(taken.content).hexdigest()}",
        revision=asked.revision,
        corrections=asked.entries,
    )
    return (made.model_dump_json(exclude_none=True, indent=1) + "\n").encode()


def file_of(taken: Taken, kind: DownloadKind, *, as_read: bool) -> bytes:
    match kind:
        case "json":
            return taken.content
        case "corrections":
            return corrections_file(taken)
        case "markdown":
            return markdown(taken, as_read=as_read)
        case "xlsx":
            return xlsx(taken, as_read=as_read)
        case "csv":
            return csv_zip(taken, as_read=as_read)


def checked_again(taken: Taken) -> dict[str, object]:
    checked = taken.checked
    read = {finding.id: finding for finding in taken.asked.findings}

    def made(one: corrected.Again) -> CheckedFinding:
        was = read.get(one.replaces or "")
        of = was or one.finding
        assert of is not None  # noqa: S101 - one of them is there
        assert of.element is not None  # noqa: S101 - and it is a table's
        table = CheckedTable(element=of.element, block=of.block or 1)
        return CheckedFinding(
            replaces=one.replaces,
            was=was.kind if was else None,
            table=table,
            finding=one.finding,
        )

    return {
        "tables": [
            CheckedTable(element=element, block=block).model_dump()
            for element, block in checked.tables
        ],
        "findings": [
            made(one).model_dump(mode="json", exclude_none=True)
            for one in checked.findings
        ],
    }


# --- The process's end ---


def handle(request: dict[str, Any]) -> tuple[dict[str, object], bytes]:
    """One request of the server's."""
    with uncollected():
        asked = Asked.model_validate_json(json.dumps(request))
        found = taken(asked)
        if found is None:
            return {"changed": True}, b""
        match asked.do:
            case "offer":
                return {"offer": offer(found).model_dump(mode="json")}, b""
            case "check":
                return {"checked": checked_again(found)}, b""
            case "file":
                assert asked.kind is not None  # noqa: S101 - the server's
                try:
                    return {}, file_of(found, asked.kind, as_read=asked.as_read)
                except ExportError as error:
                    # It names limits and places, and quotes no document.
                    return {"refused": str(error)}, b""


def main() -> None:
    serve(handle)


if __name__ == "__main__":
    main()
