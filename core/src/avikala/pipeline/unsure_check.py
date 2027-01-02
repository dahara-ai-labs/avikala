"""Was the recogniser unsure of what it wrote (#311)?

An engine can say how probable each token of an answer was held to be. Where the
recogniser profile asks for that (``token_probabilities``), each part of which
text was read is judged by the few numbers made of it (``certainty``,
``is_unsure``). No model is asked, and no part is changed. It is not the
element's ``confidence``, which stays unfilled.

It marks a part that the reader itself was unsure of. It misses badly read print
more often than not, single wrong letters, a wrong figure in a table, and most bad
English handwriting. A part without a mark is not proven right.

Figures, pictures and formulas are not judged. A part cut off at the token
limit is a failed element, and none of this check's. A part that the check of the
named language has marked is not marked again, nor counted here.

A single unsure part among sound ones is marked by itself. Where most of a page's
text, by characters, was read unsurely, the page has one finding and none for its
parts; where that holds of the document and of most of its pages, the document has
one and nothing else. A page with more than ``MOST_MARKS_ON_A_PAGE`` unsure parts
and not mostly so has its first ones marked, and one finding that says how many
there are.

The default recogniser's profile alone asks (``token_probabilities``).
"""

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from itertools import groupby

from avikala.certainty import Certainty
from avikala.pipeline.figure_lines import (
    MOSTLY_UNSURE,
    SEVERAL_UNSURE,
    UNSURE_CHECK,
    UNSURE_PART,
)
from avikala.pipeline.language_check import without_markup
from avikala.pipeline.markdown import FURNITURE_PICTURE_LABELS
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
"""With more unsure parts than this on a page, the first this many are marked and
the page has a finding that counts them all."""

_LEAST_GATHERED = 3
"""Fewer unsure parts than this are never said to be most of a page."""

MOST_DOUBT = 0.2618705751925068
"""A part is unsure where 1 less the mean probability of its tokens is this or
more. Confirmed for the default recogniser with llama.cpp, and for no other
recogniser, engine or weights."""


def is_unsure(certainty: Certainty) -> bool:
    """Whether a part may have been read wrongly: the rule. The recogniser was
    too unsure of it (``MOST_DOUBT``)."""
    return 1 - certainty.mean_probability >= MOST_DOUBT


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

    unsure: bool


def _mostly(parts: Sequence[_Judged]) -> bool:
    """Whether most of the text of ``parts``, by characters, is unsure."""
    unsure = [part for part in parts if part.unsure]
    return len(unsure) >= _LEAST_GATHERED and 2 * sum(
        part.characters for part in unsure
    ) > sum(part.characters for part in parts)


def _several(page: int, count: int) -> Finding:
    """The finding of a page with more unsure parts than are marked."""
    reason = (
        f"The reader was not sure of {count} parts of this page, and only the "
        f"first {MOST_MARKS_ON_A_PAGE} are marked. Compare the whole page with "
        "what was read."
    )
    return _finding(SEVERAL_UNSURE, reason, page)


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
        unsure = [part.element.id for part in parts if part.unsure]
        if len(unsure) > MOST_MARKS_ON_A_PAGE:
            found.append(_several(page, len(unsure)))
        reason = "The reader was not sure of this part. Compare it with the page."
        found += (
            _finding(UNSURE_PART, reason, page, element)
            for element in unsure[:MOST_MARKS_ON_A_PAGE]
        )
    return found


def check_unsure(
    elements: Sequence[Element],
    certainties: Mapping[str, Certainty | None],
    marked: Set[str] = frozenset(),
    *,
    refused: bool = False,
) -> tuple[tuple[Finding, ...], Check]:
    """What the check says of ``elements``, and its state.

    ``certainties`` has, by element ID, an entry for each part of which text was
    read: its numbers, or ``None`` where the engine gave none. ``marked`` are the
    parts the check of the named language has already marked, and ``refused``
    whether the engine refused to give the numbers. The findings are in reading
    order, and the same for the same reading.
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
        characters = len("".join(without_markup(element.text or "").split()))
        unsure = element.id not in marked and is_unsure(certainty)
        judged.append(_Judged(element, characters, unsure))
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
