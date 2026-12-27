"""Raised, lowered and struck-out text in a table's cell (C28).

A recogniser writes it as HTML tags, as LaTeX (``1,200$^{2}$``), as Markdown's
``~~`` or as Unicode's raised and lowered characters. Flattened, a power or a
footnote's mark becomes part of the figure beside it, so a cell's text says it
in plain characters, ``10^6``, ``H_2O``, ``~~850.00~~ 900.00``, and no such text
reads as a number. ``figure_of`` gives the one number that may still be read
from it: the figure that a footnote's mark stands after.

Text with no such mark is left as it is.
"""

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Literal

Position = Literal["raised", "lowered"]

CURRENCY = r"US\$|A\$|C\$|[$€£¥₹₩₽¢]|USD|EUR|GBP|INR|JPY|CHF|CNY|AUD|CAD|SGD|Rs\.?"
"""The signs and codes of money, as a pattern."""


@dataclass(frozen=True, slots=True)
class Part:
    """A piece of a cell's text, and how it is printed."""

    text: str
    position: Position | None = None
    struck: bool = False


_RAISED_CHARACTERS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ"
_LOWERED_CHARACTERS = "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎"
_UNICODE = str.maketrans(
    _RAISED_CHARACTERS + _LOWERED_CHARACTERS, "0123456789+-=()ni0123456789+-=()"
)

# The inside of a pair of braces, which may hold one pair more.
_BRACES = r"\{{(?P<{}>(?:[^{{}}\n]|\{{[^{{}}\n]*\}})*)\}}"
# What a formula marks: struck out, or raised or lowered.
_MATH_TOKEN = re.compile(
    r"\\sout"
    + _BRACES.format("sout")
    + r"|(?<!\\)(?P<sign>[\^_])(?:"
    + _BRACES.format("braced")
    + r"|(?P<single>\\[A-Za-z]+|[^\\{}\s]))"
)
# What marks its text outside a formula. A lone ``_{`` is taken for printed
# text, as in ``file_{1}``.
_BARE_TOKEN = re.compile(
    r"\\sout"
    + _BRACES.format("sout")
    + r"|(?<!\\)\^"
    + _BRACES.format("braced")
    + f"|(?P<raised>[{_RAISED_CHARACTERS}]+)|(?P<lowered>[{_LOWERED_CHARACTERS}]+)"
)
_DOLLAR = re.compile(r"(?<!\\)\$")
# The two ends of a ``\(…\)``.
_ROUND = re.compile(r"(?<!\\)\\[()]")
# What a formula holds and two amounts of money do not.
_LATEX_SIGN = re.compile(r"[\^_]|\\[A-Za-z]")
# What begins with an amount and goes on to more, with no command of LaTeX, is
# money among words and not a formula.
_SPACED_AMOUNT = re.compile(r"[0-9][^\\]*\s[^\\]*")
_ESCAPED = re.compile(r"\\([$%&#_])")
_WRAPPED = re.compile(r"\\(?:text|mathrm|textrm|mathbf|textbf)\{([^{}]*)\}")
_SIGN_COMMANDS = {"ast": "*", "star": "*", "dagger": "†", "ddagger": "‡"}
_SIGN_COMMAND = re.compile(rf"\\({'|'.join(_SIGN_COMMANDS)})(?![A-Za-z])")
_LATEX = re.compile(r"[\\{}^_$]")
_COMMAND = re.compile(r"\\[A-Za-z]")

# No formula in a cell that only marks its text is longer than this.
_MAX_FORMULA = 200


def _marked_text(written: str) -> str | None:
    """What a raised, lowered or struck mark holds, as plain text, or ``None``
    if it is more than that."""
    text = _WRAPPED.sub(r"\1", written.strip())
    text = _SIGN_COMMAND.sub(lambda found: _SIGN_COMMANDS[found[1]], text)
    text = text.strip().translate(_UNICODE)
    return text if text and not _LATEX.search(text) else None


def _formula(body: str) -> list[Part] | Literal["opaque"] | None:
    """The pieces of the formula ``body``, ``"opaque"`` if it is one that is more
    than marked text and so stays as written, or ``None`` if it marks nothing
    and may be no formula at all."""
    body = body.strip()
    if len(body) > _MAX_FORMULA or "\n" in body:
        return None
    pieces: list[Part] = []
    plain: list[str] = []
    end = 0
    marked = False
    for found in _MATH_TOKEN.finditer(body):
        single = found["single"]
        # ``$5 a_file $`` is money and a name, not a formula.
        if single and " " in body:
            continue
        held = found["sout"]
        position: Position | None = None
        if held is None:
            held = single or found["braced"]
            position = "raised" if found["sign"] == "^" else "lowered"
        text = _marked_text(held)
        if text is None:
            return "opaque"
        marked = True
        plain.append(body[end : found.start()])
        pieces.append(Part(plain[-1]))
        pieces.append(Part(text, position, struck=position is None))
        end = found.end()
    plain.append(body[end:])
    pieces.append(Part(plain[-1]))
    if not marked:
        return "opaque" if _COMMAND.search(body) else None
    if any(_LATEX.search(_ESCAPED.sub("", text)) for text in plain):
        return "opaque"
    return [
        piece
        if piece.position or piece.struck
        else Part(_ESCAPED.sub(r"\1", piece.text))
        for piece in pieces
    ]


def _bare(text: str) -> Iterator[Part]:
    """The pieces of ``text``, which is in no formula."""
    # Markdown's ``~~``: every other piece between two of them is struck.
    pieces = text.split("~~")
    for number, piece in enumerate(pieces):
        struck = number % 2 == 1 and number < len(pieces) - 1
        if struck and piece and piece == piece.strip():
            yield from (replace(part, struck=True) for part in _unstruck(piece))
            continue
        # A ``~~`` that paired with nothing is printed text.
        if number and not (number % 2 == 0 and _is_struck(pieces, number - 1)):
            piece = "~~" + piece
        yield from _unstruck(piece)


def _is_struck(pieces: Sequence[str], number: int) -> bool:
    piece = pieces[number]
    return number % 2 == 1 and number < len(pieces) - 1 and piece == piece.strip() != ""


def _unstruck(text: str) -> Iterator[Part]:
    end = 0
    for found in _BARE_TOKEN.finditer(text):
        held = next(group for group in found.groups() if group is not None)
        marked = _marked_text(held)
        if marked is None:
            continue
        yield Part(text[end : found.start()])
        if found["sout"] is not None:
            yield Part(marked, struck=True)
        else:
            yield Part(marked, "lowered" if found["lowered"] else "raised")
        end = found.end()
    yield Part(text[end:])


def _may_pair(text: str, opening: int, closing: int) -> bool:
    """Whether the dollars at ``opening`` and ``closing`` can be the two ends of
    a formula, and not the signs of two amounts of money."""
    if closing - opening > _MAX_FORMULA:
        return False
    body = text[opening + 1 : closing]
    inner = body.strip()
    if not _LATEX_SIGN.search(inner) or _SPACED_AMOUNT.fullmatch(inner):
        return False
    # A closing dollar is before no digit, and before no mark, which would make
    # it the opening one of the next formula.
    after = text[closing + 1 : closing + 9].lstrip()
    if text[closing + 1 : closing + 2].isdigit() or after.startswith(("^", "_")):
        return False
    # A mark alone may have a space on one side, as in ``$ ^{2}$``.
    return inner.startswith(("^", "_")) or body[:1].isspace() == body[-1:].isspace()


def _dollared(text: str) -> Iterator[Part]:
    """The pieces of ``text``: its formulas between dollars, and the rest."""
    dollars = [found.start() for found in _DOLLAR.finditer(text)]
    end = 0
    at = 0
    while at + 1 < len(dollars):
        opening, closing = dollars[at], dollars[at + 1]
        pair = _may_pair(text, opening, closing)
        formula = _formula(text[opening + 1 : closing]) if pair else None
        if formula is None:
            # The closing dollar may open the next formula.
            at += 1
            continue
        yield from _bare(text[end:opening])
        if formula == "opaque":
            yield Part(text[opening : closing + 1])
        else:
            yield from formula
        end = closing + 1
        at += 2
    yield from _bare(text[end:])


def _scanned(text: str) -> Iterator[Part]:
    """The pieces of ``text``: its formulas, and what is between them. A
    ``\\(…\\)`` that marks nothing stays as written."""
    end = 0
    opening = None
    for found in _ROUND.finditer(text):
        if found[0].endswith("("):
            opening = found.start()
            continue
        if opening is None:
            continue
        yield from _dollared(text[end:opening])
        formula = _formula(text[opening + 2 : found.start()])
        if isinstance(formula, list):
            yield from formula
        else:
            yield Part(text[opening : found.end()])
        end = found.end()
        opening = None
    yield from _dollared(text[end:])


def parts_of(pieces: Iterable[Part]) -> tuple[Part, ...]:
    """``pieces`` of a cell, as its tags give them, with the marks that their
    text writes, pieces printed alike joined. Empty if nothing is marked."""
    # Each run of pieces printed alike, with their texts.
    runs: list[tuple[Position | None, bool, list[str]]] = []
    for piece in pieces:
        if (piece.position or piece.struck) and piece.text.strip():
            inner = piece.text.strip().translate(_UNICODE)
            before = piece.text[: len(piece.text) - len(piece.text.lstrip())]
            after = piece.text[len(piece.text.rstrip()) :]
            split = [Part(before), replace(piece, text=inner), Part(after)]
        else:
            # Space alone is neither raised, lowered nor struck.
            split = list(_scanned(piece.text))
        for part in split:
            if not part.text:
                continue
            last = runs[-1] if runs else None
            if last and last[:2] == (part.position, part.struck):
                last[2].append(part.text)
            else:
                runs.append((part.position, part.struck, [part.text]))
    if not any(position or struck for position, struck, _ in runs):
        return ()
    return tuple(
        Part("".join(texts), position, struck) for position, struck, texts in runs
    )


_SIGNS = {"raised": "^", "lowered": "_"}


def written(parts: Sequence[Part]) -> str:
    """The text of ``parts``, with their marks said in plain characters."""
    text: list[str] = []
    struck = False
    for number, part in enumerate(parts):
        if part.struck != struck:
            text.append("~~")
            struck = part.struck
        if part.position is None:
            text.append(part.text)
            continue
        after = parts[number + 1].text[:1] if number + 1 < len(parts) else ""
        # Braces where the text could be read as ending elsewhere.
        braced = " " in part.text or (after.isdigit() and part.struck == struck)
        marked = f"{{{part.text}}}" if braced else part.text
        text.append(_SIGNS[part.position] + marked)
    if struck:
        text.append("~~")
    return "".join(text)


def unfootnoted(text: str, parts: Sequence[Part]) -> str:
    """``text`` without what stands raised at its end, as a label, a heading or a
    code is compared: ``Total^1`` is a ``Total``."""
    kept = len(parts)
    while kept and parts[kept - 1].position == "raised" and not parts[kept - 1].struck:
        kept -= 1
    return written(parts[:kept]).rstrip() if kept < len(parts) else text


# What can be nothing but a footnote's mark: stars, daggers and other such
# signs, one of the first three letters, and either, or a number, in brackets.
# Any other letter may be a unit.
_SIGN = r"[*†‡§#¶]{1,3}"
_NOTED = rf"(?:{_SIGN}|[0-9]{{1,2}}|[a-z])"
_NOTE = re.compile(
    rf"""(?: {_SIGN} (?:\s?,\s?{_SIGN})* | [abc]
    | \( \s? {_NOTED} (?:\s?,\s?{_NOTED})* \s? \)
    | \[ \s? {_NOTED} (?:\s?,\s?{_NOTED})* \s? \] )""",
    re.VERBOSE,
)
# A raised digit alone, which may be a note's number or a power.
_NOTE_DIGIT = re.compile("[1-9]")

# A cell that is a figure, with its signs, money and percent, and no words. No
# number is longer.
_FIGURE = re.compile(
    rf"""[(]? \s? [-+\u2212\u2013]? \s? (?:(?:{CURRENCY})\s?)? [-+\u2212\u2013]?
    [0-9] (?:[0-9.,'\u2019 \u00a0\u2009\u202f]* [0-9])?
    (?:\s?%)? (?:\s?(?:{CURRENCY}))? [)]? -? (?:\s?%)? (?:\s?(?:CR|DR|Cr|Dr)\.?)?""",
    re.VERBOSE,
)
_MAX_FIGURE = 40
# How a figure ends that a note's number can follow: in two decimals, or a
# group of three; and what else may stand after those.
_GROUPED_END = re.compile(
    rf"""(?: [0-9]\.[0-9]{{2}} | [0-9],[0-9]{{2}} | [1-9][0-9]{{0,2}}[.,][0-9]{{3}} )
    (?<![0-9][0-9]{{4}}) (?:\s?%)? (?:\s?(?:{CURRENCY}))? [)]?
    (?:\s?(?:CR|DR|Cr|Dr)\.?)? \Z""",
    re.VERBOSE,
)
# A group of thousands, without which a figure in brackets may be a factor.
_THOUSANDS = re.compile(r"[0-9],[0-9]{3}|[0-9]\.[0-9]{3},")
_STARS = frozenset("*†‡§")
# A star or a dagger typed after a figure. A text that starts with a star may be
# in bold.
_STARRED = re.compile(r"(?!\*)(.*[0-9][%)]?)\s?[*†‡§]{1,3}")


def _figure_shaped(text: str) -> bool:
    return len(text) <= _MAX_FIGURE and _FIGURE.fullmatch(text) is not None


def figure_of(
    text: str, parts: Sequence[Part], *, among_powers: bool = False
) -> str | None:
    """The text that a number may be read from in a cell of ``text`` and
    ``parts``: all of it where nothing is marked, what stands before a
    footnote's mark, and ``None`` where there is any doubt. ``among_powers``
    says that the cell's column shows powers or units, where a raised digit may
    be one."""
    if not parts:
        if _COMMAND.search(text):
            return None
        starred = text[-1:] in _STARS and _STARRED.fullmatch(text)
        return starred[1] if starred else text
    *rest, last = parts
    if last.position != "raised" or last.struck:
        return None
    if any(part.position or part.struck for part in rest):
        return None
    base = "".join(part.text for part in rest).rstrip()
    if not _figure_shaped(base.lstrip()):
        return None
    mark = last.text.strip()
    if _NOTE.fullmatch(mark):
        return base
    if among_powers or not _NOTE_DIGIT.fullmatch(mark) or not _GROUPED_END.search(base):
        return None
    return None if ")" in base and not _THOUSANDS.search(base) else base


# A raised text that may be an exponent.
_EXPONENT = re.compile(r"[-+\u2212]?[0-9]+|[nx]")
# A unit or a variable that takes a power, at the end of what comes before.
_UNIT_END = re.compile(r"(?<![A-Za-z])(?:mm|cm|km|dm|ft|in|yd|mi|[msxye])\Z")
_DIGIT_END = re.compile(r"[0-9)]\Z")
_YEAR_END = re.compile(r"(?<![0-9.,])(?:19|20)[0-9]{2}\Z")
# A power in a formula that stayed as written.
_POWER_IN_FORMULA = re.compile(r"\\times|10\^")


def shows_power(text: str, parts: Sequence[Part]) -> bool:
    """Whether a cell of ``text`` and ``parts`` shows a power or a unit with
    one: among such, a raised digit is not surely a footnote's number."""
    if not parts:
        return _POWER_IN_FORMULA.search(text) is not None
    before = ""  # Its end, which is all that is looked at.
    for number, part in enumerate(parts):
        raised = part.position == "raised" and not part.struck
        if raised and _EXPONENT.fullmatch(part.text):
            if _UNIT_END.search(before):
                return True
            # After a figure, unless it is that figure's note or a year's.
            after = _DIGIT_END.search(before) and not _YEAR_END.search(before)
            if after and (number + 1 < len(parts) or figure_of(text, parts) is None):
                return True
        before = (before + part.text)[-8:]
    return False


# A figure that says an amount: with decimals or a group, or of three digits.
_AMOUNT = re.compile(r"[0-9][.,][0-9]{2}|[0-9]{3}")
_YEAR = re.compile(r"(?:19|20)[0-9]{2}")


def states_amount(parts: Sequence[Part]) -> bool:
    """Whether a marked cell of ``parts`` states an amount, whether or not one
    can be read from it: such a cell heads no column."""
    base = "".join(part.text for part in parts if part.position is None).strip()
    return (
        _figure_shaped(base)
        and _AMOUNT.search(base) is not None
        and _YEAR.fullmatch(base) is None
    )
