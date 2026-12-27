"""Drawing the failure set's pages: a small PDF writer, tables, and what turns a
page into a scan.

The PDFs name three of the fourteen standard fonts and embed none, so no font
file is added to the repository; their bytes are the same on every run and every
system. A scan is that PDF rendered by PDFium and saved as a PNG, so its pixels
can change with the versions of PDFium and Pillow that ``uv.lock`` pins.

Coordinates here are in points from the top left of the page, as a reader sees
it.
"""

import hashlib
import math
from collections.abc import Generator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from io import BytesIO

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageDraw

from slm_ocr_bench.failures.answers import Box

WIDTH, HEIGHT = 595, 842
"""A4 in points."""

SCAN_DPI = 150

_FONTS = {"regular": "Helvetica", "bold": "Helvetica-Bold", "italic": "Times-Italic"}


@dataclass(frozen=True)
class Passage:
    """Words that were drawn: the text they make, and where."""

    page: int
    text: str
    objects: tuple[int, ...]
    """The page's text objects that drew it, counted from 0."""


@dataclass(frozen=True)
class Cell:
    """A cell of a table: its lines of words, and how far it reaches."""

    lines: tuple[str, ...]
    across: int = 1
    down: int = 1

    @property
    def text(self) -> str:
        return " ".join(self.lines)


@dataclass(frozen=True)
class TableRow:
    cells: tuple[str, ...]
    """One for each column; where a merged cell reaches, its text."""

    covered: tuple[int, ...]
    """The columns that a merged cell reaches into."""

    passage: Passage
    """The words the row itself draws."""


def _literal(words: str) -> str:
    """``words`` as a PDF string in the fonts' WinAnsi encoding, which holds the
    Latin letters of western Europe and no other script."""
    out: list[str] = []
    for byte in words.encode("cp1252"):
        if byte in b"()\\":
            out.append(f"\\{chr(byte)}")
        elif 32 <= byte < 127:
            out.append(chr(byte))
        else:
            out.append(f"\\{byte:03o}")
    return "".join(out)


def _number(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


@dataclass
class Sheet:
    """One page being drawn."""

    number: int
    broken: bool = False
    """The page is written as something that is no page, so that it cannot be
    loaded. What is drawn on it is lost."""

    operations: list[str] = field(default_factory=list[str])
    texts: int = 0
    _origin: float = HEIGHT

    def text(
        self,
        x: float,
        y: float,
        words: str,
        size: float = 10,
        *,
        font: str = "regular",
        grey: float = 0,
    ) -> Passage:
        """A line of words, its baseline starting ``y`` points down the page."""
        self.operations.append(
            f"BT /{font} {_number(size)} Tf {_number(grey)} g "
            f"1 0 0 1 {_number(x)} {_number(self._origin - y)} Tm "
            f"({_literal(words)}) Tj ET\n"
        )
        self.texts += 1
        return Passage(self.number, words, (self.texts - 1,))

    def paragraph(
        self,
        x: float,
        y: float,
        lines: Sequence[str],
        size: float = 10,
        *,
        leading: float | None = None,
        font: str = "regular",
    ) -> Passage:
        """Lines of words, one under the other."""
        step = leading if leading is not None else size * 1.35
        drawn = [
            self.text(x, y + step * row, line, size, font=font)
            for row, line in enumerate(lines)
        ]
        return joined(drawn)

    def line(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        *,
        width: float = 0.6,
        grey: float = 0,
    ) -> None:
        self.operations.append(
            f"{_number(width)} w {_number(grey)} G {_number(x0)} "
            f"{_number(self._origin - y0)} m {_number(x1)} "
            f"{_number(self._origin - y1)} l S\n"
        )

    def rectangle(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        grey: float = 0,
        fill: float | None = None,
        line: float = 0.6,
    ) -> None:
        box = (
            f"{_number(x)} {_number(self._origin - y - height)} "
            f"{_number(width)} {_number(height)} re"
        )
        if fill is None:
            self.operations.append(f"{_number(line)} w {_number(grey)} G {box} S\n")
        else:
            self.operations.append(f"{_number(fill)} g {box} f\n")

    @contextmanager
    def turned(self, x: float, y: float, degrees: float) -> Generator[None]:
        """What is drawn inside turns ``degrees`` anticlockwise about (x, y),
        which is its point (0, 0)."""
        angle = math.radians(degrees)
        cos, sin = math.cos(angle), math.sin(angle)
        self.operations.append(
            f"q {_number(cos)} {_number(sin)} {_number(-sin)} {_number(cos)} "
            f"{_number(x)} {_number(HEIGHT - y)} cm\n"
        )
        self._origin = 0
        try:
            yield
        finally:
            self._origin = HEIGHT
            self.operations.append("Q\n")

    def table(
        self,
        x: float,
        y: float,
        widths: Sequence[float],
        rows: Sequence[Sequence[Cell | str]],
        *,
        row_height: float = 18,
        size: float = 9,
    ) -> list[TableRow]:
        """A ruled table, its top left at (x, y). Each row holds its cells from
        the left, without those that a cell above reaches down into."""
        columns = len(widths)
        lefts = [x + sum(widths[:column]) for column in range(columns + 1)]
        reached: dict[tuple[int, int], str] = {}
        drawn: list[TableRow] = []
        for number, row in enumerate(rows):
            texts = [""] * columns
            covered: list[int] = []
            own: list[Passage] = []
            waiting = iter(row)
            column = 0
            while column < columns:
                if (number, column) in reached:
                    texts[column] = reached[number, column]
                    covered.append(column)
                    column += 1
                    continue
                given = next(waiting)
                cell = Cell((given,)) if isinstance(given, str) else given
                top = y + row_height * number
                # The capitals stand in the middle of a row, so that no rule
                # runs through a descender.
                baseline = top + (row_height + 0.7 * size) / 2
                self.rectangle(
                    lefts[column],
                    top,
                    lefts[column + cell.across] - lefts[column],
                    row_height * cell.down,
                )
                own += [
                    self.text(lefts[column] + 4, baseline + 11 * line, words, size)
                    for line, words in enumerate(cell.lines)
                    if words
                ]
                for down in range(cell.down):
                    for across in range(cell.across):
                        if down or across:
                            reached[number + down, column + across] = cell.text
                texts[column] = cell.text
                column += 1
            drawn.append(TableRow(tuple(texts), tuple(covered), joined(own)))
        return drawn


def joined(passages: Sequence[Passage]) -> Passage:
    """Passages of one page as one."""
    return Passage(
        passages[0].page,
        " ".join(passage.text for passage in passages),
        tuple(index for passage in passages for index in passage.objects),
    )


def pdf(sheets: Sequence[Sheet]) -> bytes:
    """A PDF of ``sheets``, the same bytes on every run."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]

    def add(content: bytes) -> int:
        objects.append(content)
        return len(objects)

    fonts = " ".join(
        f"/{name} "
        + str(
            add(
                f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} "
                "/Encoding /WinAnsiEncoding >>".encode()
            )
        )
        + " 0 R"
        for name, base in _FONTS.items()
    )
    kids: list[int] = []
    for sheet in sheets:
        if sheet.broken:
            kids.append(add(b"null"))
            continue
        content = "".join(sheet.operations).encode("ascii")
        stream = add(
            f"<< /Length {len(content)} >>\nstream\n".encode()
            + content
            + b"\nendstream"
        )
        kids.append(
            add(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDTH} {HEIGHT}] "
                f"/Resources << /Font << {fonts} >> >> "
                f"/Contents {stream} 0 R >>".encode()
            )
        )
    references = " ".join(f"{kid} 0 R" for kid in kids)
    objects[1] = f"<< /Type /Pages /Kids [{references}] /Count {len(kids)} >>".encode()
    out = BytesIO()
    out.write(b"%PDF-1.7\n")
    offsets: list[int] = []
    for number, content in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + content + b"\nendobj\n")
    table = out.tell()
    size = len(objects) + 1
    out.write(f"xref\n0 {size}\n0000000000 65535 f \n".encode())
    out.write("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode())
    out.write(f"trailer\n<< /Size {size} /Root 1 0 R >>\n".encode())
    out.write(f"startxref\n{table}\n%%EOF\n".encode())
    return out.getvalue()


def text_boxes(data: bytes, sheets: Sequence[Sheet]) -> list[list[Box]]:
    """For each page, the box of each of its text objects as fractions of the
    page from its top left, as PDFium places them."""
    pages: list[list[Box]] = []
    with closing(pdfium.PdfDocument(data)) as document:
        for index, sheet in enumerate(sheets):
            if sheet.broken:
                pages.append([])
                continue
            boxes: list[Box] = []
            with closing(document[index]) as page:
                for drawn in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT]):
                    left, bottom, right, top = drawn.get_bounds()
                    boxes.append(
                        (
                            left / WIDTH,
                            1 - top / HEIGHT,
                            right / WIDTH,
                            1 - bottom / HEIGHT,
                        )
                    )
            pages.append(boxes)
    return pages


def around(boxes: Sequence[Box]) -> Box:
    """The smallest box that holds ``boxes``, kept on the page."""
    return (
        max(0.0, min(box[0] for box in boxes)),
        max(0.0, min(box[1] for box in boxes)),
        min(1.0, max(box[2] for box in boxes)),
        min(1.0, max(box[3] for box in boxes)),
    )


@dataclass(frozen=True)
class Scan:
    """How a page was scanned: turned a right angle and then tilted, both
    clockwise, and with or without dirt."""

    turn: int = 0
    tilt: float = 0
    dirt: bool = False

    def __post_init__(self) -> None:
        if self.turn not in (0, 90, 180, 270):
            raise ValueError(f"a page turns by a right angle, not by {self.turn}")

    def _size(self) -> tuple[int, int]:
        width, height = (math.ceil(side * SCAN_DPI / 72) for side in (WIDTH, HEIGHT))
        return (height, width) if self.turn in (90, 270) else (width, height)

    def moved(self, box: Box) -> Box:
        """Where ``box`` of the page stands on its scan."""
        x0, y0, x1, y1 = box
        match self.turn:
            case 90:
                x0, y0, x1, y1 = 1 - y1, x0, 1 - y0, x1
            case 180:
                x0, y0, x1, y1 = 1 - x1, 1 - y1, 1 - x0, 1 - y0
            case 270:
                x0, y0, x1, y1 = y0, 1 - x1, y1, 1 - x0
            case _:
                pass
        if not self.tilt:
            return (x0, y0, x1, y1)
        width, height = self._size()
        tilted = replace(self, turn=0, dirt=False)._canvas(width, height)
        angle = math.radians(self.tilt)
        cos, sin = math.cos(angle), math.sin(angle)
        corners = [
            (
                (dx * cos - dy * sin + tilted[0] / 2) / tilted[0],
                (dx * sin + dy * cos + tilted[1] / 2) / tilted[1],
            )
            for dx in ((x0 - 0.5) * width, (x1 - 0.5) * width)
            for dy in ((y0 - 0.5) * height, (y1 - 0.5) * height)
        ]
        return around([(x, y, x, y) for x, y in corners])

    def _canvas(self, width: int, height: int) -> tuple[int, int]:
        """The size of an image of this size once it is tilted."""
        blank = Image.new("1", (width, height))
        return blank.rotate(-self.tilt, expand=True).size

    def png(self, data: bytes) -> bytes:
        """The first page of the PDF ``data`` as this scan of it."""
        with (
            closing(pdfium.PdfDocument(data)) as document,
            closing(document[0]) as page,
        ):
            image = page.render(scale=SCAN_DPI / 72).to_pil().convert("L")
        if self.turn:
            # Pillow turns anticlockwise.
            image = image.transpose(
                {
                    90: Image.Transpose.ROTATE_270,
                    180: Image.Transpose.ROTATE_180,
                    270: Image.Transpose.ROTATE_90,
                }[self.turn]
            )
        if self.tilt:
            image = image.rotate(
                -self.tilt,
                resample=Image.Resampling.BICUBIC,
                expand=True,
                fillcolor=255,
            )
        if self.dirt:
            _soil(image)
        buffer = BytesIO()
        image.save(buffer, format="PNG", compress_level=9)
        return buffer.getvalue()


def _soil(image: Image.Image) -> None:
    """Specks, a fold and the dark edge of a scanner's lid, the same on every
    run."""
    width, height = image.size
    draw = ImageDraw.Draw(image)
    draw.line((width * 0.62, 0, width * 0.64, height), fill=222, width=3)
    draw.rectangle((0, 0, 5, height), fill=70)
    noise = hashlib.shake_256(b"slm-ocr failure set: dirt").digest(700 * 6)
    for start in range(0, len(noise), 6):
        x = int.from_bytes(noise[start : start + 2], "big") % width
        y = int.from_bytes(noise[start + 2 : start + 4], "big") % height
        size, shade = noise[start + 4] % 3, 60 + noise[start + 5] % 120
        draw.ellipse((x, y, x + size, y + size), fill=shade)
