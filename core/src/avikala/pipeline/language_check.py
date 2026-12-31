"""Did a part come back in the script of the language that was named (#265)?

A recogniser that cannot read a language can answer in another script, with no
sign that anything is wrong, and somebody who cannot read the language would not
notice. So where a person names the language of a document, the letters of each
part are counted by script. No model is asked, and no part is changed.

A part is **doubtful** where it has at least ``LEAST_LETTERS`` letters and more
than half of them are in scripts that are neither the language's nor Latin, in
which names and English are written in any document. A document of a language
not written in Latin letters is doubtful as a whole where at least
``_LATIN_SHARE`` of its ``_LEAST_OF_A_DOCUMENT`` or more letters are Latin.
Formulas, pictures and failed elements are left out, as are markup and Greek
letters that stand alone, which are symbols; and only letters count: not digits,
marks or punctuation (``scripts``).

It can only tell scripts apart. A wrong answer in the right script, a language
read as another that is written the same way, one part read as Latin letters,
fewer letters than the least and a part with no more than half of them in another
script go by it.
"""

import html
import re
from collections import Counter
from collections.abc import Sequence

from avikala.pipeline.figure_lines import LANGUAGE_CHECK, LATIN_ONLY, OTHER_SCRIPT
from avikala.pipeline.languages import Language
from avikala.pipeline.markdown import FURNITURE_PICTURE_LABELS
from avikala.pipeline.normalisation import SPACED_SPAN, TIGHT_SPAN
from avikala.pipeline.scripts import LATIN, letters_by_script
from avikala.result import (
    Check,
    CheckState,
    Element,
    ElementStatus,
    ElementType,
    Finding,
    FindingKind,
    TextFormat,
)

LEAST_LETTERS = 20
"""A part with fewer letters is not judged: a word or two in another script, such
as a motto or a heading in two languages, is common in a sound document."""

MAX_FINDINGS = 1_000
"""Of the check. Past it the check is ``incomplete``, with the reason, and the
first of them are listed."""

_LEAST_OF_A_DOCUMENT = 100
_LATIN_SHARE = 0.95

# Math within text: what a formula's commands and symbols are written in says
# nothing of the language. An opening with no closing is left.
_MATH = re.compile(
    rf"""
    \$\$ (?:\\.|[^\\])+? \$\$
    | \\\[ (?:(?!\\\[).)+? \\\]
    | \\\( (?:(?!\\\().)+? \\\)
    | {TIGHT_SPAN}
    | {SPACED_SPAN}
    """,
    re.DOTALL | re.VERBOSE,
)
# What a page read whole, or a table, holds beside its words: tags with their
# attributes, comments, and the address of a link or a picture. A ``<`` before a
# space or a digit opens no tag. As above, none takes time that grows with the
# square of the text's length.
_MARKUP = re.compile(
    r"""
    <!-- (?:(?!<!--|-->).)* -->
    | </? [A-Za-z][A-Za-z0-9-]* (?: \s (?: "[^"]*" | '[^']*' | [^<>"'] )* )? /?>
    | (?<=\]) \( [^()\s]* \)
    """,
    re.DOTALL | re.VERBOSE,
)
# A Greek letter with no letter beside it, as of a coefficient or an angle: a
# symbol in a text of any language, not a word of Greek.
_LONE_GREEK = re.compile(r"(?<![^\W\d_])[\u0370-\u03ff\u1f00-\u1fff](?![^\W\d_])")


def without_markup(text: str) -> str:
    """``text`` without tags, comments and the addresses of links, and with its
    character references read as what they show."""
    return html.unescape(_MARKUP.sub(" ", text))


def letters_of_words(text: str) -> Counter[str]:
    """The letters of ``text``, which has no markup, by script, without those of
    math and Greek letters that stand alone."""
    return letters_by_script(_LONE_GREEK.sub(" ", _MATH.sub(" ", text)))


def _letters(element: Element) -> Counter[str]:
    """The letters of what was read of ``element``, by script; none of an element
    that is not looked at."""
    if (
        element.status is ElementStatus.FAILED
        or element.type in (ElementType.FORMULA, ElementType.FIGURE)
        or element.text_format is TextFormat.LATEX
        or element.layout_label in FURNITURE_PICTURE_LABELS
    ):
        return Counter()
    # Markup is taken out whatever the format says, as the Markdown of a page
    # read whole holds HTML too.
    return letters_of_words(without_markup(element.text or ""))


def _of_part(
    element: Element, letters: Counter[str], language: Language
) -> Finding | None:
    total = letters.total()
    if total < LEAST_LETTERS:
        return None
    other = Counter(
        {
            script: number
            for script, number in letters.items()
            if script != LATIN and script not in language.scripts
        }
    )
    if 2 * other.total() <= total:
        return None
    [(script, _)] = other.most_common(1)
    return Finding(
        check=LANGUAGE_CHECK,
        rule=OTHER_SCRIPT,
        kind=FindingKind.DOUBTFUL,
        page=element.page,
        element=element.id,
        reason=f"This part is in {script}, though the document was said to be in "
        f"{language.name}: it may have been misread, compare it with the page.",
    )


def _of_document(letters: Counter[str], language: Language) -> Finding | None:
    total = letters.total()
    if (
        LATIN in language.scripts
        or total < _LEAST_OF_A_DOCUMENT
        or letters[LATIN] < _LATIN_SHARE * total
    ):
        return None
    # No page: it is of the whole document.
    return Finding(
        check=LANGUAGE_CHECK,
        rule=LATIN_ONLY,
        kind=FindingKind.DOUBTFUL,
        reason="Nearly all of this document is in Latin letters, though it was said "
        f"to be in {language.name}: it may have been misread, compare it with the "
        "document.",
    )


def check_language(
    elements: Sequence[Element], language: Language
) -> tuple[tuple[Finding, ...], Check]:
    """What the check says of ``elements``, the elements of a document said to be
    in ``language``, and that it ran. The finding about the whole document comes
    first, then those of parts in reading order."""
    found: list[Finding] = []
    everything: Counter[str] = Counter()
    for element in sorted(elements, key=lambda element: element.reading_order):
        letters = _letters(element)
        everything.update(letters)
        if finding := _of_part(element, letters, language):
            found.append(finding)
    if finding := _of_document(everything, language):
        found.insert(0, finding)
    if len(found) <= MAX_FINDINGS:
        return tuple(found), Check(id=LANGUAGE_CHECK, state=CheckState.DONE)
    why = f"It found more than {MAX_FINDINGS} and lists the first {MAX_FINDINGS}."
    check = Check(id=LANGUAGE_CHECK, state=CheckState.INCOMPLETE, why=why)
    return tuple(found[:MAX_FINDINGS]), check
