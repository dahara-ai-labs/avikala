"""What the calls of the app's interface carry, and what a recording and a
corrections file hold, as "The shapes" of the milestone 14 breakdown set them out.

The browser ignores a field it does not know, and a field that does not apply is
absent, never null: each answer is written with ``exclude_none``, and a file that
holds a null is refused. The browser's types for the same shapes are in
``web/types.js``; the sample recordings are held to both.

Pages, blocks, rows and columns are counted from 1. A box is ``(x0, y0, x1, y1)``
in fractions of the page, as in ``result.v1``.
"""

from collections.abc import Iterable
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

Count = Annotated[int, Field(ge=1)]
Fraction = Annotated[float, Field(ge=0, le=1)]
Box = Annotated[list[Fraction], Field(min_length=4, max_length=4)]


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_validator(mode="before")
    @classmethod
    def absent_not_null(cls, value: Any, info: ValidationInfo) -> Any:
        if info.mode == "json" and isinstance(value, dict) and None in value.values():  # pyright: ignore[reportUnknownMemberType]
            raise ValueError("a field that does not apply is absent, never null")
        return value  # pyright: ignore[reportUnknownVariableType]


# --- GET /api/state ---


class Limits(Shape):
    """The largest of each that the app takes."""

    document_bytes: int
    pages: int
    result_bytes: int


class EngineAt(Shape):
    """``GET /api/engine``: where the engine is, said without asking it."""

    host: str
    on_this_computer: bool


class Engine(Shape):
    state: Literal["ready", "starting", "not_answering", "none", "other"]
    """``starting``: it answers that it cannot read yet, as while it loads.
    ``other``: no engine was named, and what listens does not name the model."""
    host: str
    on_this_computer: bool
    command: str | None = None
    """What sets up an engine that the app can start, where there is none yet."""
    command_download_bytes: int | None = None
    """What that command downloads."""

    starts_itself: Literal[True] | None = None
    """No engine listens, and the app starts the one set up here for the first
    document it reads."""


class State(Shape):
    """``GET /api/state``."""

    version: str
    limits: Limits
    engine: Engine
    keeps: Literal["until_deleted", "until_stopped"] = "until_deleted"
    """How long the documents taken in are kept: ``until_stopped`` with
    ``--forget``."""


# --- A document ---

type SourceName = Literal["library", "opened", "recording"]
type DocumentState = Literal[
    "waiting", "opening", "reading", "finished", "stopped", "failed"
]
type ErrorCode = Literal[
    # The contract's codes, for a document.
    "document_too_large",
    "unsupported_document_type",
    "unreadable_document",
    "too_many_pages",
    "processing_failed",
    # The app's own, for a result opened from a file.
    "result_too_large",
    "result_invalid",
    "result_mismatch",
    # The app's own, for a document read here.
    "no_engine",
    "engine_not_answering",
    "engine_stopped",
    "engine_wrong_model",
    "engine_not_started",
    "layout_model_missing",
]
type StoppedBy = Literal["person", "app"]
type FindingKind = Literal[
    "failed", "doubtful", "does_not_add_up", "could_not_be_judged"
]


class Error(Shape):
    """Why a document is ``failed``."""

    code: ErrorCode
    message: str
    command: str | None = None
    """What to run in a terminal to put it right, where one command does."""


class ReadBy(Shape):
    recogniser: str
    shape: Literal["two-stage", "single-stage"]
    engine_at: str | None = None
    """The host of the engine that read it, where that is on this computer and
    the app did not start it."""


class DocumentPage(Shape):
    number: Count
    width: float
    height: float
    unit: Literal["point", "pixel"]
    state: Literal["waiting", "reading", "done", "failed"]
    in_part: Literal[True] | None = None
    """There for a ``failed`` page of which some was read."""


class Counts(Shape):
    """How many findings of each kind a document has."""

    failed: int = 0
    doubtful: int = 0
    does_not_add_up: int = 0
    could_not_be_judged: int = 0
    gathered: int | None = None
    """Places that a check could not judge and that are said under it, not
    marked; they are in no other count."""


CheckState = Literal["done", "incomplete", "could_not_run"]
"""``done``: it looked at all it should have. ``incomplete``: it ran, but not on
everything. ``could_not_run``: it looked at nothing. The latter two say why."""


class Unjudged(Shape):
    """A place that a check could not judge, said under the check and not marked
    (C316)."""

    page: int
    element: str | None = None
    block: int | None = None
    table: int | None = None
    """Which of the page's tables the element is, from 1."""
    several: Literal[True] | None = None
    """There where the element holds more than one table."""
    rule: str
    named: Literal[True] | None = None
    """There where the place is one that a person would expect to have been
    judged, and is named on its own."""
    reason: str


class Check(Shape):
    id: str
    name: str
    state: CheckState
    why: str | None = None
    unjudged: list[Unjudged] | None = None
    """In reading order; there only in a document, not in the list of them."""
    quiet: Literal[True] | None = None
    """Listed among what was not checked, and not said as a check that failed."""
    again: Literal[True] | None = None
    """Of a quiet one: reading the document again would have it checked, which is
    said beside the headline too."""


class NamedLanguage(Shape):
    """What the line of a document's language says."""

    code: str | None = None
    name: str | None = None
    """In English."""
    own: str | None = None
    """What it calls itself, where it is written otherwise."""
    note: str | None = None
    """What is to be known of one that cannot be read well yet."""
    several: Literal[True] | None = None
    """The person said that the document is in more than one language."""
    latin: Literal[True] | None = None
    """There where a language remembered from before was taken not to be this
    document's, as nearly all of it is in Latin letters; none is then named."""


class Question(Shape):
    """That the text is in two kinds of letters and no language is named."""

    scripts: list[str]
    """The one with the most letters first."""
    languages: list[str]
    """The codes of those to offer."""
    likely: list[str]
    """The first of each script."""


class Caution(Shape):
    """What stands where "No problem found" would promise too much."""

    head: str
    text: str
    counting: Literal[True] | None = None
    """There while the letters are still being counted: it is asked again."""


class MuchUnsure(Shape):
    """A mark that says that much of a page, or of the document, is unsure."""

    id: str
    page: int | None = None
    """Absent for the whole document."""


class Document(Shape):
    """``GET /api/documents/{id}``, and ``document.json`` of a recording."""

    id: str
    name: str
    source: SourceName
    made_up: Literal[True] | None = None
    """There for a sample written by hand."""
    state: DocumentState
    error: Error | None = None
    stopped_by: StoppedBy | None = None
    """For ``stopped``: by the person, or by the app's end."""
    sent_to: str | None = None
    """The host that pictures of its regions go to, or went to, where that is not
    this computer."""
    engine_starting: Literal[True] | None = None
    """While it is being read and the app's own engine is not yet there."""
    revision: Count
    changed: list[Count]
    """The pages that changed after the revision asked for."""
    read_by: ReadBy | None = None
    """Absent where nothing says what read the document, as for an opened
    result."""
    parts_not_read: int | None = None
    """How many parts were found and not read because the reading ended."""
    kept_whole: Literal[True] | None = None
    """There where a new reading did not come to its end and what is shown is still
    the whole result of the one before."""
    reading: str | None = None
    """Names the reading that is shown, of a document of the app's own: a call to
    read it again sends it back, and is refused where another stands by then."""
    given_again: Literal[True] | None = None
    """There where the file was given again and the kept reading was opened."""
    pages: list[DocumentPage]
    findings: Counts
    checks: list[Check]
    language: NamedLanguage | None = None
    """Absent for a sample, whose language cannot be named."""
    asks: Question | None = None
    caution: Caution | None = None
    unsure: list[MuchUnsure] | None = None
    """There where the reader was not sure of much of a page or of the
    document."""


class Answered(Shape):
    """What a person has done with a document's reading."""

    changed: int
    """Places that were changed and rows that were added."""
    left: int
    """Findings that were looked at and left as they were."""


class HeldBack(Shape):
    """Changes that a new reading would start without, for which the app waits
    with it until the person says so."""

    changed: int
    left: int
    unknown: Literal[True] | None = None
    """There where the file of the changes cannot be read."""


class Taken(Shape):
    """``POST /api/documents``."""

    id: str
    held: HeldBack | None = None
    """There where the document was stopped or failed, has changes, and is for
    that not read again by itself."""


class Listed(Shape):
    """One document of ``GET /api/documents``."""

    id: str
    name: str
    source: SourceName
    made_up: Literal[True] | None = None
    state: DocumentState
    error: Error | None = None
    stopped_by: StoppedBy | None = None
    read_by: ReadBy | None = None
    pages: int
    pages_read: int | None = None
    """For a document read here, how many of its pages have been."""
    pages_in_part: int | None = None
    """Of those not read, how many were read in part."""
    findings: Counts
    checks: list[Check]
    """So that the list does not say "no problem found" where a check could not
    run."""
    earlier: Literal[True] | None = None
    """There where changes of an earlier reading are not on the one shown, and
    their list has not been closed."""
    corrected: Answered | None = None
    """There where a person has changed or answered something (C317), so that the
    list does not say "no problem found" of what no check has run on."""
    caution: Caution | None = None
    unsure: list[MuchUnsure] | None = None
    """There where the reader was not sure of much of a page or of the
    document."""

    @field_validator("checks")
    @classmethod
    def without_places(cls, checks: list[Check]) -> list[Check]:
        """The list counts them (``findings.gathered``); a document holds them."""
        return [check.model_copy(update={"unjudged": None}) for check in checks]


class Documents(Shape):
    """``GET /api/documents``."""

    documents: list[Listed]
    deleted: list[str] | None = None
    """The IDs of documents that were deleted since the app started and are not
    there again: what a page holds of one that is only not listed stays."""


# --- Languages ---


class LanguageEntry(Shape):
    """One language that can be named."""

    code: str
    codes: list[str]
    name: str
    own: list[str]
    also: list[str]
    note: str | None = None


class Chosen(Shape):
    """A choice of a language: ``PUT /api/languages`` and ``PUT
    /api/documents/{id}/language``. Empty: none is named."""

    language: str | None = None
    several: Literal[True] | None = None

    @model_validator(mode="after")
    def one_of_them(self) -> Self:
        if self.language is not None and self.several:
            raise ValueError("a language or several, not both")
        return self


class Languages(Shape):
    """``GET /api/languages``."""

    languages: list[LanguageEntry]
    last: Chosen | None = None
    """The one last chosen where a document is given."""


# --- A page ---


class TextRun(Shape):
    text: str


class MathRun(Shape):
    math: str


class TextBlock(Shape):
    kind: Literal["text"]
    heading: Annotated[int, Field(ge=1, le=6)] | None = None
    runs: list[TextRun | MathRun]
    source: str | None = None
    """The text as read, where the runs with ``$`` around their math are not it."""

    def written(self) -> str:
        """The block in its source form, in which it is corrected."""
        return written(self.runs) if self.source is None else self.source


def written(runs: Iterable[TextRun | MathRun]) -> str:
    """The runs as one text, with ``$`` around their math."""
    return "".join(
        f"${run.math}$" if isinstance(run, MathRun) else run.text for run in runs
    )


class CodeBlock(Shape):
    kind: Literal["code"]
    text: str


class FormulaBlock(Shape):
    kind: Literal["formula"]
    latex: str


class SourceBlock(Shape):
    """Text shown as it was read, with why it is shown so."""

    kind: Literal["source"]
    text: str
    why: str


class CellPart(Shape):
    """A piece of a cell's text, and how it is printed."""

    text: Annotated[str, Field(min_length=1)]
    position: Literal["raised", "lowered"] | None = None
    struck: Literal[True] | None = None


class Cell(Shape):
    row: Count
    column: Count
    text: str
    header: Literal[True] | None = None
    row_span: Annotated[int, Field(ge=2)] | None = None
    column_span: Annotated[int, Field(ge=2)] | None = None
    parts: Annotated[list[CellPart], Field(min_length=1)] | None = None
    """Where some of the cell is raised, lowered or struck out, all of it in
    pieces, as core's ``Cell.parts``: ``text`` says the same with the marks in
    plain signs, and is what is typed and compared."""


class Table(Shape):
    rows: Count
    columns: Count
    header_rows: Annotated[int, Field(ge=0)]
    caption: str | None = None
    cells: list[Cell]


class TableBlock(Shape):
    kind: Literal["table"]
    table: Table


type Block = Annotated[
    TextBlock | CodeBlock | FormulaBlock | TableBlock | SourceBlock,
    Field(discriminator="kind"),
]

type ElementKind = Literal[
    "title",
    "section_heading",
    "paragraph",
    "list_item",
    "table",
    "formula",
    "figure",
    "caption",
    "page_header",
    "page_footer",
    "page_number",
    "footnote",
    "code",
    "other",
]


class Element(Shape):
    id: str
    type: ElementKind
    label: str | None = None
    box: Box
    status: Literal["waiting", "succeeded", "failed"]
    error: str | None = None
    whole_page: Literal[True] | None = None
    blocks: list[Block]


class Finding(Shape):
    id: str
    check: str
    kind: FindingKind
    page: Count
    element: str | None = None
    """Absent for a finding about the page."""
    whole_document: Literal[True] | None = None
    """There for a finding about every page, listed on the first."""
    much: Literal[True] | None = None
    """There where it says that much of a page, or of the document, is unsure."""
    block: Count | None = None
    rows: list[Count] | None = None
    columns: list[Count] | None = None
    rows_added: list[str] | None = None
    reason: str
    found: str | None = None
    expected: str | None = None
    missing_above: Literal[True] | None = None
    """A row may be missing above the first of ``rows``."""
    missing_after: Annotated[int, Field(ge=0)] | None = None
    """A column of the table may be missing after this one, 0 before the
    first."""


class Page(Shape):
    """``GET /api/documents/{id}/pages/{n}``, and ``pages/{n}.json`` of a
    recording."""

    number: Count
    elements: list[Element]
    findings: list[Finding]


# --- Corrections ---


class Place(Shape):
    element: str
    block: Count
    row: Count | None = None
    column: Count | None = None

    @model_validator(mode="after")
    def row_and_column_go_together(self) -> Self:
        if (self.row is None) != (self.column is None):
            raise ValueError("a row and a column go together")
        return self


class Correction(Shape):
    place: Place
    read: str
    now: str
    at: str


class AddedRow(Shape):
    id: str
    element: str
    block: Count
    before: Count


class RowAdded(Shape):
    row_added: AddedRow
    now: list[str]
    at: str


class LookedAt(Shape):
    finding: str
    looked_at: Literal[True]
    at: str


Hash = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]

SendId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Sends = Annotated[list[SendId], Field(max_length=32)]


class CorrectionsFile(Shape):
    """``corrections.json``, and the body of the ``PUT``."""

    schema_version: Literal["1.0.0"]
    document: Hash
    result: Hash
    revision: Count
    corrections: list[Correction | RowAdded | LookedAt]
    sends: Sends | None = None
    """The IDs of the last saves, the latest last, by which a window whose answer
    was lost tells whether its save was written."""


class Saved(Shape):
    """What answers a ``PUT`` of corrections that were kept."""

    revision: Count
    """Of the file as it is now; the next ``PUT`` carries it."""


class EarlierChange(Shape):
    """One change of an earlier reading, with where it was."""

    change: Correction | RowAdded | LookedAt
    page: Count | None = None
    whole_document: Literal[True] | None = None
    """There for an answer to a finding about every page: it was on no one."""
    part: str | None = None
    """The type of the element."""


class EarlierReading(Shape):
    result: Hash
    revision: Count
    items: list[EarlierChange]


class UnreadReading(Shape):
    result: Hash
    path: str
    """The file of its changes, which cannot be read and is left as it is."""


class EarlierReadings(Shape):
    """``GET /api/documents/{id}/corrections/earlier``: the changes that the
    reading shown does not have, of readings whose list has not been closed."""

    readings: list[EarlierReading]
    unread: list[UnreadReading]


class ClosedReading(Shape):
    result: Hash
    revision: Annotated[int, Field(ge=0)]
    """Of the file as it was listed; 0 for one that could not be read."""


class CloseEarlier(Shape):
    """The body of ``POST .../corrections/earlier/close``."""

    readings: Annotated[list[ClosedReading], Field(max_length=1000)]


class Refused(Shape):
    """One entry of what was sent that is not kept."""

    at: int
    """Its place among the entries that were sent, from 0."""
    why: str
    """In words the screen can show."""


class NotSaved(Shape):
    """What answers a ``PUT`` of corrections that were not kept."""

    error: str
    """Why, in words the screen can show."""
    current: CorrectionsFile | None = None
    """The file as it is kept, where what was sent is not of it."""
    refused: list[Refused] | None = None
    """Each entry that stands in the way, where it is the entries that do: without
    them the rest can be kept."""


# --- Downloads (C318) and the checks on corrected figures ---


type DownloadKind = Literal[
    "docx",
    "html",
    "xlsx",
    "csv",
    "markdown",
    "json",
    "corrections",
    "pictures",
    "markdown_pictures",
]


class Line(Shape):
    """One thing to know of a file before it is taken: what it does not hold,
    what is still open in it, or what it has of a person's."""

    kind: Literal[
        "failed",
        "doubtful",
        "does_not_add_up",
        "could_not_be_judged",
        "corrected",
        "none",
    ]
    """The meaning whose sign the screen shows with it; ``none``: of none."""
    text: str


class PaperPlace(Shape):
    """A mark as the last sheet of a printed document lists it, and where on the
    screen's text its number stands."""

    words: str
    """What was found, where, and what a person did about it, if anything."""
    page: Count | None = None
    """Absent for one of the whole document, and for a line that counts the
    rest."""
    element: str | None = None
    block: Count | None = None
    row: Count | None = None
    """As read, as the screen numbers its rows."""
    column: Count | None = None
    added: str | None = None
    """The row that a person added, where it is one."""


class Offer(Shape):
    """``GET /api/documents/{id}/downloads``: what there is to take away, and
    what the files of each version say of themselves."""

    paper: str | None = None
    """What a PDF printed of the document is called, without its ending."""
    result: str | None = None
    """Of which reading this is said: ``sha256:`` and the hash of its result."""
    revision: Count | None = None
    """At which revision of the person's changes."""
    language: str | None = None
    """In which named language its findings of a language are."""
    places: list[PaperPlace] = []
    """For paper alone: the marks that the last sheet lists, in their order."""
    changes: int
    """Places that were changed and rows that were added; where it is 0, there is
    only one version."""
    left: int
    """Findings that were answered as right as read."""
    changed: list[Line]
    """Of the files with the person's changes in them."""
    read: list[Line]
    """Of the files as the document was read."""
    no_document: str | None = None
    """Why the document is more than a Word file or a web page takes, where it
    is."""
    no_excel: str | None = None
    """Why the tables are more than an Excel file takes, where they are."""
    no_csv: str | None = None
    """Why they are more than the CSV files take."""
    tables: int
    """How many tables an Excel file or CSV files would hold; 0: neither is
    offered."""
    pictures: int = 0
    """How many pictures can be taken away; 0: none is offered."""
    pictures_note: str | None = None
    """What is to be known before so many are taken."""
    no_pictures: str | None = None
    """Why there are none to take, where the document shows pictures."""


class CheckedTable(Shape):
    element: str
    block: Count


class CheckedFinding(Shape):
    replaces: str | None = None
    """The ID of a finding of what was read; absent for one newly found."""
    was: FindingKind | None = None
    """The kind of the one it replaces."""
    table: CheckedTable | None = None
    """The table that it, or the one it replaces, is of."""
    outcome: Literal[
        "holds", "gone", "found", "not_judged", "not_checked", "kept", "new"
    ]
    """What became of it: ``holds``, the same total was judged and holds; ``gone``,
    a doubt is gone, or what could not be judged now is; ``found``, it is found
    still; ``not_judged`` and ``not_checked``, its total could not be judged or is
    no longer checked; ``kept``, nothing shows that it is settled, so it stays
    open and ``finding`` is it as it was; ``new``, newly found. Only ``holds`` and
    ``gone`` say that a finding no longer stands."""
    finding: Finding | None = None
    """Absent where it holds or is gone."""


class Checked(Shape):
    """``GET /api/documents/{id}/corrections/checked``: the tables that were
    checked again on the corrected figures, and what was found there."""

    revision: Count
    """Of the corrections file that was checked."""
    tables: list[CheckedTable]
    findings: list[CheckedFinding]
    gone: list[str] | None = None
    """The IDs of answered marks that are no more: a later change took them."""


class UnreadPart(Shape):
    """A part that was found, and not read because the reading ended."""

    page: int
    id: str
    type: str
    label: str | None = None
    box: tuple[float, float, float, float]


class Gaps(Shape):
    """What a reading that ended early left unread."""

    parts: list[UnreadPart] = Field(default_factory=list[UnreadPart])
    pages: list[int] = Field(default_factory=list[int])
    """Pages of which nothing was found, so that no part stands for them."""
    in_part: list[int] = Field(default_factory=list[int])
    """Pages of which only some of what was found was read."""
