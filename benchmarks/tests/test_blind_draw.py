"""The draw of the blind page comparison's pages: by seed, from the manifest."""

from pathlib import Path

import pytest

from avikala_bench.blind import METHOD, draw
from avikala_bench.datasets import load_manifest

_MADE_UP = {
    name: [f"{name}/{number:03}.pdf" for number in range(size)]
    for name, size in (("forms", 600), ("letters", 300), ("tables", 100))
}


def test_a_share_is_in_proportion_and_adds_up_to_the_count() -> None:
    assert draw.allocate(10, {"a": 6, "b": 3, "c": 1}) == {"a": 6, "b": 3, "c": 1}
    # 3.33 each: the one page left over goes to the first name of equal remainders.
    assert draw.allocate(10, {"c": 1, "b": 1, "a": 1}) == {"c": 3, "b": 3, "a": 4}


def test_the_list_leaves_out_the_pages_set_aside() -> None:
    aside = draw.set_aside(_MADE_UP)
    listed = draw.draw_lists(_MADE_UP)["new25"]

    assert len(aside) == 200
    assert len(listed) == 25
    assert not set(listed) & aside


def test_the_same_seeds_give_the_same_pages() -> None:
    assert draw.draw_lists(_MADE_UP) == draw.draw_lists(_MADE_UP)
    assert draw.draw_unused(_MADE_UP, set(), seed=1) != draw.draw_unused(
        _MADE_UP, set(), seed=2
    )


def test_a_category_with_too_few_unused_pages_is_refused() -> None:
    used = set(_MADE_UP["tables"])

    with pytest.raises(ValueError, match="Sample larger"):
        draw.draw_unused(_MADE_UP, used, seed=1)


def test_the_committed_list_is_what_the_draw_gives() -> None:
    pages = draw.pages_by_category(load_manifest("olmocrbench"))

    committed = {path.stem for path in (METHOD / "pages").iterdir()}

    assert committed == {"new25"}
    listed = draw.read_list(METHOD / "pages" / "new25.txt")
    assert listed == draw.draw_lists(pages)["new25"]


def test_a_list_is_read_one_page_a_line(tmp_path: Path) -> None:
    listed = tmp_path / "pages.txt"
    listed.write_text("a/one.pdf\n\nb/two.words.pdf\n")

    assert draw.read_list(listed) == ["a/one.pdf", "b/two.words.pdf"]
