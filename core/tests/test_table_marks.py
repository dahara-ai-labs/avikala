"""Raised, lowered and struck-out text in a table's cell (C28): kept, said, and
never taken for part of a number."""

import time

import pytest

from slm_ocr.pipeline.markdown import to_markdown
from slm_ocr.pipeline.normalisation import normalise
from slm_ocr.pipeline.numbers import read_number
from slm_ocr.pipeline.recognition import RecognitionKind
from slm_ocr.pipeline.table_check import Reason, check_table
from slm_ocr.pipeline.table_grid import Cell, read_table
from slm_ocr.pipeline.table_marks import Part
from slm_ocr.pipeline.tables import heading_rows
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
        ("1,200<sup>2</sup>", "1,200^2", "1,200"),
        ("0.5<sup>1,2</sup>", "0.5^1,2", "0.5"),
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
        ("1,200$^{2}$", "1,200^2", "1,200"),
        ("1,200$ ^{2}$", "1,200^2", "1,200"),
        ("$1,200^{2}$", "1,200^2", "1,200"),
        ("$1,200^2$", "1,200^2", "1,200"),
        ("$1,200$^{2}$", "$1,200^2", "$1,200"),
        (r"\(1,200^{2}\)", "1,200^2", "1,200"),
        ("$10^{6}$", "10^6", None),
        ("$10^6$", "10^6", None),
        ("0.83$^{**}$", "0.83^**", "0.83"),
        ("$0.83^{***}$", "0.83^***", "0.83"),
        ("0.83^{**}", "0.83^**", "0.83"),
        (r"0.83$^{\ast}$", "0.83^*", "0.83"),
        (r"12$^{\dagger}$", "12^†", "12"),
        (r"12$^{\text{a}}$", "12^a", "12"),
        (r"\$1,200$^{2}$", r"\$1,200^2", r"\$1,200"),
        (r"$\$1,200^{2}$", "$1,200^2", "$1,200"),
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
        ("1,200²", "1,200^2", "1,200"),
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
    ["$" * 100_000, "~~" * 50_000, "^{" * 50_000, "$^{2}" * 30_000, "²" * 100_000],
)
def test_much_markup_takes_no_quadratic_time(markup: str) -> None:
    started = time.perf_counter()

    read_table(f"| a |\n|---|\n| {markup} |", TextFormat.MARKDOWN)

    assert time.perf_counter() - started < 2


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
        ("1,000.00", "200.00$^{2}$", "1,200.00"),
        ("1,000.00<sup>1</sup>", "200.00", "1,200.00<sup>2</sup>"),
        ("1,000.00²", "200.00", "1,200.00"),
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
    assert heading_rows(table) == 1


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
