"""Which script a letter is in.

Python's ``unicodedata`` knows a character's name and category, not its script,
so the ranges are held here: those of the ``Script`` property in ``Scripts.txt``
of the Unicode Character Database 15.0.0, the version of Python 3.12
(https://www.unicode.org/Public/15.0.0/ucd/Scripts.txt; ``NOTICE`` has its
licence). Only the scripts a recogniser is likely to answer in are listed, the
ranges of a script that hold no letter are left out, and ranges parted only by
code points that are not assigned are one. A letter of another script, and what
Unicode holds to be shared by scripts, such as a mathematical letter, has none
here and is not counted.
"""

import unicodedata
from bisect import bisect_right
from collections import Counter

LATIN = "Latin"

# By the name a person is told. Hiragana and Katakana are one, and the Unicode
# names Oriya and Meetei Mayek are written as the languages' own are.
_RANGES = {
    "Latin": (
        "0041-005A 0061-007A 00AA-00AA 00BA-00BA 00C0-00D6 00D8-00F6 00F8-02B8 "
        "02E0-02E4 1D00-1D25 1D2C-1D5C 1D62-1D65 1D6B-1D77 1D79-1DBE 1E00-1EFF "
        "2071-2071 207F-207F 2090-209C 212A-212B 2132-2132 214E-214E 2160-2188 "
        "2C60-2C7F A722-A787 A78B-A7FF AB30-AB5A AB5C-AB64 AB66-AB69 FB00-FB06 "
        "FF21-FF3A FF41-FF5A 10780-107BA 1DF00-1DF2A"
    ),
    "Greek": (
        "0370-0373 0375-037D 037F-0384 0386-0386 0388-03E1 03F0-03FF 1D26-1D2A "
        "1D5D-1D61 1D66-1D6A 1DBF-1DBF 1F00-1FFE 2126-2126 AB65-AB65"
    ),
    "Cyrillic": (
        "0400-0484 0487-052F 1C80-1C88 1D2B-1D2B 1D78-1D78 A640-A69F 1E030-1E08F"
    ),
    "Armenian": "0531-058F FB13-FB17",
    "Hebrew": "0591-05F4 FB1D-FB4F",
    "Arabic": (
        "0620-063F 0641-064A 0656-066F 0671-06DC 06DE-06FF 0750-077F 0870-08E1 "
        "FB50-FD3D FD40-FDFF FE70-FEFC 1EE00-1EEF1"
    ),
    "Syriac": "0700-074F 0860-086A",
    "Thaana": "0780-07B1",
    "Devanagari": "0900-0950 0955-0963 0966-097F A8E0-A8FF",
    "Bengali": "0980-09FE",
    "Gurmukhi": "0A01-0A76",
    "Gujarati": "0A81-0AFF",
    "Odia": "0B01-0B77",
    "Tamil": "0B82-0BFA",
    "Telugu": "0C00-0C7F",
    "Kannada": "0C80-0CF3",
    "Malayalam": "0D00-0D7F",
    "Sinhala": "0D81-0DF4",
    "Thai": "0E01-0E3A 0E40-0E5B",
    "Lao": "0E81-0EDF",
    "Tibetan": "0F00-0FD4",
    "Myanmar": "1000-109F A9E0-A9FE AA60-AA7F",
    "Georgian": "10A0-10FA 10FC-10FF 1C90-1CBF 2D00-2D2D",
    "Korean Hangul": "1100-11FF 3131-318E A960-A97C AC00-D7FB FFA0-FFDC",
    "Ethiopic": "1200-1399 2D80-2DDE AB01-AB2E 1E7E0-1E7FE",
    "Khmer": "1780-17F9",
    "Japanese kana": (
        "3041-3096 309D-309F 30A1-30FA 30FD-30FF 31F0-31FF FF66-FF6F FF71-FF9D "
        "1AFF0-1B167"
    ),
    "Chinese characters": (
        "3005-3005 3038-303B 3400-4DBF 4E00-9FFF F900-FAD9 16FE2-16FE3 20000-323AF"
    ),
    "Ol Chiki": "1C50-1C7F",
    "Meitei Mayek": "AAE0-AAF6 ABC0-ABF9",
}

SCRIPTS = tuple(_RANGES)

_SPANS = sorted(
    (int(first, 16), int(last, 16), script)
    for script, spans in _RANGES.items()
    for first, last in (span.split("-") for span in spans.split())
)
_STARTS = [first for first, _, _ in _SPANS]


def script_of(character: str) -> str | None:
    """The script of ``character``; ``None`` for one of no script listed."""
    code = ord(character)
    at = bisect_right(_STARTS, code) - 1
    if at < 0 or code > _SPANS[at][1]:
        return None
    return _SPANS[at][2]


def letters_by_script(text: str) -> Counter[str]:
    """How many letters of ``text`` are of each script.

    Only letters count (Unicode's general category L): not digits, of any
    script, not vowel signs and other marks, which follow their letters, not
    punctuation, the danda among it, and not the joiners.
    """
    found: Counter[str] = Counter()
    for character, number in Counter(text).items():
        letter = unicodedata.category(character).startswith("L")
        if letter and (script := script_of(character)):
            found[script] += number
    return found
