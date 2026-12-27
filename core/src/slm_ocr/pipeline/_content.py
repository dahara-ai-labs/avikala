"""How many characters a PDF page's text could run to, told before it is read.

A page's characters have a limit, and PDFium says how many there are only once
it has read them, so they are bounded from what the page is drawn from. PDFium
writes the document again, plainly: unencrypted, each object on its own and a
table of where each one is. What the page refers to is found there, and its
streams are decoded and measured.

A character comes from the bytes of a string in the page's content, or in that of
a form, as often as the form is drawn. A font's map to Unicode can give several
characters for one code, and marked content can give other text in place of its
own (``ActualText``); both are counted at the longest the page has.
"""

# pypdfium2 ships no types for much of its helpers.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportUnknownArgumentType=false, reportUnknownVariableType=false

import base64
import re
import zlib
from collections.abc import Callable, Iterable, Iterator
from io import BytesIO
from typing import NamedTuple

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

# The most bytes of a page's streams that are decoded to measure them.
_MOST_BYTES = 64_000_000

# The most objects of a document whose pages are followed through it.
_MOST_ENTRIES = 400_000

# And of ASCII85, which is rare in content and slow to decode.
_MOST_ASCII85 = 8_000_000

# No name, list or map is this many references away, and no page this deep in
# the tree of pages.
_MOST_REFERENCES = 8
_MOST_LEVELS = 64

# The clock is read once in this many steps of decoding or measuring.
_EVERY = 1024

# A reference. Its numbers are short, so that a long run of digits, as a
# signature's, is passed over once.
_REF = re.compile(rb"(\d{1,10}) \d{1,5} R")
# No list holds another, so that a dictionary is searched in time in step with
# its length.
_FILTER = re.compile(
    rb"/Filter(?![A-Za-z0-9])\s*(\[[^\[\]]*\]|/[A-Za-z0-9]+|\d+ \d+ R)"
)
_PARAMETERS = re.compile(rb"/DecodeParms\s*(\d+ \d+ R|\[[^\[\]]*\])")
_PREDICTOR = re.compile(rb"/Predictor(?!\s+1(?!\d))")
_LATE_CHANGE = re.compile(rb"/EarlyChange\s+0")
_SUBTYPE = re.compile(rb"/Subtype\s*(/[A-Za-z0-9]+|\d+ \d+ R)")
_CONTENTS = re.compile(rb"/Contents\s*(\[[^\[\]]*\]|\d+ \d+ R)")
_KIDS = re.compile(rb"/Kids\s*(\[[^\[\]]*\]|\d+ \d+ R)")
_TO_UNICODE = re.compile(rb"/ToUnicode\s*(\d+) \d+ R")
# PDFium reads the digits of a map up to the first of anything else.
_HEX = re.compile(rb"<([0-9A-Fa-f\s]*)")
# What opens, closes and escapes a literal string, and a whole hexadecimal one,
# in which PDFium passes over what is no digit, ended or not.
_TOKENS = re.compile(rb"[()\\]|<[^<>()]*>?")
# The key ``ActualText``, any letter of which content may write as ``#`` and its
# number, and its value, after any space and comments.
_ACTUAL_TEXT = re.compile(
    b"/"
    + b"".join(b"(?:%c|#%02X)" % (letter, letter) for letter in b"ActualText")
    + rb"(?:\s|%[^\r\n]{0,1000}[\r\n])*(\d+ \d+ R|/[^\s()<>\[\]/%]*|(?=[(<]))",
    re.IGNORECASE,
)


class _Uncountable(Exception):  # noqa: N818 - not an error: the answer is no
    pass


class _Object(NamedTuple):
    head: bytes
    """The object, or the dictionary of one that is a stream."""

    data: bytes | None
    """A stream's, as it is in the file, encoded."""


class _Page(NamedTuple):
    number: int
    above: tuple[int, ...]
    """The nodes of the tree of pages that it is under."""


class _Copy:
    """The objects of a PDF as PDFium writes it."""

    def __init__(self, written: bytes, count: int, check: Callable[[], None]) -> None:
        self._written = written
        self.check = check
        self.left = _MOST_BYTES
        """The bytes that may still be decoded."""
        self._objects: dict[int, _Object] = {}
        table = int(written[written.rindex(b"startxref") + 9 :].split()[0])
        entries, _, trailer = written[table:].partition(b"trailer")
        size = re.search(rb"/Size\s+(\d+)", trailer)
        if not size or int(size[1]) > _MOST_ENTRIES:
            raise _Uncountable
        words = iter(entries.split()[1:])
        offsets: dict[int, int] = {}
        for first in words:
            for number in range(int(first), int(first) + int(next(words))):
                offset, _, kind = next(words), next(words), next(words)
                if kind == b"n":
                    offsets[number] = int(offset)
        order = sorted(offsets, key=offsets.__getitem__)
        ends = [*(offsets[number] for number in order[1:]), table]
        self._spans = {
            number: (offsets[number], end)
            for number, end in zip(order, ends, strict=True)
        }
        self.pages, self._nodes = self._tree(trailer)
        # A tree that PDFium reads another way cannot be followed.
        if len(self.pages) != count:
            raise _Uncountable

    def read(self, number: int) -> _Object:
        if (found := self._objects.get(number)) is None:
            start, end = self._spans[number]
            body = self._written[start:end]
            # A literal string of PDFium's writing holds no line break.
            if stream := re.search(rb">>\s*stream\r?\n", body):
                data = body[stream.end() : body.rindex(b"endstream")]
                data = data.removesuffix(b"\n").removesuffix(b"\r")
                found = _Object(body[: stream.start() + 2], data)
            else:
                found = _Object(body.partition(b"obj")[2], None)
            self._objects[number] = found
        return found

    def head(self, number: int) -> bytes:
        return self.read(number).head

    def _first(self, text: bytes, key: bytes) -> int:
        """The object that the reference after ``key`` in ``text`` names."""
        if not (found := re.search(key + _REF.pattern, text)):
            raise _Uncountable
        return int(found[1])

    def _tree(self, trailer: bytes) -> tuple[list[_Page], set[int]]:
        """The pages in order, and every node of their tree."""
        root = self._first(trailer, rb"/Root\s*")
        stack = [_Page(self._first(self.head(root), rb"/Pages\s*"), ())]
        pages: list[_Page] = []
        nodes: set[int] = set()
        while stack:
            self.check()
            node = stack.pop()
            if not (kids := _KIDS.search(self.head(node.number))):
                pages.append(node)
                nodes.add(node.number)
                continue
            if node.number in nodes:
                continue
            nodes.add(node.number)
            if len(node.above) >= _MOST_LEVELS:
                raise _Uncountable
            listed = kids[1]
            if found := _REF.fullmatch(listed):
                listed = self.head(int(found[1]))
            above = (*node.above, node.number)
            stack += [_Page(int(n[1]), above) for n in _REF.finditer(listed)][::-1]
        return pages, nodes

    def reached(self, page: _Page) -> list[int]:
        """Every object that ``page`` refers to, directly or through others,
        or takes from the nodes above it; other pages are not followed."""
        heads = map(self.head, (page.number, *page.above))
        queue = [int(n[1]) for head in heads for n in _REF.finditer(head)]
        found: dict[int, None] = {}
        while queue:
            self.check()
            number = queue.pop()
            if number in found or number in self._nodes or number not in self._spans:
                continue
            found[number] = None
            queue += [int(n[1]) for n in _REF.finditer(self.head(number))]
        return list(found)

    def _named(self, value: bytes) -> bytes:
        """``value``, or what it refers to, through any references."""
        for _ in range(_MOST_REFERENCES):
            if not (found := _REF.fullmatch(value)):
                return value
            # A name or a list of filters is short, and a stream is neither.
            head = self.head(int(found[1]))[:256]
            value = head.partition(b"endobj")[0].strip()
        raise _Uncountable

    def contents(self, page: _Page) -> Iterator[int]:
        """The streams that are the content of ``page``, each as often as it
        is."""
        # Every value under the key, so that the page's own is among them.
        for value in _CONTENTS.finditer(self.head(page.number)):
            for named in _REF.finditer(value[1]):
                if (number := int(named[1])) not in self._spans:
                    continue
                if self.read(number).data is not None:
                    yield number
                    continue
                for listed in _REF.finditer(self.head(number)):
                    self.check()
                    yield int(listed[1])

    def is_form(self, number: int) -> bool:
        head, data = self.read(number)
        return data is not None and any(
            self._named(value[1]) == b"/Form" for value in _SUBTYPE.finditer(head)
        )

    def maps(self, heads: Iterable[bytes]) -> set[int]:
        """The fonts' maps to Unicode that ``heads`` name."""
        found: set[int] = set()
        for head in heads:
            for named in _TO_UNICODE.finditer(head):
                if (number := int(named[1])) not in self._spans:
                    continue
                head_of, data = self.read(number)
                if data is not None:
                    found.add(number)
                elif _REF.fullmatch(head_of[:256].partition(b"endobj")[0].strip()):
                    raise _Uncountable
        return found

    def decoded(self, number: int) -> bytes:
        self.check()
        head, data = self.read(number)
        if data is None:
            raise _Uncountable
        filters = _FILTER.findall(head)
        # One in a dictionary inside this one could be taken for its own.
        if len(filters) > 1:
            raise _Uncountable
        # The dictionary, and what its parameters refer to.
        referred = {
            int(named[1])
            for value in _PARAMETERS.finditer(head)
            for named in _REF.finditer(value[1])
        }
        parameters = (head, *(self.head(n) for n in referred))
        # A predictor changes the bytes again.
        if any(map(_PREDICTOR.search, parameters)):
            raise _Uncountable
        value = self._named(filters[0]) if filters else b""
        for name in re.findall(rb"/([A-Za-z0-9]+)", value):
            self.check()
            if name in (b"FlateDecode", b"Fl"):
                inflate = zlib.decompressobj()
                data = inflate.decompress(data, self.left + 1)
            elif name in (b"LZWDecode", b"LZW"):
                early = 0 if any(map(_LATE_CHANGE.search, parameters)) else 1
                data = _lzw(data, early, self.left, self.check)
            elif name in (b"ASCII85Decode", b"A85") and len(data) <= _MOST_ASCII85:
                data = data.strip().removeprefix(b"<~").removesuffix(b"~>")
                data = base64.a85decode(data)
            elif name in (b"ASCIIHexDecode", b"AHx"):
                digits = b"".join(data.partition(b">")[0].split())
                data = bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode())
            elif name in (b"RunLengthDecode", b"RL"):
                data = _run_length(data, self.left, self.check)
            else:
                raise _Uncountable
            if len(data) > self.left:
                raise _Uncountable
        self.left -= len(data)
        return data


def _lzw(data: bytes, early: int, most: int, check: Callable[[], None]) -> bytes:
    out = bytearray()
    table = [bytes([value]) for value in range(256)] + [b"", b""]
    width, held, bits, previous = 9, 0, 0, b""
    for position, byte in enumerate(data):
        if position % _EVERY == 0:
            check()
        held, bits = held << 8 | byte, bits + 8
        while bits >= width:
            bits -= width
            code, held = held >> bits, held & ((1 << bits) - 1)
            if code == 256:
                del table[258:]
                width, previous = 9, b""
                continue
            if code == 257:
                return bytes(out)
            if code < len(table):
                entry = table[code]
            elif code == len(table) and previous:
                entry = previous + previous[:1]
            else:
                raise _Uncountable
            out += entry
            if len(out) > most:
                raise _Uncountable
            if previous and len(table) < 4096:
                table.append(previous + entry[:1])
            previous = entry
            if len(table) + early >= 1 << width and width < 12:
                width += 1
    return bytes(out)


def _run_length(data: bytes, most: int, check: Callable[[], None]) -> bytes:
    out = bytearray()
    at, runs = 0, 0
    while at < len(data) and data[at] != 128:
        if runs % _EVERY == 0:
            check()
        length, runs = data[at], runs + 1
        if length < 128:
            out += data[at + 1 : at + 2 + length]
            at += 2 + length
        else:
            out += data[at + 1 : at + 2] * (257 - length)
            at += 2
        if len(out) > most:
            raise _Uncountable
    return bytes(out)


def _strings(data: bytes, check: Callable[[], None], start: int = 0) -> Iterator[int]:
    """The bytes of each string in ``data`` from ``start``, or a few more: a
    parenthesis in a comment or in the data of a picture is read as one that
    opens a string."""
    depth, opened, escaped = 0, 0, -1
    for number, match in enumerate(_TOKENS.finditer(data, start)):
        if number % _EVERY == 0:
            check()
        at, token = match.start(), match[0]
        if at == escaped:
            continue
        if token == b"(":
            if depth == 0:
                opened = at + 1
            depth += 1
        elif token == b")":
            if depth:
                depth -= 1
                if depth == 0:
                    yield at - opened
        elif token == b"\\":
            if depth:
                escaped = at + 1
        elif depth == 0:
            yield len(token) // 2
    if depth:
        yield len(data) - opened


def _longest_mapping(copy: _Copy, heads: list[bytes]) -> int:
    """The most characters a font's map gives for one code."""
    longest = 1
    for number in copy.maps(heads):
        for count, found in enumerate(_HEX.finditer(copy.decoded(number))):
            if count % _EVERY == 0:
                copy.check()
            # Four digits are one character.
            longest = max(longest, (len(b"".join(found[1].split())) + 3) // 4)
    return longest


def _longest_replacement(copy: _Copy, heads: list[bytes], streams: list[bytes]) -> int:
    """The bytes of the longest ``ActualText``."""
    longest = 0
    referred: set[int] = set()
    for text in (*heads, *streams):
        copy.check()
        for found in _ACTUAL_TEXT.finditer(text):
            value = found[1]
            if value.startswith(b"/"):
                longest = max(longest, len(value))
            elif value:
                referred.add(int(value.split()[0]))
            else:
                strings = _strings(text, copy.check, found.end())
                longest = max(longest, next(strings, 0))
    for number in referred:
        strings = _strings(copy.head(number), copy.check)
        longest = max(longest, max(strings, default=0))
    return longest


def _within(copy: _Copy, index: int, texts: int, drawings: int, limit: int) -> bool:
    copy.left = _MOST_BYTES
    page = copy.pages[index]
    reached = copy.reached(page)
    heads = [copy.head(number) for number in (page.number, *page.above, *reached)]
    content = b"\n".join([copy.decoded(number) for number in copy.contents(page)])
    # Every form the page can reach, whether it draws it or not.
    forms = [copy.decoded(number) for number in reached if copy.is_form(number)]
    mapped = _longest_mapping(copy, heads)
    replaced = texts * _longest_replacement(copy, heads, [content, *forms])
    largest = max(map(len, forms), default=0)
    # Most pages have no more bytes than this, and need no closer look.
    if (len(content) + drawings * largest) * mapped + replaced <= limit:
        return True
    strings = sum(_strings(content, copy.check)) + drawings * max(
        (sum(_strings(form, copy.check)) for form in forms), default=0
    )
    return strings * mapped + replaced <= limit


def _written(pdf: pdfium.PdfDocument) -> bytes:
    """``pdf`` as PDFium writes it again."""
    out = BytesIO()
    pdf.save(out, flags=pdfium_raw.FPDF_REMOVE_SECURITY)
    return out.getvalue()


# What says that a PDF cannot be measured.
_UNREADABLE = (
    _Uncountable,
    pdfium.PdfiumError,
    IndexError,
    KeyError,
    StopIteration,
    ValueError,
    zlib.error,
)


class Content:
    """What the pages of one document are drawn from: the document as PDFium
    writes it again, made and read once, when first asked for."""

    def __init__(self) -> None:
        self._copy: _Copy | None = None
        self._tried = False

    def characters_within(
        self,
        pdf: pdfium.PdfDocument,
        index: int,
        *,
        texts: int,
        drawings: int,
        limit: int,
        check: Callable[[], None],
    ) -> bool:
        """Whether the text of the page at ``index`` of ``pdf`` runs to no more
        than ``limit`` characters; ``False`` too if that cannot be told. The
        page has ``texts`` text objects, and draws a form that has any
        ``drawings`` times. ``check`` is called as the work goes on, and may
        stop it. The caller holds PDFium's lock."""
        try:
            if not self._tried:
                # Once, also if it is stopped.
                self._tried = True
                self._copy = _Copy(_written(pdf), len(pdf), check)
            if self._copy is None:
                return False
            self._copy.check = check
            return _within(self._copy, index, texts, drawings, limit)
        except _UNREADABLE:
            return False
