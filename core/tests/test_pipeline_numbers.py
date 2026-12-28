"""Reading a table's cell as a decimal number, only where that is certain."""

from decimal import Decimal

import pytest

from avikala.pipeline import numbers
from avikala.pipeline.numbers import (
    Ambiguous,
    Number,
    decimal_mark_of,
    is_blank,
    read_number,
)
from avikala.pipeline.table_grid import read_table
from avikala.result import TextFormat


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("0", "0"),
        ("42", "42"),
        ("2024", "2024"),
        ("1,265.30", "1265.30"),
        ("1.265,30", "1265.30"),
        ("1 265,30", "1265.30"),
        ("1 265.30", "1265.30"),
        # Spaces that do not break a line: U+00A0, U+2009 and U+202F.
        ("1\u00a0265,30", "1265.30"),
        ("1\u2009265\u202f000", "1265000"),
        ("1 265 000", "1265000"),
        ("1'265.30", "1265.30"),
        ("1,265,000", "1265000"),
        ("1.265.000", "1265000"),
        ("1,23,45,678.00", "12345678.00"),
        ("12,5", "12.5"),
        ("0,265", "0.265"),
        ("1265,300", "1265.300"),
        (".5", "0.5"),
        ("(120.00)", "-120.00"),
        ("\u22125", "-5"),
        ("\u20135", "-5"),
        ("-5", "-5"),
        ("+5", "5"),
        ("5-", "-5"),
        ("€ 0,05", "0.05"),
        ("$1,200.50", "1200.50"),
        ("-$5.00", "-5.00"),
        ("$-5.00", "-5.00"),
        ("($5.00)", "-5.00"),
        ("(5.00) €", "-5.00"),
        ("USD 12.00", "12.00"),
        ("12.00 EUR", "12.00"),
        ("Rs. 40", "40"),
        ("12 %", "12"),
        ("1,200.00*", "1200.00"),
        ("1,200.00 †", "1200.00"),
        ("1,200.00¹", "1200.00"),
        ("1,200.00 (1)", "1200.00"),
        ("1,200.00¹ $^{2}$", "1200.00"),
        ("455 [1]", "455"),
        ("455*", "455"),
        ("1,200.00(a)", "1200.00"),
        ("1,200.00 [2]", "1200.00"),
        ("1,200.00 $^{1}$", "1200.00"),
        ("250.00 CR", "250.00"),
        ("**1,200.00**", "1200.00"),
    ],
)
def test_a_number_is_read(text: str, value: str) -> None:
    number = read_number(text)

    assert isinstance(number, Number)
    assert number.value == Decimal(value)
    assert str(number.value) == value


def test_what_a_number_says_besides_its_value() -> None:
    assert read_number("12 %") == Number(Decimal("12"), places=0, percent=True)
    assert read_number("€ 0,05") == Number(Decimal("0.05"), places=2, currency="€")
    assert read_number("2.00 Cr") == Number(Decimal("2.00"), places=2, marker="CR")
    assert read_number("2.5 DR.") == Number(Decimal("2.5"), places=1, marker="DR")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "-",
        "Rent",
        "n/a",
        "000123",
        "007",
        "00.5",
        "1.2.3",
        "12.03.2024",
        "12/03/2024",
        "12-14",
        "+44 20 7946",
        "1,26,5",
        "12,34.5",
        "1.265,30,1",
        "1,265.30.1",
        "1 26",
        "1,200.00 340.00",
        "(5",
        "5)",
        "$5€",
        "-(5)",
        "--5",
        "5 %%",
        "1" * 41,
        "1e5",
        "½",
        "²",
        "\u0661\u0662",  # Arabic-Indic digits, alone and as decimals.
        "1.265,\u0661\u0662",
        "1,265.\u0661\u0662",
        "\uff11\uff12",  # Full-width digits.
        "1,234.5\u2460",  # A circled footnote mark, a subscript and a digit with
        "1,234.5\u2082",  # its full stop: digits to `str.isdigit`, not numbers.
        "1.234,5\u2488",
        # A footnote's mark after a whole number cannot be told from a power.
        "10\u00b2",
        "10\u2076",
        "10 $^2$",
        "12 (1)",
        # A crore, or a credit: ten million apart.
        "2 Cr",
        "2.5 Cr",
        "\u20b95 Cr",
        "\u20b9 2.50 Cr",
        "Rs. 1,200.00 CR",
        "5 lakh",
        "12k",
        "1.2bn",
    ],
)
def test_what_is_not_certainly_a_number_is_not_read(text: str) -> None:
    assert read_number(text) is None


@pytest.mark.parametrize(
    ("text", "grouped", "decimal", "mark"),
    [
        ("1,265", "1265", "1.265", ","),
        ("1.265", "1265", "1.265", "."),
        ("(12,500)", "-12500", "-12.500", ","),
        ("$ 1,265", "1265", "1.265", ","),
    ],
)
def test_one_mark_before_three_digits_is_ambiguous(
    text: str, grouped: str, decimal: str, mark: str
) -> None:
    number = read_number(text)

    assert isinstance(number, Ambiguous)
    assert str(number.grouped.value) == grouped
    assert str(number.decimal.value) == decimal
    assert number.mark == mark


@pytest.mark.parametrize(
    ("text", "decimal_mark", "value"),
    [
        ("1,265", ".", "1265"),
        ("1,265", ",", "1.265"),
        ("1.265", ".", "1.265"),
        ("1.265", ",", "1265"),
        # What is certain is read as it is, whatever the table's mark.
        ("12,5", ".", "12.5"),
        ("12.50", ",", "12.50"),
    ],
)
def test_the_tables_decimal_mark_settles_an_ambiguous_number(
    text: str, decimal_mark: str, value: str
) -> None:
    number = read_number(text, decimal_mark=decimal_mark)

    assert isinstance(number, Number)
    assert str(number.value) == value


def test_no_decimal_error_leaves_the_reading_of_a_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Should a form be let through that Decimal refuses.
    def let_through(body: str) -> tuple[str, None, None]:
        return "x", None, None

    monkeypatch.setattr(numbers, "_body", let_through)

    assert read_number("314159.2653") is None


def column_of(*texts: str, beside: str = "x") -> str:
    rows = "".join(f"<tr><td>{beside}</td><td>{text}</td></tr>" for text in texts)
    return f"<table>{rows}</table>"


@pytest.mark.parametrize(
    ("html", "mark"),
    [
        (column_of("1,265", "12.50"), "."),
        (column_of("1,265", "1,265.00"), "."),
        (column_of("1,265", "1,000,000"), "."),
        (column_of("1.265", "12,50"), ","),
        (column_of("1.265", "1.000.000"), ","),
        (column_of("1,265", "980", "Item 3", ""), None),
        (column_of("12.50", "12,50"), None),
        # Only the column asked for says: not a date or a position beside it.
        (column_of("1.265", "980", beside="12.03"), None),
    ],
)
def test_the_other_cells_of_a_column_say_what_its_decimal_mark_is(
    html: str, mark: str | None
) -> None:
    table = read_table(html, TextFormat.HTML)
    assert table is not None

    assert decimal_mark_of(table, [1]) == mark


def test_a_header_does_not_say_what_the_decimal_mark_is() -> None:
    table = read_table(
        "<table><tr><th>Version 1.5</th></tr><tr><td>1.265</td></tr></table>",
        TextFormat.HTML,
    )
    assert table is not None

    assert decimal_mark_of(table, [0]) is None


@pytest.mark.parametrize(
    "text", ["", " ", "-", "\u2013", "\u2014", "\u2212", "nil", "Nil", "--"]
)
def test_a_blank_cell(text: str) -> None:
    assert is_blank(text)


@pytest.mark.parametrize("text", ["0", "n/a", "x"])
def test_a_cell_that_is_not_blank(text: str) -> None:
    assert not is_blank(text)
