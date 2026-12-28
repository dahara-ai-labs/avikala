"""Raised, lowered and struck-out text in a table's cell (C28): kept, said, and
never taken for part of a number."""

import re
import time
from random import Random

import pytest

from slm_ocr.pipeline._table_html import reduce_table_html
from slm_ocr.pipeline.markdown import to_markdown
from slm_ocr.pipeline.normalisation import normalise
from slm_ocr.pipeline.numbers import read_number
from slm_ocr.pipeline.recognition import RecognitionKind
from slm_ocr.pipeline.table_check import Answer, Reason, Why, check_table
from slm_ocr.pipeline.table_grid import Cell, read_table
from slm_ocr.pipeline.table_marks import (
    Part,
    in_plain_characters,
    may_hold_a_mark,
    parts_of,
    written,
)
from slm_ocr.pipeline.tables import Certainty, column_reading, rows_above_values
from slm_ocr.result import Element, ElementStatus, ElementType, TextFormat


def cell(markup: str, text_format: TextFormat = TextFormat.HTML) -> Cell:
    table = (
        f"<table><tr><td>{markup}</td></tr></table>"
        if text_format is TextFormat.HTML
        else f"| Value |\n|---|\n| {markup} |"
    )
    read = read_table(table, text_format)
    assert read is not None
    return read.cells[-1]


@pytest.mark.parametrize("text_format", [TextFormat.HTML, TextFormat.MARKDOWN])
@pytest.mark.parametrize(
    ("markup", "text", "figure"),
    [
        # The tags.
        ("10<sup>6</sup>", "10^6", None),
        ("1,200<sup>2</sup>", "1,200^2", None),
        ("0.5<sup>1,2</sup>", "0.5^1,2", None),
        ("1200<sup>2</sup>", "1200^2", None),
        ("H<sub>2</sub>O", "H_2O", None),
        ("<s>850.00</s> 900.00", "~~850.00~~ 900.00", None),
        ("<del>5</del>", "~~5~~", None),
        ("<strike>5</strike>", "~~5~~", None),
        ("<s>10<sup>6</sup></s>", "~~10^6~~", None),
        ("10<sup>6</sup>000", "10^{6}000", None),
        ("900<s> 850 </s>", "900 ~~850~~", None),
        ("1<sup>st</sup>", "1^st", None),
        ("12<sup>a</sup>", "12^a", "12"),
        ("12<sup>1</sup>", "12^1", None),
        ("x<sup>st floor</sup>", "x^{st floor}", None),
        # LaTeX, as recognisers write it, with the base outside the dollars or
        # inside them.
        ("1,200$^{2}$", "1,200^2", None),
        ("1,200$ ^{2}$", "1,200^2", None),
        ("$1,200^{2}$", "1,200^2", None),
        ("$1,200^2$", "1,200^2", None),
        ("$1,200$^{2}$", "$1,200^2", None),
        (r"\(1,200^{2}\)", "1,200^2", None),
        ("$10^{6}$", "10^6", None),
        ("$10^6$", "10^6", None),
        ("0.83$^{**}$", "0.83^**", "0.83"),
        ("$0.83^{***}$", "0.83^***", "0.83"),
        ("0.83^{**}", "0.83^**", "0.83"),
        (r"0.83$^{\ast}$", "0.83^*", "0.83"),
        (r"12$^{\dagger}$", "12^†", "12"),
        (r"12$^{\text{a}}$", "12^a", "12"),
        (r"\$1,200$^{2}$", r"\$1,200^2", None),
        (r"$\$1,200^{2}$", "$1,200^2", None),
        ("$H_{2}O$", "H_2O", None),
        ("$x_i$", "x_i", None),
        ("$10^{-3}$", "10^-3", None),
        ("10^{-3}", "10^-3", None),
        (r"\sout{850.00} 900.00", "~~850.00~~ 900.00", None),
        (r"$\sout{850.00}$", "~~850.00~~", None),
        ("x² ~~ b", "x^2 ~~ b", None),
        ("~~5~~ ~~", "~~5~~ ~~", None),
        ("~~850.00~~ 900.00", "~~850.00~~ 900.00", None),
        # Unicode raised and lowered characters, which normalisation folds.
        ("1,200²", "1,200^2", None),
        ("m²", "m^2", None),
        ("H₂O", "H_2O", None),
        ("10⁻³", "10^-3", None),
    ],
)
def test_marked_text_is_written_as_such_and_is_no_figure_of_its_own(
    markup: str, text: str, figure: str | None, text_format: TextFormat
) -> None:
    read = cell(markup, text_format)

    assert (read.text, read.figure) == (text, figure)
    assert read.parts
    # A reader of the text alone never takes it for a number.
    assert read_number(read.text) is None


def test_a_cell_says_which_of_its_text_is_marked() -> None:
    assert cell("<s>850.00</s> 900.00").parts == (
        Part("850.00", struck=True),
        Part(" 900.00"),
    )
    assert cell("1,200$^{2}$").parts == (Part("1,200"), Part("2", "raised"))
    assert cell("H<sub>2</sub>O").parts == (
        Part("H"),
        Part("2", "lowered"),
        Part("O"),
    )


@pytest.mark.parametrize(
    ("markup", "figure"),
    [
        # A star or a dagger printed after a figure, as text, is a footnote's.
        ("0.83**", "0.83"),
        ("12.5†", "12.5"),
        ("1,200 *", "1,200"),
        # A formula is not a figure.
        (r"$1.2 \times 10^{-3}$", None),
        (r"$3.1 \pm 0.2$", None),
        (r"$25^{\circ}$C", None),
        (r"$5^{\prime}$", None),
        # Nothing marked.
        ("1,200", "1,200"),
        ("**1,200**", "**1,200**"),
        ("x_i", "x_i"),
        ("file_{1}", "file_{1}"),
        ("$5 and $10", "$5 and $10"),
        ("a $5 file_a $", "a $5 file_a $"),
        ("12<sup> </sup>", "12"),
        ("12^2", "12^2"),
    ],
)
def test_a_cell_without_a_mark_keeps_its_text(markup: str, figure: str | None) -> None:
    read = cell(markup)

    assert read.parts == ()
    assert read.text == markup.replace("<sup> </sup>", "")
    assert read.figure == figure


@pytest.mark.parametrize(
    ("answer", "kept"),
    [
        ('1,200<sup class="n">2</sup>', "1,200<sup>2</sup>"),
        ("H<SUB>2</SUB>O", "H<sub>2</sub>O"),
        ("<strike>5</strike> <del>6</del>", "<s>5</s> <del>6</del>"),
        ("10<sup>6", "10<sup>6</sup>"),
        ("6</sup></s>", "6"),
        ("<s>1</td><td>2", "<s>1</s></td><td>2"),
        ("<sup>1<td>2", "<sup>1</sup><td>2</td>"),
    ],
)
def test_the_reduced_table_keeps_the_mark_tags(answer: str, kept: str) -> None:
    text, text_format = normalise(
        f"<table><tr><td>{answer}</td></tr></table>",
        element_type=ElementType.TABLE,
        kind=RecognitionKind.TABLE,
        table_format=TextFormat.HTML,
    )

    assert kept in text
    element = Element(
        id="p1-1",
        type=ElementType.TABLE,
        page=1,
        bounding_box=(0, 0, 1, 1),
        reading_order=0,
        status=ElementStatus.SUCCEEDED,
        text=text,
        text_format=text_format,
    )
    assert to_markdown([element]).strip() == text


def test_a_mark_ahead_of_a_table_stays_in_its_caption() -> None:
    table = read_table(
        "Area m<sup>2</sup><table><tr><td>1</td></tr></table>", TextFormat.HTML
    )

    assert table is not None
    assert table.caption == "Area m^2"


@pytest.mark.parametrize(
    "markup",
    [
        "$" * 100_000,
        "~~" * 50_000,
        "^{" * 50_000,
        "$^{2}" * 30_000,
        "²" * 100_000,
        "\\(" * 97_000,
        "$^" * 90_000,
        "<sup>x" * 20_000,
        "<sup>" * 20_000 + "</s>" * 20_000,
        "<sup>" * 20_000 + "</p>" * 20_000,
        "<sup>x</sup>" * 15_000,
        "<s>x<sub>y" * 18_000,
        "<sup></sup>" * 17_000,
    ],
)
def test_much_markup_takes_no_quadratic_time(markup: str) -> None:
    started = time.perf_counter()

    read_table(f"| a |\n|---|\n| {markup} |", TextFormat.MARKDOWN)
    read_table(f"<table><tr><td>{markup}</td></tr></table>", TextFormat.HTML)

    assert time.perf_counter() - started < 4


def amounts(first: str, second: str, total: str) -> str:
    return (
        "<table><tr><th>Item</th><th>Amount</th></tr>"
        f"<tr><td>Rent</td><td>{first}</td></tr>"
        f"<tr><td>Heat</td><td>{second}</td></tr>"
        f"<tr><td>Total</td><td>{total}</td></tr></table>"
    )


def checked(html: str) -> list[tuple[Reason, tuple[int, ...]]]:
    table = read_table(html, TextFormat.HTML)
    assert table is not None
    return [(found.reason, found.rows) for found in check_table(table).findings]


@pytest.mark.parametrize(
    ("first", "second", "total"),
    [
        ("1,000.00$^{a}$", "200.00", "1,200.00"),
        ("1,000.00", "200.00$^{*}$", "1,200.00"),
        ("1,000.00<sup>b</sup>", "200.00", "1,200.00<sup>†</sup>"),
        ("1,000.00**", "200.00", "1,200.00"),
    ],
)
def test_a_footnoted_figure_is_checked_as_its_figure(
    first: str, second: str, total: str
) -> None:
    assert checked(amounts(first, second, total)) == []
    wrong = total.replace("1,200.00", "1,900.00")
    assert [reason for reason, _ in checked(amounts(first, second, wrong))] == [
        Reason.TOTAL_DOES_NOT_ADD_UP
    ]


@pytest.mark.parametrize(
    "first",
    ["~~850.00~~ 1,000.00", "<s>1,000.00</s>", "$10^{3}$", "1000<sup>2</sup>"],
)
@pytest.mark.parametrize("total", ["1,200.00", "1,900.00"])
def test_a_struck_figure_or_a_power_is_not_judged(first: str, total: str) -> None:
    assert checked(amounts(first, "200.00", total)) == []


@pytest.mark.parametrize(
    ("markup", "text"),
    [
        # A letter typed after a caret among words is no formula's.
        ("$5 a^2 b$", "$5 a^2 b$"),
        (r"25^{\circ}C", r"25^{\circ}C"),
        # A formula too long to be one of marks alone keeps its dollars.
        (f"${'x' * 300}^{{2}}$", f"${'x' * 300}^2$"),
    ],
)
def test_what_is_not_surely_a_mark_is_left(markup: str, text: str) -> None:
    read = cell(markup)

    assert read.text == text
    assert read_number(read.text) is None


def test_a_stray_closing_tag_marks_nothing() -> None:
    assert cell("5</sup>", TextFormat.MARKDOWN).text == "5</sup>"


def test_marked_text_outside_the_cells_is_said_in_one_line() -> None:
    table = read_table(
        "<table><tr><td>1</td></tr></table>Held at 10<sup>6</sup> pascal",
        TextFormat.HTML,
    )

    assert table is not None
    assert table.left_out == ("Held at 10^6 pascal",)


@pytest.mark.parametrize(
    "label", ["Total$^{1}$", "Total<sup>a</sup>", "Total¹", "Total^{**}"]
)
def test_a_footnoted_label_of_a_total_is_still_one(label: str) -> None:
    sound = amounts("1,000.00", "200.00", "1,200.00").replace(">Total<", f">{label}<")
    wrong = sound.replace("1,200.00", "1,900.00")

    assert checked(sound) == []
    assert [reason for reason, _ in checked(wrong)] == [Reason.TOTAL_DOES_NOT_ADD_UP]


@pytest.mark.parametrize("year", ["2024$^{a}$", "2024<sup>1</sup>", "2024**"])
def test_a_footnoted_year_still_heads_its_column(year: str) -> None:
    table = read_table(
        f"<table><tr><td>Item</td><td>{year}</td></tr>"
        "<tr><td>Rent</td><td>1,200.00</td></tr></table>",
        TextFormat.HTML,
    )

    assert table is not None
    assert rows_above_values(table) == 1


@pytest.mark.parametrize(
    ("markup", "characters"),
    [
        ("<s>850.00</s> 900.00", "850.00 900.00"),
        ("900<s> 850 </s>", "900 850"),
        ("<sup> </sup>x<sub>2</sub> <sup> </sup>y", "x2 y"),
        ("Held at<br>10<sup>6</sup> pascal", "Held at 106 pascal"),
        ("12<br>500<sup>a</sup>", "12\n500a"),
        (
            "<table><tr><td>1</td><td>2</td></tr></table>x<sup>2</sup>",
            "1\n2 x2",
        ),
        ("1,200$ ^{2}$ net", "1,2002 net"),
    ],
)
def test_the_parts_hold_every_character_of_the_cell(
    markup: str, characters: str
) -> None:
    read = cell(markup)

    assert "".join(part.text for part in read.parts) == characters
    assert all(part.text for part in read.parts)


def test_a_table_reads_the_same_every_time() -> None:
    html = "<table><tr><td><s>850.00</s> 900<sup>a</sup></td></tr></table>"

    assert read_table(html, TextFormat.HTML) == read_table(html, TextFormat.HTML)


@pytest.mark.parametrize(
    "markup",
    [
        # Raised pence or cents, and powers of a decimal: two digits.
        "£1,299<sup>99</sup>",
        "1,299$^{99}$",
        "1,200<sup>50</sup>",
        "12<sup>99</sup>",
        "1.05<sup>12</sup>",
        "$1.05^{12}$",
        "(1.05)<sup>10</sup>",
        "10.0<sup>6</sup>",
        "6.022<sup>23</sup>",
        "0.5<sup>1,2</sup>",
        # A figure that ends in no full decimal or thousands group.
        "1.5<sup>2</sup>",
        "1.2345<sup>1</sup>",
        "(1.05)<sup>2</sup>",
        "0.125<sup>2</sup>",
        # No digit 1 to 9, or a sign.
        "1,200<sup>0</sup>",
        "1,200<sup>-1</sup>",
        "1,200<sup>(-3)</sup>",
        "1,200<sup>+</sup>",
        "25<sup>°</sup>",
        # A letter other than a, b or c is a unit.
        "3.5<sup>h</sup>",
        "12.5<sup>d</sup>",
        "25<sup>o</sup>",
        "3<sup>rd</sup>",
        # Raised tenths, powers, and notes numbered: a raised digit is any of
        # these, and nothing in a cell says which.
        "$3.49<sup>9</sup>",
        "1.45<sup>9</sup>",
        "€1,75<sup>9</sup>",
        "1.08<sup>5</sup>",
        "0.05<sup>2</sup>",
        "9.81<sup>2</sup>",
        "$1.08^{5}$",
        "1.05<sup>(12)</sup>",
        "£4<sup>(99)</sup>",
        "1,200<sup>1</sup>",
        "1,200.00<sup>1</sup>",
        "1,200.00<sup>(1)</sup>",
        "1,200<sup>[1]</sup>",
        "12<sup>⁽¹²⁾</sup>",
        "1.250,50<sup>1</sup>",
        "(1,200.00)<sup>1</sup>",
        "-£1,299<sup>1</sup>",
        "12.50 %<sup>1</sup>",
        "1,200.00 EUR<sup>1</sup>",
        "H<sub>2</sub>O<sup>*</sup>",
        # Signs and letters that are not notes: c may be cents.
        "37.5<sup>c</sup>",
        "$1<sup>c</sup>",
        "99<sup>(c)</sup>",
        "100<sup>(n)</sup>",
        "1,200<sup>¶</sup>",
        "Note<sup>1</sup>",
        "1,200 per m<sup>2</sup>",
        # Struck or lowered, before a footnote's mark or as one.
        "<s>850.00</s><sup>a</sup>",
        "<sub>1,200.00</sub><sup>1</sup>",
        "1<sub>2</sub>.50<sup>*</sup>",
        "1,200.00<s><sup>a</sup></s>",
        "1,200.00<sub>a</sub>",
    ],
)
def test_where_a_mark_may_be_part_of_the_figure_there_is_none(markup: str) -> None:
    read = cell(markup)

    assert read.parts
    assert read.figure is None


@pytest.mark.parametrize(
    ("markup", "figure"),
    [
        ("1,200.00<sup>(a)</sup>", "1,200.00"),
        ("1,200<sup>[b]</sup>", "1,200"),
        ("12<sup>(*)</sup>", "12"),
        ("12<sup>#</sup>", "12"),
        ("12<sup>*,†</sup>", "12"),
        ("12.50<sup>a</sup>", "12.50"),
        ("1.250,50<sup>a</sup>", "1.250,50"),
        ("(1,200.00)<sup>*</sup>", "(1,200.00)"),
        ("-£1,299<sup>†</sup>", "-£1,299"),
        ("12.50 %<sup>§</sup>", "12.50 %"),
        ("$1,200.00 CR<sup>b</sup>", "$1,200.00 CR"),
    ],
)
def test_a_footnotes_mark_is_set_apart_from_its_figure(
    markup: str, figure: str
) -> None:
    assert cell(markup).figure == figure


@pytest.mark.parametrize("text_format", [TextFormat.HTML, TextFormat.MARKDOWN])
@pytest.mark.parametrize(
    ("markup", "text"),
    [
        ("$1,200^{2} $900", "$1,200^2 $900"),
        ("$1,200^{2} - $900", "$1,200^2 - $900"),
        ("$5,000^{1} and $6,000^{2}", "$5,000^1 and $6,000^2"),
        ("$1,200^{2} (2024: $900)", "$1,200^2 (2024: $900)"),
        ("Fee $100 per m^{2} or $9", "Fee $100 per m^2 or $9"),
        ("$5^{2} and $^{3}", "$5^2 and $^3"),
        ("$1,200 - $900", "$1,200 - $900"),
        ("$5 and $6", "$5 and $6"),
        # Two amounts, so the dollars are printed.
        ("$ 1,200^{1} $ 900", "$ 1,200^1 $ 900"),
        ("$1,200^{2}$ 900", "$1,200^2$ 900"),
        ("$ 1,200^{1} $ (900)", "$ 1,200^1 $ (900)"),
        ("900 then $ 1,200^{1} $", "900 then $ 1,200^1 $"),
        ("$ -1,200^{1} $ USD 900", "$ -1,200^1 $ USD 900"),
        # Each rule of the pairing, where no other one applies.
        ("$5 m^{2} total$", "$5 m^2 total$"),
        ("$^2$900", "$^2$900"),
        ("$a^{2}$^{3}", "$a^2$^3"),
        ("$ x^{2}$", "$ x^2$"),
        (r"$5 to \alpha $ 6", r"$5 to \alpha $ 6"),
        (r"\(a+b\) 1,200<sup>2</sup>", r"\(a+b\) 1,200^2"),
        (r"see \(3\)<sup>a</sup>", r"see \(3\)^a"),
        (r"\(x_i\) and \(1,200^{2}\)", r"x_i and 1,200^2"),
        (r"a \) b 1<sup>2</sup>", r"a \) b 1^2"),
        ("$x a_b$", "$x a_b$"),
        (rf"\({'x' * 300}^{{2}}\) 1<sup>2</sup>", rf"\({'x' * 300}^{{2}}\) 1^2"),
    ],
)
def test_money_and_formulas_that_mark_nothing_keep_every_character(
    markup: str, text: str, text_format: TextFormat
) -> None:
    assert cell(markup, text_format).text == text


# What a cell may hold, as written and as printed. No two can make a formula
# between them that either does not.
_PIECES = (
    ("$1,200", "$1,200"),
    ("$5", "$5"),
    ("and", "and"),
    ("-", "-"),
    ("(2024:", "(2024:"),
    ("per", "per"),
    ("m^{2}", "m2"),
    ("7$^{2}$", "72"),
    ("x$ ^{a}$", "xa"),
    ("$x^{6}$", "x6"),
    ("$H_{2}O$", "H2O"),
    ("3<sup>1</sup>", "31"),
    ("<s>850.00</s>", "850.00"),
    ("~~9~~", "9"),
    ("4²", "42"),
    ("file_{1}", "file_{1}"),
    (r"\(a+b\)", r"\(a+b\)"),
    ("5**", "5**"),
    ("$ 1,200^{1}", "$ 1,2001"),
    ("$ 900", "$ 900"),
    ("(900)", "(900)"),
    ("7", "7"),
    ("x^{2}", "x2"),
    ("$ ^{a}$", "a"),
)


def test_no_character_of_a_cell_is_lost() -> None:
    random = Random(319)  # noqa: S311 - the same cells on every run
    for _ in range(3000):
        chosen = [random.choice(_PIECES) for _ in range(random.randint(1, 6))]
        markup = " ".join(written for written, _ in chosen)

        read = cell(markup)

        kept = "".join(part.text for part in read.parts) if read.parts else read.text
        assert kept.split() == " ".join(shown for _, shown in chosen).split(), markup


@pytest.mark.parametrize(
    ("markup", "reduced", "text"),
    [
        ("1,200<sup/>2", "1,200<sup>2</sup>", "1,200^2"),
        ("12<br><sup></sup>500", "12\n500", "12\n500"),
        ("12<sup><br></sup>500", "12\n500", "12\n500"),
        ("12<s><sub></sub></s>500", "12\n500", "12\n500"),
        ("1,200<sup></sup>2", "1,200\n2", "1,200\n2"),
        ("1,200<sup> </sup>2", "1,200 2", "1,200 2"),
        ("a<sup></sup>b", "ab", "ab"),
        ("<s>a<s>b</s>c</s> d", "<s>abc</s> d", "~~abc~~ d"),
        ("<sup>1<sub>2</sub>3</sup>", "<sup>1<sub>2</sub>3</sup>", "^{1}_{2}^3"),
        ("x<sup>²</sup>", "x<sup>²</sup>", "x^2"),
    ],
)
def test_no_tag_joins_the_digits_beside_it(
    markup: str, reduced: str, text: str
) -> None:
    html = f"<table><tr><td>{markup}</td></tr></table>"

    assert reduce_table_html(html) == f"<table><tr><td>{reduced}</td></tr></table>"
    assert cell(markup).text == text


def test_a_mark_left_open_at_the_end_is_closed() -> None:
    assert (
        reduce_table_html("<table><tr><td>1<sup>2")
        == "<table><tr><td>1<sup>2</sup></td></tr></table>"
    )


def test_an_empty_mark_in_a_marked_markdown_field_joins_nothing() -> None:
    read = cell("x<sup>1</sup> 12<sup></sup>500", TextFormat.MARKDOWN)

    assert read.text == "x^1 12\n500"


@pytest.mark.parametrize(
    ("markup", "text", "figure"),
    [
        ("1,200<sup>&dagger;</sup>", "1,200^†", "1,200"),
        ("1,200<sup><i>a</i></sup>", "1,200^a", "1,200"),
        ("1,200<sup><b>1</b></sup>", "1,200^1", None),
    ],
)
def test_a_markdown_mark_is_read_through_its_entities_and_tags(
    markup: str, text: str, figure: str | None
) -> None:
    read = cell(markup, TextFormat.MARKDOWN)

    assert (read.text, read.figure) == (text, figure)


@pytest.mark.parametrize(
    "first", ["<s>850.00</s> 1,000.00", "1000<sup>2</sup>", "$1000^{2}$"]
)
def test_a_marked_amount_in_the_first_row_does_not_make_it_a_heading(
    first: str,
) -> None:
    rows = [("Rent", first), ("Heat", "200.00"), ("Water", "300.00")]
    rows.append(("Total", "1,500.00"))
    html = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows)

    table = read_table(f"<table>{html}</table>", TextFormat.HTML)

    assert table is not None
    assert rows_above_values(table) == 0
    assert check_table(table).findings == ()


def test_a_footnoted_figure_proves_how_its_column_is_written() -> None:
    table = read_table(
        "<table><tr><th>V</th></tr><tr><td>1.250</td></tr>"
        "<tr><td>0,50<sup>a</sup></td></tr><tr><td>12 500</td></tr>"
        "<tr><td>1 265,30<sup>a</sup></td></tr></table>",
        TextFormat.HTML,
    )

    assert table is not None
    column = column_reading(table, 0)
    assert column.decimal_mark == ","
    assert [found.certainty for found in column.cells] == [Certainty.CERTAIN] * 4


@pytest.mark.parametrize(
    ("second", "judged"), [("EUR<sup>b</sup>", False), ("USD<sup>b</sup>", True)]
)
def test_footnoted_currency_codes_are_read_as_their_codes(
    second: str, judged: bool
) -> None:
    rows = [("USD<sup>a</sup>", "100.00"), (second, "200.00")]
    body = "".join(f"<tr><td>x</td><td>{a}</td><td>{b}</td></tr>" for a, b in rows)
    html = (
        "<table><tr><th>Item</th><th>Currency</th><th>Amount</th></tr>"
        f"{body}<tr><td>Total</td><td></td><td>900.00</td></tr></table>"
    )

    assert bool(checked(html)) == judged


def test_a_footnoted_heading_of_totals_is_still_one() -> None:
    head = "".join(f"<th>{name}</th>" for name in ("Item", "Q1", "Q2", "Q3"))
    body = "".join(
        f"<tr><td>{name}</td><td>1.00</td><td>2.00</td><td>3.00</td>"
        f"<td>{total}</td></tr>"
        for name, total in [("a", "6.00"), ("b", "6.00"), ("c", "9.00")]
    )
    html = f"<table><tr>{head}<th>Total<sup>a</sup></th></tr>{body}</table>"

    assert [reason for reason, _ in checked(html)] == [Reason.TOTAL_DOES_NOT_ADD_UP]


def test_footnotes_hide_no_row_read_as_two() -> None:
    rows = [("1.00", "2.00"), ("3.00 4.00<sup>a</sup>", "5.00 6.00<sup>a</sup>")]
    rows += [("7.00", "8.00"), ("15.00", "21.00")]
    body = "".join(
        f"<tr><td>{name}</td><td>{a}</td><td>{b}</td></tr>"
        for name, (a, b) in zip(("x", "y", "z", "Total"), rows, strict=True)
    )
    html = f"<table><tr><th>Item</th><th>A</th><th>B</th></tr>{body}</table>"

    assert Reason.TWO_NUMBERS in [reason for reason, _ in checked(html)]


def test_a_struck_note_stays_part_of_a_label() -> None:
    assert cell("5<s><sup>1</sup></s>").plain == "5~~^1~~"
    assert cell("Total<sup>1</sup>").plain == "Total"


def totals(html: str) -> list[tuple[int, int, Answer, Why | None]]:
    table = read_table(html, TextFormat.HTML)
    assert table is not None
    return [(t.row, t.column, t.answer, t.why) for t in check_table(table).totals]


@pytest.mark.parametrize(
    ("first", "second", "total"),
    [
        # A raised digit among the values, whether or not the rest adds up.
        ("1,000.00<sup>1</sup>", "200.00", "1,200.00"),
        ("1,000.00<sup>1</sup>", "200.00", "1,900.00"),
        ("1,000.00", "200.00²", "1,200.00"),
        ("1,000.00", "CO<sub>2</sub>", "1,000.00"),
        # In the stated total.
        ("1,000.00", "200.00", "1,200.00<sup>1</sup>"),
        ("1,000.00", "200.00", "1,900.00<sup>1</sup>"),
        ("£1,299<sup>99</sup>", "£1,100<sup>50</sup>", "£2,399<sup>00</sup>"),
        ("1.05<sup>12</sup>", "1.00", "2.80"),
        ("1000<sup>2</sup>", "200.00", "1,200.00"),
    ],
)
def test_a_column_with_raised_digits_is_said_not_to_be_summed(
    first: str, second: str, total: str
) -> None:
    html = amounts(first, second, total)

    assert totals(html) == [(4, 2, Answer.NOT_JUDGED, Why.RAISED_DIGITS)]
    assert checked(html) == []


def test_raised_digits_keep_only_their_own_column_from_being_summed() -> None:
    html = (
        "<table><tr><th>Item</th><th>A</th><th>B</th></tr>"
        "<tr><td>x</td><td>1.00<sup>1</sup></td><td>2.00</td></tr>"
        "<tr><td>y</td><td>3.00</td><td>4.00</td></tr>"
        "<tr><td>Total</td><td>4.00</td><td>9.00</td></tr></table>"
    )

    assert totals(html) == [
        (4, 2, Answer.NOT_JUDGED, Why.RAISED_DIGITS),
        (4, 3, Answer.DOES_NOT_HOLD, None),
    ]


def test_a_row_with_raised_digits_is_not_added_across() -> None:
    head = "".join(f"<th>{name}</th>" for name in ("Item", "Q1", "Q2", "Total"))
    rows = [
        ("a", "1.00", "2.00", "3.00"),
        ("b", "2.00", "3.00", "5.00"),
        ("c", "4.00<sup>1</sup>", "3.00", "9.00"),
        ("d", "1.00", "1.00", "2.00<sup>2</sup>"),
    ]
    body = "".join(
        "<tr>" + "".join(f"<td>{text}</td>" for text in row) + "</tr>" for row in rows
    )

    assert totals(f"<table><tr>{head}</tr>{body}</table>") == [
        (2, 4, Answer.HOLDS, None),
        (3, 4, Answer.HOLDS, None),
        (4, 4, Answer.NOT_JUDGED, Why.RAISED_DIGITS),
        (5, 4, Answer.NOT_JUDGED, Why.RAISED_DIGITS),
    ]


def test_a_table_too_large_to_judge_still_lists_a_raised_total() -> None:
    body = f"<tr><td>x</td>{'<td>1</td>' * 9}</tr>" * 1100
    html = (
        f"<table><tr><th>Item</th>{'<th>a</th>' * 8}<th>b</th></tr>{body}"
        f"<tr><td>Total</td>{'<td>9</td>' * 8}<td>9<sup>1</sup></td></tr></table>"
    )

    found = totals(html)

    assert (1102, 10, Answer.NOT_JUDGED, Why.RAISED_DIGITS) in found
    assert (1102, 9, Answer.NOT_JUDGED, Why.TOO_LARGE) in found


@pytest.mark.parametrize(
    "heading",
    [
        "£000<sup>1</sup>",
        "£m<sup>1</sup>",
        "Q1<sup>1</sup>",
        "FY24<sup>1</sup>",
        "31.12.2024<sup>1</sup>",
        "2023 2024<sup>1</sup>",
        "Note 3<sup>1</sup>",
        "Revenue (GBP)<sup>1</sup>",
    ],
)
def test_a_heading_with_a_raised_digit_stays_a_heading(heading: str) -> None:
    html = (
        f"<table><tr><td>Item</td><td>{heading}</td></tr>"
        "<tr><td>Rent</td><td>1,000.00</td></tr>"
        "<tr><td>Heat</td><td>200.00</td></tr>"
        "<tr><td>Total<sup>1</sup></td><td>1,900.00</td></tr></table>"
    )
    table = read_table(html, TextFormat.HTML)
    assert table is not None

    assert rows_above_values(table) == 1
    assert [found.reason for found in check_table(table).findings] == [
        Reason.TOTAL_DOES_NOT_ADD_UP
    ]


def test_a_footnoted_heading_still_says_its_columns_scale() -> None:
    table = read_table(
        "<table><tr><td>£000<sup>1</sup></td></tr><tr><td>1,000</td></tr></table>",
        TextFormat.HTML,
    )

    assert table is not None
    assert column_reading(table, 0).scale == 1000


def table_rows(head: str, *rows: str) -> str:
    """A table of ``rows`` under ``head``, the cells of each parted by ``|``."""
    lines = [f"<tr>{''.join(f'<th>{name}</th>' for name in head.split('|'))}</tr>"]
    lines += [
        f"<tr>{''.join(f'<td>{text}</td>' for text in row.split('|'))}</tr>"
        for row in rows
    ]
    return f"<table>{''.join(lines)}</table>"


def answers(html: str) -> list[tuple[int, Answer, Why | None]]:
    return [(row, answer, why) for row, _, answer, why in totals(html)]


HELD = (Answer.HOLDS, None)
WRONG = (Answer.DOES_NOT_HOLD, None)
UNSUMMED = (Answer.NOT_JUDGED, Why.RAISED_DIGITS)


@pytest.mark.parametrize(
    ("rows", "found"),
    [
        # One marked row among wrong and right ones.
        (
            ["1.00<sup>1</sup>|2.00|3.00", "1.00|2.00|9.00", "1.00|2.00|3.00",
             "2.00|2.00|4.00"],
            [UNSUMMED, WRONG, HELD, HELD],
        ),
        # Marked rows as many as the rest: they have no say in what is added.
        (
            ["1.00<sup>1</sup>|2.00|3.00", "1.00|2.00<sup>2</sup>|3.00",
             "1.00|2.00|9.00", "1.00|2.00|3.00", "2.00|2.00|4.00"],
            [UNSUMMED, UNSUMMED, WRONG, HELD, HELD],
        ),
    ],
)  # fmt: skip
def test_a_marked_row_keeps_no_other_row_from_being_added_across(
    rows: list[str], found: list[tuple[Answer, Why | None]]
) -> None:
    body = [f"{chr(ord('a') + number)}|{row}" for number, row in enumerate(rows)]

    html = table_rows("Item|Q1|Q2|Total", *body)

    assert [(answer, why) for _, answer, why in answers(html)] == found


def test_a_marked_row_is_said_where_no_columns_add_up() -> None:
    html = table_rows(
        "Item|Q1|Q2|Total", "a|1.00<sup>1</sup>|2.00|3.00", "b|1.00|2.00|9.00"
    )

    assert answers(html) == [
        (2, *UNSUMMED),
        (3, Answer.NOT_JUDGED, Why.NO_COLUMNS),
    ]


@pytest.mark.parametrize(
    ("rows", "found"),
    [
        # A sum above the marked cell does not hold it.
        (
            ["a|10.00", "b|20.00", "Subtotal|35.00", "c|5.00<sup>1</sup>",
             "d|5.00", "Subtotal|10.00"],
            [(4, *WRONG), (7, *UNSUMMED)],
        ),
        (["a|10.00", "b|20.00", "Total|35.00", "Area|m<sup>2</sup>"], [(4, *WRONG)]),
        # Nor does one that starts below a total that follows it.
        (
            ["a|10.00<sup>1</sup>", "b|20.00", "Subtotal|30.00", "c|5.00",
             "d|5.00", "Subtotal|10.00"],
            [(4, *UNSUMMED), (7, *HELD)],
        ),
        (
            ["a|10.00", "b|20.00", "Subtotal|30.00<sup>1</sup>", "c|5.00",
             "d|5.00", "Subtotal|10.00"],
            [(4, *UNSUMMED), (7, *HELD)],
        ),
        # Where those rows do not add up to it, it may be a total of all above.
        (
            ["a|10.00<sup>1</sup>", "b|20.00", "Subtotal|30.00", "c|5.00",
             "d|5.00", "Total|40.00"],
            [(4, *UNSUMMED), (7, *UNSUMMED)],
        ),
        # A total stated before the marked cell lies between nothing.
        (
            ["a|10.00", "Subtotal|10.00", "c|5.00<sup>1</sup>", "d|7.00", "e|3.00",
             "Total|10.00"],
            [(3, *HELD), (7, *UNSUMMED)],
        ),
        # A total at the top adds what is below it.
        (["Total|9.00", "a|1.00<sup>1</sup>", "b|2.00"], [(2, *UNSUMMED)]),
    ],
)  # fmt: skip
def test_only_a_sum_that_would_hold_a_marked_cell_is_not_made(
    rows: list[str], found: list[tuple[int, Answer, Why | None]]
) -> None:
    assert answers(table_rows("Item|Amount", *rows)) == found


def test_a_total_that_is_not_read_has_its_text_and_no_number() -> None:
    table = read_table(
        amounts("1,000.00", "200.00", "1,200.00<sup>1</sup>"), TextFormat.HTML
    )
    assert table is not None

    [total] = check_table(table).totals

    assert (total.stated, total.stated_text) == (None, "1,200.00^1")


def test_a_total_that_is_read_has_no_text_of_its_own() -> None:
    table = read_table(amounts("1,000.00", "200.00", "1,200.00"), TextFormat.HTML)
    assert table is not None

    [total] = check_table(table).totals

    assert (total.stated, total.stated_text) == ("1200.00", None)


def test_a_line_across_the_table_is_no_value_of_a_column() -> None:
    html = table_rows("Item|Amount", "a|10.00", "b|20.00", "Total|35.00").replace(
        "<tr><td>a", '<tr><td colspan="2">Area in m<sup>2</sup></td></tr><tr><td>a'
    )

    assert answers(html) == [(5, *WRONG)]


def test_a_lowered_digit_in_a_label_marks_no_row() -> None:
    html = table_rows(
        "Gas|Q1|Q2|Total", "CO<sub>2</sub>|1.00|2.00|9.00", "b|1.00|2.00|8.00"
    )

    assert [why for *_, why in answers(html)] == [Why.NO_COLUMNS] * 2


def under(first: str, second: str, third: str, total: str) -> str:
    """A table that marks no header, of a first row, two more and a total."""
    return table_rows(
        "|", f"Rent|{first}", f"Heat|{second}", f"Water|{third}", f"Total|{total}"
    ).replace("<tr><th></th><th></th></tr>", "")


@pytest.mark.parametrize(
    ("first", "others", "total", "found"),
    [
        # A figure with a note, or a year with one: nothing in the table says
        # which, so a total that does not add up without it is left open.
        ("45", "200 300", "545", UNSUMMED),
        ("45", "200 300", "600", UNSUMMED),
        ("45", "200 300", "500", HELD),
        ("12.5", "200.0 300.0", "512.5", UNSUMMED),
        ("12.5", "200.0 300.0", "600.0", UNSUMMED),
        ("2024", "200 300", "500", HELD),
        ("2024", "200 300", "600", UNSUMMED),
        ("£45", "£200 £300", "£545", UNSUMMED),
        ("USD 10", "200 300", "600", UNSUMMED),
        # With two decimals it is a figure, and the column is not summed.
        ("45.00", "200.00 300.00", "545.00", UNSUMMED),
        ("45.00", "200.00 300.00", "600.00", UNSUMMED),
    ],
)
def test_a_first_row_that_may_be_a_figure_makes_no_finding(
    first: str, others: str, total: str, found: tuple[Answer, Why | None]
) -> None:
    second, third = others.split()
    html = under(f"{first}<sup>1</sup>", second, third, total)

    assert [(answer, why) for _, answer, why in answers(html)] == [found]
    assert checked(html) == []


@pytest.mark.parametrize(
    "first",
    [
        # A raised c, d or pilcrow is no certain note, and a struck figure
        # leaves the one beside it in doubt.
        "45<sup>c</sup>",
        "45<sup>d</sup>",
        "45<sup>\u00b6</sup>",
        "45$^{c}$",
        "<s>40</s> 45",
    ],
)
@pytest.mark.parametrize("total", ["545", "600"])
def test_a_first_row_that_is_not_read_for_its_mark_makes_no_finding(
    first: str, total: str
) -> None:
    html = under(first, "200", "300", total)

    assert [(a, why) for _, a, why in answers(html)] == [
        (Answer.NOT_JUDGED, Why.UNREADABLE)
    ]
    assert checked(html) == []


def test_a_header_that_is_marked_as_one_leaves_no_doubt() -> None:
    html = under("45<sup>1</sup>", "200", "300", "600").replace(
        "<tr><td>Rent</td><td>45<sup>1</sup></td></tr>",
        "<tr><th>Item</th><th>45<sup>1</sup></th></tr>",
    )

    assert [reason for reason, _ in checked(html)] == [Reason.TOTAL_DOES_NOT_ADD_UP]


def test_a_doubtful_first_row_leaves_the_other_columns_judged() -> None:
    html = (
        "<table><tr><td>Rent</td><td>45<sup>1</sup></td><td>1.00</td></tr>"
        "<tr><td>Heat</td><td>200</td><td>2.00</td></tr>"
        "<tr><td>Water</td><td>300</td><td>3.00</td></tr>"
        "<tr><td>Total</td><td>545</td><td>9.00</td></tr></table>"
    )

    assert totals(html) == [
        (4, 2, Answer.NOT_JUDGED, Why.RAISED_DIGITS),
        (4, 3, Answer.DOES_NOT_HOLD, None),
    ]


# The names that notation writes beside its signs, which may go with them.
_NOTATION_NAMES = (
    "textbf", "textrm", "text", "mathrm", "mathbf",
    "sout", "ddagger", "dagger", "ast", "star",
)  # fmt: skip
_AS_PRINTED = str.maketrans(
    "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207f\u2082",
    "0123456789n2",
)
_NOTATION_PIECES = [
    "a", "s", "t", "B", "7", "0", "1", ".", ",", " ", "$", "$", "^", "_", "{", "}",
    "{", "}", "\\(", "\\)", "\\sout{", "\\text{", "\\mathrm{", "\\textbf{",
    "\\ast", "\\dagger", "\\sqrt", "\\%", "\\$", "\\_", "~~", "~", "\u00b2",
    "\u207f", "\u2082", "*", "<", ">", "%", "\n", "(", ")", "=", "\\",
]  # fmt: skip


def _letters_and_digits(text: str) -> str:
    for name in _NOTATION_NAMES:
        text = text.replace(f"\\{name}", "")
    return "".join(c for c in text.translate(_AS_PRINTED) if c.isalnum())


def test_saying_a_cells_marks_in_plain_characters_loses_nothing() -> None:
    # Every letter and digit stays, as often and in the same order. What may go
    # is the signs of notation and the names above.
    chosen = Random(319)  # noqa: S311 - the same cells on every run
    changed = 0
    for _ in range(100_000):
        cell = "".join(chosen.choices(_NOTATION_PIECES, k=chosen.randint(1, 14)))
        said = in_plain_characters(cell)
        changed += said != cell

        assert _letters_and_digits(said) == _letters_and_digits(cell), cell
        # A cell that the quick test passes over is one that is not changed.
        assert may_hold_a_mark(cell) or said == cell, cell

    assert changed > 5_000


@pytest.mark.parametrize(
    ("cell", "said"),
    [
        ("1,200$^{2}$", "1,200^2"),
        (r"\(x^2\)", "x^2"),
        ("1,200\u00b2", "1,200^2"),
        (r"$\sqrt{2}$", r"$\sqrt{2}$"),
        ("$5 and $10", "$5 and $10"),
        ("  plain  text ", "  plain  text "),
    ],
)
def test_a_cells_marks_are_said_as_the_grid_says_them(cell: str, said: str) -> None:
    assert in_plain_characters(cell) == said


@pytest.mark.parametrize("text_format", [TextFormat.HTML, TextFormat.MARKDOWN])
@pytest.mark.parametrize(
    ("markup", "text"),
    [
        ("<del>1,200\u00b9</del> 900", "~~1,200^1~~ 900"),
        ("<s>10\u00b2</s>", "~~10^2~~"),
        ("<strike>H\u2082O</strike>", "~~H_2O~~"),
        ("<sup>a\u00b2</sup>", "^a^2"),
        ("<sup>1\u00b2</sup>", "^1^2"),
        ("<sub>x\u00b2</sub>", "_x^2"),
        ("<s><sup>a\u00b2</sup></s>", "~~^a^2~~"),
        ("<sup>\u00b2\u00b3</sup>", "^23"),
        ("<sub>\u00b2</sub>", "_^2"),
        ("<s>10$^{2}$</s>", "~~10^2~~"),
        (r"<s>10\(^{2}\)</s>", "~~10^2~~"),
        ("<sup>$^{2}$</sup>", "^2"),
        ("<s>$5</s>", "~~$5~~"),
        # Nothing but signs and space between them: they are of one level.
        ("<sup>\u00b9,\u00b2</sup>", "^1,2"),
        ("<sup>(\u00b9)</sup>", "^(1)"),
        ("<sup>\u00b2 \u00b3</sup>", "^{2 3}"),
        ("<sup>$^{2}$*</sup>", "^2*"),
        # A struck sign keeps its strike.
        ("<sup>\u00b9~~*~~</sup>", "^^1~~*~~"),
    ],
)
def test_a_mark_inside_a_tag_is_still_set_apart(
    markup: str, text: str, text_format: TextFormat
) -> None:
    read = cell(markup, text_format)

    assert (read.text, read.figure) == (text, None)


# What a cell's text can write, and how it is said.
_UNITS = (
    ("10\u00b2", "10^2"),
    ("10$^{2}$", "10^2"),
    (r"10\(^{2}\)", "10^2"),
    ("10^{2}", "10^2"),
    ("1,200\u00b9", "1,200^1"),
    ("H\u2082O", "H_2O"),
    ("5$_{2}$", "5_2"),
    ("a\u00b2", "a^2"),
    ("7", "7"),
    ("word", "word"),
)


def test_what_a_tag_holds_is_said_as_it_is_outside_it() -> None:
    random = Random(319)  # noqa: S311 - the same cells on every run
    for _ in range(3000):
        chosen = [random.choice(_UNITS) for _ in range(random.randint(1, 4))]
        tag = random.choice(("s", "del", "strike", "sup", "sub"))
        inner = " ".join(written for written, _ in chosen)
        said = " ".join(shown for _, shown in chosen)

        read = cell(f"<{tag}>{inner}</{tag}>")

        if tag in ("sup", "sub"):
            sign = "^" if tag == "sup" else "_"
            said = sign + (f"{{{said}}}" if " " in said else said)
        else:
            said = f"~~{said}~~"
        assert read.text == said, (tag, inner)


def test_a_tag_runs_no_raised_character_into_a_figure_and_loses_nothing() -> None:
    # The only figures typed are 0 and 1, and no 2: a 2 straight after one of them
    # is a raised or lowered one run into it.
    pieces = [
        "a", "1", "0", ".", ",", " ", "$", "$", "^", "_", "~~", "\u00b2", "\u2082",
        "\\(", "\\)", "\\text", "\\dagger", "*", "(", ")", "%",
    ]  # fmt: skip
    chosen = Random(319)  # noqa: S311 - the same cells on every run
    for _ in range(20_000):
        text = "".join(chosen.choices(pieces, k=chosen.randint(1, 10)))
        for tagged in (
            Part(text, struck=True),
            Part(text, "raised"),
            Part(text, "lowered"),
        ):
            parts = parts_of((tagged,))
            said = written(parts) if parts else text

            assert _letters_and_digits(said) == _letters_and_digits(text), tagged
            assert not re.search("[01]2", said), tagged


@pytest.mark.parametrize("text_format", [TextFormat.HTML, TextFormat.MARKDOWN])
def test_a_cell_with_nothing_to_mark_is_not_looked_through(
    text_format: TextFormat, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Most tables mark nothing, and reading them costs what it did.
    def looked_through(pieces: object) -> tuple[Part, ...]:
        raise AssertionError(pieces)

    monkeypatch.setattr("slm_ocr.pipeline.table_grid.parts_of", looked_through)

    read = cell("1,265.30 (net) <br> 12 500 [a] * 5%", text_format)

    assert read.parts == ()
