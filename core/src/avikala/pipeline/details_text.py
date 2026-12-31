"""The text of a result, made ready to be searched for details.

A document's text is a stranger's: control and direction characters are taken
out before anything is matched or given back, and what one element or one line
holds is bounded.
"""

import html
import re

from avikala.pipeline.digits import ascii_digits

MAX_ELEMENT_CHARACTERS = 200_000
MAX_LINE_CHARACTERS = 20_000

# Control characters, characters that change the direction or the form of text
# without being seen, and halves of a pair, which no encoding takes.
_UNSEEN = (
    (0x00, 0x08),
    (0x0B, 0x0C),
    (0x0E, 0x1F),
    (0x7F, 0x9F),
    (0xAD, 0xAD),
    (0x600, 0x605),
    (0x61C, 0x61C),
    (0x6DD, 0x6DD),
    (0x70F, 0x70F),
    (0x890, 0x891),
    (0x8E2, 0x8E2),
    (0x180E, 0x180E),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0xD800, 0xDFFF),
    (0xFEFF, 0xFEFF),
    (0xFFF9, 0xFFFB),
    (0x110BD, 0x110BD),
    (0x110CD, 0x110CD),
    (0x13430, 0x1343F),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE007F),
)
# A letter with a dot below written as one, in Devanagari and Bengali, is the
# letter and the dot.
_WITH_DOT = {
    **{
        0x958 + at: base + "\u093c"
        for at, base in enumerate("\u0915\u0916\u0917\u091c\u0921\u0922\u092b\u092f")
    },
    0x9DC: "\u09a1\u09bc",
    0x9DD: "\u09a2\u09bc",
    0x9DF: "\u09af\u09bc",
}


def _plain() -> dict[int, str | None]:
    """What each character that is not kept as it is becomes."""
    table: dict[int, str | None] = {
        code: None for first, last in _UNSEEN for code in range(first, last + 1)
    }
    spaces = (0x09, 0xA0, *range(0x2000, 0x200B), 0x202F, 0x205F, 0x3000)
    table.update(dict.fromkeys(spaces, " "))
    table.update(dict.fromkeys((0x0D, 0x2028, 0x2029), "\n"))
    # Hyphens, the short dash and the minus sign, the fraction's stroke, and curly
    # apostrophes. A long dash stays one: it is punctuation, never part of a code.
    table.update(dict.fromkeys((*range(0x2010, 0x2014), 0x2212), "-"))
    table.update(dict.fromkeys((0x2015, 0x2E3A, 0x2E3B), "\u2014"))
    table.update({0x2044: "/", 0x2018: "'", 0x2019: "'"})
    table.update(_WITH_DOT)
    return table


_PLAIN = _plain()


def fold(text: str) -> str:
    """``text`` without what is not seen, its spaces and dashes plain, and the
    letters that Unicode writes in two ways written in one of them."""
    text = text.translate(_PLAIN)
    return text.replace("\u09c7\u09be", "\u09cb").replace("\u09c7\u09d7", "\u09cc")


# Struck out text is no longer stated. Each pattern is bounded, so that none
# takes time that grows with the square of the text.
_STRUCK = re.compile(
    r"~~[^~\n]{1,200}~~|<(s|del|strike)>[^<]{0,500}</\1>", re.IGNORECASE
)
# A raised ordinal, as a recogniser writes it in LaTeX or HTML.
_ORDINAL = re.compile(
    r"\$? ?\^ ?\{?(?:\\text\{)?(st|nd|rd|th)\}{0,2} ?\$?|<sup>(st|nd|rd|th)</sup>"
)
_RAISED_DIGITS = re.compile(r"<sup>([0-9]{1,3})</sup>")
# A sign that Markdown takes for its own, written so that it stands for itself.
_ESCAPED = re.compile(r"\\([.\-()\[\]#*_+!])")
_ROW_END = re.compile(r"</tr>|</p>|</li>|<br ?/?>", re.IGNORECASE)
_CELL_END = re.compile(r"</t[dh]>", re.IGNORECASE)
# A number of several groups wrapped after a hyphen, as ``978-68-00232-03- 2``:
# the break is a new line, or a space in a table's cell. A date that starts with
# its year is none.
_WRAPPED = re.compile(
    r"(?<![0-9A-Za-z.,/\-])"
    r"((?!(?:1[89]|20)[0-9]{2}-)[0-9]{3,19}-(?:[0-9]{1,19}-){2,8})[ \n](?=[0-9])"
)
# The elements of HTML that a reader writes, and no other word after a ``<``:
# ``age<limit`` and ``<asha@namuna.example>`` are text.
_TAG = re.compile(
    r"</?(?:table|thead|tbody|tfoot|tr|td|th|caption|colgroup|col|br|p|div|span|sup"
    r"|sub|b|i|u|s|em|strong|del|strike|ul|ol|li|h[1-6]|a|img|hr|code|pre|font"
    r"|center|small|big|blockquote|figure|figcaption|mark|math)(?=[\s/>])"
    r"""(?:\s(?:"[^"<>]{0,500}"|'[^'<>]{0,500}'|[^<>"']){0,500})?/?>"""
    r"|<!--(?:(?!<!--|-->).){0,500}-->",
    re.IGNORECASE,
)


def unmarked(text: str) -> str:
    """A piece of text without the signs of its markup: struck text, the signs
    of emphasis, an escape's and a raised ordinal's. A raised number stands apart
    from what is beside it."""
    if "~~" in text or "<" in text:
        text = _STRUCK.sub(" ", text)
    if "^" in text or "<sup>" in text:
        text = _ORDINAL.sub(lambda found: found[1] or found[2], text)
        text = _RAISED_DIGITS.sub(r" \1 ", text)
    if "\\" in text:
        text = _ESCAPED.sub(r"\1", text)
    if "**" in text or "__" in text:
        text = text.replace("**", "").replace("__", "")
    return text


def lines_of(text: str, *, markup: bool) -> tuple[list[str], bool]:
    """The lines of an element's ``text``, ready to be searched, and whether
    something past a bound was left out. With ``markup``, as of a table that
    could not be read or a page read whole, HTML is taken as its rows."""
    whole = len(text) <= MAX_ELEMENT_CHARACTERS
    text = unmarked(fold(text[:MAX_ELEMENT_CHARACTERS]))
    if markup and "<" in text:
        text = _CELL_END.sub(" | ", _ROW_END.sub("\n", text))
        text = _TAG.sub("", text)
    if "&" in text:
        # After the tags, so that ``&lt;`` stays the sign it stands for; folded
        # again, as an entity can name a character that is not seen.
        text = fold(html.unescape(text))
    lines: list[str] = []
    if "- " in text or "-\n" in text:
        text = _WRAPPED.sub(r"\1", text)
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        whole = whole and len(line) <= MAX_LINE_CHARACTERS
        lines.append(line[:MAX_LINE_CHARACTERS])
    return lines, not whole


def code_lines(text: str) -> tuple[list[str], bool]:
    """The lines of a piece of code as they stand, indents and all, and whether
    something past a bound was left out."""
    whole = len(text) <= MAX_ELEMENT_CHARACTERS
    held = fold(text[:MAX_ELEMENT_CHARACTERS]).split("\n")
    lines = [one for one in held if one.strip()]
    whole = whole and all(len(one) <= MAX_LINE_CHARACTERS for one in lines)
    return [one[:MAX_LINE_CHARACTERS] for one in lines], not whole


def searchable(line: str) -> str:
    """``line``, a character for a character, with its digits ``0`` to ``9``."""
    return ascii_digits(line)
