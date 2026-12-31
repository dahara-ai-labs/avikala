"""Finding the dates of one line, and what each can mean.

A line is searched with its digits already ``0`` to ``9``. What is found here is
not yet a value: the order of day and month and the century of a short year are
settled with the whole document (``details``). Every pattern is bounded and
matched from a digit or a word, so that no line takes time that grows with the
square of its length.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import date

from avikala.pipeline import details_words as words
from avikala.pipeline.details_text import fold

FIRST_YEAR = 1800
LAST_YEAR = 2100
# The years of the Bengali, Saka and Vikram calendars fall between these.
_OTHER_YEARS = range(1000, 2201)

NO_SUCH_DAY = "no such day"
NOT_CONVERTED = "a date of another calendar; not converted"
NO_YEAR = "no year is written"
SEPARATORS = "its separators differ"

_ENDED = " .,;:-/'"


@dataclass(frozen=True, slots=True)
class Found:
    """Something in a line that is written as a date."""

    start: int
    end: int

    pairs: tuple[tuple[str, int, int], ...] = ()
    """What it can mean, each as an order, a month and a day. The order is
    ``dmy`` or ``mdy`` for numbers that could be either, else empty."""

    year: int | None = None
    short: int | None = None
    """The year as two digits, where it is written so."""

    sign: str = ""
    """The separator of a date written as numbers with the day or month first."""

    why: str | None = None
    """Why it is not turned into a date at all."""

    note: str | None = None
    """What is to be said of it though it is turned into a date."""

    weak: bool = False
    """Numbers with a short year and a dash or a point, as a part's number also
    is, with no word before them that says a date follows."""

    passed: bool = False
    """What may be a date and is not taken for one, as ``9.11.26`` or
    ``13/03``: it is no detail, and is said all the same."""


def _months() -> dict[str, tuple[int, bool]]:
    """Each month's word, with its number and whether it is English."""
    found: dict[str, tuple[int, bool]] = {}
    for english, groups in (
        (True, words.ENGLISH_MONTHS),
        (False, words.HINDI_MONTHS),
        (False, words.BENGALI_MONTHS),
    ):
        for number, group in enumerate(groups, start=1):
            for word in group:
                found[fold(word)] = (number, english)
    for number, group in enumerate(words.BENGALI_MONTHS, start=1):
        for word in group:
            for ending in words.BENGALI_ENDINGS:
                found.setdefault(fold(word + ending), (number, False))
    return found


_MONTHS = _months()
_OTHER_MONTHS = frozenset(fold(word) for word in words.OTHER_CALENDAR_MONTHS)

# A word: what stands between spaces, digits and punctuation, the danda of
# Indian scripts and the long dash among it.
_WORD = re.compile(r"[^\s0-9.,;:!?/\\|()\[\]{}<>\"'=+*&%#@~`^_\-\u0964\u0965\u2014]+")


def _alternatives(found: tuple[str, ...]) -> str:
    return "|".join(re.escape(fold(word)) for word in sorted(found, key=len)[::-1])


# ``1st`` follows its number at once; ``1 ला`` may stand apart.
_LATIN_ENDINGS = _alternatives(tuple(e for e in words.DAY_ENDINGS if e.isascii()))
_INDIAN_ENDINGS = _alternatives(tuple(e for e in words.DAY_ENDINGS if not e.isascii()))
_ENDINGS = rf"(?:{_LATIN_ENDINGS}|\s?(?:{_INDIAN_ENDINGS}))"
_ERA = _alternatives(words.ERA_WORDS)
# A year that comes first, and a word that joins it to what follows, which no
# letter of the same script runs on.
_JOINED_YEAR = (
    r"(?<![0-9])(?P<year>[0-9]{4})"
    rf"(?:\s{{0,3}}(?:{_alternatives((*words.ERA_WORDS, *words.YEAR_JOINERS))})"
    r"(?![\u0980-\u09ff\u0900-\u0963])\.?)"
)

# Before a month: a day, and what may stand between.
_DAY_BEFORE = re.compile(
    rf"(?<![0-9])(?P<day>[0-9]{{1,2}}){_ENDINGS}?"
    "(?P<sep>\\s{0,3}(?:-{1,2}|[./,'\u2014])\\s{0,3}|\\s{1,3})?"
    r"(?:(?:day\s{1,3})?of\s{1,3})?\Z",
    re.IGNORECASE,
)
# After a month that has a day before it: the year.
_YEAR_AFTER = re.compile(
    "\\.?(?P<sep>\\s{0,3}(?:-{1,2}|[/,.'\u2014])\\s{0,3}|\\s{1,3})?"
    # ``५ मार्च सन् १९६२``: a word for the era or the year between them.
    rf"(?:(?:{_ERA})\.?\s{{1,3}}){{0,2}}"
    r"(?:(?P<year>[0-9]{4})|(?P<short>[0-9]{2}))"
    r"(?![0-9]|[A-Za-z](?![A-Za-z]))(?![:.,][0-9])",
    re.IGNORECASE,
)
# After a month with no day before it: a day, and perhaps a year.
_DAY_AFTER = re.compile(
    "[.,]?(?:\\s{0,3}(?:-{1,2}|\u2014)\\s{0,3}|\\s{1,3})?"
    r"(?P<day>[0-9]{1,2})(?![0-9:])"
    # ``1,500`` is a number, ``October 1,1996`` a date.
    r"(?!\.[0-9])(?!,[0-9]{1,3}(?![0-9]))"
    rf"{_ENDINGS}?(?![A-Za-z])"
    "(?:(?:\\s{0,3}[,'/\u2014-]\\s{0,3}|\\s{1,3})"
    r"(?:(?P<year>[0-9]{4})(?![0-9A-Za-z:])|(?<=['\-/])(?P<short>[0-9]{2})(?![0-9])))?",
    re.IGNORECASE,
)
# A year before a month, as in ``2026-Mar-12``.
_YEAR_BEFORE = re.compile(r"(?<![0-9])(?P<year>[0-9]{4})\s{0,3}[-/.]\s{0,3}\Z")
# A year before a day, as in ``২০২৬ সালের ১২ মার্চ`` or ``१९६२ की ५ मार्च``.
_YEAR_OF = re.compile(rf"{_JOINED_YEAR}{{1,3}}\s{{1,3}}\Z", re.IGNORECASE)
# A day after its month and the word for a month, as in ``মার্চ মাসের ৫ তারিখে``,
# and the year that may stand before them.
_DAY_OF_MONTH = re.compile(
    fold(r"\s{1,3}(?:মাসের|(?:महीने|माह|मास)\s{1,3}(?:की|के))\s{1,3}")
    + rf"(?P<day>[0-9]{{1,2}})(?![0-9]){_ENDINGS}?"
)
_YEAR_OF_MONTH = re.compile(rf"{_JOINED_YEAR}{{0,3}}\s{{0,3}}\Z", re.IGNORECASE)
# A day before the one found, as in ``12-15 March`` or ``3/5 March``.
_SPAN_BEFORE = re.compile(
    rf"(?<![0-9.,/])[0-9]{{1,2}}{_ENDINGS}?\s{{0,3}}"
    "(?:-{1,2}|[/&\u2014]|to\\b|and\\b|से|থেকে)\\s{0,3}\\Z",
    re.IGNORECASE,
)

_NUMERIC = re.compile(
    r"(?P<a>[0-9](?<![0-9][0-9])[0-9]{0,3})(?P<s1> ?[./-] ?)(?P<b>[0-9]{1,2})"
    r"(?P<s2> ?[./-] ?)(?P<c>[0-9]{1,4})(?![0-9])"
)


# After such a word: ``no.`` and the like, then numbers that it names too.
def _after_word(number: str) -> str:
    return (
        r"(?:\s{0,3}(?:no|number)s?\b)?\.?\s{0,3}[#:\-]?\s{0,3}"
        rf"(?:{number}\s{{0,3}}"
        rf"(?:,|;|&|and\b|or\b|to\b|{fold('और|ও|এবং')})\s{{0,3}}){{0,12}}\Z"
    )


_AFTER_WORD = _after_word(r"[0-9][0-9./\-]{0,20}")
# Before a whole date, only numbers with parts carry a reference on to it:
# ``Figs. 4.4.2024 and 5.4.2025``, not ``clause 2 to 2026-06-10``.
_AFTER_WORD_TO_A_DATE = _after_word(r"[0-9]{1,4}[./\-][0-9][0-9./\-]{0,15}")


def _reference(after: str) -> re.Pattern[str]:
    return re.compile(
        rf"(?:§\s{{0,3}}|(?<![a-z])(?:(?:{_alternatives(words.REFERENCE_WORDS)})(?:e?s)?"
        rf"|(?:{_alternatives(words.SHORT_REFERENCES)}|no)(?=\.)){after})\Z"
    )


# ``paragraph 8.3.2024``, ``Figs. 4.4.2024 and 5.4.2025``, ``No. 12.03``.
_REFERENCE = _reference(_AFTER_WORD)
_REFERENCE_TO_A_DATE = _reference(_AFTER_WORD_TO_A_DATE)
# ``Date of release: 12.03.2026`` says what the numbers are.
_DATE_OF = re.compile(r"(?<![a-z])date\s{1,3}of\s{1,3}(?:the\s{1,3})?\Z")
_PART = re.compile(rf"(?<![a-z])(?:{_alternatives(words.PART_WORDS)}){_AFTER_WORD}")
_PART_TO_A_DATE = re.compile(
    rf"(?<![a-z])(?:{_alternatives(words.PART_WORDS)}){_AFTER_WORD_TO_A_DATE}"
)
# A word for a part's own code, which may be written with strokes too.
_CODE = re.compile(
    rf"(?<![a-z])(?:"
    rf"{_alternatives(tuple(w for w in words.PART_WORDS if not w.startswith('part')))})"
    rf"{_AFTER_WORD}"
)
# ``Date of release: 12.03.2026`` is a date, so ``release`` takes no colon.
_VERSION = re.compile(
    rf"(?:(?<![a-z])release\s{{1,3}}|(?<![a-z])(?:"
    rf"{_alternatives(tuple(w for w in words.VERSION_WORDS if w != 'release'))})"
    rf"{_AFTER_WORD})\Z"
)
_SECTION = re.compile(
    rf"(?:§\s{{0,3}}|(?<![a-z])(?:{_alternatives(words.SECTION_WORDS)}){_AFTER_WORD})\Z"
)
_WORDS_BEFORE = 200
# A word that names a date, joined to it by a sign or run on.
_DATE_WORD = re.compile(
    rf"(?<![a-z])(?:{_alternatives(words.DATE_WORDS)})[-./_]\Z", re.IGNORECASE
)
_RUN_ON = re.compile(
    rf"(?<![a-z])(?:{_alternatives((*words.DATE_WORDS, 'to'))})\Z", re.IGNORECASE
)
# ``w.e.f.`` and ``Sl.No.``: short pieces, each with its point.
_ABBREVIATION = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]{1,3}\.){2,4}\Z")
# A word of prose before the sign, as ``Name-`` and ``Rs.``; a code is written in
# capitals, in one letter or with digits.
_ORDINARY = re.compile(r"(?<![^\s(\[{,;:|>\"'])[A-Z]?[a-z]{1,24}\Z")
# Letters run on after a date, as in ``2026onwards``.
_WORD_AFTER = re.compile(r"to(?![A-Za-z])|[a-z]{2,24}(?![A-Za-z0-9])")
_BEFORE_A_DATE = re.compile(
    rf"(?<![a-z])(?:{_alternatives(words.BEFORE_A_DATE)})[.]?"
    r"\s{0,3}[:\-\u2014\u0903\u0983]?\s{0,3}\Z"
)
_NAMING = re.compile(
    rf"(?<![a-z])(?:{_alternatives(words.NAMING_A_DATE)})[.]?"
    r"\s{0,3}[:\-\u2014\u0903\u0983]{0,3}\s{0,3}\Z"
)
# A heading's number with no date before it on its line.
_LINE_START = re.compile(r"[\s#>*\-•|(]{0,12}\Z")
_HEADING_WORD = re.compile(r"[.)]?\s{1,3}[^\W0-9_]")
_CAPITAL_WORD = re.compile(r"[.)]?\s{1,3}[A-Z]")
# A number of three parts that is no date, ``3.4.1``: its first two number the
# sections of the document.
_SIBLING = re.compile(r"(?<![0-9.])([0-9]{1,2}\.[0-9]{1,2})\.[0-9](?![0-9]|\.[0-9])")
_ISO_TIME = re.compile(r"T[0-9]{2}:")

# Each run of digits, at which a date may start.
_DIGITS_START = re.compile(r"(?<![0-9])[0-9]")
# A range that ends in a date: ``12-14/07/2026`` and ``14.07 - 18.07.2026``.
# A day alone before a dash with spaces is as often a serial number.
_RANGE_WORDS = "\\s{1,3}(?:to|से|থেকে)\\s{1,3}|\\s{1,3}(?P<and>and|&)\\s{1,3}"
_RANGE_DAY = re.compile(
    r"(?<![0-9A-Za-z./\\\-:])(?P<day>[0-9]{1,2})"
    r"(?P<join>(?P<tight>-{1,2}|\u2014)|(?P<spaced>\s{1,3}(?:-{1,2}|\u2014)\s{1,3})|"
    rf"{fold(_RANGE_WORDS)})\Z"
)
_RANGE_DAY_MONTH = re.compile(
    r"(?<![0-9A-Za-z./\\\-:])(?P<a>[0-9]{1,2})(?P<sign>[./])(?P<b>[0-9]{1,2})\.?"
    r"(?:\s{0,3}(?:-{1,2}|\u2014)\s{0,3}|\s{1,3}(?:to|and|&|से|থেকে)\s{1,3})\Z"
)
_OF_THE_END = "its month and year are those of the date after it"
_YEAR_OF_THE_END = "its year is that of the date after it"
# A date with more digits after it than a year has: a note's sign glued to it,
# or a slip.
_LONG_YEAR = re.compile(
    r"(?<![0-9.,/\-])(?P<a>[0-9]{1,2})(?P<sign>[./-])(?P<b>[0-9]{1,2})(?P=sign)"
    r"[0-9]{5,8}(?![0-9])"
)
# A day and a month with no year, which a fraction looks like too.
_YEARLESS = re.compile(
    r"(?<![0-9./\-])(?P<a>[0-9]{1,2})/(?P<b>[0-9]{1,2})(?![0-9/A-Za-z]|[.\-][0-9])"
)


def siblings_of(line: str) -> list[str]:
    """The first two parts of each section number of ``line``."""
    return _SIBLING.findall(line)


def day_of(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def may_be_a_date(pairs: Sequence[tuple[str, int, int]], short: int) -> bool:
    """Whether the calendar has a day that ``pairs`` and a year of two digits
    can mean."""
    return any(
        day_of(century + short, month, day) is not None
        for century in (1900, 2000)
        for _, month, day in pairs
    )


def _is_word_character(character: str) -> bool:
    return character.isascii() and character.isalnum()


def _code_before(
    line: str, start: int, ends: AbstractSet[int], *, figures: bool
) -> bool:
    """Whether what starts at ``start`` is a piece of a longer code. ``ends`` are
    where the dates before it end. A date written as ``figures`` is joined to a
    number before it too; one with a month's word is not, as ``12-15 March``."""
    if start == 0:
        return False
    before = line[start - 1]
    if _is_word_character(before):
        return _RUN_ON.search(line, max(0, start - 16), start) is None
    if before not in "-/_." or start < 2 or not _is_word_character(line[start - 2]):
        return False
    if start - 1 in ends:  # The other end of a range of dates.
        return False
    if _DATE_WORD.search(line, max(0, start - 16), start):
        return False
    if before == "." and _ABBREVIATION.search(line, max(0, start - 16), start):
        return False
    if before in ".-":
        word = _ORDINARY.search(line, max(0, start - 32), start - 1)
        if word is not None and len(word[0]) > 1:
            return False
    if figures:
        return True
    at = start - 2
    while at >= max(0, start - 32) and _is_word_character(line[at]):
        if line[at].isalpha():
            return True
        at -= 1
    return False


def _code_after(line: str, end: int, *, iso: bool) -> bool:
    if end >= len(line):
        return False
    after = line[end]
    if _is_word_character(after):
        if iso and _ISO_TIME.match(line, end):
            return False
        return _WORD_AFTER.match(line, end) is None
    if after not in "-/_." or end + 1 >= len(line):
        return False
    following = line[end + 1]
    if following.isascii() and following.isdigit():
        return _NUMERIC.match(line, end + 1) is None
    if following.isascii() and following.isalpha():
        return following.isupper() or after != "-"
    return False


def _named(pattern: re.Pattern[str], before: str) -> bool:
    """Whether ``before`` ends in a word of ``pattern`` that names what follows,
    and no ``date of`` stands before that word."""
    found = pattern.search(before)
    return found is not None and not _DATE_OF.search(before, 0, found.start())


def _numbering(
    line: str,
    found: re.Match[str],
    *,
    heading: bool,
    siblings: AbstractSet[str],
    above: Sequence[str],
) -> bool:
    """Whether a number written with points numbers a section or a version. One
    with a year of four digits has the shape of a date and numbers no section."""
    start, end = found.span()
    before = line[max(0, start - _WORDS_BEFORE) : start].lower()
    a, b = found["a"], found["b"]
    short = len(found["c"]) != 4
    if not a.startswith("0") and not b.startswith("0"):
        heads = (before, *(head.lower() for head in above))
        if any(_named(_VERSION, head) for head in heads):
            return True
        if short and any(_SECTION.search(head) for head in heads):
            return True
    if not short:
        return False
    if f"{a}.{b}" in siblings:
        return _BEFORE_A_DATE.search(before) is None
    if len(a) != 1 or len(b) != 1:
        return False
    if _LINE_START.match(line, 0, start) is None:
        return False
    after = _HEADING_WORD if heading else _CAPITAL_WORD
    return after.match(line, end) is not None


def _opening(line: str, found: re.Match[str]) -> re.Match[str] | None:
    """The first day of a range that ends in the date ``found``, or ``None``."""
    start, sign = found.start(), found["s1"].strip()
    since = max(0, start - 16)
    opening = _RANGE_DAY_MONTH.search(line, since, start)
    if opening is not None:
        a, b = opening["a"], opening["b"]
        # ``1.5 - 12.07.2026`` begins with an amount or a version.
        two = opening["sign"] == "/" or len(a) == len(b) == 2
        if opening["sign"] == sign and two and _day_and_month(a, b):
            return opening
        return None
    opening = _RANGE_DAY.search(line, since, start)
    if opening is None or not 1 <= int(opening["day"]) <= 31:
        return None
    # ``7-25-12-2026`` is a code of four parts.
    if opening["tight"] and sign == "-":
        return None
    if opening["spaced"] or opening["and"]:
        before = line[max(0, opening.start() - 24) : opening.start()].lower()
        if _BEFORE_A_DATE.search(before) is None:
            return None
    return opening


def _first_of_range(opening: re.Match[str], end: Found) -> Found:
    """The date that ``opening`` begins, with what it lacks taken from ``end``;
    only said where that is not safe."""
    groups = opening.groupdict()
    start = opening.start()
    pairs: list[tuple[str, int, int]] = []
    if (day := groups.get("day")) is not None:
        last = opening.start() + len(day)
        # A day before a date of the day first, that is after it.
        if [order for order, _, _ in end.pairs] == ["dmy"] and int(day) < end.pairs[0][
            2
        ]:
            pairs = [("dmy", end.pairs[0][1], int(day))]
        note = _OF_THE_END
    else:
        last = opening.end("b")
        a, b = int(opening["a"]), int(opening["b"])
        for order, month, of_month in end.pairs:
            first = (b, a) if order == "dmy" else (a, b)
            real = 1 <= first[0] <= 12 and 1 <= first[1] <= 31
            if real and first <= (month, of_month):
                pairs.append((order, *first))
        note = _YEAR_OF_THE_END
    if not pairs:
        return Found(start, last, passed=True)
    return Found(
        start, last, pairs=tuple(pairs), year=end.year, sign=end.sign, note=note
    )


def _figures(
    line: str,
    found: re.Match[str],
    ends: AbstractSet[int],
    *,
    heading: bool,
    siblings: AbstractSet[str],
    above: Sequence[str],
) -> Found | None:
    """What the three numbers of ``found`` are: a date, what may be one and is
    not taken for it, or nothing."""
    start, end = found.span()
    a, b, c = found["a"], found["b"], found["c"]
    sign, second = found["s1"].strip(), found["s2"].strip()
    iso = len(a) == 4 and len(c) <= 2
    if not iso and (len(a) > 2 or len(c) not in (2, 4)):
        return None
    short = not iso and len(c) == 2
    before = line[max(0, start - _WORDS_BEFORE) : start].lower()
    # ``from 9.11.26`` is said of versions, so with points and no nought in
    # front only a word that names a date says that one follows.
    plain = sign == "." and not a.startswith("0") and not b.startswith("0")
    said = (
        _NAMING.search(before) is not None
        or (not plain and _BEFORE_A_DATE.search(before) is not None)
        or any(_NAMING.search(head.lower()) for head in above)
    )
    opened = not iso and len(c) == 4 and _opening(line, found) is not None
    if not opened and _code_before(line, start, ends, figures=True):
        return None
    if _code_after(line, end, iso=iso):
        return None
    if _CODE.search(before) or any(_CODE.search(h.lower()) for h in above):
        return None
    # A stroke numbers no section and no figure: ``12/12/2026`` stays a date.
    whole = iso or len(c) == 4
    part = _PART_TO_A_DATE if whole else _PART
    reference = _REFERENCE_TO_A_DATE if whole else _REFERENCE
    if "/" not in (sign, second) and (
        part.search(before)
        or any(_PART.search(h.lower()) for h in above)
        or _named(reference, before)
    ):
        return None
    if (
        sign == "."
        and not iso
        and _numbering(line, found, heading=heading, siblings=siblings, above=above)
    ):
        return None
    if iso:
        pairs = (("", int(b), int(c)),)
    else:
        first, other = int(a), int(b)
        pairs = (("dmy", other, first), ("mdy", first, other))
    pairs = tuple(p for p in pairs if 1 <= p[1] <= 12 and 1 <= p[2] <= 31)
    if not pairs:
        return None
    year = None if short else int(a if iso else c)
    if year is not None and not FIRST_YEAR <= year <= LAST_YEAR:
        return Found(start, end, passed=True)
    unread = Found(
        start,
        end,
        pairs=pairs,
        short=int(c) if short else None,
        sign="" if iso else sign,
        passed=True,
    )
    # ``1. 2. 2026`` numbers a list as often as it says a day.
    spaced = sign == "." and (len(found["s1"]) > 1 or len(found["s2"]) > 1)
    if spaced and (len(a) != 2 or len(b) != 2 or short):
        return unread if may_be_a_date(pairs, int(c) % 100) else None
    # ``3.4.26`` and ``1-2-26`` are more often a version or a part, unless a
    # word says that a date follows.
    if short and sign != "/" and not len(a) == len(b) == 2 and not said:
        return unread if sign == second and may_be_a_date(pairs, int(c)) else None
    if sign != second:
        return None if short else Found(start, end, why=SEPARATORS)
    return Found(
        start,
        end,
        pairs=pairs,
        year=year,
        short=int(c) if short else None,
        sign="" if iso else sign,
        weak=short and sign != "/" and not said,
    )


def _day_and_month(a: str, b: str) -> bool:
    """Whether ``a`` and ``b`` can be a day and a month, in either order."""
    first, other = int(a), int(b)
    return 1 <= min(first, other) <= 12 and 1 <= max(first, other) <= 31


class _Taken:
    """The places of a line that something stands in, none over another."""

    def __init__(self) -> None:
        self.found: list[Found] = []
        self._starts: list[int] = []

    def covers(self, start: int, end: int) -> bool:
        """Whether something kept stands anywhere from ``start`` to ``end``."""
        at = bisect_right(self._starts, start)
        if at and self.found[at - 1].end > start:
            return True
        return at < len(self.found) and self._starts[at] < end

    def note(self, one: Found, year: int) -> None:
        """Keep ``one``, which is passed over, if nothing holds the ``year`` of
        it, a place in the line."""
        at = bisect_right(self._starts, year)
        if not (at and self.found[at - 1].end > year):
            at = bisect_right(self._starts, one.start)
            self._starts.insert(at, one.start)
            self.found.insert(at, one)

    def add(self, one: Found) -> None:
        """Keep ``one`` if nothing that is kept stands where it does."""
        at = bisect_right(self._starts, one.start)
        if at and self.found[at - 1].end > one.start:
            return
        if at < len(self.found) and self._starts[at] < one.end:
            return
        self._starts.insert(at, one.start)
        self.found.insert(at, one)


def _numeric(
    line: str, *, heading: bool, siblings: AbstractSet[str], above: Sequence[str]
) -> _Taken:
    """The dates written as numbers. One is tried at each run of digits, so that
    a number before a date, as in ``1. 12/03/2026``, does not take its start."""
    full: list[Found] = []
    other: list[Found] = []
    ends: set[int] = set()
    if not ("/" in line or "-" in line or "." in line):
        return _Taken()
    for digits in _DIGITS_START.finditer(line):
        if (found := _NUMERIC.match(line, digits.start())) is None:
            continue
        one = _figures(
            line, found, ends, heading=heading, siblings=siblings, above=above
        )
        if one is None:
            continue
        ends.add(one.end)
        (full if len(found["c"]) == 4 or len(found["a"]) == 4 else other).append(one)
    taken = _Taken()
    # ``12 - 13-03-2026`` is a number and a date, not a date of the year 03.
    for one in (*full, *other):
        taken.add(one)
    for one in full:
        if one.pairs and one.sign and one.year is not None:
            found = _NUMERIC.match(line, one.start)
            if found and (opening := _opening(line, found)) is not None:
                taken.add(_first_of_range(opening, one))
    for found in _LONG_YEAR.finditer(line):
        if _day_and_month(found["a"], found["b"]):
            taken.add(Found(*found.span(), passed=True))
    return taken


def _yearless(line: str, above: Sequence[str]) -> Iterator[Found]:
    """A day and a month written as numbers with no year: said where a word says
    that a date follows, or each has two digits and one a nought in front."""
    if "/" not in line:
        return
    for found in _YEARLESS.finditer(line):
        start, end = found.span()
        a, b = found["a"], found["b"]
        if not _day_and_month(a, b):
            continue
        before = line[max(0, start - _WORDS_BEFORE) : start].lower()
        said = (
            (len(a) == len(b) == 2 and "0" in (a[0], b[0]))
            or _BEFORE_A_DATE.search(before) is not None
            or _NAMING.search(before) is not None
            or any(
                _NAMING.search(h) or _BEFORE_A_DATE.search(h)
                for h in (head.lower() for head in above)
            )
        )
        if said and not _code_before(line, start, frozenset(), figures=True):
            yield Found(start, end, passed=True)


@dataclass(frozen=True, slots=True)
class _Month:
    start: int
    end: int
    number: int
    """0 for a month of another calendar."""

    english: bool


def _month_words(line: str) -> list[_Month]:
    found: list[_Month] = []
    for word in _WORD.finditer(line):
        text = word[0]
        key = text.lower()
        if (month := _MONTHS.get(key)) is not None:
            found.append(_Month(*word.span(), *month))
        elif key in _OTHER_MONTHS:
            found.append(_Month(*word.span(), 0, False))
    return found


def _month_then_day(line: str, month: _Month, of_month: re.Match[str]) -> list[Found]:
    """``[year] month, the word for a month, day``."""
    day, number = int(of_month["day"]), month.number
    if not 1 <= day <= 31:
        return []
    leading = _YEAR_OF_MONTH.search(line, max(0, month.start - 32), month.start)
    if leading is None:
        return [Found(month.start, of_month.end(), why=NO_YEAR)]
    year = int(leading["year"])
    if not FIRST_YEAR <= year <= LAST_YEAR:
        return [Found(leading.start(), of_month.end(), passed=True)]
    pairs = (("", number, day),)
    return [Found(leading.start(), of_month.end(), pairs=pairs, year=year)]


def _month_and_year(line: str, month: _Month) -> list[Found]:
    """``March 2026``: a time and no day, so it is only said."""
    if month.english and line[month.start].islower():
        return []
    after = _YEAR_AFTER.match(line, month.end)
    if after is not None and after["year"] is not None:
        first, last, year = month.start, after.end(), int(after["year"])
    else:
        since = max(0, month.start - 32)
        leading = _YEAR_OF.search(line, since, month.start) or _YEAR_BEFORE.search(
            line, since, month.start
        )
        if leading is None:
            return []
        first, last, year = leading.start(), month.end, int(leading["year"])
    if not (FIRST_YEAR <= year <= LAST_YEAR if month.number else year in _OTHER_YEARS):
        return []
    return [Found(first, last, passed=True)]


def _written(line: str, month: _Month, ends: AbstractSet[int]) -> list[Found]:
    """The date written with the word of ``month``, with what else the words
    around it say: none for a month alone, or with no more than a year."""
    start, end, number = month.start, month.end, month.number
    if number and (of_month := _DAY_OF_MONTH.match(line, end)) is not None:
        return _month_then_day(line, month, of_month)
    before = _DAY_BEFORE.search(line, max(0, start - 24), start)
    if before is not None and _code_before(line, before.start(), ends, figures=False):
        before = None
    after = None
    day = year = short = None
    first = last = 0
    if before is not None:
        day, first = int(before["day"]), before.start()
        after = _YEAR_AFTER.match(line, end)
        if after is not None and after["short"] is not None:
            # ``12 March 15 people`` and ``1 - Oct 31`` write no year;
            # ``12-Mar-26`` does.
            apart = (after["sep"] or "").strip()
            alike = apart == (before["sep"] or "").strip() or apart == "'"
            if not alike or (not apart and not (month.english and end - start <= 4)):
                after = None
        if after is not None:
            year = int(after["year"]) if after["year"] else None
            short = int(after["short"]) if after["short"] else None
            last = after.end()
    following = _DAY_AFTER.match(line, end)
    if short is not None and following is not None and following["year"]:
        # ``sl.no.3 June 10, 2026``: the 10 is the day.
        before, short = None, None
    if year is None and short is None:
        dated = following is not None and (following["year"] or following["short"])
        if following is not None and (dated or before is None):
            day, first, last = int(following["day"]), start, following.end()
            year = int(following["year"]) if following["year"] else None
            short = int(following["short"]) if following["short"] else None
            leading = _YEAR_BEFORE.search(line, max(0, start - 16), start)
            if year is None and short is None and leading is not None:
                year, first = int(leading["year"]), leading.start()
        elif before is not None:
            last = end
    if year is None and short is None and before is not None:
        # ``২০২৬ সালের ১২ মার্চ``: the year stands before the day.
        leading = _YEAR_OF.search(line, max(0, before.start() - 32), before.start())
        if leading is not None:
            year, first, last = int(leading["year"]), leading.start(), end
    if day is None:
        return _month_and_year(line, month)
    if not 1 <= day <= 31:
        return []
    if year is None and short is None:
        word = line[start:end]
        # A month without a year: said, unless the word may well be no month.
        if number == 0 or (month.english and (word[0].islower() or number == 5)):
            return []
        return [Found(first, last, why=NO_YEAR)]
    if number == 0:
        if year is None or year not in _OTHER_YEARS:
            return []
        return [Found(first, last, why=NOT_CONVERTED)]
    if year is not None and not FIRST_YEAR <= year <= LAST_YEAR:
        return [Found(first, last, passed=True)]
    found = [Found(first, last, pairs=(("", number, day),), year=year, short=short)]
    if first < start:
        span = _SPAN_BEFORE.search(line, max(0, first - 16), first)
        if span is not None:
            found.append(Found(span.start(), first, passed=True))
    return found


# A list of days that share a month or a year, ``10, 12 and 22 December 2025``.
_DAY_IN_LIST = re.compile(
    r"(?<![0-9./:])(?P<number>[0-9]{1,2})(?![0-9]|[./:][0-9]|,[0-9]{3})"
    rf"(?:{_ENDINGS}(?![A-Za-z]))?"
)
_YEAR_IN_LIST = re.compile(
    r"(?<![0-9./\-])(?P<number>(?:1[89]|20)[0-9]{2})(?![0-9]|[./\-][0-9]|,[0-9])"
)
# Between a day and its month.
_GLUED = re.compile(
    r"\s{0,3}(?:[-./,'\u2014]\s{0,3})?(?:(?:day\s{1,3})?of\s{1,3})?", re.IGNORECASE
)
# Between two of a list.
_LINK = re.compile(
    r"\.?\s{0,3}(?:[,;]\s{0,3})?"
    rf"(?:(?:{_alternatives(words.LINK_WORDS)})"
    r"(?![a-z\u0900-\u0963\u0980-\u09ff])|&|-{1,2}|\u2014)?\s{0,3}",
    re.IGNORECASE,
)
# ``से ९ अप्रैल तक, २०२६``: a word for "until" may follow the last month.
_BEFORE_YEAR = re.compile(
    rf"\.?\s{{0,3}}(?:(?:{fold('तक|পর্যন্ত')})\s{{0,3}})?(?:[,'/\u2014-]\s{{0,3}})?"
    rf"(?:(?:{_ERA})\.?\s{{1,3}}){{0,2}}"
)
_COUNTING = re.compile(
    rf"(?:[$\u20b9]|(?<![a-z])(?:{_alternatives(words.COUNTING_WORDS)})(?:e?s)?\.?)"
    r"\s{0,3}(?:no\.?\s{0,3})?[:#]?\s{0,3}\Z"
)
_SPACED_DASH = re.compile(r"\s{1,3}(?:-{1,2}|\u2014)\s{1,3}")


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str
    """``day``, ``month`` or ``year``."""

    start: int
    end: int
    number: int


@dataclass(slots=True)
class _Item:
    """A day of a list, with the month and year that are its own or shared."""

    day: _Token
    month: _Token | None = None
    year: _Token | None = None
    own_month: bool = False
    own_year: bool = False


def _follows(line: str, first: _Token, then: _Token) -> bool:
    """Whether ``then`` can stand next to ``first`` in one list of dates."""
    start, end = first.end, then.start
    if end - start > 24:
        return False
    if then.kind == "year":
        return _BEFORE_YEAR.fullmatch(line, start, end) is not None
    glued = first.kind != then.kind and "year" not in (first.kind, then.kind)
    if glued and _GLUED.fullmatch(line, start, end):
        return True
    between = line[start:end].strip()
    return between != "" and _LINK.fullmatch(line, start, end) is not None


def _tokens(line: str, numbers: _Taken) -> list[_Token]:
    """The days, month words and years of ``line`` that are no part of a date
    written as numbers."""
    found = [
        _Token("month", month.start, month.end, month.number)
        for month in _month_words(line)
        if month.number
    ]
    if not found:
        return found
    for kind, pattern in (("year", _YEAR_IN_LIST), ("day", _DAY_IN_LIST)):
        for match in pattern.finditer(line):
            number = int(match["number"])
            if not numbers.covers(*match.span()):
                found.append(_Token(kind, *match.span(), number))
    found.sort(key=lambda token: token.start)
    apart: list[_Token] = []
    for token in found:
        if not apart or token.start >= apart[-1].end:
            apart.append(token)
    return apart


def _items(line: str, phrase: Sequence[_Token]) -> list[_Item]:
    """The days of ``phrase``, each with its month and year."""
    month_first = next(t.kind for t in phrase if t.kind != "year") == "month"
    items: list[_Item] = []
    waiting: list[_Item] = []  # For a month.
    yearless: list[_Item] = []
    month: _Token | None = None
    for place, token in enumerate(phrase):
        previous = phrase[place - 1] if place else None
        if token.kind == "day":
            item = _Item(token)
            if month_first:
                item.month = month
                item.own_month = previous is month and month is not None
                yearless.append(item)
            else:
                waiting.append(item)
            items.append(item)
        elif token.kind == "month":
            month = token
            for item in waiting:
                item.month = token
                item.own_month = previous is item.day and bool(
                    _GLUED.fullmatch(line, item.day.end, token.start)
                )
            yearless.extend(waiting)
            waiting = []
        else:
            for item in yearless:
                item.year = token
            yearless = []
            if items and previous is not None and items[-1].year is token:
                last = items[-1]
                last.own_year = previous is (last.day if month_first else last.month)
    return [item for item in items if item.month and item.year]


def _safe(line: str, items: Sequence[_Item], ends: AbstractSet[int]) -> bool:
    """Whether every number of the list is a day. Where one may count something
    else, or the order does not fit, none is taken on the word of another."""
    start = items[0].day.start
    before = line[max(0, start - 32) : start].lower()
    day_first = items[0].month is not None and items[0].month.start > start
    if day_first and (
        _COUNTING.search(before) or _code_before(line, start, ends, figures=False)
    ):
        return False
    named = _BEFORE_A_DATE.search(before) is not None
    linked: dict[int, bool] = {}
    previous: _Item | None = None
    order: tuple[int, int] = (0, 0)
    for item in items:
        month, year = item.month, item.year
        if month is None or year is None:
            return False
        if day_of(year.number, month.number, item.day.number) is None:
            return False
        here = (month.number, item.day.number)
        if previous is not None and previous.year is year:
            if here <= order:
                return False
            if previous.month is month:
                between = line[previous.day.end : item.day.start]
                if _SPACED_DASH.fullmatch(between) and not named:
                    return False
                # ``Ward 5, 12 March``: a comma alone joins no days.
                joined = between.strip(" ,;.") != ""
                linked[month.start] = linked.get(month.start, False) or joined
        previous, order = item, here
    return all(linked.values())


def _listed(
    line: str, numbers: _Taken, ends: AbstractSet[int]
) -> tuple[list[Found], list[tuple[int, int]]]:
    """The dates of each list of ``line``, and the places of those lists that
    are read; of one that is not safe, only the days that may be meant."""
    tokens = _tokens(line, numbers)
    phrases: list[list[_Token]] = []
    for token in tokens:
        if phrases and _follows(line, phrases[-1][-1], token):
            phrases[-1].append(token)
        else:
            phrases.append([token])
    found: list[Found] = []
    read: list[tuple[int, int]] = []
    for phrase in phrases:
        if sum(t.kind == "day" for t in phrase) < 2:
            continue
        if not any(t.kind == "month" for t in phrase):
            continue
        items = _items(line, phrase)
        if len(items) < 2 or all(i.own_month and i.own_year for i in items):
            continue
        if not _safe(line, items, ends):
            found.extend(
                Found(item.day.start, item.day.end, passed=True)
                for item in items
                if not (item.own_month and item.own_year)
            )
            continue
        for item in items:
            month, year, day = item.month, item.year, item.day
            assert month is not None  # noqa: S101
            assert year is not None  # noqa: S101
            start = month.start if item.own_month and month.start < day.start else None
            end = day.end
            if item.own_month and month.start > day.start:
                end = year.end if item.own_year else month.end
            elif item.own_year:
                end = year.end
            found.append(
                Found(
                    day.start if start is None else start,
                    end,
                    pairs=(("", month.number, day.number),),
                    year=year.number,
                )
            )
        read.append((phrase[0].start, phrase[-1].end))
    return found, read


# What is a whole date whatever stands beside it: three numbers with a year of
# four digits, or a day and a year around the word for a month.
_WHOLE = re.compile(
    r"(?<![0-9])(?:(?P<first>[0-9]{4})[./-](?P<m>[0-9]{1,2})[./-](?P<d>[0-9]{1,2})"
    r"|(?P<a>[0-9]{1,2})[./-](?P<b>[0-9]{1,2})[./-](?P<last>[0-9]{4}))(?![0-9])"
)
_DAY_NEAR = re.compile(rf"(?<![0-9])[0-9]{{1,2}}{_ENDINGS}?[\s./,'-]{{0,3}}\Z")
_YEAR_NEAR = re.compile(r"[.,]?[\s./,'-]{0,3}(?P<year>[0-9]{4})(?![0-9])")
_DAY_AND_YEAR = re.compile(
    rf"[.,]?\s{{0,3}}[0-9]{{1,2}}(?![0-9]){_ENDINGS}?[\s,'/-]{{1,4}}"
    r"(?P<year>[0-9]{4})(?![0-9])"
)


def _whole_dates(line: str) -> Iterator[tuple[int, int, int]]:
    """Each whole date of ``line``: where it starts and ends, and where its year
    stands."""
    for found in _WHOLE.finditer(line):
        year = found["first"] or found["last"]
        first, other = found["a"] or found["m"], found["b"] or found["d"]
        if FIRST_YEAR <= int(year) <= LAST_YEAR and _day_and_month(first, other):
            yield *found.span(), found.start("first" if found["first"] else "last")
    for month in _month_words(line):
        if not month.number:
            continue
        since = max(0, month.start - 16)
        before = _DAY_NEAR.search(line, since, month.start)
        after = _YEAR_NEAR.match(line, month.end) if before else None
        start = before.start() if before else month.start
        after = after or _DAY_AND_YEAR.match(line, month.end)
        if after is not None and FIRST_YEAR <= int(after["year"]) <= LAST_YEAR:
            yield start, after.end(), after.start("year")


def find_dates(
    line: str,
    *,
    heading: bool,
    siblings: AbstractSet[str],
    above: Sequence[str] = (),
) -> list[Found]:
    """What is written as a date in ``line``, in order. ``heading`` says whether
    the line is a title's, a heading's or a list item's, ``siblings`` are the
    section numbers of the document (``siblings_of``) and ``above`` the texts
    that head the line."""
    numbers = _numeric(line, heading=heading, siblings=siblings, above=above)
    ends = {one.end for one in numbers.found}
    listed, read = _listed(line, numbers, ends)
    starts = [start for start, _ in read]
    months: list[Found] = []
    for month in _month_words(line):
        for one in _written(line, month, ends):
            ends.add(one.end)
            # Its digits are already a date written as numbers, or of a list.
            at = bisect_right(starts, one.start)
            in_list = at and one.start < read[at - 1][1]
            if not (numbers.covers(one.start, one.end) or in_list):
                months.append(one)
    months.extend(one for one in listed if not one.passed)
    every = _Taken()
    unsure = (one for one in listed if one.passed)
    for one in (*numbers.found, *_yearless(line, above), *months, *unsure):
        every.add(one)
    for start, end, year in _whole_dates(line):
        every.note(Found(start, end, passed=True), year)
    return every.found


# A line that ends in a day's number, and one that starts with a number.
_ENDS_IN_DAY = re.compile(rf"(?<![0-9.,/\-])[0-9]{{1,2}}{_ENDINGS}?[.,]?\Z")
_STARTS_WITH_NUMBER = re.compile(r"[0-9]{1,4}(?![0-9./\-:])")


def runs_on(first: str, then: str) -> bool:
    """Whether a date in words may go on from the line ``first`` to ``then``, as
    ``14th`` and ``July, 2026``: the break between them is then a space."""
    words_of = _WORD.findall(first[-16:])
    ends_in_month = (
        bool(words_of)
        and words_of[-1].lower() in _MONTHS
        and first.rstrip(".,").endswith(words_of[-1])
    )
    if ends_in_month and _STARTS_WITH_NUMBER.match(then):
        return True
    if _ENDS_IN_DAY.search(first[-8:]) is None:
        return False
    next_word = _WORD.match(then)
    return next_word is not None and next_word[0].lower() in _MONTHS


# What a piece of a date that is broken off ends or starts with.
_PIECE = "0123456789./-"
_BARE = re.compile(r"\s{0,3}(?P<number>[0-9]{1,4})\s{0,3}")


def _may_break(piece: str, *, end: bool) -> bool:
    """Whether a date may go on past the ``end`` of ``piece``, or have begun
    before its start."""
    if not piece:
        return False
    if piece[-1 if end else 0] in _PIECE:
        return True
    found = _WORD.findall(piece[-16:] if end else piece[:16])
    return bool(found) and found[-1 if end else 0].lower() in _MONTHS


def broken(pieces: Sequence[str]) -> bool:
    """Whether a date stands across two or three ``pieces``, as lines or cells
    that are read one after another: it is no detail, as nothing says that they
    belong together."""
    if not (_may_break(pieces[0], end=True) and _may_break(pieces[1], end=False)):
        return False
    bare = [_BARE.fullmatch(piece) for piece in pieces]
    if len(pieces) == 3 and all(bare):
        # A form's boxes for day, month and year, each filled: ``1``, ``10`` and
        # ``2000`` are more often a table's numbers.
        day, month, year = (found["number"] for found in bare if found)
        return (
            len(day) == len(month) == 2
            and len(year) == 4
            and 1 <= int(day) <= 31
            and 1 <= int(month) <= 12
            and FIRST_YEAR <= int(year) <= LAST_YEAR
        )
    cut = [pieces[0][-24:], *(piece[:24] for piece in pieces[1:])]
    breaks: list[int] = []
    length = -1
    for piece in cut[:-1]:
        length += len(piece) + 1
        breaks.append(length)
    return any(
        (one.year is not None or one.short is not None)
        and any(one.start < at < one.end for at in breaks)
        for one in find_dates(" ".join(cut), heading=False, siblings=frozenset())
    )
