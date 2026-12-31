"""Was the recogniser unsure of what it wrote (#311)?

An engine can say how probable each token of an answer was held to be. Where the
recogniser profile asks for that (``token_probabilities``), each part of which
text was read is judged by the few numbers made of it (``certainty``) and by the
text (``is_unsure``). No model is asked, and no part is changed. It is not the
element's ``confidence``, which stays unfilled.

Figures, pictures and formulas are not judged. A part cut off at the token
limit is a failed element, and none of this check's. A part that the check of the
named language has marked is not marked again, nor counted here.

A single unsure part among sound ones is marked by itself. Where most of a page's
text, by characters, was read unsurely, the page has one finding and none for its
parts; where that holds of the document and of most of its pages, the document has
one and nothing else. A page with more than ``MOST_MARKS_ON_A_PAGE`` unsure parts
and not mostly so has one finding that says how many and names them. A part that
is marked for its script alone is none the reader was unsure of: it counts to
none of these.

The rule is not confirmed, and no shipped profile asks.
"""

import unicodedata
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from enum import Enum, auto
from itertools import groupby

from avikala.certainty import Certainty
from avikala.pipeline.figure_lines import (
    MOSTLY_UNSURE,
    SEVERAL_UNSURE,
    UNSURE_CHECK,
    UNSURE_PART,
)
from avikala.pipeline.language_check import letters_of_words, without_markup
from avikala.pipeline.markdown import FURNITURE_PICTURE_LABELS
from avikala.pipeline.scripts import LATIN
from avikala.result import (
    MAX_TEXT,
    Check,
    CheckState,
    Element,
    ElementType,
    Finding,
    FindingKind,
    TextFormat,
)

MAX_FINDINGS = 1_000
"""Of the check. Past it the check is ``incomplete``, with the reason, and the
first of them are listed."""

MOST_MARKS_ON_A_PAGE = 10
"""With more unsure parts than this, a page has one finding."""

_LEAST_GATHERED = 3
"""Fewer unsure parts than this are never said to be most of a page."""

MOST_DOUBT = 0.2618705751925068
"""A part is unsure where 1 less the mean probability of its tokens is this or
more. Provisional: to be confirmed for a recogniser and its engine before its
profile asks."""

# What print itself puts where nothing is written: blanks and rules to write on,
# leaders, bullets and ornaments, boxes and ticks, and the brackets of a box.
_PRINTED_SIGNS = frozenset(
    "_-=~|.*()[]{}"
    "\u00b7\u2010\u2011\u2012\u2013\u2014\u2015\u2022\u2026\u203b\u2043\u204e\u2219\u22ef"
    "\u25a0\u25a1\u25aa\u25ab\u25c6\u25c7\u25cb\u25cf\u25e6\u2605\u2606"
    "\u2610\u2611\u2612\u2713\u2714\u2717\u2718"
    + "".join(map(chr, range(0x2500, 0x2580)))  # Lines of a box drawn in type.
)


class Doubt(Enum):
    """Why a part may have been read wrongly."""

    NO_TEXT = auto()
    LOW_CERTAINTY = auto()
    OTHER_SCRIPT = auto()


def _is_of_words(character: str) -> bool:
    """Whether ``character`` is a letter, a mark of one, or a digit."""
    return unicodedata.category(character)[0] in "LMN"


def doubt_of(
    certainty: Certainty, text: str, scripts: Sequence[str] = ()
) -> Doubt | None:
    """Why a part may have been read wrongly, or ``None``: the rule.

    ``text`` is what was read of it, without markup, and ``scripts`` those the
    named language is written in; none, where no language was named. The first of
    these that holds is given:

    - the text has no letter and no digit, and more than signs that print itself
      puts where nothing is written, so that writing was likely there;
    - the recogniser was too unsure of it (``MOST_DOUBT``);
    - it has letters and none in those scripts or in Latin, in which names and
      English are written anywhere.
    """
    if not any(map(_is_of_words, text)) and set("".join(text.split())) - _PRINTED_SIGNS:
        return Doubt.NO_TEXT
    if 1 - certainty.mean_probability >= MOST_DOUBT:
        return Doubt.LOW_CERTAINTY
    letters = letters_of_words(text) if scripts else None
    if letters and letters.keys().isdisjoint((LATIN, *scripts)):
        return Doubt.OTHER_SCRIPT
    return None


def _is_judged(element: Element) -> bool:
    """Whether the rule is asked of ``element``, of which text was read."""
    return not (
        element.type in (ElementType.FIGURE, ElementType.FORMULA)
        or element.text_format is TextFormat.LATEX
        or element.layout_label in FURNITURE_PICTURE_LABELS
    )


def _finding(
    rule: str, reason: str, page: int | None = None, element: str | None = None
) -> Finding:
    return Finding(
        check=UNSURE_CHECK,
        rule=rule,
        kind=FindingKind.DOUBTFUL,
        page=page,
        element=element,
        reason=reason,
    )


@dataclass(frozen=True)
class _Judged:
    """A part that was judged."""

    element: Element

    characters: int
    """Those of its text, without space."""

    doubt: Doubt | None

    @property
    def unsure(self) -> bool:
        """Whether the reader was unsure of it, or read nothing of its writing.
        Its script says neither."""
        return self.doubt in (Doubt.NO_TEXT, Doubt.LOW_CERTAINTY)


def _mostly(parts: Sequence[_Judged]) -> bool:
    """Whether most of the text of ``parts``, by characters, is unsure."""
    unsure = [part for part in parts if part.unsure]
    return len(unsure) >= _LEAST_GATHERED and 2 * sum(
        part.characters for part in unsure
    ) > sum(part.characters for part in parts)


def _several(page: int, ids: Sequence[str]) -> Finding:
    """The one finding of a page with many unsure parts, which names as many of
    them as a reason holds."""
    said = f"The reader was not sure of {len(ids)} parts of this page: "
    end = ". Compare them with the page."
    named = ", ".join(ids)
    kept = len(ids)
    while len(said + named + end) > MAX_TEXT:
        kept -= 1
        named = f"{', '.join(ids[:kept])} and {len(ids) - kept} more"
    return _finding(SEVERAL_UNSURE, said + named + end, page)


def _findings(judged: Sequence[_Judged]) -> list[Finding]:
    """Of the parts in ``judged``, in reading order."""
    pages = [
        (page, list(parts))
        for page, parts in groupby(judged, key=lambda part: part.element.page)
    ]
    mostly_pages = sum(
        2 * sum(part.characters for part in parts if part.unsure)
        > sum(part.characters for part in parts)
        for _, parts in pages
    )
    if len(pages) > 1 and 2 * mostly_pages > len(pages) and _mostly(judged):
        return [
            _finding(
                MOSTLY_UNSURE,
                "The reader was not sure of much of this document. Compare what "
                "was read with the document.",
            )
        ]
    found: list[Finding] = []
    for page, parts in pages:
        if _mostly(parts):
            reason = (
                "The reader was not sure of much of this page. Compare what was "
                "read with the page."
            )
            found.append(_finding(MOSTLY_UNSURE, reason, page))
            continue
        ids = [part.element.id for part in parts if part.unsure]
        marked = [part for part in parts if part.doubt]
        if len(ids) > MOST_MARKS_ON_A_PAGE:
            found.append(_several(page, ids))
            marked = [part for part in marked if not part.unsure]
        reason = "The reader was not sure of this part. Compare it with the page."
        found += (
            _finding(UNSURE_PART, reason, page, part.element.id) for part in marked
        )
    return found


def check_unsure(
    elements: Sequence[Element],
    certainties: Mapping[str, Certainty | None],
    scripts: Sequence[str] = (),
    marked: Set[str] = frozenset(),
    *,
    refused: bool = False,
) -> tuple[tuple[Finding, ...], Check]:
    """What the check says of ``elements``, and its state.

    ``certainties`` has, by element ID, an entry for each part of which text was
    read: its numbers, or ``None`` where the engine gave none. ``scripts`` are
    those of the named language, ``marked`` the parts its check has already
    marked, and ``refused`` whether the engine refused to give the numbers. The
    findings are in reading order, and the same for the same reading.
    """
    read = [
        element
        for element in sorted(elements, key=lambda element: element.reading_order)
        if element.id in certainties and _is_judged(element)
    ]
    judged: list[_Judged] = []
    for element in read:
        certainty = certainties[element.id]
        if certainty is None:
            continue
        text = without_markup(element.text or "")
        doubt = None if element.id in marked else doubt_of(certainty, text, scripts)
        judged.append(_Judged(element, len("".join(text.split())), doubt))
    found = _findings(judged)
    missing = len(read) - len(judged)
    why: list[str] = []
    state = CheckState.DONE
    did = "refused to give" if refused else "gave no"
    if read and not judged:
        state = CheckState.COULD_NOT_RUN
        why.append(f"The engine {did} token probabilities, so no part was judged.")
    elif missing:
        why.append(
            f"The engine {did} token probabilities for {missing} of {len(read)} "
            "parts, so those were not judged."
        )
    if len(found) > MAX_FINDINGS:
        why.append(f"It found more than {MAX_FINDINGS} and lists the first of them.")
    if why and state is CheckState.DONE:
        state = CheckState.INCOMPLETE
    check = Check(id=UNSURE_CHECK, state=state, why=" ".join(why) or None)
    return tuple(found[:MAX_FINDINGS]), check
