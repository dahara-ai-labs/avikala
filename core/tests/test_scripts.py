"""Which script a letter is in, by the table of ``scripts``: held against the
names that Python's own Unicode database gives the letters."""

import sys
import unicodedata

import pytest

from avikala.pipeline.scripts import letters_by_script, script_of

# The scripts whose letters' Unicode names all start with the script's name.
NAMED = {
    "Devanagari": "DEVANAGARI",
    "Bengali": "BENGALI",
    "Gurmukhi": "GURMUKHI",
    "Gujarati": "GUJARATI",
    "Odia": "ORIYA",
    "Tamil": "TAMIL",
    "Telugu": "TELUGU",
    "Kannada": "KANNADA",
    "Malayalam": "MALAYALAM",
    "Sinhala": "SINHALA",
    "Thai": "THAI",
    "Ol Chiki": "OL CHIKI",
    "Meitei Mayek": "MEETEI MAYEK",
}

EVERY_LETTER = [
    character
    for character in map(chr, range(sys.maxunicode + 1))
    if unicodedata.category(character).startswith("L")
]


@pytest.mark.parametrize(("script", "name"), NAMED.items())
def test_the_table_holds_the_letters_that_are_named_for_a_script(
    script: str, name: str
) -> None:
    named = {c for c in EVERY_LETTER if unicodedata.name(c, "").startswith(name + " ")}
    held = {c for c in EVERY_LETTER if script_of(c) == script}

    assert named
    assert held == named


@pytest.mark.parametrize(
    ("character", "script"),
    [
        ("a", "Latin"),
        ("\uff3a", "Latin"),
        ("é", "Latin"),
        ("\u03b1", "Greek"),
        ("ж", "Cyrillic"),
        ("\u0627", "Arabic"),
        ("\ufefb", "Arabic"),
        ("ש", "Hebrew"),
        ("中", "Chinese characters"),
        ("\U00020000", "Chinese characters"),
        ("ひ", "Japanese kana"),
        ("ア", "Japanese kana"),
        ("한", "Korean Hangul"),
    ],
)
def test_letters_of_other_scripts(character: str, script: str) -> None:
    assert script_of(character) == script


# Shared by scripts, or of none: danda, double danda, joiners, the micro sign, a
# Japanese length mark, a mathematical letter.
@pytest.mark.parametrize(
    "character",
    ["\u0964", "\u0965", "\u200c", "\u200d", "µ", "ー", "\U0001d465", "5", " "],
)
def test_what_belongs_to_no_one_script(character: str) -> None:
    assert script_of(character) is None


def test_only_letters_are_counted() -> None:
    # Digits of the script and of Europe, its vowel signs and virama, a danda
    # and a joiner are no letters; a combining accent belongs to its letter.
    text = "क्\u200dषि १२३ 45 ।॥ e\u0301 !"

    assert letters_by_script(text) == {"Devanagari": 2, "Latin": 1}
