"""Table HTML reduced to an allow-list: the part of C28 that keeps a
recogniser's table from carrying anything but a table.

What comes out is built here from the tags of the allow-list and escaped text,
so nothing of the answer reaches it unchecked. It starts with ``<table>`` and
has no blank line, so a Markdown reader takes all of it as one block of HTML.

Some elements, ``<title>`` and ``<textarea>`` among them, have content that an
HTML parser reads as text up to their end tag, and so would take the rest of a
table with them. Their tags are removed before it reads them.
"""

import re
from collections import Counter
from html import escape
from html.parser import HTMLParser

_TABLE_TAGS = frozenset(
    {"table", "caption", "colgroup", "col", "thead", "tbody", "tfoot", "tr", "th", "td"}
)
_SPANS = ("colspan", "rowspan")
# Elements whose content is code, not text. Of any other dropped tag, the text
# inside stays.
_DROPPED_WITH_CONTENT = frozenset({"script", "style"})
# Dropped tags that part one word from the next. The first two have no end tag.
_VOID_SEPARATORS = frozenset({"br", "hr"})
_SEPARATORS = _VOID_SEPARATORS | frozenset(
    {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6"}
)
# Tags that are kept inside a table, with no attributes: they raise, lower or
# strike out their text, which would else be part of the figure beside it (C28).
_MARKS = {"sup": "sup", "sub": "sub", "s": "s", "del": "del", "strike": "s"}
_MARK_TAG = re.compile("</?(?:sup|sub|s|del)>")

# A pair of them that holds nothing but space and breaks.
_EMPTY_MARK = re.compile("<(sup|sub|s|del)>([ \t\n\r\f\x00\x01]*)</\\1>")

# Where a dropped tag stood, until it is known what stands on either side. The
# text of the document is rid of both before.
_PARTED, _EMPTIED = "\x00", "\x01"
_GAP = re.compile("[ \t\n\r\f\x00\x01]+")

# What follows a tag's name, up to its end.
_REST_OF_TAG = r"""(?:\s(?:"[^"]*"|'[^']*'|[^<>"'])*)? /?>"""

# The tags of the elements, other than the two dropped with their content, whose
# content the parser would read as text.
_TEXT_CONTENT_TAG = re.compile(
    rf"</?(?:title|textarea|plaintext|xmp|iframe|noembed|noframes){_REST_OF_TAG}",
    re.I | re.X,
)

MAX_REFERENCE_DIGITS = 640
"""A numbered character reference with more digits is text. No character needs
so many, and Python can be set to convert no fewer."""

# The ``&`` of a reference past that.
_LONG_REFERENCE = re.compile(
    rf"&(?=#(?:[0-9]{{{MAX_REFERENCE_DIGITS + 1}}}"
    rf"|[xX][0-9a-fA-F]{{{MAX_REFERENCE_DIGITS + 1}}}))"
)

# A `<` that does not open a tag, or a comment, declaration or processing
# instruction that ends. It is printed text, as in `p<n`, which the parser would
# otherwise read as a tag. The search for an end stops at the next comment or
# `<`, so it stays linear.
_LONE_LESS_THAN = re.compile(
    rf"""<(?!
        /?[A-Za-z][A-Za-z0-9:-]* {_REST_OF_TAG}
        | !--(?=(?:(?!<!--).)*?-->)
        | (?:!DOCTYPE\b|!\[|\?) [^<>]*>
    )""",
    re.I | re.S | re.X,
)

# A caption and its text, in what is written here, where any other `<` is a tag's.
_CAPTION = re.compile(f"<caption>(?:[^<]|{_MARK_TAG.pattern})*</caption>")
# The first of these after a table's own start tag says whether it has a caption.
_CAPTION_OR_TABLE = re.compile("<caption>|</?table>")


class _Table(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.written: list[str] = []
        self._open: list[str] = []
        # How many of each are in `_open`.
        self._open_count: Counter[str] = Counter()
        # The mark tags that are written and open, outermost first, and how
        # often each is open in the answer. One is not written inside itself.
        self._marked: list[str] = []
        self._depth: Counter[str] = Counter()
        self._dropping = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROPPED_WITH_CONTENT:
            # The parser reads no tag inside one, up to its end tag.
            self._dropping = True
            return
        if tag in _SEPARATORS:
            self.written.append(_PARTED)
        if name := _MARKS.get(tag):
            if not self._depth[name]:
                self._marked.append(name)
                self.written.append(f"<{name}>")
            self._depth[name] += 1
        if tag not in _TABLE_TAGS:
            return
        self._end_marks()
        spans = ""
        if tag in ("th", "td"):
            given = dict(attrs)
            spans = "".join(
                f' {name}="{value}"'
                for name in _SPANS
                if (value := given.get(name)) and re.fullmatch("[0-9]{1,4}", value)
            )
        self.written.append(f"<{tag}{spans}>")
        if tag != "col":  # It has no end tag.
            self._open.append(tag)
            self._open_count[tag] += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROPPED_WITH_CONTENT:
            self._dropping = False
            return
        if tag in _SEPARATORS - _VOID_SEPARATORS:
            self.written.append(_PARTED)
        if (name := _MARKS.get(tag)) and self._depth[name]:
            self._depth[name] -= 1
            if not self._depth[name]:
                self._end_marks(name)
        if tag in _TABLE_TAGS:
            self._end_marks()
        if self._open_count[tag]:
            while (inner := self._open.pop()) != tag:
                self._open_count[inner] -= 1
                self.written.append(f"</{inner}>")
            self._open_count[tag] -= 1
            self.written.append(f"</{tag}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # HTML takes ``<sup/>`` for a start tag, and what follows for raised.
        if tag in _MARKS:
            self.handle_starttag(tag, attrs)
        else:
            super().handle_startendtag(tag, attrs)

    def handle_data(self, data: str) -> None:
        if not self._dropping:
            data = data.replace(_PARTED, " ").replace(_EMPTIED, " ")
            self.written.append(escape(data, quote=False))

    def _end_marks(self, up_to: str | None = None) -> None:
        """Close the open mark tags: all of them, or down to ``up_to``. None of
        them goes on past a cell."""
        while self._marked:
            name = self._marked.pop()
            self._depth[name] = 0
            self.written.append(f"</{name}>")
            if name == up_to:
                return

    def close(self) -> None:
        super().close()
        self._end_marks()
        self.written += (f"</{tag}>" for tag in reversed(self._open))


def keeping_digits_apart(gap: re.Match[str]) -> str:
    """``gap``, a run of spaces and breaks, as a line break if it breaks a line
    between two digits, so that ``12<br>500`` is not read as ``12500``."""
    found, text = gap[0], gap.string
    # An emptied pair of mark tags parts only what it stands directly between.
    broken = any(mark in found for mark in "\n\r\f\x00") or not found.strip("\x01")
    before = text[gap.start() - 1 : gap.start()]
    after = text[gap.end() : gap.end() + 1]
    if broken and before.isdigit() and after.isdigit():
        return "\n"
    return found.replace(_PARTED, " ").replace(_EMPTIED, "")


def reduce_table_html(html: str) -> str:
    """``html`` as a table of nothing but the allow-listed tags, the ``colspan``
    and ``rowspan`` of a cell, the tags that mark text, and text. Empty if it
    holds no table tag and no text."""
    parser = _Table()
    html = _LONG_REFERENCE.sub("&amp;", html)
    parser.feed(_LONE_LESS_THAN.sub("&lt;", _TEXT_CONTENT_TAG.sub("", html)))
    parser.close()
    written = "".join(parser.written)
    emptied = 1
    while emptied:  # A pair may have held only another.
        written, emptied = _EMPTY_MARK.subn("\x01\\2\x01", written)
    written = _GAP.sub(keeping_digits_apart, written)
    # A character reference can have made a carriage return.
    written = written.replace("\r", "\n")
    written = re.sub(r"\n\s*\n", "\n", written).strip()
    if not written:
        return ""
    before, opening, rest = written.partition("<table>")
    if opening and "<" not in _MARK_TAG.sub("", _CAPTION.sub("", before)):
        return opening + _captioned(rest, before)
    # Text alone, or rows, a nested table's among them, with no table around.
    if "<" not in _MARK_TAG.sub("", written):
        written = f"<tr><td>{written}</td></tr>"
    return f"<table>{written}</table>"


def _captioned(rest: str, ahead: str) -> str:
    """``rest`` of a table, after its start tag, with the text written ``ahead``
    of the table in its caption. Left ahead of it, it would be read as
    Markdown."""
    parts = (part.strip() for part in re.split("</?caption>", ahead))
    text = " ".join(filter(None, parts))
    if not text:
        return rest
    found = _CAPTION_OR_TABLE.search(rest)
    if found and found[0] == "<caption>":
        return f"{rest[: found.end()]}{text} {rest[found.end() :]}"
    return f"<caption>{text}</caption>{rest}"
