r"""Every word, figure and sign of a result is in the HTML file, in the Word file
and in the Markdown (#386): over many made results, with marks in cells, signs
before figures, runs of signs and characters that are not seen.

Each made piece is a text with what must be read of it: ``1,200<sup>2</sup>``
must be read as ``1,200^2``, never as ``1,2002``.
"""

import random
import re
from collections import Counter
from collections.abc import Sequence
from html import unescape

import pytest

from avikala.pipeline import table_grid
from avikala.pipeline.export_docx import to_docx
from avikala.pipeline.export_html import to_html
from avikala.pipeline.markdown import to_markdown
from document_export_support import W, body, element, result_of, visible

# What a cell or a caption holds, and what is to be read of it.
CELLS = (
    ("1,200<sup>2</sup>", "1,200^2"),
    ("10<sup>6</sup>", "10^6"),
    ("H<sub>2</sub>O", "H_2O"),
    ("<del>850</del> 900", "~~850~~ 900"),
    ("<s>12.50</s> 14.00", "~~12.50~~ 14.00"),
    ("Total<sup>a</sup>", "Total^a"),
    ("a\x0cb", "a⟨U+000C⟩b"),
    ("1\x002", "1⟨U+0000⟩2"),
    ("7\x018", "7⟨U+0001⟩8"),
    ("5\u202e00", "5⟨U+202E⟩00"),
    ("- 5,000", "- 5,000"),
    ("+ 12 %", "+ 12 %"),
    ("(4,100.00)", "(4,100.00)"),
    ("******** 1234", "******** 1234"),
    ("________", "________"),
    ("₹ 1,23,456.00 Cr", "₹ 1,23,456.00 Cr"),
)
# A line that starts with a sign that is to be read with it, or with runs.
LINES = (
    "- 5,000",
    "+ 12 %",
    "* Excluding tax",
    "- 7",
    "+ ₹ 40",
    "* 3 pages",
    "- (45.00)",
    "+ Rs. 90",
    "******** 1234",
    "**** **** 4321",
    "________",
    "Signature: ______",
    "call 98**** 10",
    "x__y__z",
    "- US$ 5",
    "- CHF 500",
    "- A$ 12",
    "- Rs. 40",
    "- kr 7",
    "- -US$ 5",
)


def _markdown_said(markdown: str) -> str:
    text = re.sub(r"<sup>(.*?)</sup>", r"^\1", markdown)
    text = re.sub(r"<sub>(.*?)</sub>", r"_\1", text)
    text = re.sub(r"<(del|s)>(.*?)</\1>", r"~~\2~~", text)
    text = re.sub(r"</t[dhr]>", " ", text)
    text = re.sub(r"<[^<>]*>", "", text)
    return unescape(re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text))


def _html_said(page: str) -> str:
    text = re.sub(r"<sup>(.*?)</sup>", r"^\1", page)
    text = re.sub(r"<sub>(.*?)</sub>", r"_\1", text)
    text = re.sub(r"<s>(.*?)</s>", r"~~\1~~", text)
    return visible(text)


def _word_said(document: bytes) -> str:
    made: list[str] = []
    for paragraph in body(document).iter(f"{W}p"):
        for run in paragraph.iter(f"{W}r"):
            text = "".join(
                (node.text or "") if node.tag == f"{W}t" else " "
                for node in run
                if node.tag in (f"{W}t", f"{W}tab", f"{W}br")
            )
            aligned = run.find(f"{W}rPr/{W}vertAlign")
            if aligned is not None:
                sign = "^" if aligned.get(f"{W}val") == "superscript" else "_"
                text = sign + text
            if run.find(f"{W}rPr/{W}strike") is not None:
                text = f"~~{text}~~"
            made.append(text)
        made.append("\n")
    return "".join(made).replace("~~~~", "")


def _spaced(text: str) -> str:
    return " ".join(text.split())


def _table(rows: Sequence[Sequence[str]], caption: str = "") -> str:
    head = f"<caption>{caption}</caption>" if caption else ""
    body_ = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table>{head}{body_}</table>"


def _made(seed: int) -> tuple[list[dict[str, object]], Counter[str]]:
    """The elements of a made result, and what is to be read of them."""
    chance = random.Random(seed)  # noqa: S311 - a made test, not a secret
    elements: list[dict[str, object]] = []
    wanted: Counter[str] = Counter()
    for number in range(chance.randint(2, 6)):
        ident = f"p1-{number + 1}"
        kind = chance.choice(("table", "table", "item", "page", "paragraph"))
        if kind == "table":
            picks = [
                [chance.choice(CELLS) for _ in range(chance.randint(2, 4))]
                for _ in range(chance.randint(1, 5))
            ]
            width = max(map(len, picks))
            rows = [[source for source, _ in row] for row in picks]
            rows = [row + [""] * (width - len(row)) for row in rows]
            wanted.update(read for row in picks for _, read in row)
            caption = ""
            if chance.random() < 0.3:
                source, read = chance.choice(CELLS)
                caption, wanted[read] = source, wanted[read] + 1
            elements.append(element(_table(rows, caption), "table", element_id=ident))
        elif kind == "page":
            lines = [chance.choice(LINES) for _ in range(chance.randint(1, 6))]
            wanted.update(lines)
            between = chance.choice(("\n", "\n\n"))
            elements.append(
                element(
                    between.join(lines),
                    "other",
                    element_id=ident,
                    text_format="markdown",
                )
            )
        else:
            line = chance.choice(LINES)
            wanted[line] += 1
            shape = "list_item" if kind == "item" else "paragraph"
            elements.append(element(line, shape, element_id=ident))
    return elements, wanted


def _shown(read: str) -> str:
    """``read`` without a sign that may be a bullet: a file shows the bullet."""
    if re.match(r"[-+*] (?!\D{0,4}\d)[A-Za-z]", read):
        return read[2:]
    return read


def _missing(said: str, wanted: Counter[str]) -> dict[str, int]:
    said = _spaced(said)
    return {
        read: times - said.count(_spaced(read))
        for read, times in wanted.items()
        if said.count(_spaced(read)) < times
    }


def _check(elements: list[dict[str, object]], wanted: Counter[str]) -> None:
    result = result_of(*elements)
    # A bullet stands for a dash before a word, and in a list for a star or plus.
    shown = Counter[str]()
    for read, times in wanted.items():
        shown[_shown(read)] += times
    assert not _missing(_markdown_said(to_markdown(result.elements)), wanted)
    assert not _missing(_html_said(to_html(result).decode()), shown)
    assert not _missing(_word_said(to_docx(result)), shown)


@pytest.mark.parametrize("seed", range(150))
def test_every_word_figure_and_sign_is_in_all_three(seed: int) -> None:
    _check(*_made(seed))


@pytest.mark.parametrize("seed", range(40))
def test_and_in_tables_that_are_written_as_lines(
    seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(table_grid, "MAX_ROWS", 1)
    picks = [CELLS[(seed + step) % len(CELLS)] for step in range(6)]
    rows = [[source for source, _ in picks[:3]], [source for source, _ in picks[3:]]]
    text = _table(rows, picks[0][0])
    wanted = Counter(read for _, read in picks)
    wanted[picks[0][1]] += 1
    _check([element(text, "table")], wanted)


def test_and_in_a_table_of_markdown_too_large_to_lay_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(table_grid, "MAX_ROWS", 1)
    cells = ("1,200<sup>2</sup>", "<del>850</del> 900", "- 5,000", "a\x0cb")
    text = f"| {cells[0]} | {cells[1]} |\n|---|---|\n| {cells[2]} | {cells[3]} |\n"
    wanted = Counter[str](("1,200^2", "~~850~~ 900", "- 5,000", "a⟨U+000C⟩b"))
    result = result_of(element(text, "table", text_format="markdown"))
    assert not _missing(_html_said(to_html(result).decode()), wanted)
    assert not _missing(_word_said(to_docx(result)), wanted)
