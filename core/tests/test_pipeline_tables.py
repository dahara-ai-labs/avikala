"""The tables of a result, and what their columns hold."""

import re
from decimal import Decimal

import pytest

from slm_ocr.pipeline import tables
from slm_ocr.pipeline.table_grid import Table, read_table
from slm_ocr.pipeline.tables import (
    Certainty,
    Column,
    column_reading,
    heading_rows,
    rows_above_values,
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


def test_the_rows_above_the_values_of_a_table_that_marks_none() -> None:
    assert rows_above_values(table_of("Item|2023|2024", "a|1|2")) == 1
    assert rows_above_values(table_of("Item|Revenue", "a|₹5 Cr")) == 1
    # With no number at all, nothing says which rows head the others.
    assert rows_above_values(table_of("a|b")) == 0
    assert rows_above_values(table_of("a|1", head="x|y")) == 1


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


@pytest.mark.parametrize(
    "texts",
    [
        ("12 500",),
        ("12 500", "980"),
        # Whole numbers and a decimal elsewhere show no grouping by spaces.
        ("12 500", "1,200.00"),
        ("1 000 000", "2 000"),
        ("$12 500", "$2"),
    ],
)
def test_a_plain_space_parts_thousands_only_where_the_column_shows_it(
    texts: tuple[str, ...],
) -> None:
    rows = (f"{n}|{text}" for n, text in enumerate(texts))
    column = column_reading(table_of(*rows, head="x|y"), 1)

    spaced = [cell for cell in column.cells if " " in cell.text]
    assert [cell.certainty for cell in spaced] == [Certainty.AMBIGUOUS] * len(spaced)
    assert [cell.number for cell in spaced] == [None] * len(spaced)


@pytest.mark.parametrize(
    "proof", ["1 265,30", "1 265.30", "1\u00a0265", "1\u202f265", "1\u2009265"]
)
def test_a_number_that_shows_spaced_groups_proves_them_for_its_column(
    proof: str,
) -> None:
    column = column_reading(table_of("a|12 500", f"b|{proof}", head="x|y"), 1)

    first, second = column.cells
    assert (first.certainty, str(first.number and first.number.value)) == (
        Certainty.CERTAIN,
        "12500",
    )
    assert second.certainty is Certainty.CERTAIN


@pytest.mark.parametrize(
    "texts",
    [
        ("(1)",),
        ("(1)", "(2)", "(2024)"),
        ("(1)", "-120.00", "120.00", "5"),
        ("**(1)**", "( 2 )"),
    ],
)
def test_a_lone_bracketed_number_is_not_taken_for_a_negative_one(
    texts: tuple[str, ...],
) -> None:
    rows = (f"{n}|{text}" for n, text in enumerate(texts))
    column = column_reading(table_of(*rows, head="x|y"), 1)

    for cell in column.cells:
        bracketed = "(" in cell.text
        assert (cell.certainty is Certainty.AMBIGUOUS) is bracketed, cell.text


@pytest.mark.parametrize(
    "amount", ["(120.00)", "(120,50)", "($5)", "(3 %)", "(1,200,000)", "(1,200)"]
)
def test_a_bracketed_amount_shows_that_brackets_mean_minus(amount: str) -> None:
    column = column_reading(table_of("a|(1)", f"b|{amount}", head="x|y"), 1)

    first = column.cells[0]
    assert (first.certainty, str(first.number and first.number.value)) == (
        Certainty.CERTAIN,
        "-1",
    )


@pytest.mark.parametrize(
    "cell",
    [
        "12<br>500",
        "12\n500",
        "12 \r\n 500",
        "<p>12</p><p>500</p>",
        "<div>1</div><div>250</div>",
        "12<hr>500",
        "<ul><li>12</li><li>500</li></ul>",
        "<table><tr><td>12</td><td>500</td></tr></table>",
        "12<br>500,00",
        "<table><tr><td>12</td><td>500,00</td></tr></table>",
        "12<sup>1</sup>",
        "10<sup>3</sup>",
        "12<sub>2</sub>",
        "12/500",
        "12 / 500",
        "12-500",
        "12 - 500",
        "12\u2013500",
        "1,234,<br>567",
        "12.<br>50",
        "12<br>,50",
        "12<br>-500",
    ],
)
def test_two_printed_things_are_never_read_as_one_number(cell: str) -> None:
    # The column shows spaced groups, so that no other rule is what holds.
    table = table_of(f"a|{cell}", "b|1 000,00", head="x|y")

    first = column_reading(table, 1).cells[0]

    assert first.number is None, first.text


WORDS = [f"term {number}|what it means" for number in range(11)]


@pytest.mark.parametrize(
    ("rows", "count"),
    [
        # Words alone, forms, lists, specifications and checklists.
        (["Term|Meaning", *WORDS, "limit|40"], 0),
        (["Term|Meaning", "term|what it means"], 0),
        (["Name|A. Person", "Address|1 High Street", "Age|45", "Phone|n/a"], 0),
        (["Material|steel", "Height|2 m", "Colour|red"], 0),
        (["Door locked|yes", "Windows shut|yes", "Alarm set|no"], 0),
        (["A|Active", "B|Blocked", "C|Closed"], 0),
        # A list continued from the page before, and a section at the start.
        (["Rent, see note|", "Wages|1,436.52"], 0),
        (["Assets||", "Cash|1.00|2.00", "Debtors|3.00|4.00"], 0),
        (["limit|40", "Term|Meaning"], 0),
        (["1|Apples|red", "2|Pears|green"], 0),
        (["1|2", "3|4"], 0),
        # A row of words, years or dates over values.
        (["Date|Event|Cost", "2 Mar|Opened|", "3 Mar|Visited|", "4 Mar|Paid|12.00"], 1),
        (["Item|Room|Amount", "Office||", "Chairs|12|120.00"], 1),
        (["|2023|2022", "Rent|1,203.10|1,107.20", "Total|1,203.10|1,107.20"], 1),
        (["|31.12.2023|2 Mar 2022", "Rent|1,203|1,107"], 1),
        (["|2023*|2022", "Rent|1,203|1,107"], 1),
        (["|£000|£000", "Rent|1,203|1,107"], 1),
        (["Item|2023|Change", "Rent|1,203|4 %"], 1),
        (["|2023|2022", "Assets||", "Cash|1.00|2.00"], 1),
        # A column that is empty throughout does not stop it, a column whose
        # head is empty does.
        (["Item||Cost|VAT", "a||1.00|0.20", "b||2.00|0.40"], 1),
        (["Item||Cost", "a|b|1.00"], 0),
        # Two columns do not tell a list with prices from a form.
        (["Item|Amount", "Office|", "Chairs|120.00"], 0),
        (["|2023", "Rent|1,203", "Heat|1,107"], 0),
        (["Item||Cost", "a||1.00", "b||2.00"], 0),
        # Amounts head nothing.
        (["Capital|5,000|1", "Wages|3,418|2"], 0),
        (["Item|1,203 1,107|Cost", "Rent|10|5"], 0),
        (["Item|£5 m|Cost", "Rent|10|5"], 0),
        # Units and scales right below.
        (["|2023|2022", "|£000|£000", "Rent|1,203|1,107"], 2),
        (["Item|2023|2022", "|EUR|EUR", "Rent|1,203|1,107"], 2),
        (["|2023|2022", "(in thousands)||", "Rent|1,203|1,107"], 2),
        (["|2023|2022", "|1,000 EUR|1,000 EUR", "Rent|1,203|1,107"], 2),
        (["|Share|Part", "|%|%", "Rent|12|8"], 2),
        # Titles over all columns and joined cells above.
        (["[1x3]Costs", "Item|Net|Tax", "Rent|1.00|0.20"], 2),
        (
            ["[1x1]|[1x2]2023|[1x2]2022", "Item|Q1|Q2|Q1|Q2", "a|1|2|3|4", "b|5|6|7|8"],
            2,
        ),
        (["[2x1]Item|[1x2]Amount", "Net|Tax", "Rent|1.00|0.20"], 2),
        (["[1x3]Costs", "||", "Item|Net|Tax", "Rent|1.00|0.20"], 3),
        (["[1x3]Costs", "|2023|2022", "|£|£", "Rent|1.00|0.20"], 3),
        # A title alone, or above a row that heads nothing.
        (["[1x3]Costs", "Rent|1.00|2.00", "Heat|2.00|3.00"], 0),
        (["[1x2]Contact details", "Name|A. Person", "Age|45", "Town|Leeds"], 0),
        (["[1x3]Costs", "Item|Cost|", "|Net|Tax", "Rent|1.00|0.20"], 0),
        # A row above without a joined cell is no part of a head.
        (["Item|Code|Cost", "Office|tbc|tbc", "Chairs|C1|120.00", "Desks|D1|80.00"], 1),
        (["Item|Amount|", "|Net|Tax", "Rent|1.00|0.20"], 0),
        # Three rows at most, and never all of them.
        (["[1x3]A", "[1x3]B", "|x|y", "|£|£", "c|1.0|2.0"], 3),
        (["[1x3]A", "[1x3]B", "[1x3]C", "|x|y", "c|1.0|2.0"], 0),
        (["|2023", "|£"], 0),
        (["Term|Meaning"], 0),
        (["Value", "1.00"], 0),
    ],
)
def test_the_heading_rows_of_a_table_that_marks_none(
    rows: list[str], count: int
) -> None:
    def cell(text: str) -> str:
        if found := re.match(r"\[([0-9])x([0-9])\]", text):
            spans = f' rowspan="{found[1]}" colspan="{found[2]}"'
            return f"<td{spans}>{text[found.end() :]}</td>"
        return f"<td>{text}</td>"

    html = "".join(f"<tr>{''.join(map(cell, row.split('|')))}</tr>" for row in rows)
    table = read_table(f"<table>{html}</table>", TextFormat.HTML)
    assert table is not None

    assert heading_rows(table) == count


@pytest.mark.parametrize(
    ("rows", "count"),
    [
        # A year with a note still heads its column.
        (["|2023<sup>1</sup>|2022", "Rent|1.00|2.00", "Heat|3.00|4.00"], 1),
        # A marked amount is a value, and no name of a column.
        (["Item|Net|Tax", "Rent|1,200<sup>2</sup>|45<sup>1</sup>"], 1),
        (["Item|1,200<sup>2</sup>|Tax", "Rent|1.00|0.20"], 0),
        (["Item|45<sup>1</sup>|Tax", "Rent|1.00|0.20"], 0),
    ],
)
def test_marked_text_in_a_table_that_marks_no_heading(
    rows: list[str], count: int
) -> None:
    html = "".join(
        f"<tr>{''.join(f'<td>{c}</td>' for c in row.split('|'))}</tr>" for row in rows
    )
    table = read_table(f"<table>{html}</table>", TextFormat.HTML)
    assert table is not None

    assert heading_rows(table) == count


def test_header_rows_that_are_marked_are_the_heading_rows() -> None:
    table = read_table(
        "<table><tr><th>1</th></tr><tr><th>2</th></tr><tr><td>3</td></tr></table>",
        TextFormat.HTML,
    )
    assert table is not None

    assert heading_rows(table) == 2
