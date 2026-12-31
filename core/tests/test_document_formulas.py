r"""Formulas in an HTML or Word file: what is set, and what stays as it was read
(#386)."""

# Greek letters and the signs of maths are meant as written here.
# ruff: noqa: RUF001

import random
import time
from collections.abc import Callable
from xml.etree import ElementTree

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
from document_export_support import element, paragraphs, parts, result_of, visible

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


# Made formulas, each with what it says: every sign in order, one that is lowered
# or raised after ``_`` or ``^``. What is set must say the same.

type Made = tuple[str, list[str]]

LEAVES: tuple[Made, ...] = (
    ("x", ["x"]),
    ("S", ["S"]),
    # In braces, or two numbers side by side would be one.
    ("{2}", ["2"]),
    ("{1,00,000}", ["1,00,000"]),
    ("{12.5}", ["12.5"]),
    (r"\theta ", ["θ"]),
    (r"\Delta ", ["Δ"]),
    (r"\sin ", ["sin"]),
    (r"\log ", ["log"]),
    (r"\text{if }", ["if "]),
    ("+", ["+"]),
    ("-", ["−"]),
    ("=", ["="]),
    (r"\times ", ["×"]),
    (r"\,", []),
)


def _marked(mark: str, signs: list[str]) -> list[str]:
    return [mark + sign for sign in signs]


def _script(chance: random.Random, depth: int) -> Made:
    """What a mark takes, in braces."""
    latex, said = _formula(chance, depth)
    return f"{{{latex}}}", said


def _atom(chance: random.Random, depth: int) -> Made:
    if depth <= 0 or chance.random() < 0.4:
        return chance.choice(LEAVES)
    kind = chance.choice(("frac", "sqrt", "root", "bar", "hat", "fence", "group"))
    one, said = _script(chance, depth - 1)
    other, also = _script(chance, depth - 1)
    match kind:
        case "frac":
            return rf"\frac{one}{other}", ["frac(", *said, "|", *also, ")"]
        case "sqrt":
            return rf"\sqrt{one}", ["root[", "](", *said, ")"]
        case "root":
            return rf"\sqrt[{one}]{other}", ["root[", *said, "](", *also, ")"]
        case "bar" | "hat":
            return rf"\{kind}{one}", [f"{kind}(", *said, ")"]
        case "fence":
            return rf"\left({one}\right]", ["(", *said, "]"]
        case _:
            return one, said


def _formula(chance: random.Random, depth: int) -> Made:
    latex: list[str] = []
    said: list[str] = []
    for _ in range(chance.randint(1, 3)):
        if depth > 0 and chance.random() < 0.15:
            latex.append("\\sum ")
            said.append("∑")
        else:
            one, signs = _atom(chance, depth)
            latex.append(one)
            said += signs
        marks = chance.choice(("", "", "", "_", "^", "_^", "^_"))
        if marks and depth > 0 and signs_take_scripts(latex[-1]):
            held = {mark: _script(chance, depth - 1) for mark in marks}
            latex += [mark + held[mark][0] for mark in marks]
            for mark in "_^":
                if mark in held:
                    said += _marked(mark, held[mark][1])
    return "".join(latex), said


def signs_take_scripts(latex: str) -> bool:
    return latex != r"\,"


def _checked_signs(node: ElementTree.Element) -> list[str]:
    """The signs of MathML as the made formulas say them, and the check that
    each element has the parts it takes."""
    if node.tag in ("mi", "mn", "mo", "mtext"):
        return [] if node.text == "\u2061" else [node.text or ""]
    held = [_checked_signs(child) for child in node]
    takes = {"msub": 2, "msup": 2, "mfrac": 2, "mover": 2, "munder": 2, "mroot": 2}
    takes |= {"msubsup": 3, "munderover": 3}
    if node.tag in takes:
        assert len(held) == takes[node.tag], ElementTree.tostring(node)
    every = [sign for part in held for sign in part]
    match node.tag:
        case "math" | "mrow" | "mspace":
            return every
        case "mover" if node.get("accent") == "true":
            mark = {"‾": "bar", "^": "hat"}[held[1][0]]
            return [f"{mark}(", *held[0], ")"]
        case "msub" | "munder":
            return held[0] + _marked("_", held[1])
        case "msup" | "mover":
            return held[0] + _marked("^", held[1])
        case "msubsup" | "munderover":
            return held[0] + _marked("_", held[1]) + _marked("^", held[2])
        case "mfrac":
            return ["frac(", *held[0], "|", *held[1], ")"]
        case "msqrt":
            return ["root[", "](", *every, ")"]
        case "mroot":
            return ["root[", *held[1], "](", *held[0], ")"]
        case _:
            raise AssertionError(node.tag)


@pytest.mark.parametrize("seed", range(600))
def test_what_is_set_says_what_was_read(seed: int) -> None:
    latex, said = _formula(random.Random(seed), 3)  # noqa: S311 - a made test
    node = parse(latex)
    if len(latex) > 2_000:  # Past what is read.
        assert node is None
        return
    assert node is not None, latex
    for block in (False, True):
        made = ElementTree.fromstring(mathml(node, block=block))  # noqa: S314
        assert _checked_signs(made) == said, latex


def test_a_function_that_is_raised_or_lowered_is_one_part() -> None:
    for latex in (r"\sin^2\theta+\cos^2\theta=1", r"\log_2 x", r"\sqrt\sin"):
        node = parse(latex)
        assert node is not None
        _checked_signs(ElementTree.fromstring(mathml(node, block=False)))  # noqa: S314
    assert shown(r"$a_{\sin x}$") == "a_sin x"


@pytest.mark.parametrize(
    "number", ["1,00,000", "12,34,567.00", "1,000,000", "3,14", "1,00,00,000"]
)
def test_a_number_grouped_as_lakhs_stays_one(number: str) -> None:
    node = parse(f"x = {number}")
    assert node is not None
    assert f"<mn>{number}</mn>" in mathml(node, block=False)


@pytest.mark.parametrize(
    "latex", [r"\mathrm{H_2O}", r"\text{m^2}", r"\mathrm{a~b}", r"\text{50%}"]
)
def test_words_with_marks_of_latex_are_not_set(latex: str) -> None:
    assert parse(latex) is None
    page = to_html(result_of(element(f"${latex}$", element_id="p1-1"))).decode()
    assert latex in visible(page)


# Texts that a pattern with repeats within repeats takes long over.
SLOW: dict[str, Callable[[int], str]] = {
    "currencies": lambda n: "- " + "Rs." * n + "x",
    "capitals": lambda n: "- " + "USD" * n + "x",
    "marks": lambda n: "- " + "$." * n + "x",
    "spaces": lambda n: "- " + " ." * n + "x",
    "numbers": lambda n: "$" + "1,00" * n + "x$",
    "groups": lambda n: r"$\text{a} " * n,
    "scripts": lambda n: "$" + "x_" * n + "$",
    "dollars and spaces": lambda n: "$ " + " " * n + "a $",
}


@pytest.mark.parametrize("size", [40, 40_000])
@pytest.mark.parametrize("made", SLOW)
@pytest.mark.parametrize("kind", ["list_item", "other"])
def test_no_pattern_takes_long(made: str, size: int, kind: str) -> None:
    text_format = "markdown" if kind == "other" else None
    result = result_of(element(SLOW[made](size), kind, text_format=text_format))
    started = time.perf_counter()
    to_html(result)
    to_docx(result)
    assert time.perf_counter() - started < 10
