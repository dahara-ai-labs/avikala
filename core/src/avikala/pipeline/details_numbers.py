"""Finding the numbers and addresses of one line: those with a check digit, and
web and e-mail addresses.

A line is searched with its digits already ``0`` to ``9``. A number is
``proved`` only where it has the shape of its kind and its check digit fits. One
that stands beside its label and does not fit is ``unsure``, with why, and is
given whole only where it has the length of its kind and holds nothing that
passes as an Aadhaar or card number. An Aadhaar number or a payment card number
is given as its last four digits only. Numbers are not looked for inside an
address: one that holds a long number is cut to its host.
Every pattern is bounded, so that no line takes time that grows with the square
of its length.
"""

import re
from collections.abc import Iterator, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from urllib.parse import unquote

from avikala.pipeline import check_digits
from avikala.pipeline import details_words as words
from avikala.pipeline.details_text import fold
from avikala.pipeline.digits import ascii_digits

PROVED, AS_READ, UNSURE = "proved", "as_read", "unsure"

DOES_NOT_FIT = "the check digit does not fit: a character may be misread"
_NOT_THE_SHAPE = "it does not have the shape of this kind of number"
_ONLY_THE_END = "only its last four characters are given"
_PART_OF_LONGER = "it is a part of a longer number"
_LONG_REST = "the rest holds a long number and is left out"
_PAN_REST = "the rest holds a PAN and is left out"
_LONG_NAME = "the name holds a long number and is left out"
_PAN_NAME = "the name holds a PAN and is left out"


@dataclass(frozen=True, slots=True)
class Numbered:
    kind: str
    start: int
    end: int
    mark: str

    value: str | None
    """``None`` where the number is unsure and nothing can be said of it."""

    why: str | None = None
    label: str | None = None

    masked: str | None = None
    """What to give in place of the printed text, for what is not given whole."""

    holds_pan: bool = False
    """An address of which a PAN is left out."""


_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]{1,64}@(?:[A-Za-z0-9\-]{1,63}\.){1,8}"
    r"[A-Za-z]{2,24}(?![A-Za-z0-9])"
)
# As many digits in an address as make a number of it.
_LONG = 8
_SCHEME = re.compile(r"[A-Za-z][A-Za-z+.\-]{0,20}://")
_NETLOC = re.compile(r"[^/?#\\\s]*")
_HOST = re.compile(r"[\w.\-\[\]]*")
# A number written one character at a time, as in a form's boxes.
_SPACED = re.compile(r"(?:[0-9A-Z] ){7,39}[0-9A-Z](?![0-9A-Za-z])")
# Between one number of a list and the next, under one label.
_NEXT_IN_LIST = re.compile(r"\s{0,2}[,;|]\s{0,3}")
# A card number printed with no groups, taken shortly after a card's word.
_CARD_WORD = re.compile(fold(words.CARD_MENTIONS), re.IGNORECASE)
_CARD_RUN = re.compile(r"(?<![A-Za-z0-9.,])[0-9]{13,19}(?![A-Za-z0-9]|[.,][0-9])")
_PAN_LIKE = re.compile(
    r"(?<![A-Za-z])[A-Za-z]{5}[0-9]{4}[A-Za-z](?![A-Za-z])", re.ASCII
)
_URL = re.compile(
    r"(?<![A-Za-z0-9@./])(?:https?://[^\s<>\"'|`]{1,2000}"
    r"|www\.[A-Za-z0-9\-]{1,63}\.[^\s<>\"'|`]{2,2000})",
    re.IGNORECASE,
)


def _digits_in(written: str) -> int:
    return sum(c.isdigit() for c in written)


def _decoded(written: str) -> str:
    """What an address says once its ``%`` signs are read, three times at most."""
    for _ in range(3):
        once = unquote(written)
        if once == written:
            break
        written = once
    return ascii_digits(fold(written))


def _holds_pan(written: str) -> bool:
    """Whether ``written`` holds a PAN that is no part of a GSTIN, which holds
    its holder's after the two digits of a state."""
    return any(
        not (written[max(0, at - 2) : at].isdigit() and written[end : end + 1])
        for at, end in (match.span() for match in _PAN_LIKE.finditer(written))
    )


def _host_of(name: str) -> str:
    """A host's name, a long number in one of its labels covered."""
    return ".".join(
        "XXXX" if _digits_in(label) >= _LONG else label for label in name.split(".")
    )


@dataclass(frozen=True, slots=True)
class _Cut:
    """What is given of an address that is not given whole."""

    given: str
    why: str
    pan: bool
    """Whether a PAN is left out with the rest."""


def _cut_url(address: str, *, pan_asked: bool) -> _Cut | None:
    """An address as its scheme and host alone, or ``None`` where all of it can
    be given."""
    decoded = _decoded(address)
    scheme = _SCHEME.match(decoded)
    start = scheme.end() if scheme else 0
    netloc = _NETLOC.match(decoded, start)
    end = netloc.end() if netloc else start
    user, _, port = decoded[start:end].rpartition("@")
    host = _HOST.match(port)
    name = host[0] if host else ""
    rest = f"{user} {port[len(name) :]}{decoded[end:]}"
    given = _host_of(name)
    long = _digits_in(rest) >= _LONG or given != name
    pan = not pan_asked and _holds_pan(rest)
    if not (long or pan):
        return None
    return _Cut(decoded[:start] + given, _LONG_REST if long else _PAN_REST, pan)


def _cut_email(address: str, *, pan_asked: bool) -> _Cut | None:
    """An e-mail address with its name covered whole, or ``None`` where all of it
    can be given."""
    name, _, domain = address.rpartition("@")
    decoded = _decoded(name)
    long = _digits_in(decoded) >= _LONG
    pan = not pan_asked and _holds_pan(decoded)
    given = _host_of(domain)
    if not (long or pan or given != domain):
        return None
    covered = "XXXX" if long or pan else name
    why = _PAN_NAME if pan and not long else _LONG_NAME
    return _Cut(f"{covered}@{given}", why, pan)


def _address(
    kind: str, start: int, end: int, written: str, *, pan_asked: bool
) -> Numbered:
    cutting = _cut_email if kind == "email" else _cut_url
    if (cut := cutting(written, pan_asked=pan_asked)) is None:
        return Numbered(kind, start, end, AS_READ, written)
    return Numbered(
        kind,
        start,
        end,
        AS_READ,
        cut.given,
        cut.why,
        masked=cut.given,
        holds_pan=cut.pan,
    )


def find_addresses(line: str, *, pan_asked: bool) -> list[Numbered]:
    """The web and e-mail addresses of ``line``. A web address that holds an
    e-mail address is of the kind ``email_link``, as it is as personal.
    ``pan_asked`` says that a PAN may be given."""
    found: list[Numbered] = []
    if "://" in line or "www." in line.lower():
        for match in _URL.finditer(line):
            text = match[0].rstrip(".,;:!?)]}*_~")
            kind = "email_link" if "@" in text or "%40" in text else "web_address"
            end = match.start() + len(text)
            found.append(_address(kind, match.start(), end, text, pan_asked=pan_asked))
    if "@" in line:
        links = [(one.start, one.end) for one in found]
        for match in _EMAIL.finditer(line):
            if not _overlaps(links, *match.span()):
                found.append(
                    _address("email", *match.span(), match[0], pan_asked=pan_asked)
                )
    return found


def _overlaps(taken: Sequence[tuple[int, int]], start: int, end: int) -> bool:
    return any(start < other and first < end for first, other in taken)


# The visarga of Devanagari and Bengali is written as a colon.
# The first bracket closes a label that stands in brackets, as ``UID (Aadhaar)``.
_SEPARATORS = (
    r"\)?(?:\s{1,3}of\s{1,3}(?:the\s{1,3})?[A-Za-z]{1,20})?"
    r"(?:\s{0,2}\([^()\n]{0,20}\))?[\s:\-\u2014#=|.\u2026\u0903\u0964\u0983]{0,40}"
)
_LABEL = {
    kind: rf"(?<![A-Za-z0-9])(?P<label>{fold(pattern)})(?![A-Za-z])"
    rf"(?:\s{{0,3}}(?:{fold(words.NUMBER_WORDS)}|#)(?![A-Za-z]))?\.?"
    for kind, pattern in words.NUMBER_LABELS.items()
}
_BEFORE_NUMBER = {
    kind: re.compile(label + _SEPARATORS, re.IGNORECASE)
    for kind, label in _LABEL.items()
}
# A label that is all of its line or cell, or ends it: its number is in the next.
_HEADING = {
    kind: re.compile(label + _SEPARATORS + r"\Z", re.IGNORECASE)
    for kind, label in _LABEL.items()
}
# Any of the labels, to leave a line that holds none after one look.
_ANY_LABEL = re.compile(
    "|".join(fold(pattern) for pattern in words.NUMBER_LABELS.values()), re.IGNORECASE
)
_OTHER_CARD = re.compile(words.OTHER_CARDS, re.IGNORECASE)

_PERSONAL = frozenset({"aadhaar", "card", "pan"})

# No number of any kind here has fewer digits than a misread PAN.
_LEAST_DIGITS = 3
_WITHOUT_DIGITS = str.maketrans("", "", "0123456789")

_STATE_CODES = frozenset({*(f"{code:02}" for code in range(1, 39)), "97", "99"})
_HOLDERS = "PCHFATBLJG"
_GSTIN_SHAPE = r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]"
_GSTIN = re.compile(rf"(?<![A-Za-z0-9]){_GSTIN_SHAPE}(?![A-Za-z0-9])")
_PAN_SHAPE = rf"[A-Z]{{3}}[{_HOLDERS}][A-Z][0-9]{{4}}[A-Z]"
_PAN = re.compile(rf"(?<![A-Za-z0-9]){_PAN_SHAPE}(?![A-Za-z0-9])")
_IBAN_START = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}[0-9]{2}")
_ISBN = re.compile(r"(?<![A-Za-z0-9\-])97[89](?:[- ]?[0-9]){10}(?![A-Za-z0-9\-])")
_AADHAAR = re.compile(
    r"(?<![A-Za-z0-9])(?<![0-9] )[2-9][0-9]{3}([ -])[0-9]{4}\1[0-9]{4}"
    r"(?![A-Za-z0-9])(?![ -][0-9])"
)
_CARD = re.compile(
    r"(?<![A-Za-z0-9])(?<![0-9] )(?:[0-9]{4}([ -])[0-9]{4}\1[0-9]{4}\1[0-9]{4}"
    r"|3[47][0-9]{2}([ -])[0-9]{6}\2[0-9]{5})(?![A-Za-z0-9])(?![ -][0-9])"
)
# Who issues a card shows in its first digits, and how long it is.
_ISSUED = re.compile(
    r"4(?:[0-9]{12}|[0-9]{15}|[0-9]{18})|(?:5[1-5]|2[2-7])[0-9]{14}|3[47][0-9]{13}"
    r"|3(?:0[0-5]|[68][0-9])[0-9]{11}|35[0-9]{14}|6[0-9]{15,18}|8[12][0-9]{14}"
)

# Such a digit, or the hyphen that may part a number.
_LOOK_ALIKE = r"[0-9OIlSB\-]"
# What may stand where a labelled number is looked for.
_TOKEN = {
    "gstin": re.compile(r"[0-9A-Za-z]{1,20}(?: [0-9A-Za-z]{1,15}){0,5}"),
    "iban": re.compile(r"[A-Z]{2}[0-9]{2}(?: ?[0-9A-Za-z]{1,34}){1,10}"),
    # Letters are taken with the digits, so that one misread for a digit shows.
    "isbn": re.compile(
        r"[0-9](?:[0-9A-Z\-]| (?=[0-9])){7,18}[0-9A-Za-z](?![0-9A-Za-z])"
    ),
    "issn": re.compile(r"[0-9][0-9A-Za-z]{3}-?[0-9A-Za-z]{4}(?![0-9A-Za-z])"),
    "aadhaar": re.compile(
        rf"[0-9](?:{_LOOK_ALIKE}| (?={_LOOK_ALIKE})){{8,18}}[0-9OIlSB](?![0-9A-Za-z])"
    ),
    "pan": re.compile(r"[0-9A-Za-z]{10}(?![0-9A-Za-z])"),
    "card": re.compile(
        rf"[0-9](?:{_LOOK_ALIKE}| (?={_LOOK_ALIKE})){{11,22}}[0-9OIlSB](?![0-9A-Za-z])"
    ),
}


def _last_four(
    kind: str, start: int, end: int, digits: str, mark: str, why: str | None
) -> Numbered:
    return Numbered(
        kind, start, end, mark, digits[-4:], why, masked=f"XXXX {digits[-4:]}"
    )


def _gstin(number: str, start: int, end: int) -> Numbered:
    if number[:2] not in _STATE_CODES or number[5] not in _HOLDERS:
        why = "its state code or its holder's letter is none that is used"
        return Numbered("gstin", start, end, UNSURE, number, why)
    if not check_digits.gstin_fits(number):
        return Numbered("gstin", start, end, UNSURE, number, DOES_NOT_FIT)
    return Numbered("gstin", start, end, PROVED, number)


def _iban(line: str, start: int) -> Numbered | None:
    """The IBAN of a known country that starts at ``start`` and ends there
    where the country's length does."""
    length = check_digits.IBAN_LENGTHS.get(line[start : start + 2])
    if length is None:
        return None
    number: list[str] = []
    at = start
    while at < len(line) and len(number) < length:
        character = line[at]
        if character == " " and number and line[at - 1] != " ":
            at += 1
            continue
        if not (character.isascii() and character.isalnum()) or character.islower():
            return None
        number.append(character)
        at += 1
    ends = at >= len(line) or not (line[at].isascii() and line[at].isalnum())
    if len(number) != length or not ends:
        return None
    joined = "".join(number)
    if not check_digits.iban_fits(joined):
        return Numbered("iban", start, at, UNSURE, joined, DOES_NOT_FIT)
    return Numbered("iban", start, at, PROVED, joined)


def _isbn(written: str, start: int, end: int, *, labelled: bool) -> Numbered | None:
    digits = written.replace("-", "").replace(" ", "").upper()
    grouped = len(digits) < len(written)
    if labelled and not (digits[:-1].isdigit() and digits[-1] in "0123456789X"):
        if not 9 <= len(digits) <= 14 or sum(c.isdigit() for c in digits) < 7:
            return None
        return Numbered("isbn", start, end, UNSURE, digits, _NOT_THE_SHAPE)
    if len(digits) == 10 and labelled:
        if check_digits.isbn10_fits(digits):
            # No prefix says that it is one, so the label alone does.
            return Numbered("isbn", start, end, AS_READ, digits)
        return Numbered("isbn", start, end, UNSURE, digits, DOES_NOT_FIT)
    if len(digits) != 13 or not digits.isdigit():
        if labelled and 9 <= len(digits) <= 14:
            return Numbered("isbn", start, end, UNSURE, digits, _NOT_THE_SHAPE)
        return None
    if not digits.startswith(("978", "979")):
        if not labelled:
            return None
        return Numbered("isbn", start, end, UNSURE, digits, _NOT_THE_SHAPE)
    if not check_digits.isbn13_fits(digits):
        if not (labelled or written.count("-") >= 3):
            return None
        return Numbered("isbn", start, end, UNSURE, digits, DOES_NOT_FIT)
    mark = PROVED if labelled or grouped else AS_READ
    return Numbered("isbn", start, end, mark, digits)


def _aadhaar(written: str, start: int, end: int) -> Numbered | None:
    digits = written.replace("-", "").replace(" ", "")
    if len(digits) != 12:
        if not 10 <= len(digits) <= 14:
            return None
        why = "it does not have 12 digits"
        return _last_four("aadhaar", start, end, digits, UNSURE, why)
    if not digits.isdigit():
        return _last_four("aadhaar", start, end, digits, UNSURE, _NOT_THE_SHAPE)
    if digits[0] in "01":
        return _last_four("aadhaar", start, end, digits, UNSURE, _NOT_THE_SHAPE)
    if not check_digits.verhoeff_fits(digits):
        return _last_four("aadhaar", start, end, digits, UNSURE, DOES_NOT_FIT)
    # Its shape is no more than 12 digits, so the check digit proves little.
    return _last_four("aadhaar", start, end, digits, AS_READ, None)


def _card(written: str, start: int, end: int, *, labelled: bool) -> Numbered | None:
    digits = written.replace("-", "").replace(" ", "")
    if not 13 <= len(digits) <= 19:
        return None
    if not digits.isdigit():
        return _last_four("card", start, end, digits, UNSURE, _NOT_THE_SHAPE)
    if _ISSUED.fullmatch(digits) and check_digits.luhn_fits(digits):
        return _last_four("card", start, end, digits, AS_READ, None)
    if labelled and len(digits) in (15, 16):
        return _last_four("card", start, end, digits, UNSURE, DOES_NOT_FIT)
    return None


def _after_label(kind: str, line: str, at: int) -> Numbered | None:
    """The number of ``kind`` that stands at ``at``, where its label says one
    does."""
    if spaced := _SPACED.match(line, at):
        one = _after_label(kind, spaced[0].replace(" ", ""), 0)
        if one is None:
            return None
        return replace(one, start=at + 2 * one.start, end=at + 2 * one.end - 1)
    token = _TOKEN[kind].match(line, at)
    if token is None:
        return None
    written, (start, end) = token[0], token.span()
    match kind:
        case "gstin":
            joined = ""
            for group in re.finditer(r"[0-9A-Za-z]+", written):
                joined += group[0]
                if len(joined) >= 15:
                    number = joined.upper()
                    if re.fullmatch(_GSTIN_SHAPE, number):
                        return _gstin(number, start, start + group.end())
                    break
            first = written.split(" ", 1)[0].upper()
            if 10 <= len(first) <= 20 and sum(c.isdigit() for c in first) >= 4:
                end = start + len(first)
                return Numbered("gstin", start, end, UNSURE, first, _NOT_THE_SHAPE)
            return None
        case "iban":
            found = _iban(line, start)
            if found is not None:
                return found
            joined = written.replace(" ", "").upper()
            if len(joined) < 15:
                return None
            return Numbered("iban", start, end, UNSURE, joined[:34], _NOT_THE_SHAPE)
        case "isbn":
            return _isbn(written, start, end, labelled=True)
        case "issn":
            number = written.replace("-", "").upper()
            value = f"{number[:4]}-{number[4:]}"
            if not (number[:7].isdigit() and number[7] in "0123456789X"):
                if sum(c.isdigit() for c in number) < 5:
                    return None
                return Numbered("issn", start, end, UNSURE, value, _NOT_THE_SHAPE)
            if not check_digits.issn_fits(number):
                return Numbered("issn", start, end, UNSURE, value, DOES_NOT_FIT)
            return Numbered("issn", start, end, PROVED, value)
        case "aadhaar":
            return _aadhaar(written, start, end)
        case "card":
            return _card(written, start, end, labelled=True)
        case _:
            number = written.upper()
            if sum(c.isdigit() for c in number) < 3:
                return None
            if not re.fullmatch(_PAN_SHAPE, number):
                return Numbered("pan", start, end, UNSURE, number, _NOT_THE_SHAPE)
            return Numbered("pan", start, end, AS_READ, number)


def _listed_after(kind: str, line: str, one: Numbered) -> Iterator[Numbered]:
    """The numbers that are listed after ``one``, under the same label. One of no
    personal kind must fit, as years and amounts are listed too."""
    end = one.end
    while separator := _NEXT_IN_LIST.match(line, end):
        more = _after_label(kind, line, separator.end())
        if more is None or (kind not in _PERSONAL and more.mark == UNSURE):
            return
        yield more
        end = more.end


def _labelled(line: str, above: Sequence[str]) -> list[Numbered]:
    found: list[Numbered] = []
    heads = [head for head in above if _ANY_LABEL.search(head)]
    if not heads and not _ANY_LABEL.search(line):
        return found
    for kind, pattern in _BEFORE_NUMBER.items():
        for label in pattern.finditer(line):
            if kind == "card" and _OTHER_CARD.search(
                line, max(0, label.start() - 20), label.start()
            ):
                continue
            one = _after_label(kind, line, label.end())
            if one is not None:
                found.extend(
                    _with_label(each, label["label"])
                    for each in (one, *_listed_after(kind, line, one))
                )
        # The label heads this line or cell, so its number starts it.
        # ``Aadhaar No. / Card No.`` heads a column of both.
        for head in (piece for whole in heads for piece in whole.split("/")):
            label = _HEADING[kind].search(head, max(0, len(head) - 80))
            if label is None:
                continue
            start = len(line) - len(line.lstrip(" :-#|=\u0903\u0983"))
            one = _after_label(kind, line, start)
            if one is not None:
                found.extend(
                    _with_label(each, label["label"])
                    for each in (one, *_listed_after(kind, line, one))
                )
            break
    return found


def _with_label(one: Numbered, label: str) -> Numbered:
    return replace(one, label=label)


def _after_a_card_word(line: str) -> Iterator[re.Match[str]]:
    """The long numbers of ``line`` shortly after a word for a payment card, as
    in ``Card purchase 4111111111111111``."""
    for match in _CARD_RUN.finditer(line):
        since = max(0, match.start() - 30)
        if any(
            not _OTHER_CARD.search(line, max(0, word.start() - 20), word.start())
            for word in _CARD_WORD.finditer(line, since, match.start())
        ):
            yield match


def _by_shape(line: str, mentioned: AbstractSet[str]) -> list[Numbered]:
    """The numbers of ``line`` that their shape tells, without a label.
    ``mentioned`` names the kinds that the document speaks of somewhere, which
    an Aadhaar number, a card number and a PAN need."""
    found: list[Numbered] = []
    if "Z" in line:
        found.extend(_gstin(m[0], *m.span()) for m in _GSTIN.finditer(line))
    for match in _IBAN_START.finditer(line):
        if (iban := _iban(line, match.start())) is not None:
            found.append(iban)
    for match in _ISBN.finditer(line):
        if (isbn := _isbn(match[0], *match.span(), labelled=False)) is not None:
            found.append(isbn)
    if "aadhaar" in mentioned:
        for match in _AADHAAR.finditer(line):
            aadhaar = _aadhaar(match[0], *match.span())
            if aadhaar is not None and aadhaar.mark == AS_READ:
                found.append(aadhaar)
    if "card" in mentioned:
        for match in (*_CARD.finditer(line), *_after_a_card_word(line)):
            card = _card(match[0], *match.span(), labelled=False)
            if card is not None:
                found.append(card)
    if "pan" in mentioned:
        found.extend(
            Numbered("pan", *m.span(), AS_READ, m[0]) for m in _PAN.finditer(line)
        )
    return found


# What more of a number is written after it, joined by hyphens or points.
_CONTINUED = re.compile(r"(?:[\-.][0-9]{1,30}){0,12}")


def _passes(written: str) -> bool:
    """Whether some twelve or more digits of ``written``, wherever they start,
    pass as an Aadhaar or a card number."""
    for run in re.findall(r"[0-9]{12,}", written):
        for size in range(12, 20):
            for at in range(len(run) - size + 1):
                number = run[at : at + size]
                if size == 12:
                    if number[0] in "23456789" and check_digits.verhoeff_fits(number):
                        return True
                elif _ISSUED.fullmatch(number) and check_digits.luhn_fits(number):
                    return True
    return False


def _has_the_length(kind: str, written: str) -> bool:
    match kind:
        case "gstin":
            return len(written) == 15
        case "issn":
            return len(written) == 8
        case "isbn":
            return len(written) in (10, 13)
        case _:
            return len(written) == check_digits.IBAN_LENGTHS.get(written[:2])


def _withheld(line: str, one: Numbered) -> Numbered:
    """``one``, or its last four characters alone where it does not fit and
    could hold another number."""
    if one.kind in _PERSONAL:
        return one
    more = _CONTINUED.match(line, one.end)
    end = more.end() if more else one.end
    if one.mark != UNSURE and end == one.end:
        return one
    written = "".join(c for c in line[one.start : end] if c.isalnum()).upper()
    if _has_the_length(one.kind, written) and not _passes(written):
        return one
    last = written[-4:]
    why = f"{one.why or _PART_OF_LONGER}; {_ONLY_THE_END}"
    return replace(
        one, end=end, mark=UNSURE, value=last, why=why, masked=f"XXXX {last}"
    )


# A group of a number at a line's end: with a digit, or four capitals, as of a
# bank in an IBAN.
_MAY_GO_ON = re.compile(r"(?:[0-9][0-9A-Z]{0,3}|[A-Z]{4})[ -]?\Z")
# Of each line, enough for a label and the longest number.
_OVER = 120


def over_a_line_end(
    first: str, then: str, *, above: Sequence[str], mentioned: AbstractSet[str]
) -> tuple[str, list[Numbered]]:
    """The numbers that stand across the lines ``first`` and ``then``, whose end
    divides them as a space does, and the text of the two as one. Their places
    are those of that text."""
    if not (_MAY_GO_ON.search(first[-8:]) and then[:1].isdigit()):
        return "", []
    joined = f"{first}{'' if first.endswith('-') else ' '}{then}"
    start = max(0, len(first) - _OVER)
    found = find_numbers(
        joined[start : len(first) + 1 + _OVER], above=above, mentioned=mentioned
    )
    return joined, [
        replace(one, start=one.start + start, end=one.end + start)
        for one in found
        if one.start + start < len(first) < one.end + start
    ]


def find_numbers(
    line: str, *, above: Sequence[str], mentioned: AbstractSet[str]
) -> list[Numbered]:
    """The numbers of ``line``, in order, one for each place. ``above`` are the
    texts that head it: the line before, or the cells that label a cell."""
    found: list[Numbered] = []
    taken: list[tuple[int, int]] = []
    if len(line.translate(_WITHOUT_DIGITS)) > len(line) - _LEAST_DIGITS:
        return found
    # What a label says stands before what a shape says.
    for one in (*_labelled(line, above), *_by_shape(line, mentioned)):
        if not _overlaps(taken, one.start, one.end):
            held = _withheld(line, one)
            taken.append((held.start, held.end))
            found.append(held)
    return sorted(found, key=lambda one: one.start)
