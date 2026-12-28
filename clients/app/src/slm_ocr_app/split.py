"""A text cut into its parts: headings, tables, code and displayed formulas where
they stand, and the rest by its blank lines (C325).

Every line of the text is in one part, in order, so that nothing of it is lost:
a part keeps what was written of it in ``source``. The cuts are made line by
line, in time that grows with the length of the text whatever it holds, since a
recogniser can write anything.
"""

import re
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass

from slm_ocr.result import TextFormat


@dataclass(frozen=True)
class Paragraph:
    """Lines that stand together, between blank lines and other parts."""

    source: str


@dataclass(frozen=True)
class Heading:
    """A line that starts as a Markdown heading does."""

    source: str
    level: int
    text: str
    """Without its marks."""


@dataclass(frozen=True)
class Code:
    """A code block between fences."""

    source: str
    text: str
    """What is between the fences; the whole of the block where they say more
    than that it is code."""


@dataclass(frozen=True)
class Formula:
    """A formula set apart from the text."""

    source: str
    latex: str
    """What is between its delimiters, its lines as they are."""


@dataclass(frozen=True)
class TableText:
    """A table, from its first line to its end, as it is written."""

    source: str
    text_format: TextFormat


type Part = Paragraph | Heading | Code | Formula | TableText

_HEADING = re.compile(r"(#{1,6}) (?=\S)")
_OPENING_FENCE = re.compile(
    r"(?P<indent> {0,3})(?P<fence>`{3,}(?=[^`]*$)|~{3,})(?P<info>.*)"
)
_CLOSING_FENCE = re.compile(r" {0,3}(?P<fence>`{3,}|~{3,})[ \t]*")
_BLANK = re.compile(r"(?m)^[^\S\n]*$")

# A table's start or end tag, whatever its attributes: a `>` in a quoted value
# does not end it.
_TABLE_TAG = re.compile(
    r"""<(?P<closing>/?)table(?![a-z0-9-])(?:[^<>"']|"[^"]*"|'[^']*')*>""",
    re.IGNORECASE,
)
_TABLE_START = re.compile(r" {0,3}<table(?![a-z0-9-])", re.IGNORECASE)
# Another that follows on the same line.
_NEXT_TABLE = re.compile(r"[ \t]*(?P<table><table(?![a-z0-9-]))", re.IGNORECASE)

_PIPE = re.compile(r"(?<!\\)\|")
_DELIMITER = re.compile(r":?-+:?")

# How a formula set apart opens, and the mark that closes it: the first of its
# kind, so that an escaped character closes nothing.
_FORMULAS = {
    "$$": re.compile(r"\\.|(?P<close>\$\$)", re.DOTALL),
    "\\[": re.compile(r"\\\\|(?P<close>\\\])"),
}
_FORMULA_START = re.compile(r" {0,3}(?P<open>\$\$|\\\[)")


def _table_ends(text: str) -> dict[int, int]:
    """Where each table of ``text`` that is closed starts, and where it ends."""
    ends: dict[int, int] = {}
    starts: list[int] = []
    for tag in _TABLE_TAG.finditer(text):
        if not tag["closing"]:
            starts.append(tag.start())
        elif starts:
            ends[starts.pop()] = tag.end()
    return ends


def _fields(line: str) -> list[str]:
    """The cells of a line of a Markdown table, as ``read_table`` cuts them."""
    fields = _PIPE.split(line.strip())
    if len(fields) > 1 and not fields[0]:
        del fields[0]
    if len(fields) > 1 and not fields[-1].strip():
        del fields[-1]
    return [field.strip() for field in fields]


def _starts_markdown_table(lines: Sequence[str], at: int) -> bool:
    return (
        "|" in lines[at]
        and at + 1 < len(lines)
        and all(map(_DELIMITER.fullmatch, _fields(lines[at + 1])))
    )


class _Fences:
    """The lines of a text that can close a code block."""

    def __init__(self, lines: Sequence[str]) -> None:
        # For each mark, the lines that close, and the longest fence from each
        # of them on, so that a block that nothing closes is not looked for.
        self._lines: dict[str, list[int]] = {"`": [], "~": []}
        self._lengths: dict[str, list[int]] = {"`": [], "~": []}
        for number, line in enumerate(lines):
            if found := _CLOSING_FENCE.fullmatch(line):
                fence = found["fence"]
                self._lines[fence[0]].append(number)
                self._lengths[fence[0]].append(len(fence))
        self._longest = {mark: list(lengths) for mark, lengths in self._lengths.items()}
        for longest in self._longest.values():
            for at in range(len(longest) - 2, -1, -1):
                longest[at] = max(longest[at], longest[at + 1])

    def closing(self, fence: str, after: int) -> int | None:
        """The line after ``after`` that closes a block opened by ``fence``."""
        mark, length = fence[0], len(fence)
        lines, lengths = self._lines[mark], self._lengths[mark]
        at = bisect_left(lines, after + 1)
        if at == len(lines) or self._longest[mark][at] < length:
            return None
        while lengths[at] < length:
            at += 1
        return lines[at]


class _Closers:
    """Where the marks that close a formula are in a text."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._blank = [found.start() for found in _BLANK.finditer(text)]
        self._found: dict[str, list[int]] = {}

    def closing(self, opening: str, after: int) -> int | None:
        """Where the formula that ``opening`` opens ends, if the first mark that
        closes it, at or after ``after``, ends its line and no blank line lies
        between."""
        found = self._found.get(opening)
        if found is None:
            found = self._found[opening] = [
                match.start()
                for match in _FORMULAS[opening].finditer(self._text)
                if match["close"]
            ]
        at = bisect_left(found, after)
        if at == len(found):
            return None
        close = found[at]
        end = self._text.find("\n", close)
        rest = self._text[close + 2 : end if end >= 0 else len(self._text)]
        blank = bisect_left(self._blank, after)
        if rest.strip() or (blank < len(self._blank) and self._blank[blank] < close):
            return None
        return close


def split(text: str) -> list[Part]:
    """``text`` as its parts, in order."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)
    ends = _table_ends(text)
    fences = _Fences(lines)
    closers = _Closers(text)
    parts: list[Part] = []
    paragraph: list[str] = []

    def close() -> None:
        if paragraph:
            parts.append(Paragraph("\n".join(paragraph)))
            paragraph.clear()

    number = 0
    while number < len(lines):
        line = lines[number]
        if not line.strip():
            close()
            number += 1
            continue
        if found := _HEADING.match(line):
            close()
            parts.append(Heading(line, len(found[1]), line[found.end() :]))
            number += 1
            continue
        if (found := _OPENING_FENCE.fullmatch(line)) and (
            last := fences.closing(found["fence"], number)
        ) is not None:
            close()
            source = "\n".join(lines[number : last + 1])
            plain = (
                not found["indent"]
                and not found["info"].strip()
                and found["fence"] == "```"
                and lines[last].rstrip() == "```"
            )
            inner = "\n".join(lines[number + 1 : last])
            parts.append(Code(source, inner if plain else source))
            number = last + 1
            continue
        if found := _TABLE_START.match(line):
            start = offsets[number] + found.end() - len("<table")
            if end := ends.get(start):
                close()
                begun = offsets[number]
                # Those that follow one another are taken here, so that the rest
                # of a line is not copied for each.
                while True:
                    parts.append(TableText(text[begun:end], TextFormat.HTML))
                    follows = _NEXT_TABLE.match(text, end)
                    if not follows:
                        break
                    later = ends.get(follows.start("table"))
                    if not later:
                        break
                    begun, end = follows.start("table"), later
                while offsets[number + 1] <= end:
                    number += 1
                # What follows the table on its last line is read as a line.
                rest = lines[number][end - offsets[number] :]
                if rest.strip():
                    lines[number] = rest.lstrip(" \t")
                    offsets[number] = offsets[number + 1] - len(lines[number]) - 1
                else:
                    number += 1
                continue
        if found := _FORMULA_START.match(line):
            start = offsets[number] + found.end()
            ending = closers.closing(found["open"], start)
            if ending is not None and text[start:ending].strip():
                close()
                first = number
                while offsets[number + 1] <= ending + 2:
                    number += 1
                number += 1
                source = "\n".join(lines[first:number])
                parts.append(Formula(source, text[start:ending]))
                continue
        if _starts_markdown_table(lines, number):
            close()
            last = number + 2
            while last < len(lines) and "|" in lines[last]:
                last += 1
            parts.append(TableText("\n".join(lines[number:last]), TextFormat.MARKDOWN))
            number = last
            continue
        paragraph.append(line)
        number += 1
    close()
    return parts
