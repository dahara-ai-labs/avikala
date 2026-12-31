import random
import time

import pytest

from avikala.pipeline.details import count_contents, find_details, summarise_dates
from avikala.pipeline.page_area import covered_share
from avikala.result import Result
from details_support import FAILED, result_of

Box = tuple[float, float, float, float]


def boxed(result: Result, *boxes: Box) -> Result:
    """``result`` with ``boxes`` in place of those of its elements."""
    data = result.model_dump(mode="json")
    for element, box in zip(data["elements"], boxes, strict=True):
        element["bounding_box"] = box
    return Result.model_validate(data, strict=False)


def test_what_a_document_holds_is_counted() -> None:
    result = result_of(
        [
            ("title", "A report of the year"),
            ("section_heading", "1. Sums"),
            "It states 12 things, on 25/03/2026.",
            ("table", "<table><tr><td>one two</td><td>|</td></tr></table>"),
            ("figure", ""),
            ("figure", "a label"),
            ("chart", ""),
            ("formula", r"E = mc^2"),
            ("code", "def add(a, b):\n    return a + b"),
        ]
    )

    counts = count_contents(result)

    assert (counts.tables, counts.pictures, counts.charts) == (1, 2, 1)
    assert (counts.headings, counts.formulas, counts.code_blocks) == (2, 1, 1)
    assert counts.pictures_not_read == 2
    assert counts.script == "Latin"
    assert counts.characters > 60


def test_fenced_blocks_of_a_page_read_as_markdown_are_code_blocks() -> None:
    page = "Text\n```\na = 1\n```\nmore\n~~~js\nlet b\n~~~\n```\nunclosed"
    data = result_of("x").model_dump(mode="json")
    data["elements"][0] |= {"type": "other", "text": page, "text_format": "markdown"}

    counts = count_contents(Result.model_validate(data, strict=False))

    assert counts.code_blocks == 3


# Words.


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("", 0),
        ("Paid 12/03/2026 — in full.", 4),
        ("হিন্দি ও বাংলা শব্দগুলি গোনা হয়", 6),
        ("क्‍या यह शब्द‌ एक है", 5),
        ("an English page with the word 中文 in it", 9),
    ],
)
def test_words_are_runs_between_spaces(text: str, words: int) -> None:
    assert count_contents(result_of(text)).words == words


@pytest.mark.parametrize(
    "text",
    [
        "这是一份没有空格的文件。",
        "これは日本語の文章です。",
        "เอกสารนี้ไม่มีช่องว่าง",
        "ເອກະສານນີ້",
        "នេះជាឯកសារ",
        "ဤသည်မှာစာရွက်စာတမ်း",
    ],
)
def test_a_script_that_writes_no_spaces_has_no_count_of_words(text: str) -> None:
    counts = count_contents(result_of(text))

    assert counts.words is None
    assert "words" not in counts.model_dump()


# The shares of a page.


@pytest.mark.parametrize(
    ("boxes", "empty"),
    [
        ([(0.0, 0.0, 0.5, 0.5), (0.25, 0.25, 0.75, 0.75)], 56),
        ([(0.0, 0.0, 1.0, 1.0)], 0),
        ([(0.0, 0.0, 1.0, 0.999)], 1),
        ([(0.0, 0.0, 0.001, 0.001)], 99),
        ([(0.0, 0.0, 0.5, 1.0), (0.5, 0.0, 1.0, 1.0)], 0),
    ],
)
def test_the_empty_share_is_of_the_union_of_the_boxes(
    boxes: list[Box], empty: int
) -> None:
    result = boxed(result_of(["x"] * len(boxes)), *boxes)

    assert count_contents(result).page_empty_percent == empty


def test_a_page_with_no_part_is_all_empty_and_counts_in_the_document() -> None:
    result = boxed(result_of("x", []), (0.0, 0.0, 1.0, 1.0))

    assert count_contents(result, page=2).page_empty_percent == 100
    assert count_contents(result).page_empty_percent == 50
    assert count_contents(result, page=1).page_empty_percent == 0


def test_the_shares_of_some_parts_are_of_their_whole_pages() -> None:
    result = boxed(
        result_of([("figure", ""), "words"], "other"),
        (0.0, 0.0, 1.0, 0.25),
        (0.0, 0.5, 1.0, 0.75),
        (0.0, 0.0, 1.0, 1.0),
    )

    one = count_contents(result, result.elements[1:2])

    assert (one.page_empty_percent, one.page_pictures_percent) == (50, 25)
    assert (one.words, one.pictures) == (1, 0)
    both = count_contents(result, result.elements[1:])
    assert (both.page_empty_percent, both.page_pictures_percent) == (25, 12)


def test_no_part_has_no_shares_and_a_page_and_parts_are_not_both_taken() -> None:
    result = result_of("x")

    none = count_contents(result, [])

    assert (none.page_empty_percent, none.page_pictures_percent) == (None, None)
    with pytest.raises(ValueError, match="not both"):
        count_contents(result, result.elements, page=1)


def test_the_union_is_that_of_a_fine_grid() -> None:
    seeded = random.Random(387)  # noqa: S311
    cells = 50
    for _ in range(200):
        boxes: list[Box] = []
        for _ in range(seeded.randrange(1, 9)):
            xs = sorted(seeded.sample(range(cells + 1), 2))
            ys = sorted(seeded.sample(range(cells + 1), 2))
            boxes.append((xs[0] / cells, ys[0] / cells, xs[1] / cells, ys[1] / cells))
        held = {
            (x, y)
            for x0, y0, x1, y1 in boxes
            for x in range(round(x0 * cells), round(x1 * cells))
            for y in range(round(y0 * cells), round(y1 * cells))
        }

        assert covered_share(boxes) == pytest.approx(len(held) / cells**2, abs=1e-9)


# Time, and results of any version.


def test_500_pages_are_counted_in_little_time() -> None:
    page = ["Words of a page that say little."] * 8
    result = result_of(
        *[[*page, ("table", "<table><tr><td>a</td></tr></table>")]] * 500
    )

    started = time.process_time()
    count_contents(result)
    for number in range(1, 501):
        count_contents(result, page=number)

    assert time.process_time() - started < 30


def test_a_result_of_1_0_0_is_counted() -> None:
    result = result_of([("paragraph", "two words"), FAILED], version="1.0.0")

    counts = count_contents(result)

    assert (counts.words, counts.tables) == (2, 0)


def test_counting_needs_no_search(monkeypatch: pytest.MonkeyPatch) -> None:
    def searched(*args: object, **kwargs: object) -> None:
        raise AssertionError

    monkeypatch.setattr("avikala.pipeline.details.find_details", searched)

    assert count_contents(result_of("DOB 25/03/1990")).words == 2


def test_the_list_holds_what_a_document_states_and_no_count() -> None:
    result = result_of([("figure", ""), "A page of words that state nothing."])

    found = find_details(result)

    assert {one.kind for one in found.details} == {"script"}
    assert {one.kind for one in found.looked_for}.isdisjoint(
        {"tables", "pictures", "charts", "characters"}
    )


def test_a_call_for_each_piece_grows_with_the_pieces() -> None:
    def spent(pages: int) -> float:
        result = result_of(*[["Words dated 25/03/2026 and March 2026."] * 25] * pages)
        found = find_details(result)
        started = time.process_time()
        for element in result.elements:
            count_contents(result, [element])
            summarise_dates(result, found, [element])
        return time.process_time() - started

    small, large = spent(100), spent(400)

    # Four times the pieces take about four times as long, not sixteen.
    assert large < 8 * small + 0.5
