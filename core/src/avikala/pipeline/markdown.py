r"""Markdown from elements (C27).

The Markdown is a pure function of the elements. A running header or footer is
written where its words first stand at its height, and left out where a later
page repeats them there; page numbers are left out. The footnotes and side text
of a page stand after its body, each with a marker before it
(``shown_elements``). A figure has a line of its own that says its content was
not read (``figure_lines``), and
recognised text cannot be taken for a line or a marker. Recognised text cannot add
raw HTML or a link to it:

- outside math, ``<`` and ``]`` are escaped: no link, image or reference
  definition can do without a ``]``. ``[`` is left as it is, because ``\[`` opens
  displayed math and a printed ``[1]`` would be shown as a formula;
- inside a math span or a formula block, where a backslash would change the
  LaTeX, a space is added after ``<``, and between ``]`` and a following ``(``,
  ``[`` or ``:``. LaTeX ignores it. A ``<`` that ends a ``$…$`` span, where a
  space would end the span, is written ``\lt``. A math span is ``\(…\)``,
  ``\[…\]``, ``$$…$$``, ``$…$`` with no space just inside its dollars, or
  ``$ … $`` with a space just inside each, on one line;
- a code block's fence is longer than any run of backticks in the code, and no
  other text can open a code block that runs on past it;
- the only raw HTML is a table of nothing but table tags and ``sup``, ``sub``,
  ``s`` and ``del`` (C28), every one of them closed, and the comment that stands
  for a failed element. Its brackets are written as character references, so
  that it holds no link where a renderer has raw HTML turned off and reads it
  as Markdown.

What a person sees of the Markdown is what a program reads of it. A character
that is not seen (a control other than the tab and the ends of lines, a format
character other than the two joiners and the signs of Arabic writing, or a tag)
is written by its number between angle brackets, as U+202E would be, in code and
math too. Kept are the tags that write the flags of England, Scotland and Wales,
and the Mongolian vowel separator where it stands between two Mongolian letters.
A character reference to one is shown as it is printed: with its ``&``
written ``&amp;``, or, in math, with a space after it. In code a reference is
shown as written anyway.

The Markdown of a whole page, from a single-stage recogniser, keeps its headings,
lists and closed code blocks. A table of it that starts a line and is closed is
reduced to the allow-list, as the table of an element is (C28), and kept. The rest
is escaped as above.

Math is found only to keep it intact: what is written for a span taken as math
opens no HTML and no link either way.

Not covered: an element's own ``text``, which is what was recognised; a bare URL
that a renderer turns into a link by itself; and the commands with which a math
renderer makes links. Shown as text rather than as recognised: an element's table
with any other tag or attribute than those, ``colspan`` and ``rowspan``, with
a ``<`` in a cell or with tags that do not balance; a page's table that is never
closed or does not start a line; a table with a line that could open a code
block; and the backslashes, and references to unseen characters, in a page's
code spans, indented code and code blocks in a quote.
"""

import html
import re
import sys
from bisect import bisect_right
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import accumulate, groupby

from avikala.pipeline._references import REFERENCE, without_zeros
from avikala.pipeline._table_html import reduce_table_html
from avikala.pipeline.figure_lines import (
    COLUMN_CHECK,
    END_OF_LETTERING,
    FOOTNOTE,
    FURNITURE_LETTERING_ELSEWHERE,
    FURNITURE_NOT_READ,
    FURNITURE_READING_FAILED,
    LANGUAGE_CHECK,
    LATIN_LINE,
    LATIN_ONLY,
    LETTERING_FOLLOWS,
    NOT_READ,
    NOTE_NOT_READ,
    READING_FAILED,
    SCRIPT_STATE,
    SEVERAL_UNSURE,
    SIDE_TEXT,
    UNSURE_CHECK,
    UNSURE_DOCUMENT,
    UNSURE_STATE,
    column_line,
    defused,
    figure_line,
    note_marker,
    print_line,
    script_line,
    unsure_line,
    unsure_page_line,
)
from avikala.pipeline.normalisation import (
    SPACED_SPAN,
    TIGHT_SPAN,
    without_math_delimiters,
)
from avikala.result import (
    Check,
    Element,
    ElementStatus,
    ElementType,
    Finding,
    FindingKind,
    TextFormat,
)

# Page furniture (C22) by element type. A footnote is too, unless it is the note
# under a table or figure, and so is side text, whatever its type.
_FURNITURE_TYPES = frozenset(
    {ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER, ElementType.PAGE_NUMBER}
)

# Pictures of a page's header or footer: a logo, but also a seal or a signature at
# a page's foot. Each has a line, and its lettering stays in the result (#308).
FURNITURE_PICTURE_LABELS = frozenset({"header_image", "footer_image"})

_HEADINGS = frozenset({ElementType.TITLE, ElementType.SECTION_HEADING})

# What a header or footer can stand between although a sentence may run over the
# page there: nothing of it is directly beside them.
_FLOATS = frozenset({ElementType.TABLE, ElementType.FIGURE, ElementType.CAPTION})

# The furniture whose words the Markdown writes, once.
_RUNNING = frozenset({ElementType.PAGE_HEADER, ElementType.PAGE_FOOTER})

# How far apart, as a fraction of the page's height, two headers or footers with
# the same words may stand and still be a repeat.
_SAME_HEIGHT = 0.02

# Where a number in a header or footer is the page's own: right after a word for
# a page or a sheet, or where it is all that the header or footer says, with
# dashes or a total around it. Both are run on a text whose runs of space are one
# space each, and neither takes time that grows with the square of it.
_AFTER_PAGE_WORD = re.compile(
    r"""
    (?P<before>
        (?<![^\W\d_])  # Not the end of a longer word.
        (?: page | sheet | पृष्ठ | पेज | पन्ना | शीट | পৃষ্ঠা | পাতা | পেজ | শিট | শীট )
        \ ?
    )
    (?P<number>\d+) (?= (?: / \d+ )? (?: [ |] | \Z ) )  # Not "1½", "1-4".
    """,
    re.VERBOSE | re.IGNORECASE,
)
_WHOLE_NUMBER = re.compile(
    r"""
    \A (?P<before> (?P<dash>[-\u2013\u2014]?) \ ? )
    (?P<number>\d+)
    (?= (?: \ of \ \d+ )? \ ? (?P=dash) \Z )
    """,
    re.VERBOSE | re.IGNORECASE,
)

# What stands for the page's own number in the words of a header or footer: a
# character for private use, which no page prints.
_OWN_NUMBER = "\ue000"

# What can stand between the two halves of a sentence that runs on over a page:
# what floats in the body, and the pictures of headers and footers.
_BETWEEN_HALVES = frozenset(
    {
        ElementType.FIGURE,
        ElementType.CAPTION,
        ElementType.TABLE,
        ElementType.FORMULA,
        ElementType.FOOTNOTE,
    }
    | _FURNITURE_TYPES
)

# How a sentence ends, or what announces something that stands by itself: the
# Latin marks, the ellipsis, and the full stops and questions of Chinese and
# Japanese, of Devanagari and the scripts that share its dandas, and of Arabic,
# Urdu, Armenian, Ethiopic and Burmese.
_SENTENCE_ENDS = frozenset(
    ".!?:\u2026\u3002\uff01\uff1f\u0964\u0965\u06d4\u061f\u0589\u1362\u104b"
)

# What may follow the end of a sentence: closing marks, and a note's number.
_AFTER_THE_END = re.compile(
    r"""
    (?: [\s"')\]}*†‡§⁰¹²³⁴⁵⁶⁷⁸⁹\u2019\u201d\u00bb\u300d\u300f\uff09\u3011]
      | <sup> [^<>]{0,8} </sup>
      | \$ \s* \^ [^$]{0,8} \$
      | \\\( \s* \^ [^()]{0,8} \\\)
      | \[ [0-9]{1,3} \]
      | (?<= [^\W\d_] [.!?] ) [0-9]{1,3}  # A mark that lost its raising.
    )+ \Z
    """,
    re.VERBOSE,
)

# How much of a paragraph's end is looked at, so that no text takes long.
_END_LOOKED_AT = 80

# A character that is not seen, while a program reads it and the text around it
# can be shown otherwise because of it: the controls but for the tab and the ends
# of lines, the format characters, and the block of tags. Kept are the joiners
# U+200C and U+200D, which words of many scripts are written with, and the signs
# of Arabic and Kaithi writing that are format characters and are seen.
_UNSEEN = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\xad\u061c\u180e\u200b\u200e\u200f"
    r"\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff\ufff9-\ufffb"
    r"\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a"
    r"\U000e0000-\U000e007f]"
)

# What is seen although it is of those characters: the three flags that are a
# black flag, the tags of a region and the tag that cancels, and the vowel
# separator between two Mongolian letters, the first with a variation selector
# or without.
_FLAGS = "|".join(
    "\U0001f3f4"
    + "".join(chr(0xE0000 + ord(letter)) for letter in region)
    + "\U000e007f"
    for region in ("gbeng", "gbsct", "gbwls")
)
_MONGOLIAN = r"[\u1820-\u1878\u1880-\u1884\u1887-\u18a8\u18aa]"
_SELECTOR = r"[\u180b-\u180d\u180f]"
_SEEN = re.compile(
    rf"({_FLAGS}"
    rf"|(?:(?<={_MONGOLIAN})|(?<={_MONGOLIAN}{_SELECTOR}))\u180e(?={_MONGOLIAN}))"
)

_REFERENCES = re.compile(REFERENCE, re.VERBOSE)

# What matters in text, in the order it has to be read in: a backslash escape
# hides what follows it, so `\\[` is an escaped backslash and then a bracket.
_PIECE = re.compile(
    rf"""
    # Math does not nest, so a span ends the search at another opening, which
    # keeps unclosed ones from being searched to the end of the text each time.
    (?P<math>
        \\\( (?: \\ [^()] | [^\\] )*? \\\)
      | \\\[ (?: \\ [^\[\]] | [^\\] )*? \\\]
    )
    | (?P<escape> \\. )
    | (?P<dollar_math>
        \$\$ (?: \\. | [^\\$] | \$(?!\$) )+? \$\$
      | {TIGHT_SPAN}
      | {SPACED_SPAN}
    )
    | (?P<reference> {REFERENCE} )
    | (?P<special> [<\]] )
    """,
    re.VERBOSE | re.DOTALL,
)

# Inside math: an escape, a `<`, a `]` that could close the text of a link or
# name a definition, or a character reference.
_MATH_PIECE = re.compile(
    rf"\\. | < | \](?=[(\[:]) | {REFERENCE}", re.DOTALL | re.VERBOSE
)

# A line that a reader could take to open a code block, wherever it is: what is
# before the fence, the fence and what follows it. Not one behind a `>`: that
# block ends with the quote, and no line outside the quote closes it.
_FENCE_LINE = re.compile(
    r"([ \t]*(?:(?:[-+*]|[0-9]{1,9}[.)])[ \t]+)*)(`{3,}|~{3,})(.*)"
)

# The marker of a list item that starts a line, with the space after it: the
# item's content starts where this ends.
_ITEM_MARKER = re.compile(r"(?:[-+*]|[0-9]{1,9}[.)]) {1,4}(?=[^ \t])")
# The markers of the lists that can interrupt a paragraph.
_INTERRUPTING = frozenset({"-", "+", "*", "1.", "1)"})
_THEMATIC_BREAK = re.compile(r"([-*_])[ \t]*(?:\1[ \t]*){2,}")

# What a reader of Markdown takes for its own at the start of a line of a list
# item's text, so that it is not shown: the marker of a list in the list, of a
# heading or a quote, or a line that is a rule.
_SIGN_AT_START = re.compile(
    r"""
    ^ (?P<indent> [ \t]* )
    (?: (?P<number> [0-9]{1,9} ) (?= [.)] (?: [ \t] | $ ) )
      | (?= [-+*] (?: [ \t] | $ )
          | \#{1,6} (?: [ \t] | $ )
          | >
          | (?P<rule> [-*_] ) [ \t]* (?: (?P=rule) [ \t]* ){2,} $ )
    )
    """,
    re.MULTILINE | re.VERBOSE,
)
# The column where the text of a list item starts, as it is written.
_ITEM_COLUMN = 2

# A currency as it stands before a figure, or in place of one.
_CURRENCY = r"""(?:
    [A-Z]{0,3}+ [$€£¥₹₩] (?= [\s0-9(.,+-] | $ )
  | (?: USD | EUR | GBP | INR | JPY | CHF | CNY | AUD | CAD | SGD | HKD | NZD
      | AED | SAR | BDT | PKR | NPR | LKR | ZAR | SEK | NOK | DKK
      | Rs | Re | Rp | RM | Tk | Nu | kr | zł | Fr | Dh ) (?! [A-Za-z] )
)"""
# The same for a line of a paragraph, where a dash or a star before words may
# well begin an item of a list that layout detection did not name, and is left:
# before a figure or a currency it is a sign. No part is taken twice.
_SIGN_OF_PARAGRAPH = re.compile(
    rf"""
    ^ (?P<indent> [ \t]*+ )
    (?= [-+*] [ \t]++ (?: [^\w\s$€£¥₹₩] | [ \t_] )*+ (?: \d | {_CURRENCY} )
      | \#{{1,6}} (?: [ \t] | $ )
      | >
    )
    """,
    re.MULTILINE | re.VERBOSE,
)

# A blank line, or several. The group keeps them when text is split on them.
_BLANK_LINES = re.compile(r"(\n(?:[ \t]*\n)+)")

# The tags of a table, with no attributes but `colspan` and `rowspan` (C28). The
# space in one is what CommonMark takes as space, so that a tag matched here
# also starts an HTML block.
_TABLE_TAG = re.compile(
    r"""
    <(?P<closing>/?)
    (?P<name> table | caption | colgroup | col | thead | tbody | tfoot | tr | th | td
        | sup | sub | s | del )
    (?: [ \t\n]+ (?: colspan | rowspan ) [ \t\n]* = [ \t\n]*
        (?: "[^"<>]*" | '[^'<>]*' | [0-9]+ )
    )*
    [ \t\n]* /?>
    """,
    re.VERBOSE | re.IGNORECASE,
)

_TABLE_START = re.compile(r"<table", re.IGNORECASE)

# A table's start or end tag, whatever its attributes: a `>` in a quoted value
# does not end it.
_TABLE_BOUNDARY = re.compile(
    r"""<(?P<closing>/?)table(?:\s(?:"[^"]*"|'[^']*'|[^<>"'])*)?/?>""",
    re.IGNORECASE,
)

# A blank line inside a table, which would end the block of HTML.
_LINE_BREAK_BEFORE_BLANK = re.compile(r"\n[ \t]*(?=\n)")


@dataclass(frozen=True, kw_only=True)
class Written:
    """The Markdown of some elements, and what writing it did."""

    markdown: str

    figure_line_lookalikes: int
    """The places in recognised text that got a space, so that they cannot be
    taken for a figure's line."""

    unseen_characters_shown: int
    """The places in recognised text where a character that is not seen, or a
    reference to one, was written so that it shows."""


def to_markdown(
    elements: Iterable[Element],
    links: Mapping[str, str] | None = None,
    findings: Iterable[Finding] = (),
    checks: Iterable[Check] = (),
) -> str:
    """The Markdown of ``elements``, in reading order.

    ``links``, by element ID and percent-encoded, makes a figure's line a link,
    as to its saved picture (``figure_files``). A result's Markdown has none.
    ``findings`` and ``checks`` are those of the parse: a table that may have
    lost a column, a part that came back in another script than the named
    language's and one that may be read wrongly have a line under them that says
    so. A page that may mostly be read wrongly, or in several parts, has one above
    what is shown of it, or in its place if nothing is, and of such a document it
    is the first line. With no element given, every page that is found so has its
    line.
    """
    return write_markdown(elements, links, findings, checks).markdown


def shown_elements(elements: Iterable[Element]) -> list[Element]:
    """The elements that the Markdown can show, in the order it shows them.

    That is the reading order, without page numbers and without the running
    headers and footers that repeat an earlier page's, and with the footnotes
    and side text of each page after its body, before its footer. Where the last
    paragraph of a page runs on, they wait until after the first paragraph of the
    next page, so that they do not cut the sentence, and no longer: a page's
    notes come before the next page's. A header or footer waits longer where it
    would cut a sentence (``_between_sentences``).

    A header or footer repeats if the same words stand, at the same height, in
    one of an earlier page that is shown (``_words``). So the elements of one
    page alone have all of theirs.
    """
    ordered = sorted(elements, key=lambda element: element.reading_order)
    pages: list[tuple[list[Element], list[Element]]] = []  # The body and notes.
    # The heights at which the words of each header and footer are shown.
    heights: dict[str, list[float]] = {}
    for _, found in groupby(ordered, key=lambda element: element.page):
        body: list[Element] = []
        notes: list[Element] = []
        here: list[tuple[str, float]] = []  # Not compared with their own page.
        for element in found:
            if is_note(element):
                notes.append(element)
            elif _is_running(element):
                words = _words(element)
                _, top, _, bottom = element.bounding_box
                middle = (top + bottom) / 2
                # One that failed or is empty has no words that could repeat.
                if words:
                    if any(
                        abs(middle - other) <= _SAME_HEIGHT
                        for other in heights.get(words, ())
                    ):
                        continue
                    here.append((words, middle))
                body.append(element)
            elif is_furniture_picture(element) or not is_furniture(
                element.type, element.layout_label
            ):
                body.append(element)
        for words, middle in here:
            heights.setdefault(words, []).append(middle)
        pages.append((body, notes))

    shown: list[Element] = []
    held: list[Element] = []  # Notes that wait for their page's last sentence.
    for number, (body, notes) in enumerate(pages):
        runs_on = number + 1 < len(pages) and _runs_on(body, pages[number + 1][0])
        if held:
            # The page before ran on, so this one has a paragraph to end it. The
            # notes wait no longer, even if that one runs on too.
            end = next(
                place
                for place, element in enumerate(body)
                if element.type not in _BETWEEN_HALVES
            )
            shown += [*body[: end + 1], *held]
            body, held = body[end + 1 :], []
        if runs_on:
            shown += body
            held = notes
        else:
            end = len(body)
            while end and _is_at_the_foot(body[end - 1]):
                end -= 1
            # A header is above the notes, wherever it was read.
            while end < len(body) and body[end].type is ElementType.PAGE_HEADER:
                if not _is_running(body[end]):
                    break
                end += 1
            shown += [*body[:end], *notes, *body[end:]]
    return _between_sentences(shown)


def _between_sentences(shown: list[Element]) -> list[Element]:
    """``shown`` with each header and footer in a place where it cuts no
    sentence, all else as it was.

    A header or footer stands where no paragraph is before it, or no text after
    it, or where the paragraph before it has ended and the text after it is on
    the same page. It stands too where a table, a figure or a caption is
    directly before it, and one of these or a heading directly after it, or
    nothing: no sentence is on either side there. It never stands between the
    paragraphs of two pages: a reader can write a full stop that the page does
    not have, so no sign is trusted there. Else it waits, and those after it
    wait with it.
    """
    # The page of the next text, and the next block, from each place on.
    following: list[tuple[int | None, Element | None]] = []
    page = block = None
    for element in reversed(shown):
        if _is_text(element):
            page = element.page
        if _is_block_of_body(element):
            block = element
        following.append((page, block))
    following.reverse()

    placed: list[Element] = []
    waiting: list[Element] = []
    last: Element | None = None  # The last paragraph, or other text no heading.
    before: Element | None = None  # The last block, lines of furniture aside.
    for element, (page, after) in zip(shown, following, strict=True):
        free = (
            last is None
            or page is None
            or (page == last.page and _has_ended(last))
            or (
                before is not None
                and before.type in _FLOATS
                and (after is None or after.type in _FLOATS | _HEADINGS)
            )
        )
        # A page's notes stay above what waited.
        if free and not is_note(element):
            placed += waiting
            waiting = []
        if _is_running(element) and (waiting or not free):
            waiting.append(element)
            continue
        placed.append(element)
        if _is_block_of_body(element):
            before = element
        if _is_text(element) and element.type not in _HEADINGS:
            last = element
    return placed + waiting


def _is_text(element: Element) -> bool:
    """Whether ``element`` is written as text of the body, in which a sentence can
    stand: not what floats in it, not furniture and not a note."""
    return (
        element.type not in _BETWEEN_HALVES
        and not is_note(element)
        and (
            element.status is ElementStatus.FAILED or bool((element.text or "").strip())
        )
    )


def _is_block_of_body(element: Element) -> bool:
    """Whether ``element`` is written, and is no header's or footer's."""
    return (
        not _is_running(element)
        and not is_furniture_picture(element)
        and (
            element.type is ElementType.FIGURE
            or element.status is ElementStatus.FAILED
            or bool((element.text or "").strip())
        )
    )


def _has_ended(element: Element) -> bool:
    """Whether the text of ``element`` ends as a sentence does."""
    end = (element.text or "").rstrip()[-_END_LOOKED_AT:]
    return _AFTER_THE_END.sub("", end)[-1:] in _SENTENCE_ENDS


def _is_running(element: Element) -> bool:
    """Whether ``element`` is a running header or footer: words, not a picture
    and not side text."""
    return (
        element.type in _RUNNING
        and element.layout_label != "aside_text"
        and not is_furniture_picture(element)
    )


def _is_at_the_foot(element: Element) -> bool:
    """Whether a page's notes can go before ``element`` at the end of its body."""
    return _is_running(element) or (
        element.layout_label == "footer_image" and is_furniture_picture(element)
    )


def _words(element: Element) -> str:
    """What a header or footer says, as it is compared with another: the text as
    it is, its runs of space one space each, and the page's own number marked."""

    def marked(found: re.Match[str]) -> str:
        # No page has a number of ten digits, and `int` refuses very long ones.
        digits = found["number"]
        if len(digits) > 9 or int(digits) != element.page:
            return found[0]
        return found["before"] + _OWN_NUMBER

    text = " ".join((element.text or "").split())
    for pattern in (_AFTER_PAGE_WORD, _WHOLE_NUMBER):
        text = pattern.sub(marked, text)
    return text


@dataclass
class _Marks:
    """The places of one element that are written so that they show."""

    count: int = 0


def write_markdown(
    elements: Iterable[Element],
    links: Mapping[str, str] | None = None,
    findings: Iterable[Finding] = (),
    checks: Iterable[Check] = (),
) -> Written:
    """``to_markdown`` of ``elements``, with what it did."""
    blocks: list[str] = []
    lookalikes = 0
    unseen = 0
    findings = tuple(findings)
    short = {
        found.element
        for found in findings
        if found.check == COLUMN_CHECK and found.kind is FindingKind.DOUBTFUL
    }
    language_named = any(check.id == LANGUAGE_CHECK for check in checks)
    of_language = [found for found in findings if found.check == LANGUAGE_CHECK]
    other_script = {found.element for found in of_language if found.element}
    unsure_listed = any(check.id == UNSURE_CHECK for check in checks)
    of_unsure = [found for found in findings if found.check == UNSURE_CHECK]
    unsure = {found.element for found in of_unsure if found.element}
    # The pages still to have their line, and whether it is of several parts.
    unsure_pages = {
        found.page: found.rule == SEVERAL_UNSURE
        for found in of_unsure
        if found.page and not found.element
    }
    # Where the blocks of each page begin.
    starts: dict[int, int] = {}
    # Those of the whole document are above it all.
    if any(found.rule == LATIN_ONLY for found in of_language):
        blocks.append(LATIN_LINE)
    if any(found.page is None for found in of_unsure):
        blocks.append(UNSURE_DOCUMENT)
    elements = tuple(elements)
    for element in shown_elements(elements):
        link = (links or {}).get(element.id)
        if is_furniture_picture(element):
            block = _furniture_picture(element, link)
        else:
            note = is_note(element)
            marks = _Marks()
            block = _note_block(element, marks) if note else _block(element, marks)
            block = _named(block, marks)
            unseen += marks.count
            # A line is looked for in what comes out, so after that.
            block, changed = defused(
                block, language_named=language_named, unsure_listed=unsure_listed
            )
            lookalikes += changed
            if note and block:
                # A marker says one thing: the script, which says why, if both.
                state = None
                if element.id in other_script:
                    state = SCRIPT_STATE
                elif element.id in unsure:
                    state = UNSURE_STATE
                block = _note(element, block, state)
            if element.type is ElementType.FIGURE:
                block = _figure(element, block, link)
            # A comment is not seen where the Markdown is rendered, and where no
            # region was found nothing else shows that something is missing.
            if line := print_line(element):
                block = f"{block}\n\n{line}"
        if block:
            starts.setdefault(element.page, len(blocks))
        if block and element.page in unsure_pages:
            several = unsure_pages.pop(element.page)
            blocks.append(unsure_page_line(element.page, several=several))
        if block:
            blocks.append(block)
        if element.id in short:
            blocks.append(column_line(element))
        # A note's marker says it: a line of another kind would be at odds with it.
        if element.id in other_script and not is_note(element):
            blocks.append(script_line(element))
        if element.id in unsure and not is_note(element):
            blocks.append(unsure_line(element))
    # A page of which nothing is shown, as one of page numbers alone, has its
    # line all the same, before what follows it. Not one that was not asked for.
    given = {element.page for element in elements}
    for page, several in sorted(unsure_pages.items()):
        if elements and page not in given:
            continue
        later = (start for other, start in starts.items() if other > page)
        at = min(later, default=len(blocks))
        blocks.insert(at, unsure_page_line(page, several=several))
        starts = {other: start + (start >= at) for other, start in starts.items()}
    markdown = "\n\n".join(blocks) + "\n" if blocks else ""
    return Written(
        markdown=markdown,
        figure_line_lookalikes=lookalikes,
        unseen_characters_shown=unseen,
    )


def shown_characters(text: str) -> str:
    """``text`` with each character that is not seen, or that reorders what is
    around it, written by its number, as every file of a document writes it."""
    return _named(text, _Marks())


def _named(block: str, marks: _Marks) -> str:
    """``block`` with each character that is not seen written by its number."""
    # The odd parts are what is seen all the same. Few blocks can hold one.
    holds = "\U0001f3f4" in block or "\u180e" in block
    parts = _SEEN.split(block) if holds else [block]
    for place in range(0, len(parts), 2):
        parts[place], named = _UNSEEN.subn(
            lambda found: f"\u27e8U+{ord(found[0]):04X}\u27e9", parts[place]
        )
        marks.count += named
    return "".join(parts)


def _is_unseen(reference: str) -> bool:
    """Whether the character reference ``reference`` stands for a character that
    is not seen."""
    reference = without_zeros(reference)
    if reference[1] == "#":
        # The character of the number, as CommonMark reads it: HTML gives some
        # of the controls another, or none.
        hexadecimal = reference[2] in "xX"
        digits = reference[3 if hexadecimal else 2 :].removesuffix(";")
        number = int(digits, 16 if hexadecimal else 10)
        characters = chr(number) if number <= sys.maxunicode else ""
    else:
        characters = html.unescape(reference)
    return _UNSEEN.search(characters) is not None


def _as_printed(reference: str, marks: _Marks) -> str:
    """``reference``, escaped if a renderer would make an unseen character of
    it, so that it is shown as it is printed."""
    if not _is_unseen(reference):
        return reference
    marks.count += 1
    return f"&amp;{reference[1:]}"


def page_markdown(elements: Iterable[Element], page: int) -> str:
    """The Markdown of the elements on page number ``page``."""
    return to_markdown(element for element in elements if element.page == page)


def has_figure_line(element: Element) -> bool:
    """Whether the Markdown has a line for ``element``: a figure of the body, or a
    picture of a header or footer."""
    return is_furniture_picture(element) or (
        element.type is ElementType.FIGURE
        and not is_furniture(element.type, element.layout_label)
    )


def is_furniture_picture(element: Element) -> bool:
    """Whether ``element`` is the picture of a header or footer. A label mapped to
    a type of the body is not one."""
    return element.layout_label in FURNITURE_PICTURE_LABELS and is_furniture(
        element.type, element.layout_label
    )


def is_furniture(element_type: ElementType, layout_label: str | None) -> bool:
    """Whether an element of this type and label is of the page's furniture, not
    of its body. The Markdown writes a footnote and side text after the body, of
    the picture of a header or footer a line, without its words, and the words of
    a running header or footer where no earlier page had them; page numbers it
    leaves out."""
    if layout_label == "aside_text":
        return True
    if element_type is ElementType.FOOTNOTE:
        return layout_label != "vision_footnote"
    return element_type in _FURNITURE_TYPES


def is_note(element: Element) -> bool:
    """Whether ``element`` is a footnote or side text, which the Markdown writes
    after the body of its page. Side text that is a figure is not."""
    return element.type is not ElementType.FIGURE and (
        element.layout_label == "aside_text"
        or (
            element.type is ElementType.FOOTNOTE
            and element.layout_label != "vision_footnote"
        )
    )


def _is_block(note: Element) -> bool:
    """Whether what was read of ``note`` is a table, a formula or code, which
    cannot be written on one line."""
    return note.text_format is not None or note.type in (
        ElementType.CODE,
        ElementType.FORMULA,
    )


def _note_block(note: Element, marks: _Marks) -> str:
    """What was read of the footnote or side text ``note``, as ``_block``, but
    plain text on one line: no line of it can then make a heading, a list, a
    quote or a table, of itself or of the marker before it."""
    if note.status is ElementStatus.FAILED or _is_block(note):
        return _block(note, marks)
    text = (note.text or "").replace("\r\n", "\n").replace("\r", "\n")
    return _plain(one_line(text), marks)


def _note(note: Element, block: str, state: str | None) -> str:
    """The footnote or side text ``note`` in Markdown, ``block`` being what
    ``_note_block`` gives of it, and ``state`` what a check says of it."""
    kind = SIDE_TEXT if note.layout_label == "aside_text" else FOOTNOTE
    if note.status is ElementStatus.FAILED:
        # The line of print that was not read says it where there is one.
        if print_line(note):
            return block
        return f"{block}\n{note_marker(note, kind, NOTE_NOT_READ)}"
    # A blank line, so that no first line of a block takes the marker into it.
    between = "\n\n" if _is_block(note) else " "
    return f"{note_marker(note, kind, state)}{between}{block}"


def _runs_on(body: list[Element], following: list[Element]) -> bool:
    """Whether the last sentence of a page's ``body`` goes on in a paragraph of
    the ``following`` page's. It is a guess from how the paragraph ends."""
    last = next(
        (one for one in reversed(body) if one.type not in _BETWEEN_HALVES), None
    )
    first = next((one for one in following if one.type not in _BETWEEN_HALVES), None)
    if (
        last is None
        or first is None
        or last.type not in (ElementType.PARAGRAPH, ElementType.LIST_ITEM)
        or first.type is not ElementType.PARAGRAPH
        or first.status is ElementStatus.FAILED
    ):
        return False
    end = (last.text or "").rstrip()[-_END_LOOKED_AT:]
    end = _AFTER_THE_END.sub("", end)
    return bool(end) and end[-1] not in _SENTENCE_ENDS


def _figure(element: Element, block: str, link: str | None) -> str:
    """What the figure ``element`` is in Markdown, ``block`` being what was read
    of it as ``_block`` writes it, and ``link`` what its line links to."""
    if element.status is ElementStatus.FAILED:
        # One mark: the comment of every failed element, and the line that says
        # the same to a reader who sees no comment.
        return f"{block}\n{figure_line(element, READING_FAILED, link)}"
    if block:
        return "\n\n".join(
            (
                figure_line(element, LETTERING_FOLLOWS, link),
                block,
                figure_line(element, END_OF_LETTERING),
            )
        )
    return figure_line(element, NOT_READ, link)


def _furniture_picture(element: Element, link: str | None) -> str:
    """What the picture of a header or footer ``element`` is in Markdown: a line,
    as it may be a seal or a signature, and none of its words. ``link`` is what
    the line links to."""
    if element.status is ElementStatus.FAILED:
        line = figure_line(element, FURNITURE_READING_FAILED, link)
        return f"{_block(element, _Marks())}\n{line}"  # A comment alone.
    lettered = (element.text or "").strip()
    state = FURNITURE_LETTERING_ELSEWHERE if lettered else FURNITURE_NOT_READ
    return figure_line(element, state, link)


def _block(element: Element, marks: _Marks) -> str:
    """What was read of ``element``, or that it failed, in Markdown; empty if
    there is nothing."""
    # A reader of the Markdown alone sees the gap.
    if element.status is ElementStatus.FAILED:
        return f"<!-- element {element.id} failed -->"
    text = (element.text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return ""
    if element.type is ElementType.CODE:
        return _code_block(text)
    text = text.strip()
    match element.type, element.text_format:
        case ElementType.FORMULA, _:
            return _formula_block(text, marks)
        case _, TextFormat.LATEX:
            return _formula_block(without_math_delimiters(text), marks)
        case _, TextFormat.HTML:
            table = _LINE_BREAK_BEFORE_BLANK.sub("", text)
            if is_kept_table(table):
                return _kept_table(table, marks)
            return _signs_shown(_plain(text, marks), _SIGN_OF_PARAGRAPH, 0)
        case ElementType.OTHER, TextFormat.MARKDOWN:
            return _markdown_text(text, marks)
        case ElementType.TITLE, _:
            return f"# {one_line(_plain(text, marks))}"
        case ElementType.SECTION_HEADING, _:
            return f"## {one_line(_plain(text, marks))}"
        case ElementType.LIST_ITEM, _:
            item = _signs_shown(_plain(text, marks), _SIGN_AT_START, _ITEM_COLUMN)
            return "- " + item.replace("\n", "\n  ")
        case _, TextFormat.MARKDOWN:  # What came as Markdown is left as it is.
            return _plain(text, marks)
        case _:
            return _signs_shown(_plain(text, marks), _SIGN_OF_PARAGRAPH, 0)


def _signs_shown(written: str, signs: re.Pattern[str], column: int) -> str:
    """``written``, which starts at ``column``, with a backslash before each sign
    that ``signs`` finds at the start of a line, so that it is shown. Not inside
    math, where a backslash is LaTeX."""
    if signs.search(written) is None:
        return written
    spans = [
        found.span()
        for found in _PIECE.finditer(written)
        if found["math"] or found["dollar_math"]
    ]
    starts = [start for start, _ in spans]

    def escaped(found: re.Match[str]) -> str:
        before = bisect_right(starts, found.start()) - 1
        if before >= 0 and found.start() < spans[before][1]:
            return found[0]
        reached = column
        for character in found["indent"]:
            reached += 4 - reached % 4 if character == "\t" else 1
        if reached - column > 3:  # It is shown as it is from so far in.
            return found[0]
        return f"{found[0]}\\"

    return signs.sub(escaped, written)


def one_line(text: str) -> str:
    return " ".join(line.strip() for line in text.split("\n") if line.strip())


def _plain(text: str, marks: _Marks) -> str:
    """Text that is not meant as Markdown, or a Markdown table: no line of it
    may open a code block."""
    return re.sub(r"(?m)^( {0,3})(?=```|~~~)", r"\1\\", _escape(text, marks))


def _escape(text: str, marks: _Marks) -> str:
    """``text`` with nothing in it that opens HTML or a link."""

    def piece(found: re.Match[str]) -> str:
        if found["special"]:
            return "\\" + found[0]
        if found["escape"]:
            return found[0]
        if found["reference"]:
            return _as_printed(found[0], marks)
        return _escape_math(found[0], marks)

    return _PIECE.sub(piece, text)


def _escape_math(math: str, marks: _Marks) -> str:
    def piece(found: re.Match[str]) -> str:
        if found[0] == "]":
            return "] "
        if found[0].startswith("&"):
            if not _is_unseen(found[0]):
                return found[0]
            marks.count += 1
            # A space, which LaTeX ignores, and then it is no reference.
            return f"& {found[0][1:]}"
        if found[0] != "<":
            return found[0]
        following = math[found.end() : found.end() + 1]
        if following == "$":
            return "\\lt"
        return "<" if following.isspace() or not following else "< "

    return _MATH_PIECE.sub(piece, math)


def _formula_block(latex: str, marks: _Marks) -> str:
    # A blank line would end the block, and LaTeX allows none in math.
    latex = _escape_math(re.sub(r"\n[ \t]*(?=\n)", "", latex), marks)
    # An empty group keeps a line from opening a code block.
    latex = re.sub(r"(?m)^( {0,3})(?=```|~~~)", r"\1{}", latex)
    return f"$$\n{latex}\n$$"


def _code_block(code: str) -> str:
    longest = max((len(run) for run in re.findall("`+", code)), default=0)
    fence = "`" * max(3, longest + 1)
    end = "" if code.endswith("\n") else "\n"
    return f"{fence}\n{code}{end}{fence}"


def _depths(html: str) -> Iterator[int]:
    """The number of tags open after each table tag of ``html``; -1 after one
    that closes nothing or closes out of order."""
    opened: list[str] = []
    for tag in _TABLE_TAG.finditer(html):
        name = tag["name"].lower()
        if name == "col":  # It has no end tag.
            continue
        if not tag["closing"]:
            opened.append(name)
        elif not opened or opened.pop() != name:
            yield -1
            continue
        yield len(opened)


def is_kept_table(html: str) -> bool:
    """Whether ``html`` is a table that can be kept as HTML: it holds no tag but
    a table's, every tag it opens it closes, and no line of it could open a code
    block where a renderer reads it as Markdown."""
    depths = list(_depths(html))
    return (
        bool(_TABLE_START.match(html))
        and "<" not in _TABLE_TAG.sub("", html)
        and -1 not in depths
        and depths[-1:] == [0]
        and not any(_fence(line) for line in html.split("\n"))
    )


def _kept_table(table: str, marks: _Marks) -> str:
    table = _REFERENCES.sub(lambda found: _as_printed(found[0], marks), table)
    # With raw HTML turned off a renderer reads a table's text as Markdown, and
    # a character reference for a bracket is no part of a link.
    return table.replace("[", "&#91;").replace("]", "&#93;")


def table_ends(markdown: str) -> dict[int, int]:
    """Where each table of ``markdown`` that is closed starts, and where it
    ends."""
    ends: dict[int, int] = {}
    starts: list[int] = []  # Those of the tables still open.
    for tag in _TABLE_BOUNDARY.finditer(markdown):
        if not tag["closing"]:
            starts.append(tag.start())
        elif starts:
            ends[starts.pop()] = tag.end()
    return ends


def _fence(line: str) -> re.Match[str] | None:
    """``line`` as the line that opens a code block, if it could be one."""
    found = _FENCE_LINE.fullmatch(line)
    if found is None or (found[2][0] == "`" and "`" in found[3]):
        return None
    return found


def _markdown_text(markdown: str, marks: _Marks) -> str:
    """Markdown from a recogniser that read a whole page.

    It is read line by line. A table that starts a line and is closed is kept as
    HTML, reduced to the allow-list and with a blank line before and after it,
    and a code block that is closed, at the start of a line or in a list item, is
    left as it is. The lines between them are escaped.
    """
    lines = markdown.split("\n")
    offsets = list(accumulate((len(line) + 1 for line in lines), initial=0))
    ends = table_ends(markdown)
    written: list[str] = []
    run: list[str] = []  # Lines still to be escaped.
    text_until = 0  # A table that is not kept is text up to where it ends.
    item: int | None = None  # The content column of the list item being read.
    number = 0
    while number < len(lines):
        line = lines[number]
        start = offsets[number]
        end = ends.get(start)
        if end is not None and start >= text_until:
            table = reduce_table_html(markdown[start:end])
            if is_kept_table(table):
                written += _escaped(run, marks)
                run = []
                if written and written[-1].strip(" \t"):
                    written.append("")
                written.append(_kept_table(table, marks))
                number = bisect_right(offsets, end - 1) - 1
                rest = lines[number][end - offsets[number] :].lstrip(" \t")
                if rest:
                    # What follows on the last line of the table is read next.
                    offsets[number] += len(lines[number]) - len(rest)
                    lines[number] = rest
                else:
                    number += 1
                if number < len(lines) and lines[number].strip(" \t"):
                    written.append("")
                item = None
                continue
            text_until = end
        after_blank = number == 0 or not lines[number - 1].strip(" \t")
        item = item_column(line, item, after_blank=after_blank)
        closing = closed_at(lines, number, item)
        if closing is None:
            run.append(line)
            number += 1
        else:
            written += _escaped(run, marks)
            run = []
            written += lines[number : closing + 1]
            number = closing + 1
    written += _escaped(run, marks)
    return "\n".join(written)


def item_column(line: str, item: int | None, *, after_blank: bool) -> int | None:
    """The content column of the list item that holds ``line``, of the lists
    that start a line, given that of the line before; ``None`` if in doubt."""
    if not line.strip(" \t"):
        return item
    marker = _ITEM_MARKER.match(line)
    if marker and not _THEMATIC_BREAK.fullmatch(line):
        # A list numbered from another number than 1 starts only where there is
        # no paragraph for it to be part of.
        starts = marker[0].split()[0] in _INTERRUPTING
        return marker.end() if starts or after_blank or item is not None else None
    # A line that is not indented can go on with the item's paragraph, and is
    # taken to end the item: a block after it is then escaped.
    return item if item is not None and line.startswith(" " * item) else None


def closed_at(lines: list[str], number: int, item: int | None) -> int | None:
    """The line that closes the code block that ``lines[number]`` opens, if it
    opens one that is to be kept.

    A block is kept if it starts a line, or is in a list item (``item`` is the
    content column), and a line closes it that a reader of the Markdown is sure
    to close it at.
    """
    opening = _fence(lines[number])
    if opening is None:
        return None
    before, fence = opening[1], opening[2]
    closes = rf"{fence[0]}{{{len(fence)},}}[ \t]*"
    if not before:
        closing = re.compile(f" {{0,3}}{closes}")
        return next(
            (
                later
                for later in range(number + 1, len(lines))
                if closing.fullmatch(lines[later])
            ),
            None,
        )
    indent = len(before)
    on_marker_line = indent == item and _ITEM_MARKER.match(before + fence) is not None
    if item is None or not (
        on_marker_line or (before == " " * indent and item <= indent <= item + 3)
    ):
        return None
    # The list item, and the block with it, ends at a line that is indented
    # less than the block. A line that could close the block at another
    # indentation than its own leaves in doubt where it ends.
    closing = re.compile(rf"[ \t]*{closes}")
    for later in range(number + 1, len(lines)):
        line = lines[later]
        if closing.fullmatch(line):
            return later if line.startswith(" " * indent + fence[0]) else None
        if line.strip(" \t") and not line.startswith(" " * indent):
            return None
    return None


def _escaped(run: list[str], marks: _Marks) -> list[str]:
    """``run``, lines of a page outside its tables and code blocks, escaped. A
    line that could open a code block is escaped too: every code block that a
    reader finds outside a quote is then one that was kept."""
    if not run:
        return []
    pieces = _BLANK_LINES.split("\n".join(run))
    text = "".join(_escape(piece, marks) for piece in pieces)
    return [
        f"{found[1]}\\{line[len(found[1]) :]}" if (found := _fence(line)) else line
        for line in text.split("\n")
    ]
