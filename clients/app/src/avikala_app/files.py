"""The files a person takes away (C318, task 14.9): Markdown, Excel, CSV and
JSON of a document, and their corrections.

``JSON`` is the result as read, byte for byte where the document was read to its
end, and the corrections are a second file: what a machine read and what a person
wrote are never mixed. Markdown, Excel and CSV have the corrections in them, or
are as read where that is asked for, and say which. So do the Word file and the
web page. The writers are the pipeline's own (``markdown``, ``export_html``,
``export_docx``, ``export_xlsx``, ``export_csv``).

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
import re
import unicodedata
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from avikala.pipeline import export_csv, export_docx, export_html, export_xlsx
from avikala.pipeline.export import (
    AddedRow as SheetRow,
)
from avikala.pipeline.export import (
    Correction as SheetCorrection,
)
from avikala.pipeline.export import (
    ExportError,
    ExportFinding,
    ExtraSheet,
    Kind,
    SheetTable,
)
from avikala.pipeline.export_csv import to_csv
from avikala.pipeline.export_xlsx import to_xlsx
from avikala.pipeline.figure_lines import (
    COLUMN_CHECK,
    LANGUAGE_CHECK,
    LATIN_LINE,
    LATIN_ONLY,
)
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
from avikala.result import Finding as ResultFinding
from avikala_app import corrected, corrections, taken_pictures
from avikala_app.content import (
    by_page,
    drawn,
    made_of,
    page_of,
    uncollected,
)
from avikala_app.findings import COUNTED, UNSURE_CHECK
from avikala_app.language import as_marked
from avikala_app.placed import Places
from avikala_app.processes import command_of, serve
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
    PaperPlace,
    RowAdded,
    Shape,
    SourceBlock,
    TableBlock,
    TextBlock,
)
from avikala_app.shapes import Element as Shown
from avikala_app.sources import AsRead
from avikala_app.split import split

COMMAND = command_of("avikala_app.files")

# The most a file may be, more than the largest result that is kept.
MOST_BYTES = 320 * 1024**2
_NOT_READ_PART = "not read: the reading ended before this part was read"
_NOT_READ_PAGE = "not read: the reading ended before this page was read"
# So many pages are named, and the rest counted.
_NAMED_PAGES = 12

type Entry = Correction | RowAdded | LookedAt


class Asked(Shape):
    """What the server asks of the process."""

    do: Literal["offer", "file", "check", "picture"]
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
    paper: bool = False
    """What is said is for the printed document, which shows the screen."""
    earlier: bool = False
    """Changes of an earlier reading are not on this one."""
    unreadable: bool = False
    """The file of the corrections cannot be read."""
    kind: DownloadKind | None = None
    as_read: bool = False
    pictures: taken_pictures.Source | None = None
    """Where pictures are cut from, where the document has its own file."""
    language: str | None = None
    """The code of the language that the findings were made for, where one was
    named for the document."""
    element: str | None = None
    """Of the picture that is asked for by itself."""
    markdown_name: str = "document.md"
    """What the Markdown beside the pictures is called."""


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
    """With what was not read standing in it as failed, and with the findings and
    check of the language named for it, for the writers."""
    content: bytes
    """The file of it as it was read."""
    unnamed: Result
    """As ``result``, without what a language named since the reading says."""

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
    read = completed(Result.model_validate_json(data), asked.gaps)
    said = as_marked(read, asked.language, asked.findings, asked.checks)
    return Taken(asked, said, data, read)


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


def _on(findings: Sequence[Finding]) -> str:
    """Where ``findings`` are: their pages, and the whole document."""
    pages = [one.page for one in findings if not one.whole_document]
    said = [_pages_said(pages)] if pages else []
    if len(pages) < len(findings):
        said.append("the whole document")
    return " and on ".join(said)


# The characters that reorder the text around them, by the names that the screen
# shows them under (C310).
_REORDERING = dict(
    zip(
        "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069",
        ("LRE", "RLE", "PDF", "LRO", "RLO", "LRI", "RLI", "FSI", "PDI"),
        strict=True,
    )
)


# The flags of England, Scotland and Wales are tags that show.
_FLAGS = re.compile(
    "(\U0001f3f4\U000e0067\U000e0062"
    "(?:\U000e0065\U000e006e\U000e0067|\U000e0073\U000e0063\U000e0074"
    "|\U000e0077\U000e006c\U000e0073)\U000e007f)"
)
# Characters with no width, the soft hyphen, and tags. The joiners U+200C and
# U+200D are not among them, as words of many scripts are written with them, and
# nor are the marks of direction, which honest Urdu and Arabic text holds. The
# Mongolian vowel separator is one, but between two Mongolian letters.
_NOT_SEEN = re.compile(
    "[\u00ad\u200b\u2060-\u2064\ufeff\U000e0000-\U000e007f]"
    "|(?<![\u1820-\u18aa\u180b-\u180d\u180f])\u180e|\u180e(?![\u1820-\u18aa])"
)


def _by_number(found: re.Match[str]) -> str:
    return f"[U+{ord(found[0]):04X}]"


def _named(one: str) -> str:
    if one in _REORDERING:
        return f"[{_REORDERING[one]}]"
    if unicodedata.category(one) == "Cc" and one not in "\t\n\r":
        return f"[U+{ord(one):04X}]"
    return one


def _shown(text: str) -> str:
    """``text`` as the screen shows it, for a table file: with the characters that
    would be acted on or not be seen written out. A file of Markdown is left to
    the writer of Markdown, which shows them its own way."""
    return "".join(
        run
        if at % 2
        # The unseen ones first, while what stands beside each is as it was.
        else "".join(map(_named, _NOT_SEEN.sub(_by_number, run)))
        for at, run in enumerate(_FLAGS.split(text))
    )


def _shown_table(table: Table) -> Table:
    """``table`` with its texts as ``_shown`` writes them."""
    return replace(
        table,
        caption=_shown(table.caption),
        cells=tuple(
            replace(
                cell,
                text=_shown(cell.text),
                parts=tuple(
                    replace(part, text=_shown(part.text)) for part in cell.parts
                ),
            )
            for cell in table.cells
        ),
    )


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
        where = _on(judged)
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


# What is said of a check that ran, but not on everything, where plainer words
# than its name can say it (as the screen does).
_IN_PART = {
    "lost_column": "Not every table could be checked for a lost column.",
    "tables": "Not every table could be checked.",
}


def _lower(name: str) -> str:
    return name[:1].lower() + name[1:]


_NO_TOTAL_AS_READ = "No stated total was recognised in its tables as they were read."
_UNSUMMED_AS_READ = (
    "In some of its tables no stated total was recognised as they were read."
)


def _missed(check: Check, *, changed: bool) -> str:
    """That a check did not look at all it should have, with why. ``changed``:
    the file holds what a person changed."""
    if check.id == "totals":
        # A change may have made a total recognisable.
        as_read = (
            _UNSUMMED_AS_READ if check.state == "incomplete" else _NO_TOTAL_AS_READ
        )
        return as_read if changed else check.why or ""
    # The check of what was read says what is so, and would read as the opposite.
    reading = check.id == "reading"
    name = "whether every part found was read" if reading else _lower(check.name)
    if check.state == "incomplete":
        head = _IN_PART.get(check.id, f"Checked only in part: {name}.")
    else:
        head = f"Not checked: {name}."
    return f"{head} {check.why or ''}".strip()


def _gathered(check: Check) -> str:
    """The places that a check could not judge and that are not marked, said once
    for the document; nothing where there is none."""
    places = check.unjudged or []
    if not places:
        return ""
    small = "small " if all(one.rule == "small_table" for one in places) else ""
    tables = len({(one.page, one.element) for one in places})
    were = "table was" if tables == 1 else "tables were"
    return f"{tables:,} {small}{were} not checked for a lost column."


def _unchecked(taken: Taken, *, as_read: bool) -> list[Line]:
    changed_by_hand = not as_read and bool(taken.values)
    made = [
        Line(kind="could_not_be_judged", text=text)
        for check in taken.asked.checks
        for text in (
            _missed(check, changed=changed_by_hand)
            if check.state != "done" and not check.quiet
            else "",
            _gathered(check),
        )
        if text
    ]
    # One that was never asked is no failure, and is said quietly, as the screen
    # says it.
    made += [
        Line(kind="none", text=f"Not checked: {_lower(check.name)}.")
        for check in taken.asked.checks
        if check.quiet
    ]
    if as_read or not taken.values:
        return made
    covered = set(taken.checked.tables)
    changed = {
        (one.row_added.element, one.row_added.block)
        if isinstance(one, RowAdded)
        else (one.place.element, one.place.block)
        for one in taken.values
        if isinstance(one, RowAdded) or one.place.row is not None
    }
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
    if again := len(changed & covered):
        if again == len(changed):
            said = "Each table you changed was checked again."
        else:
            were = "was" if again == 1 else "were"
            said = f"{again:,} of the {len(changed):,} tables you changed {were} "
            said += "checked again."
        made.append(Line(kind="corrected", text=said))
    if others:
        what = _count(others, "change of yours was", "changes of yours were")
        made.append(Line(kind="corrected", text=f"{what} not checked."))
    return made


_ANSWERED = {
    "looked_at": "Left as read by you",
    "changed": "Changed by you",
    "holds": "Adds up with your change",
    "gone": "No longer found with your change",
}
# So many answers are written out one by one in the Markdown, and the rest
# counted.
_ANSWERS_WRITTEN = 50


def _answers(taken: Taken, *, as_read: bool) -> list[corrected.Standing]:
    """The findings that a person's answers or changes have closed."""
    return [one for one in taken.standing(as_read=as_read) if one.state != "open"]


def _answered(taken: Taken, *, as_read: bool) -> list[Line]:
    """How many marked places the person dealt with, so that none goes unsaid."""
    done = _answers(taken, as_read=as_read)
    made: list[Line] = []
    for states, one_word, more, said in (
        (("looked_at",), "marked place", "marked places", " that you left as read"),
        (("changed",), "marked place", "marked places", " that you changed"),
        (
            ("holds",),
            "sum that now adds up",
            "sums that now add up",
            " with your change",
        ),
        (("gone",), "mark", "marks", ": no longer found with your change"),
    ):
        if found := [each.finding for each in done if each.state in states]:
            what = _count(len(found), one_word, more)
            made.append(Line(kind="corrected", text=f"{what}{said}, on {_on(found)}."))
    return made


def _settled(taken: Taken, *, as_read: bool) -> list[Line]:
    """How many findings are open and how many settled, in the words the export
    says it in, so that no doubt goes without a word."""
    standing = taken.standing(as_read=as_read)
    settled = sum(one.state != "open" for one in standing)
    if not settled:
        return []
    opened = len(standing) - settled
    said = f"{opened:,}" if opened else "none"
    text = f"Findings: {said} open, {settled:,} settled."
    # Those are not in the list of findings, so are not in its number.
    if under := sum(len(check.unjudged or []) for check in taken.asked.checks):
        what = "place could" if under == 1 else "places could"
        are = "is said under its" if under == 1 else "are said under their"
        text += f" Besides these, {under:,} {what} not be judged and {are} check."
    return [Line(kind="corrected", text=text)]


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
    elif asked.paper and asked.unsaved:
        # What is printed is what is on the screen: one sentence, not two that
        # say against each other.
        said = (
            "With your changes, some of them not yet saved; the marks are those of "
            "what is saved."
        )
        made.append(Line(kind="failed", text=said))
    elif as_read and changes:
        what = "change is" if changes == 1 else f"{changes:,} changes are"
        made.append(Line(kind="corrected", text=f"As read: your {what} not in it."))
    elif changes:
        what = _count(changes, "change", "changes")
        made.append(Line(kind="corrected", text=f"With your {what}."))
    else:
        made.append(Line(kind="none", text="As read, with no changes of yours."))
    if asked.unsaved and not asked.paper:
        said = "Changes made on the screen that are not saved are not in it."
        made.append(Line(kind="failed", text=said))
    made += _not_read(taken, as_read=as_read)
    made += _marked(taken, as_read=as_read)
    made += _answered(taken, as_read=as_read)
    made += _unchecked(taken, as_read=as_read)
    if not as_read and taken.applied.not_applied:
        count = len(taken.applied.not_applied)
        what = _count(count, "change does", "changes do")
        said = f"{what} not fit what was read, and is not in it."
        made.append(Line(kind="failed", text=said))
    if asked.earlier:
        said = "Changes of an earlier reading of the document are not in it."
        made.append(Line(kind="corrected", text=said))
    if asked.paper and taken.standing(as_read=as_read):
        said = "The places to look at are listed on the last page."
        made.append(Line(kind="none", text=said))
    return made


def offer(taken: Taken) -> Offer:
    sheets = _sheets(taken, as_read=True)
    tables = sum(one.table is not None for one in sheets)
    return Offer(
        # The Word file and the web page take as much as each other.
        no_document=export_html.refusal(taken.result) or None,
        no_excel=export_xlsx.refusal(sheets) or None,
        no_csv=export_csv.refusal(sheets) or None,
        changes=len(taken.values),
        left=len(taken.left),
        changed=lines(taken, as_read=False),
        places=_paper_places(taken) if taken.asked.paper else [],
        read=lines(taken, as_read=True),
        tables=tables,
        **taken_pictures.offered(
            taken.result,
            has_file=taken.asked.pictures is not None,
            unread=_unread(taken.asked).keys(),
        ),  # pyright: ignore[reportArgumentType]
    )


def _notes(taken: Taken, *, as_read: bool, counted: bool = True) -> list[str]:
    """What a file says at its top. ``counted`` adds how many findings are open and
    settled, which the writers of the table files say for themselves."""
    return [
        f"From {taken.asked.name}, read by Avikala.",
        *(line.text for line in lines(taken, as_read=as_read)),
        *([one.text for one in _settled(taken, as_read=as_read)] if counted else []),
    ]


# --- The text of the document: Markdown, Word and the web page ---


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


def _latin(result: Result) -> bool:
    return any(
        one.check == LANGUAGE_CHECK and one.rule == LATIN_ONLY
        for one in result.findings
    )


def _parts(
    elements: Sequence[Element],
    result: Result,
    links: Mapping[str, str] | None = None,
) -> Iterator[tuple[Element, str]]:
    """Each element that is shown, in order, with its Markdown as core's writer
    gives it, with the findings and checks of the result handed over, so that its
    lines are kept: of a table that may have lost a column, of another script
    than the language named, and footnotes and side text in their places. They
    are written one by one, so that what the app adds stands by its own part."""
    findings: dict[str, list[ResultFinding]] = {}
    for one in result.findings:
        if one.element and one.rule != LATIN_ONLY:
            findings.setdefault(one.element, []).append(one)
    for element in shown_elements(elements):
        written = to_markdown(
            [element],
            links,
            findings=findings.get(element.id, []),
            checks=result.checks,
        ).rstrip("\n")
        yield element, written


def _lined(finding: Finding) -> bool:
    """Whether core's writer gives a finding a line."""
    column = finding.check == COLUMN_CHECK and finding.kind == "doubtful"
    return column or finding.check in (LANGUAGE_CHECK, UNSURE_CHECK)


def _of_no_part(result: Result) -> Mapping[int, str]:
    """The lines, in core's own words, of the findings about a page or the whole
    document, by page, 0 for the document; that of a document in Latin letters is
    written apart."""
    findings: dict[int, list[ResultFinding]] = {}
    for one in result.findings:
        if one.element is None and one.rule != LATIN_ONLY:
            findings.setdefault(one.page or 0, []).append(one)
    lines: dict[int, str] = {}
    for page, of_it in findings.items():
        # With no element to write, the writer gives those lines and no others.
        written = to_markdown([], findings=of_it, checks=result.checks)
        lines[page] = written.rstrip("\n")
    return lines


_TYPED = "Typed by you: this part was not read."


def _answered_by(done: Sequence[corrected.Standing]) -> dict[str, str]:
    """By its element, by its page's number for one about a page, or by "" for the
    whole document, what a person answered of a line that core's writers put
    there."""
    answered: dict[str, str] = {}
    for one in done:
        if _lined(one.finding):
            found = one.finding
            key = "" if found.whole_document else found.element or f"{found.page}"
            answered[key] = f"{_ANSWERED[one.state]}."
    return answered


def _body(
    elements: Sequence[Element],
    result: Result,
    done: Sequence[corrected.Standing],
    typed: Set[str],
    links: Mapping[str, str] | None = None,
) -> str:
    """The parts of the document, each with what is to be said by it: that it was
    not read, or was typed by a person, and what was answered of the line that
    stands under it."""
    answered = {key: f"*{said}*" for key, said in _answered_by(done).items()}
    blocks: list[str] = []
    if _latin(result):
        blocks.append(LATIN_LINE)  # Of the whole document, so above it all.
    lines = dict(_of_no_part(result))
    blocks.append(lines.pop(0, ""))
    blocks.append(answered.get("", ""))
    for element, written in _parts(elements, result, links):
        if written and (line := lines.pop(element.page, "")):
            blocks += (line, answered.get(f"{element.page}", ""))
        blocks.append(written)
        failed = element.status is ElementStatus.FAILED
        # Where the writer says a failed part only in a comment, which is not
        # seen where the Markdown is shown, a line is put after it.
        if failed and written and "\n[" not in written:
            blocks.append(f"*{_said_of(element)}*")
        if element.id in typed:
            blocks.append(f"*{_TYPED}*")
        blocks.append(answered.get(element.id, ""))
    return "\n\n".join(block for block in blocks if block)


_KIND_WORDS = {
    "does_not_add_up": "Does not add up",
    "doubtful": "Doubtful",
    "could_not_be_judged": "Could not be judged",
    "failed": "Not read",
}


def _numbered(what: str, numbers: Sequence[int]) -> str:
    if len(numbers) == 1:
        return f"{what} {numbers[0]}"
    named = ", ".join(map(str, numbers[:-1]))
    return f"{what}s {named} and {numbers[-1]}"


def _at(finding: Finding, elements: Mapping[str, Element]) -> str:
    """The place of one finding, as it is named before what it says."""
    if finding.whole_document:
        return "the whole document"
    said = [f"page {finding.page}"]
    if element := elements.get(finding.element or ""):
        what = "table" if element.type is ElementType.TABLE else "part"
        said.append(f"{what} {element.id}")
    if finding.rows:
        said.append(_numbered("row", finding.rows))
    if finding.rows_added:
        said.append("an added row")
    if finding.columns:
        said.append(_numbered("column", finding.columns))
    return ", ".join(said)


def _line(one: corrected.Standing, named: Callable[[Finding], str]) -> str:
    """What was found, or what a person did about it, its place and the reason."""
    if one.state == "open":
        said = _KIND_WORDS[one.finding.kind]
        if one.new:
            said = f"Found after your changes. {said}"
    else:
        said = _ANSWERED[one.state]
    return f"{said}, {named(one.finding)}: {one.finding.reason}"


def _paper_places(taken: Taken) -> list[PaperPlace]:
    """The marks as the last sheet lists them: what is still open, the most
    pressing first, then what was answered; each with its place as the screen
    numbers it, so that its number can stand there."""
    named = Places(_elements(taken, as_read=False)).of
    # The same findings twice: as the screen numbers their rows, and as the
    # written tables do, which the words speak of.
    pairs = list(
        zip(
            taken.standing(as_read=False),
            _as_written(taken, as_read=False),
            strict=True,
        )
    )
    still = sorted(
        (pair for pair in pairs if pair[1].state == "open"),
        key=lambda pair: list(_KIND_WORDS).index(pair[1].finding.kind),
    )
    done = [pair for pair in pairs if pair[1].state != "open"]
    # All of them: paper is what somebody else gets, and no "and more".
    made: list[PaperPlace] = []
    for screen, written in (*still, *done):
        finding = screen.finding
        words = _line(written, named)
        if finding.whole_document:
            made.append(PaperPlace(words=words))
            continue
        made.append(
            PaperPlace(
                words=words,
                page=finding.page,
                element=finding.element,
                block=finding.block,
                row=finding.rows[0] if finding.rows else None,
                column=finding.columns[0] if finding.columns else None,
                added=finding.rows_added[0] if finding.rows_added else None,
            )
        )
    return made


def _listed(
    found: Sequence[corrected.Standing], named: Callable[[Finding], str], more: str
) -> list[str]:
    """One line for each of ``found`` with its place and reason, up to a number,
    and the rest counted."""
    made: list[str] = []
    for one in found[:_ANSWERS_WRITTEN]:
        made.append(_line(one, named))
    if (rest := len(found) - _ANSWERS_WRITTEN) > 0:
        made.append(f"And {rest:,} more {more}.")
    return made


def _elements(taken: Taken, *, as_read: bool) -> list[Element]:
    """The elements that Markdown, Word and the web page are given: those read, or
    with the corrections written in, numbered in the order they stand. What
    every writer is to be given of the elements is made here and nowhere else."""
    elements = taken.result.elements if as_read else _written_back(taken)
    return [
        one.model_copy(update={"reading_order": order})
        for order, one in enumerate(elements)
    ]


@dataclass(frozen=True)
class _Said:
    """What a file of text says beside what was read."""

    top: list[str]
    """At its head: what the file says of itself, then each mark that is still
    open and each that was answered, with its place."""
    done: list[corrected.Standing]
    typed: Set[str]
    """The parts that were not read and that a person typed."""


def _said(
    taken: Taken,
    elements: Sequence[Element],
    *,
    as_read: bool,
    named: Callable[[Finding], str],
    pictures: str | None = None,
) -> _Said:
    """What a file of ``elements`` says, each mark's place as ``named`` says it;
    ``pictures`` is what is to be said of pictures that are not in it."""
    standing = _as_written(taken, as_read=as_read)
    # The most pressing first.
    still = sorted(
        (one for one in standing if one.state == "open"),
        key=lambda one: list(_KIND_WORDS).index(one.finding.kind),
    )
    done = [one for one in standing if one.state != "open"]
    top = [*_notes(taken, as_read=as_read), *filter(None, [pictures])]
    top += _listed(still, named, "places still marked")
    top += _listed(done, named, "places that you answered")
    typed = {
        one.id
        for one in taken.result.elements
        if not as_read and one.status is ElementStatus.FAILED
    } - {one.id for one in elements if one.status is ElementStatus.FAILED}
    return _Said(top, done, typed)


# The checks whose lines are said of what was read.
_OF_WHAT_WAS_READ = (LANGUAGE_CHECK, UNSURE_CHECK)


def _still_lined(
    taken: Taken, done: Sequence[corrected.Standing], *, as_read: bool, markdown: bool
) -> tuple[Result, Sequence[corrected.Standing]]:
    """The result whose findings core's writers are given, and of what was
    answered that which is said by their lines. A line of the check of the letters,
    or of an unsure reading, is said of what was read: once a person changed the
    part, it is not said. Where a person answered that it is right as read, it is
    said as long as that answer stands beside it, as it does everywhere in the
    Markdown, and in the Word file and the web page not for a page or for an unsure
    document. As read, it is said."""
    if as_read:
        return taken.result, done

    def about(finding: Finding) -> tuple[str, str | None, int | None]:
        if finding.whole_document:
            return finding.check, None, None
        return finding.check, finding.element, None if finding.element else finding.page

    def lined(one: corrected.Standing) -> bool:
        found = one.finding
        beside = (
            markdown
            or found.element
            or (found.whole_document and found.check == LANGUAGE_CHECK)
        )
        return one.state == "open" or (one.state == "looked_at" and bool(beside))

    of_read = [
        one
        for one in _as_written(taken, as_read=False)
        if one.finding.check in _OF_WHAT_WAS_READ
    ]
    gone = {about(one.finding) for one in of_read if not lined(one)}
    gone -= {about(one.finding) for one in of_read if lined(one)}
    if not gone:
        return taken.result, done
    findings = tuple(
        one
        for one in taken.result.findings
        if (one.check, one.element, None if one.element else one.page) not in gone
    )
    # What was answered of a line that is gone, and stood under no part, is not
    # said by itself: the top of the file lists it.
    kept = [
        one for one in done if one.finding.element or about(one.finding) not in gone
    ]
    return taken.result.model_copy(update={"findings": findings}), kept


def markdown(
    taken: Taken,
    *,
    as_read: bool,
    links: Mapping[str, str] | None = None,
    said_of_pictures: str | None = None,
) -> bytes:
    """The text of every page, in reading order, under what the file says of
    itself. A part that was not read is said in its place, and what a person
    answered of a finding is said at its line and at the top."""
    elements = _elements(taken, as_read=as_read)
    # The Markdown, which programs read too, names parts by their identifiers.
    by_id = {one.id: one for one in elements}
    said = _said(
        taken,
        elements,
        as_read=as_read,
        named=lambda finding: _at(finding, by_id),
        pictures=said_of_pictures,
    )
    result, done = _still_lined(taken, said.done, as_read=as_read, markdown=True)
    body = _body(elements, result, done, said.typed, links)
    head = [f"> {_paragraph(line)}" for line in said.top]
    text = "\n>\n".join(head) + "\n\n" + body + "\n"
    return text.encode("utf-8", errors="replace")


# What a file says of a sample's pictures, which are not cut.
_NO_PICTURES_OF_A_SAMPLE = (
    "The pictures are not in this file: a sample holds only pictures of its pages."
)


def _left_out(made: taken_pictures.Cut) -> str | None:
    """What a file says of the pictures that are not in it."""
    if not made.not_in:
        return None
    why = ", ".join(f"{count:,} ({reason})" for reason, count in made.not_in.items())
    return f"{made.saved:,} of {made.of:,} pictures are in this file. Not in it: {why}."


def _under(done: Sequence[corrected.Standing], typed: Set[str]) -> dict[str, list[str]]:
    """What the Word file and the web page say under each element. Core writes
    its own line for each finding: what was answered of it stands under that of a
    part, and under that of a document in Latin letters. Of an unsure page or
    document the list at the top says it."""
    after: dict[str, list[str]] = {key: [_TYPED] for key in typed}
    placed = [
        one
        for one in done
        if one.finding.element
        or (one.finding.whole_document and one.finding.check == LANGUAGE_CHECK)
    ]
    for key, answer in _answered_by(placed).items():
        after.setdefault(key, []).append(answer)
    return after


def document(
    taken: Taken, kind: Literal["docx", "html"], *, as_read: bool
) -> tuple[dict[str, object], bytes]:
    """The Word file or the web page, and how many of the pictures it holds. It
    says what the Markdown says, by the same lines."""
    elements = _elements(taken, as_read=as_read)
    source = taken.asked.pictures
    cut: taken_pictures.Cut | None = None
    of_pictures: str | None = None
    if taken_pictures.pictured(taken.result):
        if source is None:
            of_pictures = _NO_PICTURES_OF_A_SAMPLE
        else:
            unread = _unread(taken.asked)
            cut = taken_pictures.cut(source, taken.result, elements, unread=unread)
            of_pictures = _left_out(cut)
    places = Places(elements)
    said = _said(
        taken, elements, as_read=as_read, named=places.of, pictures=of_pictures
    )
    result, done = _still_lined(taken, said.done, as_read=as_read, markdown=False)
    after = _under(done, said.typed)
    write = export_docx.to_docx if kind == "docx" else export_html.to_html
    content = write(
        elements,
        findings=result.findings,
        checks=result.checks,
        pictures=None if cut is None else cut.pictures,
        notes=said.top,
        after=after,
        title=taken.asked.name,
        language=taken.asked.language,
        max_bytes=MOST_BYTES,
    )
    if cut is None:
        return {}, content
    told = {"saved": cut.saved, "of": cut.of, "not": cut.not_in}
    return {"pictures": told}, content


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
        block, old = now.blocks[number], was.blocks[number]
        source, text_format = part.source, TextFormat.MARKDOWN
        if block != old:
            # A further table is written from its grid, as the first.
            at = (element.id, number + 1)
            grid = _table_text(blocks[number][1], block, old, tables, at)
            if grid is None:
                source = _source(block)
            else:
                source, text_format = grid, TextFormat.HTML
        yield element.model_copy(
            update={
                "id": f"{element.id}-{number}",
                "type": ElementType.OTHER,
                "layout_label": None,
                "text": source,
                "text_format": text_format,
            }
        )


# --- Tables: Excel and CSV ---


def _sheets(taken: Taken, *, as_read: bool) -> list[SheetTable]:
    """The tables of the document, each grid the app shows by its block, as
    read: the corrections are put in by the export itself."""
    typed = {one.place.element for one in taken.values if isinstance(one, Correction)}
    short = {
        one.element
        for one in taken.asked.findings
        if one.check == COLUMN_CHECK and one.kind == "doubtful"
    }
    # Of those, the ones that a person has said are right as read.
    called_right = {
        one.finding.element
        for one in taken.standing(as_read=as_read)
        if one.finding.check == COLUMN_CHECK and one.state == "looked_at"
    }
    made: list[SheetTable] = []
    for element in sorted(taken.result.elements, key=lambda one: one.reading_order):
        place = (element.id, element.page, element.bounding_box)
        a_table = element.type is ElementType.TABLE
        if element.status is ElementStatus.FAILED:
            if a_table:
                why = element.error.message if element.error else ""
                why = why.removeprefix("not read: ")
                if element.id in typed and not as_read:
                    why = "what was typed for it is on the Corrections sheet"
                made.append(SheetTable(*place, None, not_read=f"not read: {why}"))
            continue
        blocks = drawn(element)
        grids = 0
        for number, (block, table) in enumerate(blocks, 1):
            if isinstance(block, TableBlock) and table is not None:
                table = replace(table, caption=block.table.caption or "")
                made.append(
                    SheetTable(
                        *place,
                        table,
                        block=number,
                        may_have_lost_a_column=element.id in short,
                    )
                )
                grids += 1
        if grids or not (a_table or made_of(element) == "table"):
            continue
        # Shown as text: read as the pipeline reads it, as the command does.
        # A byte order mark at its start is no part of it.
        text = _shown((element.text or "").removeprefix("\ufeff"))
        table = read_table(text, element.text_format or TextFormat.HTML)
        why = "" if table else "not read: it is not a table that can be read"
        made.append(
            SheetTable(
                *place,
                table,
                block=1,
                not_read=why,
                may_have_lost_a_column=element.id in short,
            )
        )
    return [
        replace(
            one,
            table=None if one.table is None else _shown_table(one.table),
            not_read=_shown(one.not_read),
            column_answer="left as read by you"
            if one.element_id in called_right
            else "",
        )
        for one in made
    ]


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
                    texts=tuple(map(_shown, entry.now)),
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
                read=_shown(entry.read),
                now=_shown(entry.now),
                at=entry.at,
                page=pages.get(place.element),
            )
        )
    return made


_STATUS = {
    "open": "",
    "looked_at": "Left as read by you",
    "changed": "You changed what it names",
}


def _status(one: corrected.Standing) -> str:
    """Where a finding stands, as its row in a table says it."""
    if one.state == "holds":
        said = "Adds up with your change"
    elif one.state == "gone":
        said = "No longer found with your change"
    else:
        said = _STATUS[one.state]
    if one.new:
        return "; ".join(filter(None, ("Found after your changes", said)))
    return said


def _as_written(taken: Taken, *, as_read: bool) -> list[corrected.Standing]:
    """Where each finding stands, its rows numbered as the tables are written:
    with the added ones among them."""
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
    made: list[corrected.Standing] = []
    for one in taken.standing(as_read=as_read):
        finding = one.finding
        if names := rows.get((finding.element or "", finding.block or 0)):
            named = [*(finding.rows or []), *(finding.rows_added or [])]
            written = sorted(names.index(row) + 1 for row in named if row in names)
            update = {"rows": written or None, "rows_added": None}
            one = replace(one, finding=finding.model_copy(update=update))
        made.append(one)
    return made


def _sheet_findings(
    taken: Taken, sheets: Sequence[SheetTable], *, as_read: bool
) -> list[ExportFinding]:
    """Every finding, where it stands, its rows as the tables are written."""
    grids = {
        (one.element_id, one.block)
        for one in sheets
        if one.table is not None and one.block is not None
    }
    made: list[ExportFinding] = []
    for one in _as_written(taken, as_read=as_read):
        finding = one.finding
        key = (finding.element or "", finding.block or 0)
        made.append(
            ExportFinding(
                kind=Kind(finding.kind),
                page=None if finding.whole_document else finding.page,
                element_id=finding.element or "",
                block=finding.block if key in grids else None,
                rows=tuple(finding.rows or ()),
                columns=tuple(finding.columns or ()),
                # As the workbook calls it, which counts what it judged of.
                check="table" if finding.check == "tables" else finding.check,
                reason=_shown(finding.reason),
                found=_shown(finding.found or ""),
                expected=_shown(finding.expected or ""),
                status=_status(one),
                settled=one.state != "open",
            )
        )
    # The places said under their check, and not marked, are findings too.
    made += [
        ExportFinding(
            kind=Kind.COULD_NOT_BE_JUDGED,
            page=place.page,
            element_id=place.element or "",
            block=place.block if (place.element, place.block) in grids else None,
            check=check.id,
            reason=_shown(place.reason),
        )
        for check in taken.asked.checks
        for place in check.unjudged or []
    ]
    return made


_STATES = {"done": "Done", "incomplete": "In part", "could_not_run": "Could not run"}


# The check of tables, without how many stated totals it found (as the screen).
_UNCOUNTED = "Shape and stated totals of tables"


def _counted(check: Check) -> bool:
    return check.id == "tables" and check.name.startswith(COUNTED)


def _checks_sheet(taken: Taken, *, changed: bool) -> ExtraSheet:
    """What was checked of the document as it was read, and how far. ``changed``:
    the file holds what a person changed, of which the count of stated totals
    that add up is not said, nor that no sums were checked."""
    rows = [
        (
            _shown(_UNCOUNTED if changed and _counted(check) else check.name),
            "Not checked" if check.quiet else _STATES[check.state],
            _shown(
                _NO_TOTAL_AS_READ
                if changed and check.id == "totals"
                else check.why or _gathered(check)
            ),
        )
        for check in taken.asked.checks
    ]
    return ExtraSheet("Checks", [("Check", "State", "Why"), *rows])


def _tables_of(taken: Taken, *, as_read: bool) -> dict[str, Any]:
    """What both exports are given."""
    sheets = _sheets(taken, as_read=as_read)
    # As read, nothing a person typed is in any sheet or file.
    changes = [] if as_read else _sheet_changes(taken, sheets)
    # The export says how many are settled itself.
    return {
        "source": sheets,
        "findings": _sheet_findings(taken, sheets, as_read=as_read),
        "corrections": changes or None,
        "apply_corrections": not as_read,
        "notes": [_shown(one) for one in _notes(taken, as_read=as_read, counted=False)],
        "extra_sheets": [
            _checks_sheet(taken, changed=not as_read and bool(taken.values))
        ],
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


def result_file(taken: Taken) -> bytes:
    """The result as read: the file as it is, byte for byte. Of a reading that did
    not reach the end, what was not read stands in it as failed elements, as the
    pipeline writes a part it could not read, so that a program sees it."""
    if not (taken.asked.gaps.parts or taken.asked.gaps.pages):
        return taken.content
    result = taken.unnamed
    text = to_markdown(result.elements, findings=result.findings, checks=result.checks)
    return result.model_copy(update={"markdown": text}).model_dump_json().encode()


def corrections_file(taken: Taken) -> bytes:
    """The corrections, which name the JSON they go with by its hash."""
    asked = taken.asked
    made = CorrectionsFile(
        schema_version=corrections.SCHEMA_VERSION,
        document=asked.document,
        result=f"sha256:{hashlib.sha256(result_file(taken)).hexdigest()}",
        revision=asked.revision,
        corrections=asked.entries,
    )
    return (made.model_dump_json(exclude_none=True, indent=1) + "\n").encode()


def file_of(taken: Taken, kind: DownloadKind, *, as_read: bool) -> bytes:
    match kind:
        case "json":
            return result_file(taken)
        case "corrections":
            return corrections_file(taken)
        case "markdown":
            return markdown(taken, as_read=as_read)
        case "xlsx":
            return xlsx(taken, as_read=as_read)
        case "csv":
            return csv_zip(taken, as_read=as_read)
        case "pictures" | "markdown_pictures":
            raise ValueError("made by pictures_of")
        case "docx" | "html":
            raise ValueError("made by document")


def _unread(asked: Asked) -> Mapping[str, str]:
    """The parts that were found and not read, of which the text shows no
    picture, with why."""
    return {part.id: _NOT_READ_PART for part in asked.gaps.parts}


def pictures_of(
    taken: Taken, kind: DownloadKind, *, as_read: bool
) -> tuple[dict[str, object], bytes]:
    """The zip of the pictures, alone or beside the Markdown, and how many of
    them it holds."""
    source = taken.asked.pictures
    assert source is not None  # noqa: S101 - the server's

    def beside(links: Mapping[str, str], said: str | None) -> bytes:
        return markdown(taken, as_read=as_read, links=links, said_of_pictures=said)

    made = taken_pictures.zipped(
        source,
        taken.result,
        beside if kind == "markdown_pictures" else None,
        taken.asked.markdown_name,
        unread=_unread(taken.asked),
    )
    told = {"saved": made.saved, "of": made.of, "not": made.not_in}
    return {"pictures": told}, made.content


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
            outcome=one.outcome,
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
        try:
            return _done(found, asked)
        except taken_pictures.ChangedError:
            message = "the document's file has changed or is not there"
            return {"refused": message}, b""


def _done(found: Taken, asked: Asked) -> tuple[dict[str, object], bytes]:
    match asked.do:
        case "picture":
            assert asked.pictures is not None  # noqa: S101 - the server's
            assert asked.element is not None  # noqa: S101 - the server's
            place = taken_pictures.place_of(found.result, asked.element)
            # Of a part that was not read the text shows no picture.
            if place is None or asked.element in _unread(asked):
                return {"missing": True}, b""
            made = taken_pictures.one_picture(
                asked.pictures, found.result, asked.element
            )
            if isinstance(made, str):
                return {"refused": made}, b""
            return {"page": place[0], "number": place[1]}, made
        case "offer":
            return {"offer": offer(found).model_dump(mode="json")}, b""
        case "check":
            return {"checked": checked_again(found)}, b""
        case "file":
            assert asked.kind is not None  # noqa: S101 - the server's
            if asked.kind in ("pictures", "markdown_pictures"):
                return pictures_of(found, asked.kind, as_read=asked.as_read)
            try:
                if asked.kind in ("docx", "html"):
                    return document(found, asked.kind, as_read=asked.as_read)
                return {}, file_of(found, asked.kind, as_read=asked.as_read)
            except ExportError as error:
                # It names limits and places, and quotes no document.
                return {"refused": str(error)}, b""


def main() -> None:
    serve(handle)


if __name__ == "__main__":
    main()
