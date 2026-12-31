"""Was the recogniser unsure of what it wrote (#311)?

An engine can say how probable each token of an answer was held to be. Where the
recogniser profile asks for that (``token_probabilities``), each part of which
text was read is judged by the few numbers made of it (``certainty``) and by the
text (``is_unsure``). No model is asked, and no part is changed. It is not the
element's ``confidence``, which stays unfilled.

Figures, pictures, formulas and a part of nothing but one sign repeated, as an
ornament or a lone dash is, are not judged. A part cut off at the token limit is
a failed element, and none of this check's.

A single unsure part among sound ones is marked by itself, unless the check of
the named language has already marked it. Where a page is mostly unsure, or has
more than ``MOST_MARKS_ON_A_PAGE``, it has one finding and none for its parts;
where most parts of most pages are, the document has one and nothing else.

The rule is not confirmed, and no shipped profile asks.
"""

import unicodedata
from collections.abc import Mapping, Sequence, Set
from itertools import groupby

from avikala.certainty import Certainty
from avikala.pipeline.figure_lines import MOSTLY_UNSURE, UNSURE_CHECK, UNSURE_PART
from avikala.pipeline.language_check import letters_of_words, without_markup
from avikala.pipeline.markdown import FURNITURE_PICTURE_LABELS
from avikala.pipeline.scripts import LATIN
from avikala.result import (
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
"""Fewer unsure parts than this are each marked, whatever their share."""

MOST_DOUBT = 0.2618705751925068
"""A part is unsure where 1 less the mean probability of its tokens is this or
more. Chosen on handwritten lines read by the default recogniser on llama.cpp,
to be confirmed."""


def _is_of_words(character: str) -> bool:
    """Whether ``character`` is a letter, a mark of one, or a digit."""
    return unicodedata.category(character)[0] in "LMN"


def is_unsure(certainty: Certainty, text: str, scripts: Sequence[str] = ()) -> bool:
    """Whether a part may have been read wrongly: the rule.

    ``text`` is what was read of it, without markup, and ``scripts`` those the
    named language is written in; none, where no language was named. It may be,
    where the text has no letter and no digit; where the recogniser was too
    unsure of it (``MOST_DOUBT``); or where it has letters and none in those
    scripts or in Latin, in which names and English are written anywhere.
    """
    if not any(map(_is_of_words, text)):
        return True
    if 1 - certainty.mean_probability >= MOST_DOUBT:
        return True
    letters = letters_of_words(text) if scripts else None
    return bool(letters) and letters.keys().isdisjoint((LATIN, *scripts))


def _is_judged(element: Element, text: str) -> bool:
    """Whether the rule is asked of ``element``, of which ``text`` was read."""
    if (
        element.type in (ElementType.FIGURE, ElementType.FORMULA)
        or element.text_format is TextFormat.LATEX
        or element.layout_label in FURNITURE_PICTURE_LABELS
    ):
        return False
    signs = set("".join(text.split()))
    return len(signs) != 1 or _is_of_words(signs.pop())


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


def _mostly(unsure: int, judged: int) -> bool:
    return unsure >= _LEAST_GATHERED and 2 * unsure > judged


def _findings(
    judged: Sequence[tuple[Element, bool]], marked: Set[str]
) -> list[Finding]:
    """Of the parts in ``judged``, in reading order, each with whether it is
    unsure. ``marked`` are the parts that have a finding of their own already."""
    pages = [
        (page, list(parts))
        for page, parts in groupby(judged, key=lambda part: part[0].page)
    ]
    unsure_pages = sum(2 * sum(u for _, u in parts) > len(parts) for _, parts in pages)
    if (
        len(pages) > 1
        and 2 * unsure_pages > len(pages)
        and _mostly(sum(unsure for _, unsure in judged), len(judged))
    ):
        return [
            _finding(
                MOSTLY_UNSURE,
                "The reader was not sure of much of this document. Compare what "
                "was read with the document.",
            )
        ]
    found: list[Finding] = []
    for page, parts in pages:
        unsure = [element for element, is_so in parts if is_so]
        if _mostly(len(unsure), len(parts)) or len(unsure) > MOST_MARKS_ON_A_PAGE:
            reason = (
                "The reader was not sure of much of this page. Compare what was "
                "read with the page."
            )
            found.append(_finding(MOSTLY_UNSURE, reason, page))
            continue
        reason = "The reader was not sure of this part. Compare it with the page."
        found += (
            _finding(UNSURE_PART, reason, page, one.id)
            for one in unsure
            if one.id not in marked
        )
    return found


def check_unsure(
    elements: Sequence[Element],
    certainties: Mapping[str, Certainty | None],
    scripts: Sequence[str] = (),
    marked: Set[str] = frozenset(),
) -> tuple[tuple[Finding, ...], Check]:
    """What the check says of ``elements``, and its state.

    ``certainties`` has, by element ID, an entry for each part of which text was
    read: its numbers, or ``None`` where the engine gave none. ``scripts`` are
    those of the named language, and ``marked`` the parts its check has already
    marked. The findings are in reading order, and the same for the same reading.
    """
    read = [
        (element, text)
        for element in sorted(elements, key=lambda element: element.reading_order)
        if element.id in certainties
        and _is_judged(element, text := without_markup(element.text or ""))
    ]
    judged = [
        (element, is_unsure(certainty, text, scripts))
        for element, text in read
        if (certainty := certainties[element.id]) is not None
    ]
    found = _findings(judged, marked)
    missing = len(read) - len(judged)
    why: list[str] = []
    state = CheckState.DONE
    if read and not judged:
        state = CheckState.COULD_NOT_RUN
        why.append("The engine gave no token probabilities, so no part was judged.")
    elif missing:
        why.append(
            f"The engine gave no token probabilities for {missing} of {len(read)} "
            "parts, so those were not judged."
        )
    if len(found) > MAX_FINDINGS:
        why.append(f"It found more than {MAX_FINDINGS} and lists the first of them.")
    if why and state is CheckState.DONE:
        state = CheckState.INCOMPLETE
    check = Check(id=UNSURE_CHECK, state=state, why=" ".join(why) or None)
    return tuple(found[:MAX_FINDINGS]), check
