"""The languages a person can name, by English name, own name or ISO code."""

from pathlib import Path

import pytest

from avikala.pipeline.languages import LANGUAGES, language_of, names_of_languages
from avikala.pipeline.scripts import SCRIPTS


@pytest.mark.parametrize(
    ("given", "name"),
    [
        ("gujarati", "Gujarati"),
        ("GUJARATI", "Gujarati"),
        (" Gujarati ", "Gujarati"),
        ("ગુજરાતી", "Gujarati"),
        ("gu", "Gujarati"),
        ("guj", "Gujarati"),
        ("oriya", "Odia"),
        ("or", "Odia"),
        # With the letter written as two code points, or as the one that stands
        # for them.
        ("ଓଡ\u0b3cିଆ", "Odia"),
        ("ଓ\u0b5cିଆ", "Odia"),
        ("हिंदी", "Hindi"),
        ("हिन्दी", "Hindi"),
        ("bangla", "Bengali"),
        ("panjabi", "Punjabi"),
        ("sat", "Santali"),
        ("trp", "Kokborok"),
        ("kokborok", "Kokborok"),
        ("Kok Borok", "Kokborok"),
        ("tripuri", "Kokborok"),
        ("Tiprakok", "Kokborok"),
        ("ককবরক", "Kokborok"),
        ("english", "English"),
        ("اردو", "Urdu"),
    ],
)
def test_a_language_is_named_in_any_of_its_ways(given: str, name: str) -> None:
    assert language_of(given).name == name


@pytest.mark.parametrize("given", ["", "klingon", "gu jarati", "hi-IN"])
def test_a_name_that_is_not_known_is_refused_without_being_quoted(given: str) -> None:
    with pytest.raises(ValueError, match="Gujarati") as refused:
        language_of(given)

    assert "klingon" not in str(refused.value)


def test_no_name_or_code_stands_for_two_languages() -> None:
    every = [
        key.casefold()
        for language in LANGUAGES
        for key in (language.name, *language.codes, *language.own_names, *language.also)
    ]

    assert len(every) == len(set(every))


def test_each_language_is_written_in_a_script_of_the_table() -> None:
    assert all(set(language.scripts) <= set(SCRIPTS) for language in LANGUAGES)
    assert all(language.scripts for language in LANGUAGES)


def test_the_scheduled_languages_of_india_kokborok_and_english_are_listed() -> None:
    assert len(LANGUAGES) == 24
    assert names_of_languages() == ", ".join(sorted(one.name for one in LANGUAGES))


def test_the_languages_the_documentation_calls_not_usable_yet() -> None:
    assert sorted(one.name for one in LANGUAGES if not one.usable) == [
        "Gujarati",
        "Kannada",
        "Manipuri",
        "Odia",
        "Punjabi",
        "Santali",
    ]


def test_the_documentation_lists_the_languages_of_the_table() -> None:
    page = Path(__file__).resolve().parents[2] / "docs" / "pipeline.md"
    section = page.read_text(encoding="utf-8").split(
        "### Naming the language of a document"
    )[1]
    listed = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in section.split("| Language | Also | Codes | Scripts |")[1]
        .split("\n\n")[0]
        .splitlines()[2:]
    ]

    assert listed == [
        [
            one.name + ("" if one.usable else r" \*"),
            ", ".join((*one.also, *one.own_names)) or "\u2013",
            ", ".join(f"`{code}`" for code in one.codes),
            ", ".join(one.scripts),
        ]
        for one in LANGUAGES
    ]
