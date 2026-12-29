"""Tables drawn for the tests of ``table_columns``, and their text as a
recogniser would give it, with or without one of their columns."""

import random
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

from PIL import Image, ImageDraw, ImageFont

_WORDS = ("Cement", "Gravel", "Timber", "Copper", "Paint", "Glass", "Sand", "Lime")


@dataclass(frozen=True)
class Drawn:
    """A table as drawn: ``rows`` of cells, the first the headings, and
    ``merged``, a heading over the columns from 2 to the last, above them."""

    rows: Sequence[Sequence[str]]
    merged: str = ""

    @property
    def columns(self) -> int:
        return len(self.rows[0])

    def html(self, without: int | None = None) -> str:
        """The table as HTML, without the column ``without``, counted from 0."""
        kept = [c for c in range(self.columns) if c != without]
        written: list[str] = []
        if self.merged:
            over = len([c for c in kept if c])
            first = '<td rowspan="2">' + escape(self.rows[0][0]) + "</td>"
            written.append(
                (first if 0 in kept else "")
                + f'<td colspan="{over}">{escape(self.merged)}</td>'
            )
        for number, row in enumerate(self.rows):
            written.append(
                "".join(
                    f"<td>{escape(row[c])}</td>"
                    for c in kept
                    if not (self.merged and number == 0 and c == 0)
                )
            )
        rows = "".join(f"<tr>{row}</tr>" for row in written)
        return f"<table>{rows}</table>"


def table(
    columns: int = 5, rows: int = 8, *, merged: bool = False, seed: int = 346
) -> Drawn:
    """A table of items and amounts."""
    rng = random.Random(seed)  # noqa: S311
    head = ["Item", *(f"Year {2001 + number}" for number in range(columns - 1))]
    body = [
        [
            f"{rng.choice(_WORDS)} {number}",
            *(f"{rng.randint(100, 99_999):,}" for _ in range(columns - 1)),
        ]
        for number in range(1, rows)
    ]
    return Drawn([head, *body], merged="Amounts in rupees" if merged else "")


def picture(
    drawn: Drawn,
    *,
    ruled: bool,
    size: int = 24,
    width: int | None = None,
    dark: bool = False,
) -> Image.Image:
    """``drawn`` as a picture, with every line ruled, or with none."""
    font = ImageFont.load_default(size)
    ink, paper = ("white", "black") if dark else ("black", "white")
    wide = width or int(size * 7.5)
    high = int(size * 2)
    margin = size
    extra = 1 if drawn.merged else 0
    image = Image.new(
        "RGB",
        (
            drawn.columns * wide + 2 * margin,
            (len(drawn.rows) + extra) * high + 2 * margin,
        ),
        paper,
    )
    draw = ImageDraw.Draw(image)
    for number, row in enumerate(drawn.rows):
        for column, text in enumerate(row):
            down = number + extra
            if drawn.merged and number == 0 and column == 0:
                down = 0
            draw.text(
                (margin + column * wide + size // 2, margin + down * high + size // 2),
                text,
                font=font,
                fill=ink,
            )
    if drawn.merged:
        draw.text(
            (margin + wide + size // 2, margin + size // 2),
            drawn.merged,
            font=font,
            fill=ink,
        )
    if ruled:
        right, bottom = image.width - margin, image.height - margin
        for number in range(len(drawn.rows) + extra + 1):
            y = margin + number * high
            left = margin + wide if drawn.merged and number == 1 else margin
            draw.line((left, y, right, y), fill=ink, width=2)
        for column in range(drawn.columns + 1):
            x = margin + column * wide
            # No line runs through the heading over several columns.
            top = (
                margin + high if drawn.merged and 1 < column < drawn.columns else margin
            )
            draw.line((x, top, x, bottom), fill=ink, width=2)
    return image
