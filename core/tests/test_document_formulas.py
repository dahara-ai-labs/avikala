r"""Formulas in an HTML or Word file: what is set, and what stays as it was read
(#386)."""

# Greek letters and the signs of maths are meant as written here.
# ruff: noqa: RUF001

import pytest

from avikala.pipeline.document_formulas import (
    Latex,
    Math,
    Simple,
    Words,
    inline,
    mathml,
    parse,
)
from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html
from document_export_support import element, paragraphs, parts, result_of

SAID = "Formulas set in a fixed-width face are LaTeX, as they were read."


def shown(text: str) -> str:
    """``text`` as its formulas are set: a lowered piece after ``_``, a raised
    one after ``^``, LaTeX in ``{}`` and maths of a file's own as ``MATH``."""
    made: list[str] = []
    for segment in inline(text):
        match segment:
            case Words(words):
                made.append(words)
            case Simple(pieces):
                for piece, position in pieces:
                    mark = {"raised": "^", "lowered": "_", None: ""}[position]
                    made.append(mark + piece)
            case Math():
                made.append("MATH")
            case Latex(latex):
                made.append(f"{{{latex}}}")
    return "".join(made)


@pytest.mark.parametrize(
    ("read", "set_as"),
    [
        ("wet ($L_0$) and ($L_1$)", "wet (L_0) and (L_1)"),
        ("of $S$ in", "of S in"),
        ("($r < 0.3$)", "(r < 0.3)"),
        ("about $10^3$ cells", "about 10^3 cells"),
        ("$x_{i}^{2}$", "x_i^2"),
        ("$x^{-1}$", "x^−1"),
        (r"\(\alpha + \beta\) and $\mu$", "α + β and μ"),
        ("$90^\\circ$", "90°"),
        ("$2$ of them", "2 of them"),
        (r"$\sin^2 x$", "sin^2 x"),
        (r"$95\%$", "95%"),
        ("$ n = 5 $", "n = 5"),
        (r"$\frac{1}{2}$", "MATH"),
        (r"$\mathbf{x}$", r"{\mathbf{x}}"),
        ("$x y$", "$x y$"),
        ("$12 34^2$", "{12 34^2}"),
    ],
)
def test_math_in_text_loses_its_dollars(read: str, set_as: str) -> None:
    assert shown(read) == set_as


@pytest.mark.parametrize(
    "money",
    [
        "pays $5 and $10",
        "$100-$200",
        "$ 5 to $ 10",
        "A$5 and B$",
        "$5 kg$",
        "the cost in $ and in $ terms",
        "$1,000$",
        "US$ 40, or $40.00",
        "file_$name and $path",
        "\\$x\\$",
        "$ 1,200 - $",
    ],
)
def test_an_amount_of_money_keeps_its_dollars(money: str) -> None:
    assert shown(money) == money


@pytest.mark.parametrize(
    "latex",
    [
        r"\begin{matrix}1\end{matrix}",
        r"\mathbf{x}",
        r"\unknown",
        "50%",
        "a & b",
        "x_1_2",
        "^",
        "{a",
        "a}",
        r"\lim_{n} a",
        r"\left( a",
        "a" * 3_000,
        "{" * 900,
        r"\bar" * 400,
        r"\frac" * 300,
        "x^{" * 200,
        r"\sum" * 100,
    ],
)
def test_what_is_not_known_is_not_set(latex: str) -> None:
    assert parse(latex) is None


def test_a_formula_is_set_with_its_parts_in_their_places() -> None:
    node = parse(r"S = \frac{L_0 - L_1}{L_0} \times 100\,\%")
    assert node is not None
    html = mathml(node, block=True)
    assert "<mfrac><mrow><msub><mi>L</mi><mn>0</mn></msub><mo>−</mo>" in html


def test_a_formula_without_braces_takes_one_sign() -> None:
    node = parse("x^23")
    assert node is not None
    assert "<msup><mi>x</mi><mn>2</mn></msup><mn>3</mn>" in mathml(node, block=False)


def test_both_files_set_formulas_and_say_once_what_is_latex() -> None:
    result = result_of(
        element("Loss $L_0$ rises.", element_id="p1-1"),
        element(r"\frac{a}{b}", "formula", element_id="p1-2"),
        element(r"\oiint_C x", "formula", element_id="p1-3"),
        element(r"Set $\mathcal{X}$ here.", element_id="p1-4"),
        element("$E = mc^2$", "formula", element_id="p1-5"),
    )
    page = to_html(result).decode()
    assert "$" not in page[page.index("<main>") :]
    assert '<span class="nobreak" dir="ltr">L<sub>0</sub></span>' in page
    assert page.count("<math") == 2
    assert page.count(SAID) == 1
    assert '<pre class="latex" dir="ltr"><code>\\oiint_C x</code>' in page
    assert '<code class="latex" dir="ltr">\\mathcal{X}</code>' in page

    document = to_docx(result)
    xml = parts(document)["word/document.xml"].decode()
    assert "$" not in xml
    # Simple ones are set; the rest stays LaTeX, which every reader shows.
    written = [text for _, text in paragraphs(document)]
    assert "E = mc2" in written
    assert r"\frac{a}{b}" in written
    assert "oMath" not in xml
    assert '<w:vertAlign w:val="subscript"/>' in xml
    assert '<w:rStyle w:val="Latex"/>' in xml
    assert [text for _, text in paragraphs(document)].count(SAID) == 1


def test_a_word_file_says_of_the_latex_it_keeps_where_html_sets_it() -> None:
    result = result_of(element(r"Half is $\frac{1}{2}$.", element_id="p1-1"))
    assert SAID not in to_html(result).decode()
    assert SAID in [text for _, text in paragraphs(to_docx(result))]


def test_latex_is_not_spoken_of_where_there_is_none() -> None:
    result = result_of(element("Loss $L_0$ rises by $5.", element_id="p1-1"))
    assert SAID not in to_html(result).decode()
    assert SAID not in [text for _, text in paragraphs(to_docx(result))]
