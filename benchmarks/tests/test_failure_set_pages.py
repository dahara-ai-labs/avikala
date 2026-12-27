"""The failure set's maker: its pages are the same every time, and what an answer
says is on a page is there, at the place it says.
"""

import subprocess
import sys
from contextlib import closing
from decimal import Decimal
from functools import cache
from io import BytesIO
from itertools import combinations
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from PIL import Image

from failure_set_support import answer
from slm_ocr.pipeline.documents import open_document
from slm_ocr_bench.failures.answers import (
    Absent,
    Answer,
    Box,
    Header,
    Row,
    Spot,
    Text,
)
from slm_ocr_bench.failures.cases import (
    CASES,
    _case,  # pyright: ignore[reportPrivateUsage]
)
from slm_ocr_bench.failures.draft import Case, Draft
from slm_ocr_bench.failures.drawing import Scan, Sheet, pdf, text_boxes
from slm_ocr_bench.failures.reading import words

# The page of the unreadable-page case that cannot be loaded.
BROKEN = ("unreadable-page", 3)

# Where words are drawn on top of one another on purpose.
OVERPRINTED = {"stamp-over-text", "watermark"}


@cache
def _document(name: str) -> bytes:
    return CASES[name].document()


def _text_layer(data: bytes) -> list[list[str]]:
    """The words of each page of the PDF, as PDFium extracts them."""
    pages: list[list[str]] = []
    with closing(pdfium.PdfDocument(data)) as document:
        for index in range(len(document)):
            try:
                page = document[index]
            except pdfium.PdfiumError:
                pages.append([])
                continue
            with closing(page):
                pages.append(words(page.get_textpage().get_text_bounded()))
    return pages


def _count(within: list[str], passage: str) -> int:
    wanted = words(passage)
    return sum(
        within[at : at + len(wanted)] == wanted
        for at in range(len(within) - len(wanted) + 1)
    )


def _without_leaders(pages: list[list[str]]) -> list[list[str]]:
    # An entry and its page number are apart on a contents page.
    return [[word for word in page if set(word) != {"."}] for page in pages]


def test_every_kind_of_failure_has_a_case() -> None:
    covered = {issue for case in CASES.values() for issue in case.issues}

    # The feature issues that are about a way a reading fails.
    assert covered >= {239, 241, 242, 243, 245, 246, 247, 248, 251, 252, 254}
    assert covered >= {258, 259, 260, 261, 262}


@pytest.mark.parametrize("name", CASES)
def test_a_case_is_made_the_same_every_time(name: str) -> None:
    assert CASES[name].document() == _document(name)
    assert CASES[name].answer() == answer(name)


def test_another_process_makes_the_same_bytes() -> None:
    script = (
        "import sys, hashlib\n"
        "from slm_ocr_bench.failures.cases import CASES\n"
        "for case in CASES.values():\n"
        "    data = case.document() + case.answer().model_dump_json().encode()\n"
        "    print(case.name, hashlib.sha256(data).hexdigest())\n"
    )
    runs = [
        subprocess.run(  # noqa: S603 - this Python, on the script above
            [sys.executable, "-c", script],
            check=True,
            capture_output=True,
            encoding="utf-8",
            env={"PYTHONHASHSEED": seed},
        ).stdout
        for seed in ("1", "2")
    ]

    assert runs[0] == runs[1]
    assert len(runs[0].splitlines()) == len(CASES)


def test_the_whole_set_is_small() -> None:
    assert sum(len(_document(name)) for name in CASES) < 1_000_000


@pytest.mark.parametrize("name", CASES)
def test_the_pipeline_opens_every_document_but_the_damaged_one(name: str) -> None:
    if name == BROKEN[0]:
        with closing(pdfium.PdfDocument(_document(name))) as document:
            assert len(document) == 4
            with pytest.raises(pdfium.PdfiumError):
                document[BROKEN[1] - 1]
            for index in (0, 1, 3):
                document[index].close()
        return

    opened = open_document(_document(name))

    for page in opened.pages:
        opened.render(page.number)


@pytest.mark.parametrize("name", CASES)
def test_what_an_answer_expects_is_in_the_pages_own_text(name: str) -> None:
    """A check of the answers against what PDFium, not this code, reads from the
    PDF: of a scan, from the PDF it was scanned from."""
    case, expected = CASES[name], answer(name)
    pages = _without_leaders(_text_layer(pdf(case.drafted().sheets)))

    for one in expected.expectations:
        if isinstance(one, Text):
            assert _count(pages[one.page - 1], one.text) == one.times, one.text
        elif isinstance(one, Absent):
            assert _count(pages[one.page - 1], one.text) == 0, one.text
        elif isinstance(one, Header | Row):
            # The row's own cells, one after the other. Spaces are left out, as
            # PDFium does not always put one between two cells.
            own = [c for i, c in enumerate(one.cells) if i not in one.covered]
            row = "".join(words(" ".join(own)))
            assert row in "".join(pages[one.page - 1]), row


def _final_page(name: str, page: int) -> Image.Image:
    data = _document(name)
    if CASES[name].scan:
        return Image.open(BytesIO(data)).convert("L")
    with (
        closing(pdfium.PdfDocument(data)) as document,
        closing(document[page - 1]) as loaded,
    ):
        return loaded.render(scale=1).to_pil().convert("L")


def _spots(expected: Answer) -> list[Spot]:
    return [
        one for one in expected.expectations if isinstance(one, Text | Header | Row)
    ]


@pytest.mark.parametrize("name", CASES)
def test_a_box_holds_print(name: str) -> None:
    """Of a turned or tilted scan this checks that the boxes moved with the
    page."""
    images: dict[int, Image.Image] = {}
    for spot in _spots(answer(name)):
        image = images.setdefault(spot.page, _final_page(name, spot.page))
        x0, y0, x1, y1 = spot.box
        crop = image.crop(
            (
                int(x0 * image.width),
                int(y0 * image.height),
                int(x1 * image.width) + 1,
                int(y1 * image.height) + 1,
            )
        )
        # The darkest pixel of an 8-bit grey crop.
        assert min(crop.tobytes()) < 150, spot


def _overlap(a: Box, b: Box) -> bool:
    return (
        min(a[2], b[2]) - max(a[0], b[0]) > 0.001
        and min(a[3], b[3]) - max(a[1], b[1]) > 0.001
    )


@pytest.mark.parametrize("name", sorted(set(CASES) - OVERPRINTED))
def test_no_words_run_into_others_or_off_the_page(name: str) -> None:
    sheets = CASES[name].drafted().sheets
    for boxes in text_boxes(pdf(sheets), sheets):
        for box in boxes:
            assert 0 <= box[0] < box[2] <= 1, box
            assert 0 <= box[1] < box[3] <= 1, box
        for a, b in combinations(boxes, 2):
            assert not _overlap(a, b), (a, b)


def _dark(sheet: Sheet, *, words_drawn: bool) -> set[int]:
    """The dark pixels of the page with its words alone, or with all but them."""
    part = Sheet(1)
    part.operations = [
        operation
        for operation in sheet.operations
        if operation.startswith("BT ") is words_drawn
    ]
    with (
        closing(pdfium.PdfDocument(pdf([part]))) as document,
        closing(document[0]) as page,
    ):
        image = page.render(scale=2).to_pil().convert("L")
    return {at for at, value in enumerate(image.tobytes()) if value < 150}


@pytest.mark.parametrize("name", sorted(set(CASES) - OVERPRINTED))
def test_no_rule_runs_through_print(name: str) -> None:
    for sheet in CASES[name].drafted().sheets:
        through = _dark(sheet, words_drawn=True) & _dark(sheet, words_drawn=False)
        assert not through


def _amount(text: str, *, comma: bool = False) -> Decimal:
    if comma:
        text = text.replace(".", "").replace(",", ".")
    return Decimal(text.replace(",", "") or "0")


def _body(name: str) -> list[tuple[str, ...]]:
    return [one.cells for one in answer(name).expectations if isinstance(one, Row)]


def _printed(name: str, label: str) -> str:
    return next(
        one.text.removeprefix(label)
        for one in answer(name).expectations
        if isinstance(one, Text) and one.text.startswith(label)
    )


@pytest.mark.parametrize(
    ("name", "off"),
    [("bank-statement", "0"), ("bank-statement-wrong-sum", "90.00")],
)
def test_a_statements_sums_hold_but_for_the_planted_one(name: str, off: str) -> None:
    rows = _body(name)
    balance = _amount(rows[0][4])
    for _date, _what, out, into, after in rows[1:]:
        balance += _amount(into) - _amount(out)
        assert _amount(after) == balance

    closing = _amount(_printed(name, "Closing balance: "))

    assert closing - balance == Decimal(off)


@pytest.mark.parametrize(
    ("name", "off"), [("invoice", "0"), ("invoice-wrong-sum", "-18.00")]
)
def test_an_invoices_sums_hold_but_for_the_planted_one(name: str, off: str) -> None:
    *lines, net, tax, total = _body(name)
    amounts = [_amount(line[3], comma=True) for line in lines]
    for _what, quantity, price, amount in lines:
        assert int(quantity) * _amount(price, comma=True) == _amount(amount, comma=True)

    due = sum(amounts, Decimal(0))
    assert due == _amount(net[3], comma=True)
    assert _amount(tax[3], comma=True) == due / 5
    assert _amount(total[3], comma=True) - due * 6 / 5 == Decimal(off)


def test_a_turned_box_moves_with_the_page() -> None:
    box = (0.1, 0.2, 0.3, 0.25)

    assert Scan().moved(box) == box
    assert Scan(90).moved(box) == pytest.approx((0.75, 0.1, 0.8, 0.3))
    assert Scan(180).moved(box) == pytest.approx((0.7, 0.75, 0.9, 0.8))
    assert Scan(270).moved(box) == pytest.approx((0.2, 0.7, 0.25, 0.9))


def test_the_documentation_names_every_case() -> None:
    page = Path(__file__).resolve().parents[2] / "docs" / "failure-set.md"
    rows = page.read_text(encoding="utf-8").split("\n")

    for name, case in CASES.items():
        row = next(
            line for line in rows if line.startswith("| ") and f"`{name}`" in line
        )
        for issue in case.issues:
            assert f"#{issue}" in row, (name, issue)


def test_two_cases_cannot_share_a_name() -> None:
    with pytest.raises(ValueError, match="two cases"):
        _case("blank-page", "", ())(lambda draft: None)


def test_a_scan_turns_by_a_right_angle_only() -> None:
    with pytest.raises(ValueError, match="right angle"):
        Scan(45)


def test_a_scan_is_of_one_page() -> None:
    def two(draft: Draft) -> None:
        draft.page()
        draft.page()

    case = Case(name="two", shows="", issues=(), draw=two, scan=Scan())

    with pytest.raises(ValueError, match="more than one page"):
        case.drafted()


def test_a_name_with_a_bracket_or_a_backslash_is_drawn_as_it_is() -> None:
    sheet = Sheet(1)
    sheet.text(56, 100, "a (b) \\ c, €1")

    assert _text_layer(pdf([sheet])) == [["a", "(b)", "\\", "c,", "€1"]]


def test_a_script_the_fonts_do_not_hold_is_refused() -> None:
    with pytest.raises(UnicodeEncodeError):
        Sheet(1).text(56, 100, "नमस्ते")
