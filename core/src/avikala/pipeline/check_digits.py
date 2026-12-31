"""Whether a number's check digit fits: GSTIN, IBAN, ISBN, ISSN, Aadhaar and
payment card numbers.

A check digit that fits says little by itself: by luck it fits about one number
in 10 (Aadhaar, cards, ISBN-13), one in 36 (GSTIN) or one in 97 (IBAN). Who asks
also asks for the number's shape.

Written here from the published rules; no library is used.
"""

_BASE_36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# The countries whose IBAN has each length, from the IBAN registry of SWIFT.
_IBAN_COUNTRIES = (
    (15, "NO"),
    (16, "BE"),
    (18, "DK FI FK FO GL NL SD"),
    (19, "MK SI"),
    (20, "AT BA EE KZ LT LU MN XK"),
    (21, "CH HR LI LV"),
    (22, "BG BH CR DE GB GE IE ME RS VA"),
    (23, "AE GI IL IQ OM SO TL"),
    (24, "AD CZ ES MD PK RO SA SE SK TN VG"),
    (25, "LY PT ST"),
    (26, "IS TR"),
    (27, "DJ FR GR IT MC MR SM"),
    (28, "AL AZ BY CY DO GT HN HU LB NI PL SV"),
    (29, "BR EG PS QA UA"),
    (30, "JO KW MU YE"),
    (31, "MT SC"),
    (32, "LC"),
)
IBAN_LENGTHS = {
    country: length
    for length, countries in _IBAN_COUNTRIES
    for country in countries.split()
}


def gstin_fits(number: str) -> bool:
    """Of the 15 characters of a GSTIN, digits and capitals."""
    total = 0
    for place, character in enumerate(number[:14]):
        product = _BASE_36.index(character) * (1 + place % 2)
        total += product // 36 + product % 36
    return _BASE_36[-total % 36] == number[14]


def iban_fits(number: str) -> bool:
    """Of an IBAN without spaces, by ISO 7064 mod 97-10."""
    moved = number[4:] + number[:4]
    return int("".join(str(_BASE_36.index(c)) for c in moved)) % 97 == 1


def isbn13_fits(digits: str) -> bool:
    return sum(int(d) * (1 + 2 * (i % 2)) for i, d in enumerate(digits)) % 10 == 0


def _eleven(number: str) -> bool:
    """Weights that fall to 1, the last character perhaps ``X`` for ten."""
    values = (10 if c in "Xx" else int(c) for c in number)
    return sum((len(number) - i) * value for i, value in enumerate(values)) % 11 == 0


def isbn10_fits(number: str) -> bool:
    return _eleven(number)


def issn_fits(number: str) -> bool:
    """Of the 8 characters of an ISSN, without its hyphen."""
    return _eleven(number)


def _times(first: int, second: int) -> int:
    """The product in the dihedral group of order 10."""
    if first < 5 and second < 5:
        return (first + second) % 5
    if first < 5:
        return (second - 5 + first) % 5 + 5
    if second < 5:
        return (first - 5 - second) % 5 + 5
    return (first - second) % 5


_TURN = (1, 5, 7, 6, 2, 8, 3, 0, 9, 4)


def _turned(digit: int, times: int) -> int:
    for _ in range(times % 8):
        digit = _TURN[digit]
    return digit


def verhoeff_fits(digits: str) -> bool:
    """Verhoeff's check, as an Aadhaar number has it."""
    check = 0
    for place, digit in enumerate(reversed(digits)):
        check = _times(check, _turned(int(digit), place))
    return check == 0


def luhn_fits(digits: str) -> bool:
    """Luhn's check, as a payment card number has it."""
    total = 0
    for place, digit in enumerate(reversed(digits)):
        value = int(digit) * (1 + place % 2)
        total += value - 9 if value > 9 else value
    return total % 10 == 0
