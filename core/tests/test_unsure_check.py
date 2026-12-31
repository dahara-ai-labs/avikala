"""The check of a reading the recogniser was unsure of (#311): the rule that says
what is unsure, and how the parts are then marked: a single one among sound ones,
and one finding for a page or document that is mostly so."""

import pytest

from avikala.certainty import Certainty
from avikala.local.engine import DEFAULT_PROFILE
from avikala.pipeline.profiles import load_profile, profile_names
from avikala.pipeline.unsure_check import (
    MAX_FINDINGS,
    MOST_DOUBT,
    MOST_MARKS_ON_A_PAGE,
    check_unsure,
    is_unsure,
)
from avikala.result import (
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


def test_a_part_is_unsure_from_the_cut_on() -> None:
    assert is_unsure(certainty(1 - MOST_DOUBT))
    assert not is_unsure(certainty(1 - MOST_DOUBT + 1e-9))


# What forms and print hold with no letter or digit, and a word in another script
# than a named one: the text is not asked about.
@pytest.mark.parametrize(
    "text",
    [
        "__/__/____",
        "\u20b9 ______",
        "______/-",
        ":",
        "\u25fb",
        "\u25a2",
        "?",
        "\u0915\u0941\u0932",
    ],
)
def test_the_certainty_alone_speaks_whatever_the_text_is(text: str) -> None:
    sure, _ = check_unsure([part(text)], {"p1-1": SOUND})
    unsure, _ = check_unsure([part(text)], {"p1-1": UNSURE})

    assert (len(sure), len(unsure)) == (0, 1)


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


def test_a_part_already_marked_is_not_marked_again() -> None:
    findings, check = check_unsure(*document("usu"), marked={"p1-1"})

    assert [found.element for found in findings] == ["p1-3"]
    assert check.state is CheckState.DONE


def test_a_part_already_marked_counts_to_no_page_and_no_document() -> None:
    elements, found = document("uuu", "uuu")

    findings, _ = check_unsure(elements, found, marked={"p1-1", "p1-2", "p1-3"})

    assert places(findings) == [("mostly_unsure", 2, None)]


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


def test_past_the_bound_the_first_parts_are_marked_and_the_page_counts_all() -> None:
    sound = "s" * 489

    most, _ = check_unsure(*document("u" * MOST_MARKS_ON_A_PAGE + sound))
    findings, check = check_unsure(*document("s" + "u" * 40 + sound))

    assert len(most) == MOST_MARKS_ON_A_PAGE
    assert places(findings) == [
        ("several_unsure", 1, None),
        *(("unsure_part", 1, f"p1-{number}") for number in range(2, 12)),
    ]
    assert findings[0].reason == (
        "The reader was not sure of 40 parts of this page, and only the first 10 "
        "are marked. Compare the whole page with what was read."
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


def test_the_default_recognisers_profile_alone_asks() -> None:
    # The rule's cut was confirmed for that model, and for no other.
    asking = [n for n in profile_names() if load_profile(n).token_probabilities]

    assert asking == [DEFAULT_PROFILE]
