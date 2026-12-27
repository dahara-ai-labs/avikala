"""Which text between dollars is drawn as math: only what reads as math. Core's rule
of which text is math (docs/pipeline.md, "Which text is math") decides how text is
escaped; drawing on its guess alone would drop dollars and join words of money and
prose."""

import json
from pathlib import Path

import pytest

from slm_ocr.result import Element
from slm_ocr_app.content import page_of, runs
from slm_ocr_app.shapes import MathRun, TableBlock, TextRun

_GOLDEN = Path(__file__).resolve().parents[3] / "core" / "tests" / "golden"


def _drawn(text: str) -> list[str]:
    return [run.math for run in runs(text) if isinstance(run, MathRun)]


# Money, prose and references: each is shown as it was read.
_AS_READ = [
    "Stated in US$, not HK$.",
    "Amounts (US$) and (CA$)",
    "Cost: $5 and $10.",
    "From $ 5 to $ 9.",
    "US$1,000 and A$2,000 in cash.",
    "Revenue ($m) and profit ($m).",
    "Price: $10-$20.",
    "NZ$ and AU$ rates",
    "R$ 100,00 e US$ 20,00",
    "Paid $5 (about \u20ac4) and owe C$",
    "Tickets: $, $$ and $$$.",
    "Restaurants rated $$ to $$$",
    "Fees of US$2.5m/C$3.1m apply.",
    "Between $100 and CA$",
    "Totals: US$ 1,000; HK$ 7,800.",
    "Raised $1.2bn and S$",
    "Raised $5-10m$ in all.",
    "Net (loss)/profit in US$ (Note 3) and HK$",
    "Save $10 on orders over $",
    "US$/t and A$/t prices",
    "Prices in $ (excluding tax) at $",
    "AUD$ 5 and NZD$ 7",
    "$100 USD$ only",
    "Net: $1,000.00$ due",
    "At $1 = A$1.50 and $1 = A$",
    "Rate: $1 = \u00a50.92$ today",
    "Deposit of $500, balance of $",
    "In $ millions, except per share in $",
    "Fee: $50/hour, min. $",
    "US $1,000 (CA $",
    "See \\[1\\] and \\[2, 3\\].",
    "Items \\(2\\) and \\(3\\).",
    "Ticked \\[see note 2\\] below.",
    "A range of $5,000+$ a year",
    "Exchange: 1 $ = 0.9 $ today",
    "Balance <$5> or >$",
]

# Real math, and what is drawn of it.
_MATH = [
    ("Let $n$ pages.", ["n"]),
    ("The mean $\\mu$.", ["\\mu"]),
    ("Here $a<b$ holds.", ["a<b"]),
    ("So $E = mc^2$.", ["E = mc^2"]),
    ("Each $x_i$ of them.", ["x_i"]),
    ("A function $f(x)$.", ["f(x)"]),
    ("In $O(n \\log n)$ time.", ["O(n \\log n)"]),
    ("The pair $(a, b)$.", ["(a, b)"]),
    ("Both $x, y$ are.", ["x, y"]),
    ("On $[0, 1]$ it is.", ["[0, 1]"]),
    ("There are $n!$ ways.", ["n!"]),
    ("Twice, $2x$, over.", ["2x"]),
    ("A ratio $\\frac{a}{b}$.", ["\\frac{a}{b}"]),
    ("About $10^6$ of them.", ["10^6"]),
    ("Small ($r < 0.3$).", ["r < 0.3"]),
    ("A share of $5\\%$.", ["5\\%"]),
    ("Its size $|x|$.", ["|x|"]),
    ("So $ S = L_0 - L_1 $ here.", [" S = L_0 - L_1 "]),
    ("The limit $x^+$.", ["x^+"]),
    ("So $\\text{speed} = d/t$.", ["\\text{speed} = d/t"]),
    ("At $V_{out}$ it is.", ["V_{out}"]),
    ("Then $P(A \\mid B)$.", ["P(A \\mid B)"]),
    ("Of $\\sin x$.", ["\\sin x"]),
    ("Sum $a+b$ of them.", ["a+b"]),
    ("Where \\(x\\) is.", ["x"]),
    ("Where \\[x^2\\] is.", ["x^2"]),
    ("Then $-x$ again.", ["-x"]),
    ("Within $\\pm 0.5$.", ["\\pm 0.5"]),
    ("So $f'(x) = 0$.", ["f'(x) = 0"]),
    ("As $$\\sum_i x_i$$ shows.", ["\\sum_i x_i"]),
    ("The set $A$ of them.", ["A"]),
    ("Paid US$5 for $x$ units.", ["x"]),
    ("In US$ and $n$ of them.", ["n"]),
    ("Then $x = A$ follows.", ["x = A"]),
    ("A step $dx$ along.", ["dx"]),
    ("Where $0 < x < 1$ holds.", ["0 < x < 1"]),
    (
        "So $\\begin{pmatrix} a & b \\end{pmatrix}$.",
        ["\\begin{pmatrix} a & b \\end{pmatrix}"],
    ),
    ("A $\\color{red} x$ mark.", ["\\color{red} x"]),
    ("The $\\mathbf{softmax}(z)$ of it.", ["\\mathbf{softmax}(z)"]),
    ("Its $\\operatorname*{argmax}_x f$.", ["\\operatorname*{argmax}_x f"]),
]


@pytest.mark.parametrize("text", _AS_READ)
def test_money_prose_and_references_are_shown_as_read(text: str) -> None:
    assert runs(text) == [TextRun(text=text)]


@pytest.mark.parametrize(("text", "math"), _MATH)
def test_real_math_is_drawn(text: str, math: list[str]) -> None:
    assert _drawn(text) == math


def test_the_math_of_the_golden_results_is_drawn() -> None:
    drawn: list[str] = []
    for path in sorted(_GOLDEN.glob("*/expected.json")):
        for element in json.loads(path.read_text("utf-8"))["elements"]:
            text = element.get("text", "")
            if "$" in text and element["type"] != "formula":
                drawn += _drawn(text)

    assert sorted(drawn) == ["\\mu", "a<b", "n"]


# What the guess still gets wrong, kept here so that a change to it is seen: real
# math shown as its source.
@pytest.mark.parametrize(
    "text",
    ["The $2$ cases.", "A product $abc$.", "In $\\triangle$ $ABC$.", "$x = 1 if y$"],
)
def test_some_math_is_left_as_its_source(text: str) -> None:
    assert _drawn(text) in ([], ["\\triangle"])


@pytest.mark.parametrize("cell", ["$5", "$ 1,000.00 $", "US$ 5 - US$ 9", "$x$"])
def test_a_price_in_a_table_is_its_cell_s_text(cell: str) -> None:
    """Cells are never drawn as math: each is its text."""
    element = {
        "id": "p1-1",
        "type": "table",
        "page": 1,
        "bounding_box": [0, 0, 1, 1],
        "status": "succeeded",
        "text": f"<table><tr><td>{cell}</td></tr></table>",
        "text_format": "html",
        "reading_order": 1,
    }

    (block,) = page_of(1, [Element.model_validate(element)]).elements[0].blocks

    assert isinstance(block, TableBlock)
    assert [one.text for one in block.table.cells] == [cell]
