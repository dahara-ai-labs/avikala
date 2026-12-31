"""The check of a reading the recogniser was unsure of (#311): the rule that says
what is unsure, and how the parts are then marked: a single one among sound ones,
and one finding for a page or document that is mostly so."""

import pytest

from avikala.certainty import Certainty
from avikala.pipeline.languages import language_of
from avikala.pipeline.profiles import load_profile, profile_names
from avikala.pipeline.unsure_check import (
    MAX_FINDINGS,
    MOST_DOUBT,
    MOST_MARKS_ON_A_PAGE,
    Doubt,
    check_unsure,
    doubt_of,
)
from avikala.result import (
    MAX_TEXT,
    CheckState,
    Element,
    ElementStatus,
    ElementType,
    Finding,
    FindingKind,
    TextFormat,
)


def certainty(probability: float) -> Certainty:
    return Certainty(
        tokens=10,
        mean_probability=probability,
        mean_logprob=-1.0,
        lowest_logprob=-2.0,
        weak_tokens=0,
    )


SOUND, UNSURE = certainty(0.99), certainty(0.2)
BENGALI = language_of("bengali").scripts
TOTAL = "\u09ae\u09cb\u099f"  # A word in Bengali letters.
HINDI_TOTAL = "\u0915\u0941\u0932"  # One in Devanagari.


def test_a_part_is_unsure_from_the_cut_on() -> None:
    least_sure = certainty(1 - MOST_DOUBT)

    assert doubt_of(least_sure, "Total") is Doubt.LOW_CERTAINTY
    assert doubt_of(certainty(1 - MOST_DOUBT + 1e-9), "Total") is None


@pytest.mark.parametrize("text", ["?", "- - ?", "\u0964", "\u0964 ...", "!", ",", '"'])
def test_punctuation_alone_is_doubted_however_sure_the_tokens(text: str) -> None:
    assert doubt_of(certainty(1.0), text) is Doubt.NO_TEXT


# What print itself puts where nothing is written, and empty cells.
BLANKS = [
    "",
    "  ",
    "______.",
    "\u2610 \u2612",
    "[ ] ( )",
    "* * *",
    "-",
    "\u2014\u2014\u2014",
    "\u2022",
    ". . . . .",
    "|  |",
    "\u2500\u2500\u2500",
    "\u2713",
]


@pytest.mark.parametrize("text", BLANKS)
def test_a_blank_a_box_or_a_rule_the_reader_is_sure_of_is_not_doubted(
    text: str,
) -> None:
    assert doubt_of(certainty(1.0), text, BENGALI) is None
    assert doubt_of(UNSURE, text) is Doubt.LOW_CERTAINTY


@pytest.mark.parametrize("text", ["12,500", "\u09e7\u09e8", "a", TOTAL])
def test_a_letter_or_a_digit_is_text(text: str) -> None:
    assert doubt_of(certainty(1.0), text, BENGALI) is None


@pytest.mark.parametrize(
    ("text", "scripts", "expected"),
    [
        (HINDI_TOTAL, BENGALI, Doubt.OTHER_SCRIPT),
        (HINDI_TOTAL, (), None),  # No language named: no script is foreign.
        ("Total amount", BENGALI, None),
        (f"{TOTAL} {HINDI_TOTAL}", BENGALI, None),
        (f"{HINDI_TOTAL} Total", BENGALI, None),
        (f"{HINDI_TOTAL} 25", BENGALI, Doubt.OTHER_SCRIPT),
        ("\u03b1 = 2", BENGALI, None),  # A Greek letter alone is a symbol.
        ("$\\alpha + x$ 25", BENGALI, None),
        ("25", BENGALI, None),
    ],
)
def test_letters_of_neither_the_languages_script_nor_latin_are_doubted(
    text: str, scripts: tuple[str, ...], expected: Doubt | None
) -> None:
    assert doubt_of(certainty(1.0), text, scripts) is expected


def part(
    text: str,
    element_type: ElementType = ElementType.PARAGRAPH,
    text_format: TextFormat | None = None,
    layout_label: str = "text",
) -> Element:
    return Element(
        id="p1-1",
        type=element_type,
        status=ElementStatus.SUCCEEDED,
        page=1,
        bounding_box=(0.0, 0.0, 0.5, 0.5),
        reading_order=0,
        layout_label=layout_label,
        text=text,
        text_format=text_format,
    )


@pytest.mark.parametrize(
    "element",
    [
        part("lettering", ElementType.FIGURE, layout_label="image"),
        part("x^2", ElementType.FORMULA, TextFormat.LATEX, "formula"),
        part("SEAL", ElementType.PAGE_FOOTER, layout_label="footer_image"),
    ],
)
def test_what_is_not_judged_is_not_marked(element: Element) -> None:
    findings, check = check_unsure([element], {"p1-1": UNSURE})

    assert (findings, check.state) == ((), CheckState.DONE)


@pytest.mark.parametrize(("cell", "marked"), [("?", True), ("-", False), ("", False)])
def test_a_table_is_judged_by_the_text_of_its_cells(cell: str, marked: bool) -> None:
    table = part(
        f"<table><tr><td>{cell}</td><td>{cell}</td></tr></table>",
        ElementType.TABLE,
        TextFormat.HTML,
        "table",
    )

    findings, _ = check_unsure([table], {"p1-1": SOUND})

    assert [found.element for found in findings] == (["p1-1"] if marked else [])


def test_a_part_already_marked_is_not_marked_again() -> None:
    findings, check = check_unsure(*document("usu"), marked={"p1-1"})

    assert [found.element for found in findings] == ["p1-3"]
    assert check.state is CheckState.DONE


def test_a_part_already_marked_counts_to_no_page_and_no_document() -> None:
    elements, found = document("uuu", "uuu")

    findings, _ = check_unsure(elements, found, marked={"p1-1", "p1-2", "p1-3"})

    assert places(findings) == [("mostly_unsure", 2, None)]


def test_parts_doubted_for_their_script_alone_make_no_page_mostly_unsure() -> None:
    elements, found = document("s" * 30)
    for place in range(12):
        elements[place] = elements[place].model_copy(update={"text": HINDI_TOTAL})

    findings, _ = check_unsure(elements, found, scripts=BENGALI)

    assert [one.rule for one in findings] == ["unsure_part"] * 12


def test_a_page_is_mostly_unsure_by_its_characters_and_not_by_its_parts() -> None:
    elements, found = document("uuus")
    elements[3] = elements[3].model_copy(update={"text": "word " * 20})

    findings, _ = check_unsure(elements, found)

    assert [one.element for one in findings] == ["p1-1", "p1-2", "p1-3"]


def document(
    *pages: str,
) -> tuple[list[Element], dict[str, Certainty | None]]:
    """A page for each of ``pages``, with a part for each of its letters: ``s``
    read soundly, ``u`` unsurely and ``-`` with no probabilities."""
    elements: list[Element] = []
    found: dict[str, Certainty | None] = {}
    values = {"s": SOUND, "u": UNSURE, "-": None}
    for number, parts in enumerate(pages, start=1):
        for position, part in enumerate(parts, start=1):
            element = Element(
                id=f"p{number}-{position}",
                type=ElementType.PARAGRAPH,
                status=ElementStatus.SUCCEEDED,
                page=number,
                bounding_box=(0.0, 0.0, 0.5, 0.5),
                reading_order=len(elements),
                layout_label="text",
                text="words",
            )
            elements.append(element)
            found[element.id] = values[part]
    return elements, found


def places(findings: tuple[Finding, ...]) -> list[tuple[str, int | None, str | None]]:
    return [(found.rule, found.page, found.element) for found in findings]


def test_an_unsure_part_among_sound_ones_is_marked_by_itself() -> None:
    findings, check = check_unsure(*document("sus"))

    [found] = findings
    assert (found.check, found.rule, found.kind) == (
        "unsure_reading",
        "unsure_part",
        FindingKind.DOUBTFUL,
    )
    assert (found.page, found.element) == (1, "p1-2")
    assert found.reason == (
        "The reader was not sure of this part. Compare it with the page."
    )
    assert (check.id, check.state, check.why) == (
        "unsure_reading",
        CheckState.DONE,
        None,
    )


@pytest.mark.parametrize(
    ("pages", "expected"),
    [
        # Two are not yet "much of a page", whatever their share of it.
        (["uu"], [("unsure_part", 1, "p1-1"), ("unsure_part", 1, "p1-2")]),
        (["uus"], [("unsure_part", 1, "p1-1"), ("unsure_part", 1, "p1-2")]),
        (["uuu"], [("mostly_unsure", 1, None)]),
        (["uuusss"], [("unsure_part", 1, f"p1-{n}") for n in (1, 2, 3)]),
        (["uuuuss"], [("mostly_unsure", 1, None)]),
        # One page of two: the page is named, and the part on the other.
        (["uuuuu", "usss"], [("mostly_unsure", 1, None), ("unsure_part", 2, "p2-1")]),
        (["uuu", "uus"], [("mostly_unsure", None, None)]),
        (["u", "u", "u"], [("mostly_unsure", None, None)]),
        (["u", "u"], [("unsure_part", 1, "p1-1"), ("unsure_part", 2, "p2-1")]),
        # Most parts, but of one page of three: that page is where to look.
        (["uuuuuuuu", "s", "s"], [("mostly_unsure", 1, None)]),
    ],
)
def test_what_is_mostly_unsure_has_one_finding(
    pages: list[str], expected: list[tuple[str, int | None, str | None]]
) -> None:
    findings, _ = check_unsure(*document(*pages))

    assert places(findings) == expected


def test_the_wording_of_a_page_and_of_the_document() -> None:
    [of_page], _ = check_unsure(*document("uuu"))
    [of_all], _ = check_unsure(*document("uuu", "uuu"))

    assert of_page.reason == (
        "The reader was not sure of much of this page. Compare what was read with "
        "the page."
    )
    assert of_all.reason == (
        "The reader was not sure of much of this document. Compare what was read "
        "with the document."
    )


def test_more_marks_than_a_page_holds_are_one_finding_that_names_them() -> None:
    sound = "s" * 489

    most, _ = check_unsure(*document("u" * MOST_MARKS_ON_A_PAGE + sound))
    [more], _ = check_unsure(*document("u" * 11 + sound))

    assert len(most) == MOST_MARKS_ON_A_PAGE
    assert (more.rule, more.page, more.element) == ("several_unsure", 1, None)
    named = ", ".join(f"p1-{number}" for number in range(1, 12))
    assert more.reason == (
        f"The reader was not sure of 11 parts of this page: {named}. Compare them "
        "with the page."
    )


def test_more_names_than_a_reason_holds_are_counted() -> None:
    [found], check = check_unsure(*document("u" * 400 + "s" * 600))

    assert len(found.reason) <= MAX_TEXT
    assert found.reason.startswith(
        "The reader was not sure of 400 parts of this page: p1-1, p1-2, "
    )
    named = found.reason.split(": ")[1].split(" and ")[0].split(", ")
    assert found.reason.endswith(
        f" and {400 - len(named)} more. Compare them with the page."
    )
    assert check.state is CheckState.DONE


def test_the_same_reading_gives_the_same_findings_in_reading_order() -> None:
    elements, found = document("ssus", "usss")

    findings, _ = check_unsure(elements, found)

    assert check_unsure(list(reversed(elements)), found)[0] == findings
    assert [one.element for one in findings] == ["p1-3", "p2-1"]


def test_with_nothing_read_the_check_is_done() -> None:
    findings, check = check_unsure([], {})

    assert (findings, check.state) == ((), CheckState.DONE)


def test_with_no_probabilities_the_check_could_not_run() -> None:
    findings, check = check_unsure(*document("--"))

    assert findings == ()
    assert (check.state, check.why) == (
        CheckState.COULD_NOT_RUN,
        "The engine gave no token probabilities, so no part was judged.",
    )


def test_with_probabilities_for_some_parts_alone_the_check_is_incomplete() -> None:
    findings, check = check_unsure(*document("u-s"))

    assert places(findings) == [("unsure_part", 1, "p1-1")]
    assert (check.state, check.why) == (
        CheckState.INCOMPLETE,
        "The engine gave no token probabilities for 1 of 3 parts, so those were "
        "not judged.",
    )


def test_a_refusal_is_said_in_the_check() -> None:
    _, check = check_unsure(*document("--"), refused=True)
    _, some = check_unsure(*document("s-"), refused=True)

    assert check.why == (
        "The engine refused to give token probabilities, so no part was judged."
    )
    assert some.why == (
        "The engine refused to give token probabilities for 1 of 2 parts, so those "
        "were not judged."
    )


def test_findings_past_the_bound_are_left_out_and_said() -> None:
    pages = ["uss"] * (MAX_FINDINGS + 1)

    findings, check = check_unsure(*document(*pages))

    assert len(findings) == MAX_FINDINGS
    assert check.state is CheckState.INCOMPLETE
    assert check.why is not None
    assert str(MAX_FINDINGS) in check.why


def test_no_shipped_profile_asks_until_the_rule_is_confirmed() -> None:
    assert not any(load_profile(name).token_probabilities for name in profile_names())
