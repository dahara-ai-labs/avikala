"""The check of a named language (#265): a part whose letters are mostly in a
script that is neither the language's nor Latin is said to be doubtful."""

import itertools

import pytest

from avikala.pipeline.language_check import (
    LEAST_LETTERS,
    MAX_FINDINGS,
    check_language,
)
from avikala.pipeline.languages import Language, language_of
from avikala.pipeline.scripts import letters_by_script
from avikala.result import (
    CheckState,
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Finding,
    FindingKind,
    TextFormat,
)
from language_samples import ENGLISH, ENGLISH_AND_FIGURES, SENTENCES


def element(
    text: str,
    order: int = 0,
    *,
    page: int = 1,
    element_type: ElementType = ElementType.PARAGRAPH,
    text_format: TextFormat | None = None,
    layout_label: str = "text",
) -> Element:
    return Element(
        id=f"p{page}-{order + 1}",
        type=element_type,
        status=ElementStatus.SUCCEEDED,
        page=page,
        bounding_box=(0.0, 0.0, 0.5, 0.5),
        reading_order=order,
        layout_label=layout_label,
        text=text,
        text_format=text_format,
    )


def failed(order: int = 0) -> Element:
    return Element(
        id=f"p1-{order + 1}",
        type=ElementType.PARAGRAPH,
        status=ElementStatus.FAILED,
        page=1,
        bounding_box=(0.0, 0.0, 0.5, 0.5),
        reading_order=order,
        error=ElementError(message="not read"),
    )


def findings(language: str, *elements: Element) -> tuple[Finding, ...]:
    found, check = check_language(elements, language_of(language))
    assert (check.id, check.state) == ("language_script", CheckState.DONE)
    return found


def found_in(language: str, text: str) -> bool:
    return bool(findings(language, element(text)))


def test_a_part_in_another_script_is_doubtful_and_says_why() -> None:
    [finding] = findings("gujarati", element(SENTENCES["Hindi"]))

    assert finding == Finding(
        check="language_script",
        rule="other_script",
        kind=FindingKind.DOUBTFUL,
        page=1,
        element="p1-1",
        reason="This part came back in Devanagari, though the document was said "
        "to be in Gujarati: it was probably misread.",
    )


def test_the_script_named_is_the_one_with_most_letters() -> None:
    text = SENTENCES["Bengali"] + SENTENCES["Tamil"][:25]

    [finding] = findings("gujarati", element(text))

    assert "came back in Bengali" in finding.reason


def test_fewer_letters_than_the_least_are_not_judged() -> None:
    assert not found_in("gujarati", "क" * (LEAST_LETTERS - 1))
    assert found_in("gujarati", "क" * LEAST_LETTERS)


def test_at_most_half_in_another_script_is_not_mostly() -> None:
    assert not found_in("gujarati", "क" * 20 + "ક" * 20)
    assert found_in("gujarati", "क" * 21 + "ક" * 20)
    assert not found_in("gujarati", "क" * 20 + "a" * 20)


def test_digits_signs_and_marks_are_no_letters() -> None:
    assert not found_in("gujarati", "१२३४५६७८९० ।॥ " * 20 + "कि" * 19)


@pytest.mark.parametrize(
    ("language", "own", "other"),
    [
        ("Hindi", "Marathi", None),
        ("Marathi", "Hindi", None),
        ("Bengali", "Assamese", None),
        ("Assamese", "Bengali", None),
        ("Urdu", "Kashmiri", None),
    ],
)
def test_languages_that_share_a_script_are_not_told_apart(
    language: str, own: str, other: None
) -> None:
    assert not found_in(language, SENTENCES[own])


@pytest.mark.parametrize("element_type", [ElementType.FORMULA, ElementType.FIGURE])
def test_formulas_and_pictures_are_left_out(element_type: ElementType) -> None:
    text = SENTENCES["Hindi"]
    text_format = TextFormat.LATEX if element_type is ElementType.FORMULA else None
    part = element(text, element_type=element_type, text_format=text_format)

    assert not findings("gujarati", part)


@pytest.mark.parametrize("label", ["header_image", "footer_image"])
def test_a_picture_of_a_header_or_footer_is_left_out(label: str) -> None:
    picture = element(
        SENTENCES["Hindi"], element_type=ElementType.PAGE_HEADER, layout_label=label
    )

    assert not findings("gujarati", picture)


def test_a_failed_part_is_not_looked_at() -> None:
    assert not findings("gujarati", failed())


@pytest.mark.parametrize(
    "math",
    [
        "$" + r"\text{" + "क" * 30 + "}$",
        r"\(" + "\u03b1" * 30 + r"\)",
        r"\[" + "\u03b1" * 30 + r"\]",
        "$$\n" + "\u03b1" * 30 + "\n$$",
    ],
)
def test_formulas_within_text_are_left_out(math: str) -> None:
    assert not found_in("gujarati", f"ક {math}")


def test_latex_is_left_out() -> None:
    latex = element(
        "\u03b1" * 30, element_type=ElementType.OTHER, text_format=TextFormat.LATEX
    )

    assert not findings("gujarati", latex)


def test_the_tags_of_a_table_are_no_letters_and_its_references_are() -> None:
    cells = "".join(f"<tr><td>{'&#x915;' * 5}</td></tr>" for _ in range(5))
    table = element(
        f"<table>{cells}</table>",
        element_type=ElementType.TABLE,
        text_format=TextFormat.HTML,
    )

    assert findings("gujarati", table)


def test_a_document_nearly_all_in_latin_letters_has_one_finding() -> None:
    parts = [element(ENGLISH, order) for order in range(3)]

    [finding] = findings("gujarati", *parts)

    assert finding == Finding(
        check="language_script",
        rule="latin_only",
        kind=FindingKind.DOUBTFUL,
        page=1,
        reason="Nearly all of this document came back in Latin letters, though it "
        "was said to be in Gujarati: compare it with the document.",
    )


def test_a_short_document_in_latin_letters_is_not_judged() -> None:
    assert not findings("gujarati", element("a" * 99))
    assert findings("gujarati", element("a" * 100))


def test_nearly_all_is_95_in_100() -> None:
    assert findings("gujarati", element("a" * 95 + "ક" * 5))
    assert not findings("gujarati", element("a" * 94 + "ક" * 6))


def test_an_english_document_is_not_told_that_it_is_in_latin_letters() -> None:
    assert not findings("english", *(element(ENGLISH, order) for order in range(3)))


def test_a_document_has_the_finding_about_it_before_those_of_its_parts() -> None:
    parts = [element("a" * 2000, 0), element("क" * 30, 1)]

    assert [finding.rule for finding in findings("gujarati", *parts)] == [
        "latin_only",
        "other_script",
    ]


def test_past_the_bound_the_check_says_that_it_does_not_list_all() -> None:
    parts = [element("क" * 30, order) for order in range(MAX_FINDINGS + 1)]

    found, check = check_language(parts, language_of("gujarati"))

    assert len(found) == MAX_FINDINGS
    assert check.state is CheckState.INCOMPLETE
    assert check.why == "It found more than 1000 and lists the first 1000."


# --- The bars ---

LANGUAGES: tuple[Language, ...] = tuple(map(language_of, SENTENCES))


def answers(text: str) -> list[str]:
    """``text``, and as short a piece of it as is judged, from its start and
    from its end."""

    def shortest(pieces: list[str]) -> str:
        return next(
            piece
            for piece in pieces
            if sum(letters_by_script(piece).values()) >= LEAST_LETTERS
        )

    starts = [text[:end] for end in range(1, len(text) + 1)]
    ends = [text[-end:] for end in range(1, len(text) + 1)]
    return [text, shortest(starts), shortest(ends)]


def script(text: str) -> str:
    [(most, _)] = letters_by_script(text).most_common(1)
    return most


# Each language, and English, with each answer in a script it is not written in.
WRONG = [
    (language.name, answer)
    for language, other in itertools.product(
        (*LANGUAGES, language_of("english")), SENTENCES
    )
    if script(SENTENCES[other]) not in language.scripts
    for answer in answers(SENTENCES[other])
]


def test_every_answer_in_a_wrong_script_is_found() -> None:
    assert len(SENTENCES) == 15
    missed = [
        (language, answer)
        for language, answer in WRONG
        if not found_in(language, answer)
    ]

    assert not missed
    assert len(WRONG) == 639


@pytest.mark.parametrize("language", SENTENCES)
def test_no_sound_part_is_marked(language: str) -> None:
    sentence = SENTENCES[language]
    mixed = [
        sentence,
        ENGLISH,
        ENGLISH_AND_FIGURES,
        f"{sentence} {ENGLISH_AND_FIGURES}",
        f"{ENGLISH} {ENGLISH} {sentence[:30]}",
        f"{sentence[:30]} {ENGLISH} {ENGLISH}",
    ]

    # Each in a document of its own, which holds some of the language.
    for text in mixed:
        assert not findings(language, element(sentence, 0), element(text, 1)), text
