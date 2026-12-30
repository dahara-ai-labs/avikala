"""Makes the app's five sample documents and their recordings.

    uv run --locked python clients/app/scripts/make_samples.py

Each is a real PDF of our own with invented names and figures, a picture of each
page made by the pipeline's own renderer, and what a reader might have read from
it, written by hand here. Drawing and reading stand side by side, so that a box is
where its text was drawn, and the mistakes in a reading are the ones planted here:
search for ``PLANTED``. The files follow "The shapes" in
``plans/milestone-14-app.md``. Each sample also has a ``result.json``, the same
reading as ``result.v1``, which is what is downloaded of it.
"""

import argparse
import ctypes
import hashlib
import io
import json
import math
import random
from collections.abc import Generator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from avikala.pipeline.documents import open_document
from avikala.pipeline.markdown import to_markdown
from avikala.pipeline.table_changes import to_html
from avikala.pipeline.table_grid import Cell, Table
from avikala.result import Result

SAMPLES = Path(__file__).resolve().parents[1] / "src/avikala_app/samples"

type Json = dict[str, Any]
type Colour = tuple[float, float, float]

BLACK: Colour = (0.08, 0.08, 0.09)
GREY: Colour = (0.42, 0.42, 0.45)
RULE: Colour = (0.72, 0.72, 0.75)

# PDF's standard fonts, which every reader has, so that no font is embedded.
FONTS = {
    "sans": "Helvetica",
    "bold": "Helvetica-Bold",
    "serif": "Times-Roman",
    "serif-bold": "Times-Bold",
    "italic": "Times-Italic",
    "typed": "Courier",
    "typed-bold": "Courier-Bold",
    "symbol": "Symbol",
}
# The few characters used of the Symbol font: their codes and widths.
SYMBOLS = {"∑": (0x53, 713), "−": (0x2D, 549), "×": (0xB4, 549), "=": (0x3D, 549)}


class Metrics:
    """The widths of the standard fonts' characters, asked of PDFium."""

    def __init__(self) -> None:
        self._pdf = pdfium.PdfDocument.new()
        self._fonts = {
            key: pdfium_c.FPDFText_LoadStandardFont(self._pdf.raw, name.encode())
            for key, name in FONTS.items()
        }
        self._widths: dict[tuple[str, str], float] = {}

    def width(self, text: str, font: str, size: float) -> float:
        return sum(self._glyph(font, letter) for letter in text) * size / 1000

    def _glyph(self, font: str, letter: str) -> float:
        if font == "symbol":
            return SYMBOLS[letter][1]
        if (font, letter) not in self._widths:
            width = ctypes.c_float()
            pdfium_c.FPDFFont_GetGlyphWidth(
                self._fonts[font], ord(letter), 1000, ctypes.byref(width)
            )
            self._widths[font, letter] = width.value
        return self._widths[font, letter]


METRICS = Metrics()


@dataclass(frozen=True)
class Math:
    """Math within a line: its LaTeX, and how it is drawn."""

    latex: str
    drawn: tuple[tuple[str, str, float, float], ...]
    """Text, font, size as a share of the line's, and drop as a share of it."""


type Run = str | Math


@dataclass
class Page:
    """A page being drawn, in points from its top left, and what was read on it."""

    number: int
    width: float = 595
    height: float = 842
    ops: list[str] = field(default_factory=list[str])
    elements: list[Json] = field(default_factory=list[Json])
    findings: list[Json] = field(default_factory=list[Json])
    _extent: list[float] | None = None

    def _cover(self, x0: float, y0: float, x1: float, y1: float) -> None:
        if self._extent is not None:
            old = self._extent
            self._extent = [
                min(old[0], x0),
                min(old[1], y0),
                max(old[2], x1),
                max(old[3], y1),
            ]

    def text(
        self,
        x: float,
        y: float,
        text: str,
        *,
        font: str = "sans",
        size: float = 9,
        align: str = "left",
        colour: Colour = BLACK,
    ) -> float:
        """Draws ``text`` on the baseline ``y``; returns where it ends."""
        width = METRICS.width(text, font, size)
        x -= {"left": 0, "right": width, "centre": width / 2}[align]
        if font == "symbol":
            data = bytes(SYMBOLS[letter][0] for letter in text)
        else:
            data = text.encode("cp1252")
        shown = "".join(
            f"\\{byte:03o}" if byte > 126 or byte < 32 or byte in b"()\\" else chr(byte)
            for byte in data
        )
        self.ops.append(
            f"BT {_rgb(colour)} rg /{font} {size:g} Tf "
            f"{x:.2f} {self.height - y:.2f} Td ({shown}) Tj ET"
        )
        self._cover(x, y - 0.74 * size, x + width, y + 0.22 * size)
        return x + width

    def line(
        self,
        points: Sequence[tuple[float, float]],
        *,
        width: float = 0.6,
        colour: Colour = RULE,
    ) -> None:
        path = " ".join(
            f"{x:.2f} {self.height - y:.2f} {'l' if index else 'm'}"
            for index, (x, y) in enumerate(points)
        )
        self.ops.append(f"{_rgb(colour)} RG {width:g} w 1 J 1 j {path} S")
        xs, ys = zip(*points, strict=True)
        self._cover(min(xs), min(ys), max(xs), max(ys))

    def fill(self, x0: float, y0: float, x1: float, y1: float, colour: Colour) -> None:
        self.ops.append(
            f"{_rgb(colour)} rg {x0:.2f} {self.height - y1:.2f} "
            f"{x1 - x0:.2f} {y1 - y0:.2f} re f"
        )
        self._cover(x0, y0, x1, y1)

    def flow(
        self,
        x: float,
        y: float,
        width: float,
        runs: Sequence[Run],
        *,
        font: str = "serif",
        size: float = 9.5,
        leading: float = 12.4,
        colour: Colour = BLACK,
    ) -> float:
        """Sets ``runs`` in lines of ``width``, justified; returns the next y."""
        words: list[list[tuple[str, str, float, float]]] = []
        joined = False
        for run in runs:
            if isinstance(run, Math):
                pieces = [
                    (text, face, size * share, size * drop)
                    for text, face, share, drop in run.drawn
                ]
                if joined and words:
                    words[-1].extend(pieces)
                else:
                    words.append(pieces)
                joined = True
                continue
            parts = run.split(" ")
            for index, part in enumerate(parts):
                if not part:
                    continue
                piece = (part, font, size, 0.0)
                if index == 0 and joined and words:
                    words[-1].append(piece)
                else:
                    words.append([piece])
            joined = not run.endswith(" ")
        space = METRICS.width(" ", font, size)
        lines: list[tuple[list[int], float]] = []
        current: list[int] = []
        used = 0.0
        widths = [
            sum(METRICS.width(text, face, high) for text, face, high, _ in word)
            for word in words
        ]
        for index, wide in enumerate(widths):
            if current and used + space + wide > width:
                lines.append((current, used))
                current, used = [], 0.0
            used += wide + (space if current else 0)
            current.append(index)
        lines.append((current, used))
        for number, (indices, used) in enumerate(lines):
            last = number == len(lines) - 1
            gap = space
            if not last and len(indices) > 1:
                gap += (width - used) / (len(indices) - 1)
            at = x
            for index in indices:
                for text, face, high, drop in words[index]:
                    at = self.text(
                        at, y + drop, text, font=face, size=high, colour=colour
                    )
                at += gap
            y += leading
        return y

    @contextmanager
    def region(
        self,
        kind: str,
        label: str,
        blocks: Sequence[Json] = (),
        *,
        error: str | None = None,
        pad: float = 2.5,
    ) -> Generator[str]:
        """What is drawn inside is one element, whose box is drawn around it."""
        identifier = f"p{self.number}-{len(self.elements) + 1}"
        self._extent = [math.inf, math.inf, -math.inf, -math.inf]
        yield identifier
        x0, y0, x1, y1 = self._extent
        self._extent = None
        element: Json = {
            "id": identifier,
            "type": kind,
            "label": label,
            "box": [
                round(max(0, x0 - pad) / self.width, 4),
                round(max(0, y0 - pad) / self.height, 4),
                round(min(self.width, x1 + pad) / self.width, 4),
                round(min(self.height, y1 + pad) / self.height, 4),
            ],
            "status": "failed" if error else "succeeded",
        }
        if error:
            element["error"] = error
        element["blocks"] = list(blocks)
        self.elements.append(element)

    def find(self, check: str, kind: str, reason: str, **place: Any) -> None:
        self.findings.append(
            {
                "id": f"p{self.number}-f{len(self.findings) + 1}",
                "check": check,
                "kind": kind,
                "page": self.number,
                **{key: value for key, value in place.items() if key == "element"},
                **{
                    key: place[key]
                    for key in ("block", "rows", "columns")
                    if key in place
                },
                "reason": reason,
                **{
                    key: place[key]
                    for key in ("found", "expected", "missing_above")
                    if key in place
                },
            }
        )


def _rgb(colour: Colour) -> str:
    return " ".join(f"{part:g}" for part in colour)


# --- What was read -----------------------------------------------------------


def words(*runs: Run, heading: int | None = None) -> Json:
    return {
        "kind": "text",
        **({"heading": heading} if heading else {}),
        "runs": [
            {"math": run.latex} if isinstance(run, Math) else {"text": run}
            for run in runs
        ],
    }


def formula(latex: str) -> Json:
    return {"kind": "formula", "latex": latex}


@dataclass(frozen=True)
class Span:
    text: str
    columns: int


type CellText = str | Span | None


def grid(rows: Sequence[Sequence[CellText]], *, caption: str | None = None) -> Json:
    """A table's block. ``None`` is a place that nothing was read for."""
    cells: list[Json] = []
    for number, row in enumerate(rows, start=1):
        column = 1
        for cell in row:
            if cell is None:
                column += 1
                continue
            span = cell.columns if isinstance(cell, Span) else 1
            text = cell.text if isinstance(cell, Span) else cell
            entry: Json = {"row": number, "column": column, "text": text}
            if span > 1:
                entry["column_span"] = span
            if number == 1:
                entry["header"] = True
            cells.append(entry)
            column += span
    table: Json = {
        "rows": len(rows),
        "columns": max(
            cell["column"] + cell.get("column_span", 1) - 1 for cell in cells
        ),
        "header_rows": 1,
    }
    if caption:
        table["caption"] = caption
    return {"kind": "table", "table": {**table, "cells": cells}}


def draw_table(
    page: Page,
    x: float,
    y: float,
    columns: Sequence[tuple[float, str]],
    rows: Sequence[Sequence[CellText]],
    *,
    leading: float = 17,
    size: float = 9,
    font: str = "sans",
    bold: str = "bold",
    strong: Sequence[int] = (),
    band: Colour | None = None,
) -> float:
    """Draws ``rows`` in ``columns`` of a width and an alignment."""
    wide = sum(width for width, _ in columns)
    if band:
        page.fill(x, y, x + wide, y + leading, band)
    for number, row in enumerate(rows):
        base = y + leading * 0.68
        face = bold if number == 0 or number in strong else font
        at, index = x, 0
        for cell in row:
            span = cell.columns if isinstance(cell, Span) else 1
            text = cell.text if isinstance(cell, Span) else cell or ""
            width = sum(columns[index + step][0] for step in range(span))
            align = columns[index][1]
            place = {"left": at + 5, "right": at + width - 5, "centre": at + width / 2}
            page.text(place[align], base, text, font=face, size=size, align=align)
            at += width
            index += span
        y += leading
        page.line([(x, y), (x + wide, y)], width=0.9 if number == 0 else 0.4)
    return y


def money(value: Decimal) -> str:
    return f"{value:,.2f}"


# --- The statement -----------------------------------------------------------

BANK: Colour = (0.07, 0.29, 0.33)

OPENING = Decimal("4218.36")
# Date, details, and the amount: below nought is paid out.
ENTRIES: tuple[tuple[tuple[str, str, str], ...], ...] = (
    (
        ("2 Mar", "Card takings, 27 to 28 February", "1284.70"),
        ("2 Mar", "Pellow Flour Mill, invoice 7714", "-642.18"),
        ("3 Mar", "Rent, 4 Brindle Lane", "-1150.00"),
        ("4 Mar", "Card takings, 3 March", "518.25"),
        ("5 Mar", "Tarn Valley Dairy", "-287.64"),
        ("6 Mar", "Wages, week 9", "-1436.52"),
        ("6 Mar", "Card takings, 4 to 5 March", "1102.90"),
        ("9 Mar", "Water, Eastmere Supply", "-118.60"),
        ("9 Mar", "Card takings, 6 to 7 March", "1391.15"),
        ("10 Mar", "Kettering Oven Service, call-out", "-165.00"),
        ("11 Mar", "Market stall, Saltby Square", "-48.00"),
        ("11 Mar", "Cash paid in, Saltby branch", "376.40"),
        ("12 Mar", "Card takings, 9 to 11 March", "1207.35"),
        ("13 Mar", "Wages, week 10", "-1436.52"),
        ("13 Mar", "Pellow Flour Mill, invoice 7760", "-598.02"),
    ),
    (
        ("16 Mar", "Card takings, 12 to 14 March", "1540.05"),
        ("16 Mar", "Insurance, Holm Mutual", "-94.27"),
        ("17 Mar", "Tarn Valley Dairy", "-301.18"),
        ("17 Mar", "Order 311, Aldous Tea Rooms", "264.00"),
        ("18 Mar", "Paper bags, Wick Packaging", "-96.35"),
        ("18 Mar", "Card takings, 16 to 17 March", "884.60"),
        ("19 Mar", "Electricity, Norrland Power", "-412.09"),
        ("20 Mar", "Wages, week 11", "-1436.52"),
        ("20 Mar", "Card takings, 18 to 19 March", "1033.75"),
        ("23 Mar", "Card takings, 20 to 21 March", "1422.80"),
        ("23 Mar", "Bank charge, cash handling", "-6.50"),
        ("24 Mar", "Van fuel, Saltby Garage", "-61.20"),
        ("24 Mar", "Order 318, Aldous Tea Rooms", "264.00"),
        ("25 Mar", "Tax, quarter 4", "-1875.00"),
        ("25 Mar", "Card takings, 23 to 24 March", "967.45"),
        ("26 Mar", "Pellow Flour Mill, invoice 7815", "-655.40"),
        ("26 Mar", "Tarn Valley Dairy", "-279.96"),
        ("27 Mar", "Wages, week 12", "-1436.52"),
        ("27 Mar", "Card takings, 25 to 26 March", "1118.30"),
    ),
    (
        ("30 Mar", "Card takings, 27 to 28 March", "1487.95"),
        ("30 Mar", "Telephone, Lindqvist Telecom", "-38.40"),
        ("31 Mar", "Bank charge, monthly", "-15.00"),
        ("31 Mar", "Card takings, 30 March", "492.10"),
    ),
)

STATEMENT_COLUMNS = (
    (52, "left"),
    (228, "left"),
    (72, "right"),
    (72, "right"),
    (79, "right"),
)


def _logo(page: Page, x: float, y: float) -> None:
    page.fill(x, y, x + 26, y + 26, BANK)
    for step in range(3):
        page.line(
            [(x + 6 + step * 7, y + 20), (x + 6 + step * 7, y + 12 - step * 3)],
            width=2.6,
            colour=(1, 1, 1),
        )


def statement() -> list[Page]:
    pages: list[Page] = []
    balance = OPENING
    for number, entries in enumerate(ENTRIES, start=1):
        page = Page(number)
        x = 46.0
        if number == 1:
            with page.region("figure", "image"):
                _logo(page, x, 44)
            with page.region("page_header", "header", [words("Quillhaven Bank")]):
                page.text(
                    x + 36, 63, "Quillhaven Bank", font="bold", size=15, colour=BANK
                )
            with page.region(
                "paragraph",
                "text",
                [words("Saltby branch, 12 Corn Street, Saltby SB1 4QT")],
            ):
                page.text(
                    549,
                    54,
                    "Saltby branch, 12 Corn Street,",
                    size=8,
                    align="right",
                    colour=GREY,
                )
                page.text(549, 65, "Saltby SB1 4QT", size=8, align="right", colour=GREY)
            with page.region(
                "title", "doc_title", [words("Business account statement")]
            ):
                page.text(x, 116, "Business account statement", font="bold", size=18)
            with page.region(
                "paragraph",
                "text",
                [
                    words(
                        "Brindle Lane Bakery, 4 Brindle Lane, Saltby SB2 7HN. "
                        "Account 00417752, sort code 09-00-41. 1 to 31 March 2026."
                    )
                ],
            ):
                page.text(
                    x,
                    138,
                    "Brindle Lane Bakery, 4 Brindle Lane, Saltby SB2 7HN",
                    size=9.5,
                )
                page.text(x, 152, "Account 00417752, sort code 09-00-41", size=9.5)
                page.text(x, 166, "1 to 31 March 2026", size=9.5)
            top = 190.0
        else:
            with page.region(
                "page_header",
                "header",
                [words("Quillhaven Bank. Brindle Lane Bakery, account 00417752")],
            ):
                page.text(x, 56, "Quillhaven Bank", font="bold", size=10, colour=BANK)
                page.text(
                    549,
                    56,
                    "Brindle Lane Bakery, account 00417752",
                    size=8,
                    align="right",
                    colour=GREY,
                )
            top = 80.0
        shown: list[list[CellText]] = [
            ["Date", "Details", "Paid out", "Paid in", "Balance"]
        ]
        shown.append(["", "Balance brought forward", "", "", money(balance)])
        for date, details, amount in entries:
            value = Decimal(amount)
            balance += value
            out, paid_in = (money(-value), "") if value < 0 else ("", money(value))
            shown.append([date, details, out, paid_in, money(balance)])
        last = number == len(ENTRIES)
        shown.append(
            [
                "",
                "Closing balance" if last else "Balance carried forward",
                "",
                "",
                money(balance),
            ]
        )
        read = [list(row) for row in shown]
        if number == 1:
            # PLANTED: a 1 read as a 7.
            wrong = next(i for i, row in enumerate(read) if row[2] == "118.60")
            read[wrong][2] = "178.60"
        if number == 2:
            # PLANTED: two columns run together.
            fuel = next(i for i, row in enumerate(read) if row[2] == "61.20")
            joined = f"61.20 {read[fuel][4]}"
            read[fuel][2], read[fuel][4] = joined, ""
            # PLANTED: a row that was not read.
            lost = next(i for i, row in enumerate(read) if row[2] == "96.35")
            del read[lost]
        with page.region("table", "table", [grid(read)]) as table:
            top = draw_table(
                page,
                x,
                top,
                STATEMENT_COLUMNS,
                shown,
                leading=22 if number == 1 else 23,
                strong=(1, len(shown) - 1),
                band=(0.91, 0.94, 0.94),
            )
        if number == 1:
            row = next(i for i, row in enumerate(read) if row[2] == "178.60") + 1
            page.find(
                "statement",
                "does_not_add_up",
                "178.60 was read as paid out, but the balance falls by 118.60 on "
                "this row.",
                element=table,
                block=1,
                rows=[row],
                columns=[3],
                found="178.60",
                expected="118.60",
            )
        if number == 2:
            row = (
                next(
                    i
                    for i, row in enumerate(read)
                    if row[1] == "Card takings, 16 to 17 March"
                )
                + 1
            )
            page.find(
                "statement",
                "does_not_add_up",
                "From 17 to 18 March the balance rises by 788.25, but this row pays "
                "in 884.60. A row with 96.35 paid out may be missing above it.",
                element=table,
                block=1,
                rows=[row],
                found="884.60",
                expected="788.25",
                missing_above=True,
            )
            row = (
                next(
                    i
                    for i, row in enumerate(read)
                    if row[1] == "Van fuel, Saltby Garage"
                )
                + 1
            )
            page.find(
                "tables",
                "doubtful",
                "Two numbers stand in one cell, and the cell for the balance is empty.",
                element=table,
                block=1,
                rows=[row],
                columns=[3],
                found=cast(str, read[row - 1][2]),
            )
        if last:
            _statement_end(page, x, top + 34)
        with page.region("page_footer", "footer", [words(f"Page {number} of 3")]):
            page.text(
                549, 806, f"Page {number} of 3", size=8, align="right", colour=GREY
            )
        pages.append(page)
    return pages


def _statement_end(page: Page, x: float, y: float) -> None:
    amounts = [Decimal(entry[2]) for entries in ENTRIES for entry in entries]
    paid_in = sum((a for a in amounts if a > 0), Decimal(0))
    paid_out = -sum((a for a in amounts if a < 0), Decimal(0))
    with page.region("section_heading", "paragraph_title", [words("Summary of March")]):
        page.text(x, y, "Summary of March", font="bold", size=12)
    rows: list[list[CellText]] = [
        ["", "Amount"],
        ["Opening balance", money(OPENING)],
        ["Paid in", money(paid_in)],
        ["Paid out", money(paid_out)],
        ["Closing balance", money(OPENING + paid_in - paid_out)],
        ["Interest earned this year", "31.07"],
    ]
    with page.region("table", "table", [grid(rows)]) as table:
        y = draw_table(
            page,
            x,
            y + 12,
            ((200, "left"), (90, "right")),
            rows,
            leading=21,
            strong=(4,),
            band=(0.91, 0.94, 0.94),
        )
    page.find(
        "statement",
        "could_not_be_judged",
        "The interest covers the whole year. This statement has only March, so it "
        "was not compared.",
        element=table,
        block=1,
        rows=[6],
    )
    small = (
        "Charges for cash handling are worked out on the notes and coin paid in "
        "between the first and the last working day of the month, at the rates in "
        "force on the day of each payment, and are taken on the next working day. "
        "Tell us within 60 days if an entry on this statement is not yours. "
        "Quillhaven Bank is an invented name, and so is every other on this page."
    )
    # PLANTED: a part that was not read.
    with page.region(
        "paragraph", "text", error="the answer was cut off at the token limit"
    ) as failed:
        page.flow(
            x, y + 32, 503, [small], font="sans", size=7.6, leading=10.6, colour=GREY
        )
    page.find(
        "reading",
        "failed",
        "The answer broke off before its end, so nothing of it was kept.",
        element=failed,
    )


# --- The invoice -------------------------------------------------------------

JOINER: Colour = (0.55, 0.25, 0.12)


def invoice() -> list[Page]:
    page = Page(1)
    x = 54.0
    with page.region("page_header", "header", [words("Fennick & Thole, joiners")]):
        page.text(x, 72, "Fennick & Thole", font="serif-bold", size=22, colour=JOINER)
        page.text(x, 88, "joiners", font="italic", size=13, colour=JOINER)
    with page.region(
        "paragraph",
        "text",
        [words("The Old Sawmill, Ferry Road, Saltby SB3 1AL. Registered 5520143.")],
    ):
        page.text(
            541, 64, "The Old Sawmill, Ferry Road", size=8.5, align="right", colour=GREY
        )
        page.text(541, 76, "Saltby SB3 1AL", size=8.5, align="right", colour=GREY)
        page.text(541, 88, "Registered 5520143", size=8.5, align="right", colour=GREY)
    with page.region("title", "doc_title", [words("Invoice 2026-0318")]):
        page.text(x, 146, "Invoice 2026-0318", font="serif-bold", size=17)
    with page.region(
        "paragraph",
        "text",
        [words("For Aldous Tea Rooms, 31 Quay Parade, Saltby SB1 2RD")],
    ):
        page.text(x, 172, "For Aldous Tea Rooms", size=9.5)
        page.text(x, 185, "31 Quay Parade, Saltby SB1 2RD", size=9.5)
    with page.region(
        "paragraph",
        "text",
        [words("Date 18 March 2026. To be paid by 17 April 2026.")],
    ):
        page.text(541, 172, "Date 18 March 2026", size=9.5, align="right")
        page.text(541, 185, "To be paid by 17 April 2026", size=9.5, align="right")
    items = (
        ("Oak counter top, oiled, 2.4 m", 1, "684.00"),
        ("Wall shelf in ash, 1.2 m", 6, "72.50"),
        ("Shelf bracket, steel", 12, "8.75"),
        ("Fitting on site, hours", 9, "46.00"),
        ("Delivery within Saltby", 1, "35.00"),
    )
    rows: list[list[CellText]] = [["Item", "Quantity", "Price", "Amount"]]
    total = Decimal(0)
    for name, count, price in items:
        amount = count * Decimal(price)
        total += amount
        rows.append([name, str(count), price, money(amount)])
    tax = (total * Decimal("0.20")).quantize(Decimal("0.01"))
    sums: list[list[CellText]] = [
        [Span("Net total", 3), money(total)],
        [Span("Tax at 20 %", 3), money(tax)],
        [Span("To pay", 3), money(total + tax)],
    ]
    rows += sums
    with page.region("table", "table", [grid(rows)]):
        y = draw_table(
            page,
            x,
            218,
            ((247, "left"), (70, "right"), (80, "right"), (90, "right")),
            rows,
            leading=25,
            size=9.5,
            strong=(len(rows) - 1,),
            band=(0.96, 0.93, 0.91),
        )
    pay: list[Run] = [
        "Please pay into account 00820316, sort code 09-00-41, and give the number of "
        "the invoice. Timber stays ours until it is paid for. We mend what we made for "
        "ten years, so keep this page."
    ]
    with page.region("paragraph", "text", [words(*pay)]):
        page.flow(x, y + 38, 330, pay, font="sans", size=9.2, leading=13)
    with page.region("page_footer", "footer", [words("Thank you for asking us.")]):
        page.text(
            x, 786, "Thank you for asking us.", font="italic", size=11, colour=JOINER
        )
    return [page]


# --- The report --------------------------------------------------------------


def _sub(letter: str, below: str) -> tuple[tuple[str, str, float, float], ...]:
    return ((letter, "italic", 1, 0), (below, "serif", 0.68, 0.18))


WET = Math("L_0", _sub("L", "0"))
DRY = Math("L_1", _sub("L", "1"))
SHRINK = Math("S", (("S", "italic", 1, 0),))
PLAIN = Math("r < 0.3", (("r", "italic", 1, 0), (" < 0.3", "serif", 1, 0)))

FORMULA_ONE = r"S = \frac{L_0 - L_1}{L_0} \times 100\,\%"
FORMULA_TWO = r"\bar{S} = \frac{1}{n} \sum_{i=1}^{n} S_i"


def _formula_one(page: Page, x: float, y: float) -> None:
    at = page.text(x, y, "S", font="italic", size=11.5)
    at = page.text(at + 5, y, "=", font="symbol", size=11)
    left = at + 6
    at = page.text(left + 2, y - 7, "L", font="italic", size=11)
    at = page.text(at, y - 5, "0", font="serif", size=7.5)
    at = page.text(at + 3, y - 7, "−", font="symbol", size=11)
    at = page.text(at + 3, y - 7, "L", font="italic", size=11)
    right = page.text(at, y - 5, "1", font="serif", size=7.5) + 2
    page.line([(left, y - 3), (right, y - 3)], width=0.6, colour=BLACK)
    at = page.text((left + right) / 2 - 5, y + 8, "L", font="italic", size=11)
    page.text(at, y + 10, "0", font="serif", size=7.5)
    at = page.text(right + 5, y, "×", font="symbol", size=11)
    page.text(at + 4, y, "100 %", font="serif", size=11)


def _formula_two(page: Page, x: float, y: float) -> None:
    at = page.text(x, y, "S", font="italic", size=11.5)
    page.line([(x + 1.5, y - 10), (at, y - 10)], width=0.6, colour=BLACK)
    at = page.text(at + 5, y, "=", font="symbol", size=11)
    left = at + 6
    page.text(left + 6, y - 7, "1", font="serif", size=11, align="centre")
    page.line([(left, y - 3), (left + 12, y - 3)], width=0.6, colour=BLACK)
    page.text(left + 6, y + 8, "n", font="italic", size=11, align="centre")
    at = page.text(left + 17, y + 3, "∑", font="symbol", size=18)
    middle = (left + 17 + at) / 2
    page.text(middle, y - 13, "n", font="italic", size=7.5, align="centre")
    page.text(middle, y + 13, "i = 1", font="italic", size=7.5, align="centre")
    at = page.text(at + 3, y, "S", font="italic", size=11.5)
    page.text(at, y + 2.5, "i", font="italic", size=7.5)


REPORT_COLUMNS = (
    "Body",
    "Water, %",
    "Wet, mm",
    "Dry, mm",
    "Fired, mm",
    "S dry, %",
    "S fired, %",
    "S total, %",
    "Soak, min",
    "Peak, °C",
    "Absorbs, %",
    "Bars",
)
REPORT_ROWS = (
    ("Ashdown", 19.2, 93.6, 87.9, 20, 1220, 3.1, 12),
    ("Ashdown", 21.5, 92.8, 87.1, 20, 1240, 2.4, 12),
    ("Ashdown", 23.8, 91.7, 85.8, 40, 1240, 1.9, 11),
    ("Corrie", 18.7, 94.4, 89.6, 20, 1220, 4.6, 12),
    ("Corrie", 20.9, 93.9, 88.7, 20, 1240, 3.8, 12),
    ("Corrie", 22.6, 93.1, 87.8, 40, 1240, 3.0, 12),
    ("Fell", 20.1, 92.9, 86.2, 20, 1220, 2.2, 10),
    ("Fell", 22.3, 92.0, 85.0, 20, 1240, 1.6, 12),
    ("Fell", 24.4, 90.8, 83.5, 40, 1240, 0.9, 12),
)


def _report_rows() -> list[list[CellText]]:
    rows: list[list[CellText]] = [list(REPORT_COLUMNS)]
    for body, water, dry, fired, soak, peak, absorbs, bars in REPORT_ROWS:
        rows.append(
            [
                body,
                f"{water:.1f}",
                "100.0",
                f"{dry:.1f}",
                f"{fired:.1f}",
                f"{100 - dry:.1f}",
                f"{(dry - fired) / dry * 100:.1f}",
                f"{100 - fired:.1f}",
                str(soak),
                str(peak),
                f"{absorbs:.1f}",
                str(bars),
            ]
        )
    return rows


def _chart(page: Page, x: float, y: float, width: float, height: float) -> None:
    page.line(
        [(x, y), (x, y + height), (x + width, y + height)], width=0.8, colour=GREY
    )
    colours: tuple[Colour, ...] = (
        (0.72, 0.36, 0.16),
        (0.20, 0.42, 0.55),
        (0.35, 0.35, 0.38),
    )
    for index, body in enumerate(("Ashdown", "Corrie", "Fell")):
        points = [
            (
                x + (row[1] - 18) / 7 * width,
                y + height - (100 - row[3] - 9) / 9 * height,
            )
            for row in REPORT_ROWS
            if row[0] == body
        ]
        page.line(points, width=1.6, colour=colours[index])
        page.text(
            points[-1][0] + 4, points[-1][1] + 3, body, size=7, colour=colours[index]
        )
    page.text(
        x + width, y + height + 11, "Water added, %", size=7, align="right", colour=GREY
    )
    page.text(x + 4, y + 6, "Total shrinkage, %", size=7, colour=GREY)


REPORT_TITLE = "How much three stoneware bodies shrink"
REPORT_TEXT: dict[str, tuple[Run, ...]] = {
    "why": (
        "A lid that fitted when it was thrown may not fit when it is fired. Every body "
        "shrinks twice, first as the water leaves it and again as it melts together, and "
        "potters who change their clay have to change their sizes with it. We measured "
        "three bodies sold for the wheel, each with three amounts of water.",
    ),
    "how": (
        "Bars of 100 mm were cut from one block for each mix, marked with a steel gauge, "
        "and measured wet (",
        WET,
        ") and dry (",
        DRY,
        "). The shrinkage ",
        SHRINK,
        " of a bar is",
    ),
    "mean": (
        "and the figure given for a mix is the mean of ",
        SHRINK,
        " over its bars, leaving out any that cracked:",
    ),
    "found": (
        "All three shrink more the wetter they are mixed. Fell shrinks most, 16.5 % at its "
        "wettest, and takes up the least water after firing. Corrie moves least and is the "
        "safest choice for lids and boxes. The longer soak made little difference by "
        "itself (",
        PLAIN,
        ").",
    ),
    "note": (
        "* One bar of Ashdown and two of Fell cracked in drying and were not measured. "
        "The bodies and their makers are invented.",
    ),
    "caption": ("Figure 1. Total shrinkage against the water added.",),
    "table": ("Table 1. Mean of all bars of each mix.*",),
}


def _report_read_rows() -> list[list[CellText]]:
    rows = _report_rows()
    # PLANTED: a row that is one cell short.
    rows[7][11] = None
    return rows


def report() -> list[Page]:
    page = Page(1)
    left, right, wide = 48.0, 307.0, 240.0
    text = REPORT_TEXT
    with page.region(
        "page_header", "header", [words("Saltby Craft Papers, number 14")]
    ):
        page.text(
            left,
            44,
            "Saltby Craft Papers, number 14",
            font="italic",
            size=9,
            colour=GREY,
        )
    with page.region("title", "doc_title", [words(REPORT_TITLE)]):
        page.text(left, 80, REPORT_TITLE, font="serif-bold", size=21)
    with page.region(
        "paragraph", "text", [words("Ines Marchetti-Vale and Tobiah Renn")]
    ):
        page.text(
            left, 98, "Ines Marchetti-Vale and Tobiah Renn", font="italic", size=11
        )
    y = 128.0
    with page.region("section_heading", "paragraph_title", [words("Why it matters")]):
        page.text(left, y, "Why it matters", font="serif-bold", size=12)
    with page.region("paragraph", "text", [words(*text["why"])]):
        y = page.flow(left, y + 16, wide, text["why"])
    with page.region("section_heading", "paragraph_title", [words("How we measured")]):
        page.text(left, y + 12, "How we measured", font="serif-bold", size=12)
    with page.region("paragraph", "text", [words(*text["how"])]):
        y = page.flow(left, y + 28, wide, text["how"])
    with page.region("formula", "display_formula", [formula(FORMULA_ONE)]):
        _formula_one(page, left + 62, y + 14)
    with page.region("paragraph", "text", [words(*text["mean"])]):
        y = page.flow(left, y + 42, wide, text["mean"])
    with page.region("formula", "display_formula", [formula(FORMULA_TWO)]):
        _formula_two(page, left + 82, y + 18)
    with page.region("figure", "chart"):
        _chart(page, right + 4, 122, wide - 40, 128)
    with page.region("caption", "figure_title", [words(*text["caption"])]):
        page.flow(right, 280, wide, text["caption"], size=8.6)
    y = 308.0
    with page.region("section_heading", "paragraph_title", [words("What we found")]):
        page.text(right, y, "What we found", font="serif-bold", size=12)
    with page.region("paragraph", "text", [words(*text["found"])]):
        page.flow(right, y + 16, wide, text["found"])
    y = 424.0
    with page.region("caption", "table_title", [words(*text["table"])]):
        page.text(left, y, cast(str, text["table"][0]), font="serif-bold", size=9.5)
    columns = ((57, "left"), *((40.2, "right"),) * 11)
    with page.region("table", "table", [grid(_report_read_rows())]) as table:
        y = draw_table(
            page,
            left,
            y + 9,
            columns,
            _report_rows(),
            leading=23,
            size=7.4,
            font="serif",
            bold="serif-bold",
        )
    page.find(
        "tables",
        "doubtful",
        "This row has 11 cells and the others have 12. One was not read, or two were "
        "run together.",
        element=table,
        block=1,
        rows=[8],
    )
    with page.region("footnote", "footnote", [words(*text["note"])]):
        page.flow(left, y + 20, 499, text["note"], size=8, leading=10)
    with page.region("page_number", "number", [words("27")]):
        page.text(297.5, 806, "27", font="serif", size=9, align="centre")
    return [page]


def report_whole() -> list[Page]:
    """The same page, read whole: one element, its parts, and no places."""
    page = report()[0]
    text = REPORT_TEXT
    blocks = [
        words(REPORT_TITLE, heading=1),
        words("Ines Marchetti-Vale and Tobiah Renn"),
        words("Why it matters", heading=2),
        words(*text["why"]),
        words("How we measured", heading=2),
        words(*text["how"]),
        formula(FORMULA_ONE),
        words(*text["mean"]),
        formula(FORMULA_TWO),
        words(*text["caption"]),
        words("What we found", heading=2),
        words(*text["found"]),
        words(*text["table"]),
        grid(_report_rows()),
        words(*text["note"]),
    ]
    page.elements = [
        {
            "id": "p1-1",
            "type": "other",
            "box": [0, 0, 1, 1],
            "status": "succeeded",
            "whole_page": True,
            "blocks": blocks,
        }
    ]
    page.findings = []
    return [page]


# --- The turned scan ---------------------------------------------------------

SKEW = 0.9
"""How far the scan is askew, in degrees."""


def delivery() -> list[Page]:
    page = Page(1, width=842, height=595)
    x = 70.0
    typed: Json = {"font": "typed", "size": 12}
    with page.region("title", "doc_title", [words("DELIVERY NOTE 4471")]):
        page.text(x, 84, "DELIVERY NOTE 4471", font="typed-bold", size=21)
    with page.region(
        "paragraph", "text", [words("Pellow Flour Mill, Mill Lane, Pellow PW4 9TR")]
    ):
        page.text(x, 112, "Pellow Flour Mill", **typed)
        page.text(x, 128, "Mill Lane, Pellow PW4 9TR", **typed)
    with page.region(
        "paragraph",
        "text",
        [words("To: Brindle Lane Bakery, Saltby. 26 March 2026, van 3.")],
    ):
        page.text(480, 112, "To: Brindle Lane Bakery, Saltby", **typed)
        page.text(480, 128, "26 March 2026, van 3", **typed)
    rows: list[list[CellText]] = [["Goods", "Sacks", "kg each", "kg"]]
    total = 0
    for goods, sacks, each in (
        ("Strong white flour", 14, 25),
        ("Wholemeal, stoneground", 6, 25),
        ("Rye, light", 3, 16),
        ("Semolina", 2, 12),
    ):
        total += sacks * each
        rows.append([goods, str(sacks), str(each), str(sacks * each)])
    rows.append(["Total", "25", "", str(total)])
    read = [list(row) for row in rows]
    # PLANTED: an 8 read as a 3, above a total that the table states itself.
    wrong = next(i for i, row in enumerate(read) if row[0] == "Rye, light")
    read[wrong][3] = "43"
    with page.region("table", "table", [grid(read)]) as table:
        draw_table(
            page,
            x,
            164,
            ((330, "left"), (110, "right"), (120, "right"), (142, "right")),
            rows,
            leading=31,
            size=12,
            font="typed",
            bold="typed-bold",
            strong=(len(rows) - 1,),
        )
    page.find(
        "tables",
        "does_not_add_up",
        "The total is stated as 572, and the rows above it add up to 567. A figure "
        "above may have been misread, or the page may itself be wrong.",
        element=table,
        block=1,
        rows=[len(rows)],
        columns=[4],
        found="572",
        expected="567",
    )
    # PLANTED: a part under a stain.
    with page.region(
        "paragraph",
        "text",
        error="the recogniser answered with nothing for a region with ink",
    ) as failed:
        page.text(x, 404, "Two sacks of rye to follow on Monday 30 March.", **typed)
        page.text(x, 422, "Keep dry. One pallet to go back with the van.", **typed)
    page.find(
        "reading",
        "failed",
        "There is ink here, but nothing came back.",
        element=failed,
    )
    with page.region("paragraph", "text", [words("Taken in by")]):
        page.text(x, 506, "Taken in by", **typed)
    with page.region("figure", "seal"):
        page.line(
            [
                (
                    x + 100 + step * 3.1,
                    500 - 15 * math.sin(step * 0.83) * math.cos(step * 0.19),
                )
                for step in range(50)
            ],
            width=1.3,
            colour=(0.15, 0.2, 0.5),
        )
    # The skew moves every box: the upright box around the turned one.
    centre = page.width / 2, page.height / 2
    angle = math.radians(SKEW)
    for element in page.elements:
        x0, y0, x1, y1 = element["box"]
        corners = [
            _turn(cx * page.width, cy * page.height, centre, angle)
            for cx in (x0, x1)
            for cy in (y0, y1)
        ]
        element["box"] = [
            round(min(corner[0] for corner in corners) / page.width, 4),
            round(min(corner[1] for corner in corners) / page.height, 4),
            round(max(corner[0] for corner in corners) / page.width, 4),
            round(max(corner[1] for corner in corners) / page.height, 4),
        ]
    return [page]


def _turn(
    x: float, y: float, centre: tuple[float, float], angle: float
) -> tuple[float, float]:
    # Anticlockwise as seen, as Pillow turns a picture.
    dx, dy = x - centre[0], y - centre[1]
    return (
        centre[0] + dx * math.cos(angle) + dy * math.sin(angle),
        centre[1] - dx * math.sin(angle) + dy * math.cos(angle),
    )


def askew(pages: Sequence[Page]) -> Image.Image:
    """The page as it lay on the scanner, before anything else befell it."""
    with closing(pdfium.PdfDocument(write_pdf(pages))) as pdf:
        clean = pdf[0].render(scale=150 / 72).to_pil().convert("L")
    return clean.rotate(SKEW, resample=Image.Resampling.BICUBIC, fillcolor=255)


def _scan(pages: Sequence[Page]) -> bytes:
    """The page as a scanner made it: askew, stained, noisy and on its side."""
    paper = askew(pages)
    width, height = paper.size
    shade = random.Random(14)  # noqa: S311 - the same noise each time
    noise = Image.frombytes(
        "L", (width // 2, height // 2), shade.randbytes((width // 2) * (height // 2))
    ).resize((width, height), Image.Resampling.BICUBIC)
    paper = ImageChops.multiply(paper, noise.point([225 + v // 9 for v in range(256)]))
    paper = paper.filter(ImageFilter.GaussianBlur(0.7))
    stain = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(stain)
    for step in range(46):
        cx = int(width * (0.09 + 0.47 * step / 46))
        cy = int(height * (0.695 + 0.012 * math.sin(step * 1.3)))
        r = 34 + int(9 * math.sin(step * 0.7))
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=74)
    paper = ImageChops.multiply(paper, stain.filter(ImageFilter.GaussianBlur(9)))
    tinted = Image.merge(
        "RGB",
        (
            paper,
            paper.point([int(v * 0.985) for v in range(256)]),
            paper.point([int(v * 0.95) for v in range(256)]),
        ),
    )
    data = io.BytesIO()
    # On its side in the file, and turned back by the page's rotation.
    tinted.transpose(Image.Transpose.ROTATE_90).save(data, "JPEG", quality=74)
    return write_scan_pdf(data.getvalue(), (height, width), (595, 842))


# --- Files -------------------------------------------------------------------


def _pdf(objects: Sequence[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        start,
    )
    return bytes(out)


def write_pdf(pages: Sequence[Page]) -> bytes:
    first = 3 + len(FONTS)
    fonts = [
        (
            f"<< /Type /Font /Subtype /Type1 /BaseFont /{name}"
            + ("" if key == "symbol" else " /Encoding /WinAnsiEncoding")
            + " >>"
        ).encode()
        for key, name in FONTS.items()
    ]
    names = " ".join(f"/{key} {3 + index} 0 R" for index, key in enumerate(FONTS))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            "<< /Type /Pages /Count {} /Kids [{}] >>".format(
                len(pages),
                " ".join(f"{first + 2 * index} 0 R" for index in range(len(pages))),
            )
        ).encode(),
        *fonts,
    ]
    for index, page in enumerate(pages):
        content = "\n".join(page.ops).encode("ascii")
        objects += [
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page.width:g} {page.height:g}]"
                f" /Resources << /Font << {names} >> >> /Contents {first + 2 * index + 1} 0 R >>"
            ).encode(),
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        ]
    return _pdf(objects)


def write_scan_pdf(
    jpeg: bytes, pixels: tuple[int, int], points: tuple[float, float]
) -> bytes:
    content = b"q %g 0 0 %g 0 0 cm /scan Do Q" % points
    return _pdf(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %g %g] /Rotate 90"
            b" /Resources << /XObject << /scan 5 0 R >> >> /Contents 4 0 R >>" % points,
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB"
            b" /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n%s\nendstream"
            % (*pixels, len(jpeg), jpeg),
        ]
    )


def to_json(value: Any, indent: int = 0) -> str:
    """JSON with each value that fits on a line written on one."""
    flat = json.dumps(value, ensure_ascii=False)
    if len(flat) + indent <= 110 or not isinstance(value, dict | list):
        return flat
    inner = " " * (indent + 2)
    if isinstance(value, dict):
        entries = cast(Json, value).items()
        lines = [f"{json.dumps(k)}: {to_json(v, indent + 2)}" for k, v in entries]
        opening, closing_ = "{", "}"
    else:
        lines = [to_json(entry, indent + 2) for entry in cast(list[Any], value)]
        opening, closing_ = "[", "]"
    body = f",\n{inner}".join(lines)
    return f"{opening}\n{inner}{body}\n{' ' * indent}{closing_}"


@dataclass(frozen=True)
class Sample:
    folder: str
    name: str
    pages: list[Page]
    checks: tuple[Json, ...]
    shape: str = "two-stage"
    scanned: bool = False


def _check(identifier: str, name: str, why: str | None = None) -> Json:
    state = {"state": "could_not_run", "why": why} if why else {"state": "done"}
    return {"id": identifier, "name": name, **state}


READING = _check("reading", "Every part found was read")
# What the app's own check of tables says of each sample's tables, which a test
# holds these to.
SHAPE = _check("tables", "Shape of tables")
BALANCES = _check("statement", "Balances of a statement")


NO_TOTAL = _check(
    "totals",
    "Sums of stated totals",
    "No stated total was recognised in its tables, so no sums were checked.",
)


def _totals(came_to: str) -> Json:
    return _check("tables", f"Shape of tables and their stated totals ({came_to})")


def samples() -> list[Sample]:
    return [
        # Its balances are checked by a check of its own, made up with it, so that
        # it is not said that no sums were.
        Sample(
            "statement", "statement-march.pdf", statement(), (READING, SHAPE, BALANCES)
        ),
        Sample(
            "invoice",
            "invoice-2026-0318.pdf",
            invoice(),
            (READING, _totals("1 adds up"), _check("invoice", "Sums of an invoice")),
        ),
        Sample(
            "report",
            "shrinkage-of-stoneware.pdf",
            report(),
            (READING, SHAPE, NO_TOTAL),
        ),
        Sample(
            "delivery",
            "delivery-note-4471.pdf",
            delivery(),
            (READING, _totals("1 adds up and 1 is marked")),
            scanned=True,
        ),
        Sample(
            "report-whole",
            "shrinkage-of-stoneware.pdf",
            report_whole(),
            (
                READING,
                _check(
                    "tables",
                    "Shape and stated totals of tables",
                    "The page was read whole, and this check does not look into such text.",
                ),
            ),
            shape="single-stage",
        ),
    ]


KINDS = ("failed", "doubtful", "does_not_add_up", "could_not_be_judged")


def documents(sample: Sample) -> dict[str, Json]:
    """The sample's JSON files, by their path in its folder."""
    findings = [finding for page in sample.pages for finding in page.findings]
    files: dict[str, Json] = {
        "document.json": {
            "id": sample.folder,
            "name": sample.name,
            "source": "recording",
            "made_up": True,
            "state": "finished",
            "revision": 1,
            "changed": [page.number for page in sample.pages],
            "read_by": {"recogniser": "none: written by hand", "shape": sample.shape},
            "pages": [
                {
                    "number": page.number,
                    "width": page.width,
                    "height": page.height,
                    "unit": "point",
                    "state": "done",
                }
                for page in sample.pages
            ],
            "findings": {
                kind: sum(finding["kind"] == kind for finding in findings)
                for kind in KINDS
            },
            "checks": list(sample.checks),
        }
    }
    for page in sample.pages:
        files[f"pages/{page.number}.json"] = {
            "number": page.number,
            "elements": page.elements,
            "findings": page.findings,
        }
    files["result.json"] = result(sample)
    return files


def _table_text(table: Json) -> str:
    """The table of a block as the HTML a recogniser writes."""
    cells = tuple(
        Cell(
            cell["row"] - 1,
            cell["column"] - 1,
            cell.get("row_span", 1),
            cell.get("column_span", 1),
            cell["text"],
            cell.get("header", False),
        )
        for cell in table["cells"]
    )
    made = Table(
        cells,
        table["rows"],
        table["columns"],
        table["header_rows"],
        table.get("caption", ""),
        overhanging=(),
        clipped=(),
    )
    return to_html(made)


def _source(block: Json) -> str:
    """A block as it stands in the text of a result."""
    match block["kind"]:
        case "table":
            return _table_text(block["table"])
        case "formula":
            return block["latex"]
        case _:
            written = "".join(
                f"${run['math']}$" if "math" in run else run["text"]
                for run in block["runs"]
            )
            level = block.get("heading")
            return f"{'#' * level} {written}" if level else written


def _element(element: Json, page: int, order: int) -> Json:
    """An element of a page's file as ``result.v1`` has it."""
    made: Json = {
        "id": element["id"],
        "type": element["type"],
        "page": page,
        "bounding_box": element["box"],
        "reading_order": order,
        "status": element["status"],
    }
    if "label" in element:
        made["layout_label"] = element["label"]
    if element["status"] == "failed":
        return made | {"error": {"message": element["error"]}}
    blocks = element["blocks"]
    if element.get("whole_page"):
        parts = (
            f"$${_source(block)}$$" if block["kind"] == "formula" else _source(block)
            for block in blocks
        )
        return made | {"text": "\n\n".join(parts), "text_format": "markdown"}
    formats = {"table": "html", "formula": "latex"}
    text = "\n\n".join(map(_source, blocks))
    if format_ := formats.get(element["type"]):
        made["text_format"] = format_
    return made | {"text": text}


def result(sample: Sample) -> Json:
    """What the sample's pages hold, as the ``result.v1`` of their reading."""
    elements = [
        (page.number, element) for page in sample.pages for element in page.elements
    ]
    made = {
        "schema_version": "1.0.0",
        "pages": [
            {
                "number": page.number,
                "width": page.width,
                "height": page.height,
                "unit": "point",
            }
            for page in sample.pages
        ],
        "markdown": "",
        "elements": [
            _element(element, page, order)
            for order, (page, element) in enumerate(elements)
        ],
    }
    read = Result.model_validate(made)
    return made | {"markdown": to_markdown(read.elements)}


def corrections(document: bytes, files: dict[str, Json]) -> Json:
    """What a person might have put right in the statement. The result it names
    is its pages' files as they are written, as the app takes it."""
    pages = [
        to_json(value) + "\n"
        for name, value in files.items()
        if name.startswith("pages/")
    ]
    digit = files["pages/1.json"]["findings"][0]
    lost = files["pages/2.json"]["findings"][0]
    failed = files["pages/3.json"]["findings"][-1]
    return {
        "schema_version": "1.0.0",
        "document": f"sha256:{hashlib.sha256(document).hexdigest()}",
        "result": f"sha256:{hashlib.sha256(''.join(pages).encode()).hexdigest()}",
        "revision": 3,
        "corrections": [
            {
                "place": {
                    "element": digit["element"],
                    "block": 1,
                    "row": digit["rows"][0],
                    "column": digit["columns"][0],
                },
                "read": digit["found"],
                "now": digit["expected"],
                "at": "2026-12-27T18:12:00Z",
            },
            {
                "row_added": {
                    "id": "a1",
                    "element": lost["element"],
                    "block": 1,
                    "before": lost["rows"][0],
                },
                "now": [
                    "18 Mar",
                    "Paper bags, Wick Packaging",
                    "96.35",
                    "",
                    "5,528.88",
                ],
                "at": "2026-12-27T18:12:40Z",
            },
            {"finding": failed["id"], "looked_at": True, "at": "2026-12-27T18:13:10Z"},
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Make the app's sample documents.")
    parser.add_argument("--into", type=Path, default=SAMPLES)
    into = cast(Path, parser.parse_args().into)
    with ThreadPoolExecutor() as pictures:
        for sample in samples():
            folder = into / sample.folder
            (folder / "pages").mkdir(parents=True, exist_ok=True)
            data = _scan(sample.pages) if sample.scanned else write_pdf(sample.pages)
            (folder / "document.pdf").write_bytes(data)
            files = documents(sample)
            if sample.folder == "statement":
                files["corrections.json"] = corrections(data, files)
            for name, value in files.items():
                (folder / name).write_text(to_json(value) + "\n", encoding="utf-8")
            opened = open_document(data)
            for page in opened.pages:
                # Encoding is the slow part, and Pillow does it outside Python's lock.
                pictures.submit(
                    opened.render(page.number).image.save,
                    folder / "pages" / f"{page.number}.webp",
                    lossless=not sample.scanned,
                    quality=82 if sample.scanned else 80,
                    method=4,
                )
            print(f"{sample.folder}: {len(opened.pages)} page(s), {len(data):,} bytes")


if __name__ == "__main__":
    main()
