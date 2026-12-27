"""The draw of the blind page comparison's pages: by seed, from the manifest."""

from pathlib import Path

import pytest

from slm_ocr_bench.blind import METHOD, draw
from slm_ocr_bench.datasets import load_manifest

_MADE_UP = {
    name: [f"{name}/{number:03}.pdf" for number in range(size)]
    for name, size in (("forms", 600), ("letters", 300), ("tables", 100))
}


def test_a_share_is_in_proportion_and_adds_up_to_the_count() -> None:
    assert draw.allocate(10, {"a": 6, "b": 3, "c": 1}) == {"a": 6, "b": 3, "c": 1}
    # 3.33 each: the one page left over goes to the first name of equal remainders.
    assert draw.allocate(10, {"c": 1, "b": 1, "a": 1}) == {"c": 3, "b": 3, "a": 4}


def test_the_lists_have_their_sizes_and_share_no_page_they_should_not() -> None:
    lists = draw.draw_lists(_MADE_UP)

    build, test = set(lists["build50"]), set(lists["test150"])
    assert (len(build), len(test)) == (50, 150)
    assert not build & test
    assert len(lists["read25"]) == 25
    assert set(lists["read25"]) <= test
    assert len(lists["new25"]) == 25
    assert not set(lists["new25"]) & (build | test)


def test_the_same_seeds_give_the_same_pages() -> None:
    assert draw.draw_lists(_MADE_UP) == draw.draw_lists(_MADE_UP)
    assert draw.draw_unused(_MADE_UP, set(), seed=1) != draw.draw_unused(
        _MADE_UP, set(), seed=2
    )


def test_a_category_with_too_few_unused_pages_is_refused() -> None:
    used = set(_MADE_UP["tables"])

    with pytest.raises(ValueError, match="Sample larger"):
        draw.draw_unused(_MADE_UP, used, seed=1)


@pytest.mark.parametrize("name", ["build50", "test150", "read25", "new25"])
def test_a_committed_list_is_what_the_draw_gives(name: str) -> None:
    pages = draw.pages_by_category(load_manifest("olmocrbench"))

    committed = draw.read_list(METHOD / "pages" / f"{name}.txt")

    assert committed == draw.draw_lists(pages)[name]


def test_a_list_is_read_one_page_a_line(tmp_path: Path) -> None:
    listed = tmp_path / "pages.txt"
    listed.write_text("a/one.pdf\n\nb/two.words.pdf\n")

    assert draw.read_list(listed) == ["a/one.pdf", "b/two.words.pdf"]
