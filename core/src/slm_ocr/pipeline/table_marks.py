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
_ROUND = re.compile(r"\\\(([^\n]*?)\\\)")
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


def _scanned(text: str) -> Iterator[Part]:
    """The pieces of ``text``: its formulas, and what is between them."""
    text = _ROUND.sub(r"$\1$", text)
    dollars = [found.start() for found in _DOLLAR.finditer(text)]
    end = 0
    at = 0
    while at + 1 < len(dollars):
        opening, closing = dollars[at], dollars[at + 1]
        formula = _formula(text[opening + 1 : closing])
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


def parts_of(pieces: Iterable[Part]) -> tuple[Part, ...]:
    """``pieces`` of a cell, as its tags give them, with the marks that their
    text writes, pieces printed alike joined. Empty if nothing is marked."""
    found: list[Part] = []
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
            last = found[-1] if found else None
            if last and (last.position, last.struck) == (part.position, part.struck):
                found[-1] = replace(last, text=last.text + part.text)
            else:
                found.append(part)
    if not any(part.position or part.struck for part in found):
        return ()
    return tuple(found)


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


# A footnote's mark: stars, daggers or a letter, or a list of them, which stands
# after any figure, and numbers, which after a whole number may be a power.
_SIGN = r"(?:\*{1,3}|[†‡§]|[a-h])"
_SIGN_MARK = re.compile(rf"{_SIGN}(?:\s?,\s?{_SIGN})*")
_NUMBER_MARK = re.compile(r"[1-9][0-9]?(?:\s?,\s?[1-9][0-9]?)*")
_FIGURE_END = re.compile(r"[0-9](?:\s?[%)])*\Z")
_SEPARATED_END = re.compile(r"[0-9][.,][0-9]+(?:\s?[%)])*\Z")
# A star or a dagger typed after a figure. A text that starts with a star may be
# in bold.
_STARS = frozenset("*†‡§")
_STARRED = re.compile(r"(?!\*)(.*[0-9][%)]?)\s?[*†‡§]{1,3}")


def unfootnoted(text: str, parts: Sequence[Part]) -> str:
    """``text`` without what stands raised at its end, as a label, a heading or a
    code is compared: ``Total^1`` is a ``Total``."""
    kept = list(parts)
    while kept and kept[-1].position == "raised" and not kept[-1].struck:
        del kept[-1]
    return written(kept).rstrip() if len(kept) < len(parts) else text


def figure_of(text: str, parts: Sequence[Part]) -> str | None:
    """The text that a number may be read from in a cell of ``text`` and
    ``parts``: all of it where nothing is marked, what stands before a
    footnote's mark, and ``None`` where there is doubt: a power, lowered or
    struck text, or a formula."""
    if not parts:
        if _COMMAND.search(text):
            return None
        starred = text[-1:] in _STARS and _STARRED.fullmatch(text)
        return starred[1] if starred else text
    marks: list[str] = []
    rest = list(parts)
    while rest and rest[-1].position == "raised" and not rest[-1].struck:
        marks.append(rest.pop().text.strip())
    if not marks or any(part.position or part.struck for part in rest):
        return None
    base = "".join(part.text for part in rest).rstrip()
    if all(map(_SIGN_MARK.fullmatch, marks)) and _FIGURE_END.search(base):
        return base
    if all(map(_NUMBER_MARK.fullmatch, marks)) and _SEPARATED_END.search(base):
        return base
    return None
