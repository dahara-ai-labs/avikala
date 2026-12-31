"""The digits of the scripts of India, and the wide ones of East Asian text,
read as ``0`` to ``9``.

One place for it, so that whatever reads numbers reads the same digits. The
text keeps its length, so that a place found in what comes out is the same
place in what went in.
"""

# The first code point of each run of ten: Devanagari, Bengali, Gurmukhi,
# Gujarati, Odia, Tamil, Telugu, Kannada, Malayalam, Meitei Mayek, Ol Chiki,
# the two Arabic runs, the second of which Urdu uses, and the wide digits.
_ZEROS = (
    0x0966,
    0x09E6,
    0x0A66,
    0x0AE6,
    0x0B66,
    0x0BE6,
    0x0C66,
    0x0CE6,
    0x0D66,
    0xABF0,
    0x1C50,
    0x0660,
    0x06F0,
    0xFF10,
)
_DIGITS = {zero + value: str(value) for zero in _ZEROS for value in range(10)}


def ascii_digits(text: str) -> str:
    """``text`` with each digit of those scripts written ``0`` to ``9``, one
    character for one. Every other character, a raised or circled digit among
    them, is left as it is."""
    return text.translate(_DIGITS)
