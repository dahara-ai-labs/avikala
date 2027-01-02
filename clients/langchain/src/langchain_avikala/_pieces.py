"""A result as **pieces**: LangChain ``Document``s with their text, their
metadata and their IDs (C402, C408 to C412).

A piece's metadata is flat: text, whole numbers and decimals, so that no vector
store refuses or drops any of it, and it is the same for the same reading.
"""

import json
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from functools import partial
from typing import Literal

from langchain_core.documents import Document

from avikala.pipeline.details import count_contents
from avikala.pipeline.figure_lines import (
    END_OF_LETTERING,
    LETTERING_FOLLOWS,
    figure_line,
)
from avikala.pipeline.markdown import (
    has_figure_line,
    is_furniture,
    shown_elements,
    to_markdown,
)
from avikala.result import (
    Check,
    CheckState,
    Element,
    ElementStatus,
    ElementType,
    Finding,
    FindingKind,
    Page,
    Result,
)
from langchain_avikala._details import DATES_NOT_READ, Counting, Stated

Mode = Literal["document", "page", "element"]

MAX_REMARKS = 20
"""The lines of ``remarks`` at most, besides those of the whole document: the
checks that were not finished, and what was found of it all. The last then says
how many more there are."""

MAX_SECTION = 200
"""The characters of a heading in ``section`` at most."""

# The IDs of the pieces are made in a namespace of the package's own.
# This URL is a name and not a link: it keeps the organisation's old address,
# since another one would change the ID of every piece already in a store.
_NAMESPACE = uuid.uuid5(
    uuid.NAMESPACE_URL, "https://github.com/daharalabs/avikala/langchain"
)

# The decimals of a number that is not whole: a store gives more back changed.
_DECIMALS = 6

_HEADINGS = frozenset({ElementType.TITLE, ElementType.SECTION_HEADING})

type Metadata = dict[str, str | int | float]

# The Markdown of some elements.
type _Write = Callable[[Sequence[Element]], str]


class Kind(Enum):
    """What is counted in a piece, in the order in which ``remarks`` says it."""

    FAILED = ("failed_elements", "failed element", "failed elements")
    FINDING = ("findings", "finding", "findings")
    NOT_JUDGED = ("not_judged", "place not judged", "places not judged")
    WITHOUT_TEXT = (
        "elements_without_text",
        "element without text",
        "elements without text",
    )

    def __init__(self, key: str, one: str, several: str) -> None:
        self.key = key
        """Of the metadata."""

        self._one, self._several = one, several

    def counted(self, number: int) -> str:
        return f"{number} {self._one if number == 1 else self._several}"


# How a check that did not do all it was to do is said.
_UNFINISHED = {
    CheckState.COULD_NOT_RUN: "could not run",
    CheckState.INCOMPLETE: "did not look at everything",
}


def _checks(checks: Sequence[Check]) -> str:
    """The least that can be said of all ``checks``. A result that names none,
    as one of 1.0.0, is ``unknown``: nobody is known to have looked."""
    states = {check.state for check in checks}
    for worst in (CheckState.COULD_NOT_RUN, CheckState.INCOMPLETE, CheckState.DONE):
        if worst in states:
            return worst.value
    return "unknown"


def pieces(
    result: Result, *, source: str, sha: str, mode: Mode, stated: Stated | None = None
) -> list[Document]:
    """The pieces of ``result``, the result of the document ``source`` whose
    bytes have the SHA-256 ``sha``, in the given mode. ``stated`` says what
    stands in it, and by default nothing of its dates."""
    stated = stated or Stated(result, source=source)
    reading = _Reading(result, source=source, sha=sha, mode=mode, stated=stated)
    if mode == "document":
        return [reading.whole()]
    found: list[Document] = []
    sections = _sections(result.elements)
    for page in result.pages:
        elements = sorted(
            (element for element in result.elements if element.page == page.number),
            key=lambda element: element.reading_order,
        )
        # The page's elements alone, made once for each page and not for each
        # piece: what is counted of one then takes no longer in a long document.
        on_page = reading.with_alone(elements)
        if mode == "page":
            found.append(reading.page(page, on_page, elements))
            continue
        found += [
            reading.element(page, on_page, element, sections[element.id])
            for element in elements
        ]
        if reading.has_a_piece_of_its_own(page) or not elements:
            found.append(reading.page_itself(page, elements))
    return found


def not_read(
    *,
    source: str,
    sha: str | None,
    mode: Mode,
    code: str,
    reason: str,
    dates: bool = False,
) -> Document:
    """The piece that stands for a document that was not read. It has no counts,
    which would read as nothing found. With ``dates`` it says that no date was
    read and that its range of dates is open, so that a filter by date can keep
    it in sight."""
    metadata: Metadata = {"source": source}
    if sha is not None:
        metadata["document_sha256"] = sha
    metadata |= {
        "mode": mode,
        "status": "failed",
        "error": code,
        "remarks": _one_line(reason),
    }
    if dates:
        metadata |= DATES_NOT_READ
    return Document(
        page_content=f"[This document was not read: {code}]",
        metadata=metadata,
        # A place of its own: with that of the document's piece, storing this
        # one would replace what an earlier load read.
        id=_identifier(source, sha, mode, ["not read"]),
    )


def _identifier(
    source: str, sha: str | None, mode: Mode, place: int | str | list[str] | None
) -> str:
    """A UUID made of the source, the document's bytes, the mode and the place:
    nothing for a document, a page's number, an element's ID, or, for a document
    that was not read, a list, which no element's ID can be."""
    return str(uuid.uuid5(_NAMESPACE, json.dumps([source, sha, mode, place])))


@dataclass(frozen=True)
class _Reading:
    """One result, and what each of its pieces takes from it."""

    result: Result
    source: str
    sha: str
    mode: Mode
    stated: Stated

    def whole(self) -> Document:
        text = self.result.markdown
        empty = not text.strip()
        note = _left_out("", self.result.elements, empty=empty)
        if empty:
            text = "[This document has nothing in its Markdown]"
        counting = partial(count_contents, self.result)
        return self._piece(
            None,
            text,
            self.result.elements,
            self.result.findings,
            counting,
            {},
            note,
        )

    def on(self, page: Page) -> list[Finding]:
        """The findings that the text of ``page`` is written with: its own, and
        on the first those of the whole document, whose line the Markdown has
        above everything."""
        return [
            f
            for f in self.result.findings
            if (1 if _of_the_whole_document(f) else f.page) == page.number
        ]

    def page(
        self, page: Page, on_page: Result, elements: Sequence[Element]
    ) -> Document:
        findings = self.on(page)
        text = self._written(elements, findings)
        empty = not to_markdown(elements).strip()
        note = _left_out(f"page {page.number}: ", elements, empty=empty)
        if empty:
            # A line about the whole document can stand on a page with nothing.
            text = "\n".join(filter(None, (text, _empty_page(page))))
        counting = partial(count_contents, on_page, page=page.number)
        return self._piece(
            page.number, text, elements, findings, counting, _size(page), note
        )

    def element(
        self, page: Page, on_page: Result, element: Element, section: str | None
    ) -> Document:
        """The piece of ``element``, which is in ``on_page`` with the others of
        ``page``."""
        box = dict(
            zip(
                ("x0", "y0", "x1", "y1"),
                map(_decimal, element.bounding_box),
                strict=True,
            )
        )
        where: Metadata = _size(page)
        where |= {"element_id": element.id, "type": element.type.value}
        if element.layout_label is not None:
            where["layout_label"] = element.layout_label
        if element.text_format is not None:
            where["text_format"] = element.text_format.value
        if element.confidence is not None:
            where["confidence"] = _decimal(element.confidence)
        where["reading_order"] = element.reading_order
        if section is not None:
            where["section"] = section
        own = [f for f in self.result.findings if f.element == element.id]
        text = _element_text(
            element, partial(self._written, findings=own), self._written
        )
        # What is said of the page is said of each of its parts. The line that
        # the Markdown has of it stands once, in the piece of the page itself.
        of_the_page = [
            f
            for f in self.result.findings
            if f.page == page.number and f.element is None
        ]
        counting = partial(count_contents, on_page, [element])
        return self._piece(
            element.id, text, [element], [*of_the_page, *own], counting, where | box
        )

    def has_a_piece_of_its_own(self, page: Page) -> bool:
        """Whether element mode needs a piece for ``page`` itself, besides those
        of its elements: it has a finding about the page, or a line of the whole
        document's stands there."""
        about = [f for f in self.on(page) if f.element is None]
        own = [f for f in about if not _of_the_whole_document(f)]
        return bool(own) or bool(self._written([], about))

    def page_itself(self, page: Page, elements: Sequence[Element]) -> Document:
        """The piece of type ``page`` in element mode, for a page with no element
        or for which ``has_a_piece_of_its_own``."""
        findings = [f for f in self.on(page) if f.element is None]
        said = self._written([], findings)
        if not elements:
            text = "\n".join(filter(None, (said, _empty_page(page))))
        else:
            text = said or (
                f"[Page {page.number}: see the remarks on the page as a whole]"
            )
        where = _size(page) | {"type": "page"}
        # It holds none of the page's elements, which have pieces of their own,
        # and a page with none is counted as page mode counts it.
        nothing = self.with_alone(())
        counting = (
            partial(count_contents, nothing, ())
            if elements
            else partial(count_contents, nothing, page=page.number)
        )
        return self._piece(page.number, text, [], findings, counting, where)

    def with_alone(self, elements: Sequence[Element]) -> Result:
        """The result with these elements alone."""
        return self.result.model_copy(update={"elements": tuple(elements)})

    def _written(
        self, elements: Sequence[Element], findings: Sequence[Finding] = ()
    ) -> str:
        """The Markdown of ``elements``, with the lines that the pipeline writes
        of ``findings``, as the document's Markdown has them."""
        return to_markdown(elements, findings=findings, checks=self.result.checks)

    def _piece(
        self,
        place: int | str | None,
        text: str,
        elements: Sequence[Element],
        findings: Sequence[Finding],
        counting: Counting,
        where: Metadata,
        note: str | None = None,
    ) -> Document:
        failed = [e for e in elements if e.status is ElementStatus.FAILED]
        empty = [
            e
            for e in elements
            if e.status is ElementStatus.SUCCEEDED and not (e.text or "").strip()
        ]
        # What is of the whole document says something of every piece: it is
        # counted in each, and said apart.
        of_the_whole = [f for f in self.result.findings if _of_the_whole_document(f)]
        own = [f for f in findings if not _of_the_whole_document(f)]
        judged, not_judged = counted([*of_the_whole, *own])
        # What was judged before what could not be.
        doubts = sorted(own, key=_not_judged)
        checks = self.result.checks
        metadata: Metadata = {
            "source": self.source,
            "document_sha256": self.sha,
            "mode": self.mode,
            "schema_version": self.result.schema_version,
            "pages": len(self.result.pages),
            **where,
            "status": "partial" if failed else "succeeded",
            "failed_elements": len(failed),
            "elements_without_text": len(empty),
            "findings": judged,
            "not_judged": not_judged,
            "checks": _checks(checks),
        }
        if checks:
            metadata["checks_named"] = ", ".join(check.id for check in checks)
        # What is of the document, and so said as such in each of its pieces:
        # the checks that were not finished, and what was found of it all.
        of_the_document = [
            *(
                f"check {check.id}, of the whole document, "
                f"{_UNFINISHED[check.state]}: {check.why}"
                for check in checks
                if check.state is not CheckState.DONE
            ),
            *(f"whole document: {finding.reason}" for finding in of_the_whole),
        ]
        # The worst first, as the last lines are the ones that are left out.
        lines = [
            *(
                (Kind.FAILED, f"page {e.page}, {e.id}: not read: {_why(e)}")
                for e in failed
            ),
            *(
                (Kind.NOT_JUDGED if _not_judged(f) else Kind.FINDING, _said(f))
                for f in doubts
            ),
            *(
                (
                    Kind.WITHOUT_TEXT,
                    f"page {e.page}, {e.id}: {e.type.value}: no text was read from it",
                )
                for e in empty
            ),
        ]
        if remarks := _remarks(
            of_the_document, note, lines, by_element=self.mode == "element"
        ):
            metadata["remarks"] = remarks
        # After the released keys, whose order stays as it was.
        held = None if place is None else elements
        metadata |= self.stated.metadata(held, counting)
        return Document(
            page_content=text,
            metadata=metadata,
            id=_identifier(self.source, self.sha, self.mode, place),
        )


def _why(element: Element) -> str:
    assert element.error is not None  # noqa: S101 - a failed element has one
    return element.error.message


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _not_judged(finding: Finding) -> bool:
    return finding.kind is FindingKind.COULD_NOT_BE_JUDGED


def _of_the_whole_document(finding: Finding) -> bool:
    """A finding with no page is of the whole document."""
    return finding.page is None


def counted(findings: Iterable[Finding]) -> tuple[int, int]:
    """How many of ``findings`` are doubts, and how many are places that could
    not be judged."""
    every = list(findings)
    not_judged = sum(map(_not_judged, every))
    return len(every) - not_judged, not_judged


def _said(finding: Finding) -> str:
    element = f", {finding.element}" if finding.element else ""
    return f"page {finding.page}{element}: {finding.reason}"


def _remarks(
    of_the_document: Sequence[str],
    note: str | None,
    lines: Sequence[tuple[Kind, str]],
    *,
    by_element: bool,
) -> str:
    """The lines ``of_the_document``, never cut; then at most ``MAX_REMARKS``
    lines, the ``note`` first and the last saying how many more of each kind
    there are."""
    counted = [] if note is None else [note]
    room = MAX_REMARKS - len(counted)
    if len(lines) > room:
        more = Counter(kind for kind, _ in lines[room - 1 :])
        rest = ", ".join(kind.counted(more[kind]) for kind in Kind if more[kind])
        ending = "" if by_element else "; element mode has a piece for each"
        counted += [line for _, line in lines[: room - 1]]
        counted.append(f"more not shown: {rest}{ending}")
    else:
        counted += [line for _, line in lines]
    return "\n".join(map(_one_line, [*of_the_document, *counted]))


def _decimal(number: float) -> float:
    return round(float(number), _DECIMALS)


def _size(page: Page) -> Metadata:
    return {
        "page": page.number,
        "page_width": _decimal(page.width),
        "page_height": _decimal(page.height),
        "page_unit": page.unit.value,
    }


def _empty_page(page: Page) -> str:
    return f"[Page {page.number} has nothing in its Markdown]"


def _lettered_picture(element: Element) -> bool:
    """Whether ``element`` is a picture of a header or footer with lettering: the
    Markdown has a line for it, and none of its words."""
    return (
        has_figure_line(element)
        and is_furniture(element.type, element.layout_label)
        and bool((element.text or "").strip())
    )


def _left_out(place: str, elements: Sequence[Element], *, empty: bool) -> str | None:
    """The line that says what was read of ``elements`` and is not in their
    Markdown, or ``None``: the lettering of header and footer pictures, and,
    where the Markdown is ``empty``, everything else it leaves out, by type."""
    types: dict[str, None] = {}
    if empty:
        shown = {element.id for element in shown_elements(elements)}
        types = dict.fromkeys(
            "side text" if element.layout_label == "aside_text" else element.type.value
            for element in sorted(elements, key=lambda element: element.reading_order)
            if element.id not in shown and (element.text or "").strip()
        )
    if any(map(_lettered_picture, elements)):
        types["lettering of a picture in the header or footer"] = None
    if not types:
        return None
    return (
        f"{place}read, but left out of the Markdown: {', '.join(types)}; element "
        "mode has it"
    )


def _element_text(element: Element, write: _Write, plain: _Write) -> str:
    """The text of the piece of ``element``: what the Markdown has of it, what it
    would have of it as a paragraph where it leaves it out, and otherwise that it
    was not read. ``write`` is the pipeline's writer with what the checks say of
    the element, and ``plain`` without."""
    written = write([element])
    place = f"{element.id} on page {element.page}"
    if element.status is ElementStatus.FAILED:
        # Only a line that is seen where the Markdown is shown says it: not the
        # comment, and not the line of a check, which says something else.
        if _seen(plain([element])):
            return written
        missing = f"[{place} was not read]"
        doubts = _seen(written)
        return "\n\n".join((missing, *doubts)) + "\n" if doubts else missing
    if to_markdown([element]).strip():
        if _lettered_picture(element):
            return _with_lettering(element, written, plain)
        return written
    if (element.text or "").strip():
        return _as_paragraph(element, write)
    missing = f"[{place} has no text: its content was not read]"
    return f"{missing}\n\n{written}" if written.strip() else missing


def _seen(markdown: str) -> list[str]:
    """The lines of ``markdown`` that are seen where it is shown."""
    lines = markdown.split("\n")
    return [line for line in lines if line.strip() and not line.startswith("<!--")]


def _with_lettering(element: Element, written: str, plain: _Write) -> str:
    """A picture of a header or footer with its lettering, between the two lines
    that the Markdown has around the lettering of a figure of the body. Its own
    line in ``written`` says that the lettering is elsewhere, and what follows
    that line is what the checks say of the picture."""
    said = written.partition("\n")[2].strip("\n")
    blocks = (
        figure_line(element, LETTERING_FOLLOWS),
        _as_paragraph(element, plain).strip("\n"),
        figure_line(element, END_OF_LETTERING),
        said,
    )
    return "\n\n".join(filter(None, blocks)) + "\n"


def _as_paragraph(element: Element, write: _Write) -> str:
    """What the Markdown leaves out of ``element``, written by the pipeline's own
    function all the same, as a paragraph would be, so that it is as safe."""
    paragraph = {"type": ElementType.PARAGRAPH, "layout_label": None}
    return write([element.model_copy(update=paragraph)])


def _sections(elements: Iterable[Element]) -> dict[str, str | None]:
    """The heading that each element stands under, by element ID: the last
    before it in reading order, over the end of a page too. After a heading that
    was not read there is none, as the one before would be wrong, and none is
    better than a wrong one."""
    ordered = sorted(elements, key=lambda element: element.reading_order)
    # Print that was not read and has no label, of which the pipeline does not
    # know the kind, may be a heading. It is listed after its page's regions,
    # wherever it is, so it ends the section from the start of its page, and
    # again at its own place.
    unread = {
        element.id: element.page
        for element in ordered
        if element.status is ElementStatus.FAILED
        and element.type is ElementType.OTHER
        and element.layout_label is None
    }
    pages = set(unread.values())
    found: dict[str, str | None] = {}
    section: str | None = None
    page = 0
    for element in ordered:
        if element.page != page:
            page = element.page
            if page in pages:
                section = None
        if element.id in unread:
            section = None
        found[element.id] = section
        if element.type in _HEADINGS and not is_furniture(
            element.type, element.layout_label
        ):
            # A heading that failed has no text, as one that was not sent has.
            section = _one_line(element.text or "")[:MAX_SECTION] or None
    return found
