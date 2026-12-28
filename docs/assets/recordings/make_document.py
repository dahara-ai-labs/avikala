"""Makes ``invoice.pdf``, the made-up document that the recordings read.

    uv run --locked python docs/assets/recordings/make_document.py invoice.pdf

Two pages with invented names and figures, drawn as the app's samples are
(``clients/app/scripts/make_samples.py``). Page 1 has a table whose **printed
total is wrong on purpose**, so that the mark in the app and in ``check`` is a
true finding of a true reading. Page 2 has a paragraph and a bar chart, which the
default recogniser does not read. The same bytes come out every time.
"""

import argparse
import sys
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[3] / "clients/app/scripts"))

from make_samples import (
    GREY,
    RULE,
    CellText,
    Colour,
    Page,
    Span,
    draw_table,
    money,
    write_pdf,
)

INK: Colour = (0.16, 0.25, 0.2)
BAR: Colour = (0.33, 0.5, 0.4)

# Item, how many, and the price of one.
ITEMS = (
    ("Rye flour, 25 kg sack", 12, "18.40"),
    ("Baking parchment, roll", 30, "4.25"),
    ("Proofing basket, cane", 16, "9.75"),
    ("Dough scraper, steel", 24, "3.10"),
    ("Delivery, northern route", 1, "45.00"),
)
# The items come to 623.70: the invoice adds up 40 too much.
PRINTED_TOTAL = Decimal("663.70")

DELIVERED = (("January", 14), ("February", 19), ("March", 27))


def amounts() -> list[Decimal]:
    return [count * Decimal(price) for _, count, price in ITEMS]


def _rows() -> list[list[CellText]]:
    rows: list[list[CellText]] = [["Item", "Quantity", "Price", "Amount"]]
    for (name, count, price), amount in zip(ITEMS, amounts(), strict=True):
        rows.append([name, str(count), price, money(amount)])
    rows.append([Span("Total", 3), money(PRINTED_TOTAL)])
    return rows


def table_html() -> str:
    """The table as a recogniser would give it, for the stand-in of a dry run."""
    lines: list[str] = []
    for row in _rows():
        cells = "".join(
            f'<td colspan="{cell.columns}">{cell.text}</td>'
            if isinstance(cell, Span)
            else f"<td>{cell}</td>"
            for cell in row
        )
        lines.append(f"<tr>{cells}</tr>")
    return f"<table>{''.join(lines)}</table>"


def _first_page() -> Page:
    page = Page(1)
    x = 54.0
    page.text(x, 76, "Quillfern Supply", font="serif-bold", size=24, colour=INK)
    page.text(x, 94, "for bakeries", font="italic", size=13, colour=INK)
    for line, y in (("4 Malthouse Yard", 68), ("Orrinby OR2 7QF", 81)):
        page.text(541, y, line, size=9, align="right", colour=GREY)
    page.text(x, 152, "Invoice 2027-0142", font="serif-bold", size=18)
    page.text(x, 178, "For Harbour Lane Bakery, 9 Harbour Lane, Orrinby", size=10)
    page.text(x, 192, "12 April 2027. To be paid by 12 May 2027.", size=10)
    y = draw_table(
        page,
        x,
        218,
        ((247, "left"), (70, "right"), (80, "right"), (90, "right")),
        _rows(),
        leading=26,
        size=10,
        strong=(len(ITEMS) + 1,),
        band=(0.91, 0.95, 0.92),
    )
    page.flow(
        x,
        y + 40,
        340,
        [
            "Please pay by bank transfer and give the number of the invoice. Flour "
            "keeps for six months in a dry place; tell us if a sack arrives torn."
        ],
        font="sans",
        size=10,
        leading=15,
    )
    return page


def _second_page() -> Page:
    page = Page(2)
    x = 54.0
    page.text(x, 92, "Deliveries this quarter", font="serif-bold", size=18)
    page.flow(
        x,
        122,
        487,
        [
            "Your orders of flour grew through the winter. From May the northern "
            "route leaves on Tuesdays and Fridays, so an order placed by noon the "
            "day before reaches you with the morning round."
        ],
        size=11,
        leading=16,
    )
    left, base, high = 96.0, 470.0, 220.0
    page.text(x, 214, "Sacks of flour delivered", font="bold", size=10)
    for value in (0, 10, 20, 30):
        y = base - high * value / 30
        page.line([(left, y), (520, y)], width=0.5, colour=RULE)
        page.text(left - 8, y + 3, str(value), size=9, align="right", colour=GREY)
    for index, (month, sacks) in enumerate(DELIVERED):
        at = left + 40 + index * 135
        top = base - high * sacks / 30
        page.fill(at, top, at + 76, base, BAR)
        page.text(at + 38, top - 6, str(sacks), size=10, align="centre")
        page.text(at + 38, base + 16, month, size=10, align="centre")
    return page


def invoice_pdf() -> bytes:
    return write_pdf([_first_page(), _second_page()])


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Make the recordings' document.")
    parser.add_argument("output", type=Path, help="where to write the PDF")
    parser.parse_args(argv).output.write_bytes(invoice_pdf())


if __name__ == "__main__":
    main()
