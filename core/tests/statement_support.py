"""Results of made-up bank and card statements, for the statement checks."""

from collections.abc import Sequence

from slm_ocr.pipeline.financial import StatementReport, check_statement_result
from slm_ocr.result import Result

Block = tuple[str, str, int]
"""A block's element type, its text and its page."""

Written = Block | tuple[str, str, int, str]
"""A block, and ``md`` for a table written in Markdown."""


def table(rows: Sequence[Sequence[str]], *, page: int = 1) -> Block:
    """A table as a recogniser writes one, its first row the headings."""
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return ("table", f"<table>{body}</table>", page)


def text(words: str, *, page: int = 1) -> Block:
    return ("paragraph", words, page)


def result(*blocks: Written) -> Result:
    pages = max((block[2] for block in blocks), default=1)
    elements: list[dict[str, object]] = []
    for order, (kind, words, page, *markdown) in enumerate(blocks):
        element: dict[str, object] = {
            "id": f"p{page}-{order + 1}",
            "type": kind,
            "page": page,
            "bounding_box": [0.1, 0.1, 0.9, 0.2],
            "reading_order": order,
            "status": "succeeded",
            "text": words,
        }
        if kind == "table":
            element["text_format"] = "markdown" if markdown else "html"
        elements.append(element)
    return Result.model_validate(
        {
            "schema_version": "1.0.0",
            "pages": [
                {"number": number, "width": 9, "height": 9, "unit": "pixel"}
                for number in range(1, pages + 1)
            ],
            "markdown": "",
            "elements": elements,
        },
        strict=False,
    )


def check(*blocks: Block) -> StatementReport:
    return check_statement_result(result(*blocks))


HEADINGS = ["Date", "Details", "Paid out", "Paid in", "Balance"]

# The statement of the failure set, as a recogniser would write it.
LINES = [
    ["01 Mar", "Balance brought forward", "", "", "2,480.15"],
    ["03 Mar", "Ostrander Bakery Supplies", "318.40", "", "2,161.75"],
    ["05 Mar", "Takings, market stall", "", "1,204.00", "3,365.75"],
    ["09 Mar", "Rent of the net loft", "950.00", "", "2,415.75"],
    ["12 Mar", "Van repair, T. Merrin", "276.35", "", "2,139.40"],
    ["17 Mar", "Takings, market stall", "", "987.60", "3,127.00"],
    ["21 Mar", "Wages", "1,450.00", "", "1,677.00"],
    ["24 Mar", "Refund of deposit", "", "75.00", "1,752.00"],
    ["28 Mar", "Harbour dues", "64.90", "", "1,687.10"],
]


def british(
    lines: Sequence[Sequence[str]] = LINES, closing: str = "1,687.10"
) -> tuple[Block, ...]:
    return (
        ("title", "Quillon Harbour Mutual", 1),
        text("Statement of account 00418-2207 for March 2031"),
        table([HEADINGS, *lines]),
        text(f"Closing balance: {closing}"),
    )


def edited(row: int, column: int, value: str) -> list[list[str]]:
    """``LINES`` with one cell changed. ``row`` is the table's, from 1, so that
    the headings are row 1."""
    lines = [list(line) for line in LINES]
    lines[row - 2][column - 1] = value
    return lines
