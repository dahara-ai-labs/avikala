"""The tables of a result, and what their columns hold."""

from decimal import Decimal

import pytest

from slm_ocr.pipeline import tables
from slm_ocr.pipeline.table_grid import Table, read_table
from slm_ocr.pipeline.tables import (
    Certainty,
    Column,
    column_reading,
    heading_rows,
    tables_of,
)
from slm_ocr.result import Result, TextFormat


def table_of(*rows: str, head: str = "", caption: str = "") -> Table:
    def row(cells: str, tag: str) -> str:
        inner = "".join(f"<{tag}>{cell}</{tag}>" for cell in cells.split("|"))
        return f"<tr>{inner}</tr>"

    header = f"<thead>{row(head, 'th')}</thead>" if head else ""
    body = "".join(row(cells, "td") for cells in rows)
    html = f"<table><caption>{caption}</caption>{header}{body}</table>"
    table = read_table(html, TextFormat.HTML)
    assert table is not None
    return table


def readings(column: Column) -> list[tuple[str, Certainty, str | None]]:
    return [
        (cell.text, cell.certainty, cell.number and str(cell.number.value))
        for cell in column.cells
    ]


def test_a_column_is_read_as_numbers_with_what_is_certain() -> None:
    table = table_of("a|1.265,00", "b|1.265", "c|-", "d|n/a", head="x|EUR")

    column = column_reading(table, 1)

    assert readings(column) == [
        ("1.265,00", Certainty.CERTAIN, "1265.00"),
        ("1.265", Certainty.CERTAIN, "1265"),
        ("-", Certainty.BLANK, None),
        ("n/a", Certainty.NOT_A_NUMBER, None),
    ]
    assert (column.heading, column.decimal_mark, column.currency) == (
        ("EUR",),
        ",",
        "EUR",
    )
    assert (column.percent, column.scale) == (False, 1)
    assert [cell.row for cell in column.cells] == [1, 2, 3, 4]


def test_a_mark_that_the_column_does_not_settle_is_ambiguous() -> None:
    column = column_reading(table_of("a|1,250", "b|2,125"), 1)

    assert column.decimal_mark is None
    assert {cell.certainty for cell in column.cells} == {Certainty.AMBIGUOUS}


@pytest.mark.parametrize(
    "texts",
    [
        ("1.250", "2"),
        ("1.125", "3", "7"),
        ("1,250", "2"),
        ("1.265", "980"),
        ("123456789012345", "1,265"),
        # Each has a mark before three digits, so neither proves the other.
        ("1,265", "2,000"),
        ("$1.250", "$2"),
        ("1.250 %", "2 %"),
    ],
)
def test_whole_numbers_and_places_prove_no_decimal_mark(
    texts: tuple[str, ...],
) -> None:
    rows = (f"{n}|{text}" for n, text in enumerate(texts))
    column = column_reading(table_of(*rows, head="x|y"), 1)

    assert column.decimal_mark is None
    for cell in column.cells:
        unsure = "," in cell.text or "." in cell.text
        assert cell.certainty is (Certainty.AMBIGUOUS if unsure else Certainty.CERTAIN)
        assert (cell.number is None) is unsure


@pytest.mark.parametrize(
    ("proof", "value"),
    [
        # Both marks, the other mark before one or two digits, a mark before
        # other than three digits, and a mark written twice.
        ("1,000.00", "1.250"),
        ("1.000,00", "1250"),
        ("2.5", "1.250"),
        ("2,50", "1250"),
        ("0.125", "1.250"),
        ("1,000,000", "1.250"),
        ("1.000.000", "1250"),
    ],
)
def test_a_mark_is_proved_by_another_number_of_the_column(
    proof: str, value: str
) -> None:
    column = column_reading(table_of("a|1.250", f"b|{proof}", head="x|y"), 1)

    assert readings(column)[0] == ("1.250", Certainty.CERTAIN, value)


@pytest.mark.parametrize(
    "cell",
    ["₹5 Cr", "2.5 Cr", "₹2.50 Cr", "5 lakh", "12k", "$5M", "1.2bn", "3 Mio."],
)
def test_a_number_with_a_scale_word_is_ambiguous(cell: str) -> None:
    [found] = column_reading(table_of(f"a|{cell}", head="x|y"), 1).cells

    assert (found.certainty, found.number) == (Certainty.AMBIGUOUS, None)


def test_a_credit_is_read_where_the_amount_has_its_cents() -> None:
    [found] = column_reading(table_of("a|1,200.00 Cr", head="x|y"), 1).cells

    assert found.number is not None
    assert (found.number.value, found.number.marker) == (Decimal("1200.00"), "CR")


@pytest.mark.parametrize(
    ("heading", "caption", "scale"),
    [
        ("Amount (in thousands)", "", 1_000),
        ("$'000", "", 1_000),
        ("€m", "", 1_000_000),
        ("USD bn", "", 1_000_000_000),
        ("TEUR", "", 1_000),
        ("k€", "", 1_000),
        ("₹ Cr", "", 10_000_000),
        ("₹ in lakhs", "", 100_000),
        ("Amount", "All figures in millions", 1_000_000),
        ("Length (m)", "", 1),
        ("Model 1,000", "", 1),
        ("£ thousands", "in millions", None),
    ],
)
def test_the_scale_that_a_heading_or_the_caption_states(
    heading: str, caption: str, scale: int | None
) -> None:
    column = column_reading(table_of("a|12", head=f"x|{heading}", caption=caption), 1)

    assert column.scale == scale
    [cell] = column.cells
    assert cell.certainty is (
        Certainty.AMBIGUOUS if scale is None else Certainty.CERTAIN
    )


def test_the_unit_written_with_the_numbers() -> None:
    money = column_reading(table_of("a|$1.00", "b|2.00", head="x|EUR"), 1)
    mixed = column_reading(table_of("a|$1.00", "b|€2.00"), 1)
    shares = column_reading(table_of("a|10 %", "b|20 %"), 1)
    plain = column_reading(table_of("a|1"), 1)

    assert (money.currency, mixed.currency, plain.currency) == ("$", None, "")
    assert (shares.percent, plain.percent) == (True, False)


def test_the_heading_rows_of_a_table_that_marks_none() -> None:
    assert heading_rows(table_of("Item|2023|2024", "a|1|2")) == 1
    assert heading_rows(table_of("Item|Revenue", "a|₹5 Cr")) == 1
    # With no number at all, nothing says which rows head the others.
    assert heading_rows(table_of("a|b")) == 0
    assert heading_rows(table_of("a|1", head="x|y")) == 1


def element(number: int, **fields: object) -> dict[str, object]:
    return {
        "id": f"p1-{number}",
        "type": "table",
        "page": 1,
        "bounding_box": [0.1, 0.1, 0.9, 0.2],
        "reading_order": number,
        "status": "succeeded",
        "text_format": "html",
        "text": "<table><tr><td>a</td></tr></table>",
    } | fields


def result_of(*elements: dict[str, object]) -> Result:
    return Result.model_validate(
        {
            "schema_version": "1.0.0",
            "pages": [{"number": 1, "width": 595, "height": 842, "unit": "point"}],
            "markdown": "",
            "elements": list(elements),
        }
    )


def test_the_tables_of_a_result() -> None:
    result = result_of(
        element(3, type="other"),
        element(1),
        element(2, text=""),
        element(4, type="other", text="A\n\n<table></table>", text_format="markdown"),
        element(5, type="paragraph", text="No table.", text_format=None),
    )

    assert [(found.element.id, found.table is None) for found in tables_of(result)] == [
        ("p1-1", False),
        ("p1-2", True),
        ("p1-3", False),
        ("p1-4", True),
    ]


def test_a_table_whose_reading_fails_is_listed_unread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(text: str, text_format: TextFormat) -> None:
        raise ValueError("SECRET")

    monkeypatch.setattr(tables, "read_table", fail)

    [found] = tables_of(result_of(element(1)))

    assert found.table is None
