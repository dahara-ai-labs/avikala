"""The lines and markers that say in the Markdown what stands where.

A reader of the Markdown alone, a person or a program that passes it to a
language model, would not know that a picture was there. So each figure has a
line in its place in the reading order, which says that its content was not read.
Where lettering was read in it, a line before the lettering says so and a line
after it ends it. A picture of a page's header or footer has a line too, but its
lettering stays out of the Markdown, as all of the furniture's words do.

Print that was not read, a table that may have lost a column, a part that came
back in another script than the named language's, and what the recogniser was
unsure of, have lines of the same form. A footnote and side text have a marker
of that form before what was read of them.

Every word of the lines is here, and the pattern that finds them is made of the
same words. A line holds nothing of the document: its kind is the layout label's,
and its ID and page are the element's. ``docs/pipeline.md`` says what each means.
"""

import html
import re
import unicodedata
from itertools import pairwise

from avikala.pipeline._references import REFERENCE, without_zeros
from avikala.result import Element, ElementType

NOT_READ = "content not read"
LETTERING_FOLLOWS = "content not read, the text that follows is its lettering"
READING_FAILED = "content not read, reading it failed"
END_OF_LETTERING = "end of its lettering"
FURNITURE_NOT_READ = "content not read, in the header or footer"
FURNITURE_LETTERING_ELSEWHERE = (
    "content not read, in the header or footer, its lettering is in the result, "
    "not here"
)
FURNITURE_READING_FAILED = (
    "content not read, in the header or footer, reading it failed"
)

# Print that no region covers, which the parse marks (#241): the messages of its
# failed element, by which it is told apart, and the states of its line.
LEFT_OUT = "print here is in no region that layout detection found: not read"
LEFT_OUT_IN_SEVERAL = (
    "print in several places of this page is in no region that layout detection "
    "found: not read"
)
TOO_LITTLE_READ = (
    "print here is in a region that scored under the threshold, and too little "
    "was read in it to keep: not read"
)
_PRINT_STATES = {
    LEFT_OUT: "not read",
    TOO_LITTLE_READ: "not read",
    LEFT_OUT_IN_SEVERAL: "not read, in several places",
}
_PRINT_KIND = "Print"

# A table that may have lost a column in reading (#346): its line names it, and
# the findings of the check that says so are told apart by its name.
COLUMN_CHECK = "lost_column"
COLUMN_REASON = (
    "This table may have lost a column in reading: compare it with the page."
)
_TABLE_KIND = "Table"
_COLUMN_STATE = "may have lost a column"

# A footnote and side text, which stand after the body of their page (#347).
FOOTNOTE = "Footnote"
SIDE_TEXT = "Side text"
_NOTE_KINDS = f"{FOOTNOTE}|{SIDE_TEXT}"
NOTE_NOT_READ = "not read"

# A part that came back in another script than the named language's (#265) has a
# line as print or as a table does, which recognised text cannot write already.
# The line about the whole document is of its own form.
LANGUAGE_CHECK = "language_script"
OTHER_SCRIPT = "other_script"
LATIN_ONLY = "latin_only"
SCRIPT_STATE = "in another script, may be misread"
LATIN_LINE = "[Text of the whole document: in Latin letters, may be misread]"

# What the recogniser was unsure of (#311): a part has a line as above, and a
# page or the whole document one of its own form.
UNSURE_CHECK = "unsure_reading"
UNSURE_PART = "unsure_part"
SEVERAL_UNSURE = "several_unsure"
MOSTLY_UNSURE = "mostly_unsure"
UNSURE_STATE = "may be read wrongly"
_UNSURE_PAGE = "much of its text may be read wrongly"
_UNSURE_PARTS = "several of its parts may be read wrongly"
_EITHER_OF_A_PAGE = f"(?:{_UNSURE_PAGE}|{_UNSURE_PARTS})"
UNSURE_DOCUMENT = "[Text of the whole document: much of it may be read wrongly]"

# What a figure is called by its layout label; any other is a figure.
_KINDS = {"chart": "Chart", "seal": "Seal"}
_OTHER_KIND = "Figure"
_EVERY_KIND = "|".join((_OTHER_KIND, *_KINDS.values()))
_STATES = "|".join(
    (
        NOT_READ,
        LETTERING_FOLLOWS,
        READING_FAILED,
        END_OF_LETTERING,
        FURNITURE_NOT_READ,
        FURNITURE_LETTERING_ELSEWHERE,
        FURNITURE_READING_FAILED,
    )
)

# What a link may be: percent-encoded, it has no space and no parenthesis.
_LINK = r"[^()\s]*"

# No backreference, which RE2 and the engines like it do not have.
FIGURE_LINE = (
    rf"^\[({_EVERY_KIND}) (p[0-9]+-[0-9]+) on page ([0-9]+): ({_STATES})\]"
    rf"(?:\({_LINK}\))?$"
)
"""What finds the lines, with ``re.MULTILINE``: the kind, the element's ID, the
page and what the line says. The part in parentheses is for a link."""

PRINT_LINE = (
    rf"^\[{_PRINT_KIND} (p[0-9]+-[0-9]+) on page ([0-9]+): "
    rf"({'|'.join(dict.fromkeys(_PRINT_STATES.values()))})\]$"
)
"""What finds the lines that say where print was not read, with
``re.MULTILINE``: the element's ID, the page and what the line says."""

TABLE_LINE = rf"^\[{_TABLE_KIND} (p[0-9]+-[0-9]+) on page ([0-9]+): {_COLUMN_STATE}\]$"
"""What finds the lines that say a table may have lost a column, with
``re.MULTILINE``: the table's ID and page."""

NOTE_MARKER = (
    rf"^\[({_NOTE_KINDS}) (p[0-9]+-[0-9]+) on page ([0-9]+)"
    rf"(?:: ({NOTE_NOT_READ}|{SCRIPT_STATE}|{UNSURE_STATE}))?\](?: |$)"
)
"""What finds the markers of footnotes and side text, with ``re.MULTILINE``: the
kind, the element's ID, the page and, of one that was not read or came back in
another script or was read unsurely, what says so. What follows a marker was
read of the page."""

SCRIPT_LINE = (
    rf"^\[(?:{_TABLE_KIND}|{_PRINT_KIND}) (p[0-9]+-[0-9]+) on page ([0-9]+):"
    rf" {SCRIPT_STATE}\]$"
)
"""What finds the lines that say a part came back in another script, with
``re.MULTILINE``: the element's ID and page."""

UNSURE_LINE = (
    rf"^\[(?:{_TABLE_KIND}|{_PRINT_KIND}) (p[0-9]+-[0-9]+) on page ([0-9]+):"
    rf" {UNSURE_STATE}\]$"
)
"""What finds the lines that say a part may be read wrongly, with
``re.MULTILINE``: the element's ID and page."""

UNSURE_PAGE_LINE = rf"^\[Page ([0-9]+): {_EITHER_OF_A_PAGE}\]$"
"""What finds the lines that say so of much of a page, or of several of its
parts, with ``re.MULTILINE``."""

UNSURE_DOCUMENT_LINE = rf"^{re.escape(UNSURE_DOCUMENT)}$"
"""What finds the line that says so of much of the document, with
``re.MULTILINE``."""

# The lines about the whole document and about a page, each looked for only where
# its check is listed, as only there can it be written.
_OPENING_OF_DOCUMENT = re.compile(rf"\[(?={re.escape(LATIN_LINE[1:])})")
_OPENING_OF_UNSURE = re.compile(
    rf"\[(?=Page [0-9]+: {_EITHER_OF_A_PAGE}\]|{re.escape(UNSURE_DOCUMENT[1:])})"
)


# How a line or a marker opens, as a reader would see it.
_OPENING = re.compile(
    rf"\[(?=(?:{_EVERY_KIND}|{_PRINT_KIND}|{_TABLE_KIND}|{_NOTE_KINDS})"
    r" p[0-9]+-[0-9]+ on page [0-9])"
)

# The brackets that a reader takes for "[": it, the full-width one and the one
# for upright text. A character reference can write any of them.
_MAY_HOLD_ONE = re.compile("[\\[&\ufe47\uff3b]")

# What Markdown source is read as, piece by piece: what writes another character
# than itself, and each other character.
_DECODED = rf"""
    (?P<reference> {REFERENCE} )
    # But not `\&`: in a table kept as HTML the backslash is shown and the
    # reference after it is still read.
    | \\ (?P<escaped> [!-%'-/:-@\[-`{{-~\n] )
"""
_CHARACTER = r"(?P<character> . )"
# Comments and tags, which a renderer of HTML does not show and a code block does.
# As in HTML, a comment that is not closed runs to the end, which also means that
# many of them take no longer than other text.
_MARKUP = r"(?P<markup> <!-- .*? (?: --> | \Z ) | </?[A-Za-z][^<>]*> )"

_AS_WRITTEN = re.compile(f"{_DECODED} | {_CHARACTER}", re.VERBOSE | re.DOTALL)
_AS_HTML = re.compile(f"{_DECODED} | {_MARKUP} | {_CHARACTER}", re.VERBOSE | re.DOTALL)

# Marks of emphasis, code and struck text, which a reader does not see.
_MARKS = frozenset("*_`~")


def figure_kind(element: Element) -> str:
    """What the figure ``element`` is called in its line."""
    return _KINDS.get(element.layout_label or "", _OTHER_KIND)


def figure_line(element: Element, state: str, link: str | None = None) -> str:
    """The line of the figure ``element`` that says ``state``, as a link to
    ``link`` if there is one."""
    line = f"[{figure_kind(element)} {element.id} on page {element.page}: {state}]"
    if link is None:
        return line
    if not re.fullmatch(_LINK, link):
        raise ValueError("a link must be percent-encoded: no space or parenthesis")
    return f"{line}({link})"


def print_line(element: Element) -> str | None:
    """The line that says where print was not read, if ``element`` is the mark
    of that; ``None`` for any other."""
    state = element.error and _PRINT_STATES.get(element.error.message)
    if not state:
        return None
    return f"[{_PRINT_KIND} {element.id} on page {element.page}: {state}]"


def note_marker(note: Element, kind: str, state: str | None = None) -> str:
    """The marker of ``note``, ``kind`` being ``FOOTNOTE`` or ``SIDE_TEXT``, and
    ``state`` what it says of one that was not read."""
    said = f": {state}" if state else ""
    return f"[{kind} {note.id} on page {note.page}{said}]"


def column_line(table: Element) -> str:
    """The line that says ``table`` may have lost a column."""
    return f"[{_TABLE_KIND} {table.id} on page {table.page}: {_COLUMN_STATE}]"


def _part_line(element: Element, state: str) -> str:
    kind = _TABLE_KIND if element.type is ElementType.TABLE else _PRINT_KIND
    return f"[{kind} {element.id} on page {element.page}: {state}]"


def script_line(element: Element) -> str:
    """The line that says ``element`` came back in another script."""
    return _part_line(element, SCRIPT_STATE)


def unsure_line(element: Element) -> str:
    """The line that says ``element`` may be read wrongly."""
    return _part_line(element, UNSURE_STATE)


def unsure_page_line(page: int, *, several: bool = False) -> str:
    """The line that says so of much of page ``page``, or of ``several`` of its
    parts."""
    return f"[Page {page}: {_UNSURE_PARTS if several else _UNSURE_PAGE}]"


def defused(
    markdown: str, *, language_named: bool = False, unsure_listed: bool = False
) -> tuple[str, int]:
    """``markdown`` of recognised text with a space after the bracket of anything
    that would be read as a figure line, and how many got one.

    It is judged by what comes out: what a renderer, or a conversion to plain
    text, shows of it, with tags and comments shown, as in code, and with them
    gone. What the pattern finds in the source is among the first. The space goes
    into the source. ``language_named`` is whether the line about a whole
    document, which only a parse with a language can write, counts as one, and
    ``unsure_listed`` whether those of the check of an unsure reading do.
    """
    if not _MAY_HOLD_ONE.search(markdown):
        return markdown, 0
    readings = [_AS_WRITTEN, _AS_HTML] if "<" in markdown else [_AS_WRITTEN]
    found_at: set[int] = set()
    for pieces in readings:
        shown, ends = _as_read(markdown, pieces)
        found_at.update(ends[found.start()] for found in _OPENING.finditer(shown))
        for listed, opening in (
            (language_named, _OPENING_OF_DOCUMENT),
            (unsure_listed, _OPENING_OF_UNSURE),
        ):
            if listed:
                found = opening.finditer(shown)
                found_at.update(ends[each.start()] for each in found)
    places = sorted(found_at)
    if not places:
        return markdown, 0
    cuts = [0, *places, len(markdown)]
    parts = (markdown[start:end] for start, end in pairwise(cuts))
    return " ".join(parts), len(places)


def _as_read(markdown: str, pieces: re.Pattern[str]) -> tuple[str, list[int]]:
    """The characters that a reader of ``markdown`` sees, made plain, and for
    each where what wrote it ends. ``pieces`` is ``_AS_WRITTEN`` or ``_AS_HTML``.

    Character references and backslash escapes are decoded; marks of emphasis and
    code and characters of no width are gone, and with ``_AS_HTML`` comments and
    tags; a full-width or other compatibility form is the plain one, a dash is a
    hyphen, and a run of space is one space. It reads more as seen than any one
    renderer does, which at worst puts a space where none was needed.
    """
    shown: list[str] = []
    ends: list[int] = []
    for piece in pieces.finditer(markdown):
        if piece.lastgroup == "markup":
            continue
        if piece["reference"]:
            written = html.unescape(without_zeros(piece["reference"]))
        else:
            written = piece["escaped"] or piece["character"]
        for one in unicodedata.normalize("NFKC", written):
            if one in _MARKS or _has_no_width(one):
                continue
            if one.isspace():
                if shown and shown[-1] == " ":
                    continue
                one = " "
            elif one == "\u2212" or unicodedata.category(one) == "Pd":
                one = "-"
            shown.append(one)
            ends.append(piece.end())
    return "".join(shown), ends


def _has_no_width(character: str) -> bool:
    """Whether ``character`` shows as nothing: a format character, a variation
    selector or the grapheme joiner."""
    return (
        unicodedata.category(character) == "Cf"
        or "\ufe00" <= character <= "\ufe0f"
        or "\U000e0100" <= character <= "\U000e01ef"
        or character == "\u034f"
    )
