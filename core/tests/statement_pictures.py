"""Pages of made statements, drawn for the tests of the headings that are carried
over pages, with the regions layout detection would find on them and the HTML of
each table."""

import io
import random
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from html import escape

from PIL import Image, ImageDraw, ImageFont

from avikala.pipeline.layout import Region

PAGE = (1240, 1754)
"""A4 at 150 dots an inch."""

HEADINGS: tuple[str, ...] = (
    "Date",
    "Particulars",
    "Ref no.",
    "Withdrawal",
    "Deposit",
    "Balance",
)
OTHER_HEADINGS = ("Day", "Customer name", "Voucher", "Received", "Refunded", "Total")
WIDTHS = (150, 330, 130, 160, 150, 180)
_RIGHT = frozenset({3, 4, 5})
_NAMES = ("Grain stores", "Power supply", "Salary", "Cold room", "Cash", "Rent")
_LEFT, _PITCH, _SIZE = 70, 46, 23


def rows(
    count: int, *, seed: int = 252, brought_forward: bool = False
) -> list[list[str]]:
    """Lines of a statement; with ``brought_forward``, the first with only the
    balance."""
    rng = random.Random(seed)  # noqa: S311
    balance = 500_000
    made: list[list[str]] = []
    if brought_forward:
        made.append(["", "Balance brought forward", "", "", "", f"{balance:,}.00"])
    for number in range(count - len(made)):
        amount = rng.randint(100, 9_000)
        out = number % 7 != 3
        balance += -amount if out else amount
        cells = [
            f"{1 + number % 28:02}-Sep-2026",
            f"{rng.choice(_NAMES)} {rng.randint(1, 99)}",
            str(rng.randint(100_000, 999_999)),
            f"{amount:,}.00" if out else "",
            "" if out else f"{amount:,}.00",
            f"{balance:,}.00",
        ]
        made.append(cells)
    return made


def html(body: Sequence[Sequence[str]]) -> str:
    """The table of ``body``, its first row the headings if they are among it."""
    written = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>"
        for row in body
    )
    return f"<table>{written}</table>"


@dataclass(frozen=True)
class Table:
    """A table to be drawn: its rows, and its headings if they stand on it."""

    body: Sequence[Sequence[str]]
    headings: Sequence[str] | None = None
    ruled: bool = False
    centred_headings: bool = False
    """Whether the headings stand in the middle of their columns."""
    widths: Sequence[int] = WIDTHS
    left: int = _LEFT

    @property
    def html(self) -> str:
        head = [self.headings] if self.headings else []
        return html([*head, *self.body])

    def draw(self, page: Image.Image, top: int) -> tuple[int, int, int, int]:
        """Draw it on ``page`` from ``top``, and give its box."""
        draw = ImageDraw.Draw(page)
        font = ImageFont.load_default(_SIZE)
        lines = [self.headings] if self.headings else []
        lines += self.body
        right = self.left + sum(self.widths)
        for number, row in enumerate(lines):
            y = top + 10 + number * _PITCH
            x = self.left
            for column, (text, width) in enumerate(zip(row, self.widths, strict=True)):
                if self.centred_headings and row is self.headings:
                    at = x + (width - draw.textlength(text, font=font)) / 2
                elif column in _RIGHT:
                    at = x + width - 10 - draw.textlength(text, font=font)
                else:
                    at = x + 10
                draw.text((at, y), text, font=font, fill="black")
                x += width
        bottom = top + 10 + len(lines) * _PITCH
        if self.ruled:
            for number in range(len(lines) + 1):
                y = top + 4 + number * _PITCH
                draw.line((self.left, y, right, y), fill="black", width=2)
            x = self.left
            for width in (0, *self.widths):
                x += width
                end = top + 4 + len(lines) * _PITCH
                draw.line((x, top + 4, x, end), fill="black", width=2)
        return (self.left - 4, top, right + 4, bottom)


@dataclass(frozen=True)
class Text:
    """A line of print that is a region of its own."""

    words: str
    label: str = "text"


@dataclass
class Page:
    """What stands on a page, from the top."""

    parts: Sequence[Table | Text]
    image: Image.Image = field(default_factory=lambda: Image.new("RGB", PAGE, "white"))
    regions: list[Region] = field(default_factory=list[Region])

    def __post_init__(self) -> None:
        font = ImageFont.load_default(_SIZE)
        draw = ImageDraw.Draw(self.image)
        top = 80
        for order, part in enumerate(self.parts):
            if isinstance(part, Table):
                box = part.draw(self.image, top)
                label = "table"
            else:
                draw.text((_LEFT, top + 8), part.words, font=font, fill="black")
                wide = draw.textlength(part.words, font=font)
                box = (_LEFT - 4, top, round(_LEFT + wide) + 4, top + 40)
                label = part.label
            self.regions.append(Region(label=label, box=box, score=0.9, order=order))
            top = box[3] + 40


def pdf(pages: Sequence[Image.Image]) -> bytes:
    """A PDF of ``pages``, each rendered at its own pixels at 200 DPI."""
    data = io.BytesIO()
    first, *rest = pages
    first.save(data, "PDF", resolution=200, save_all=True, append_images=rest)
    return data.getvalue()


def statement(*, pages: int = 3, ruled: bool = False, on_each: int = 14) -> list[Page]:
    """A statement over ``pages``, its headings on the first page alone, each
    later one starting with the balance brought forward, and a page number at
    the foot of each."""
    made: list[Page] = []
    for number in range(pages):
        table = Table(
            rows(on_each, seed=252 + number, brought_forward=number > 0),
            headings=None if number else HEADINGS,
            ruled=ruled,
        )
        parts: list[Table | Text] = [table, Text(f"Page {number + 1}", "number")]
        if not number:
            parts.insert(0, Text("Account of an example holder", "doc_title"))
        made.append(Page(parts))
    return made


def without(table: Table, **changes: object) -> Table:
    return replace(table, **changes)  # type: ignore[arg-type]
