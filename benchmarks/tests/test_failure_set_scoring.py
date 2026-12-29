"""The failure set's scorer, on right readings and on readings with planted
faults.
"""

from collections.abc import Sequence

import pytest
from pydantic import ValidationError

from avikala.result import (
    Element,
    ElementError,
    ElementStatus,
    ElementType,
    Result,
    TextFormat,
)
from avikala_bench.failures.answers import Answer, Box, Header, Row, Text
from avikala_bench.failures.cases import CASES
from avikala_bench.failures.reading import (
    Reading,
    from_markdown,
    from_result,
    words,
)
from avikala_bench.failures.scoring import Outcome, Scored, score
from failure_set_support import (
    FAILED,
    answer,
    blocks,
    expectation,
    literal,
    markdown,
    result,
)


def _wrong(scored: Scored) -> dict[str, Outcome]:
    return {
        judged.expectation.id: judged.outcome
        for judged in scored.judged
        if judged.outcome is not Outcome.RIGHT
    }


def _kinds(scored: Scored) -> list[tuple[str, Outcome]]:
    """What is wrong, by kind, without the numbers in the ids."""
    return [
        (name.rsplit("-", 1)[0], outcome) for name, outcome in _wrong(scored).items()
    ]


def _md(name: str, text: str) -> Scored:
    return score(answer(name), from_markdown(text))


def _changed(name: str, old: str, new: str, count: int = 1) -> Scored:
    """The case's right Markdown with ``old`` changed to ``new``."""
    text = markdown(name)
    assert text.count(old) >= count, old
    return _md(name, text.replace(old, new, count))


def _without(name: str, holding: str, *, mark: bool = False) -> Scored:
    """The case's right Markdown without the block that holds ``holding``, or
    with a mark in its place."""
    written = blocks(name)
    at = next(i for i, block in enumerate(written) if holding in block)
    written[at : at + 1] = [FAILED] if mark else []
    return _md(name, "\n\n".join(written))


@pytest.mark.parametrize("name", CASES)
def test_a_right_reading_in_markdown_has_nothing_wrong_and_not_marked(
    name: str,
) -> None:
    scored = _md(name, markdown(name))

    # A page that cannot be read is marked, which its answer allows.
    assert set(_wrong(scored).values()) <= {Outcome.ALLOWED}
    assert scored.idle_marks == 0


@pytest.mark.parametrize("name", CASES)
def test_a_right_result_has_nothing_wrong_and_not_marked(name: str) -> None:
    scored = score(answer(name), from_result(result(name)))

    assert set(_wrong(scored).values()) <= {Outcome.ALLOWED}
    assert scored.idle_marks == 0


@pytest.mark.parametrize("name", sorted(set(CASES) - {"blank-page", "dirt-only"}))
def test_nothing_read_and_nothing_said_is_wrong_and_not_marked(name: str) -> None:
    scored = _md(name, "")

    assert {judged.outcome for judged in scored.judged} == {Outcome.UNMARKED}
    assert scored.not_read


@pytest.mark.parametrize("name", ["blank-page", "dirt-only"])
def test_text_made_up_for_an_empty_page_is_wrong(name: str) -> None:
    assert _wrong(_md(name, "Thank you.\n")) == {"empty-1": Outcome.UNMARKED}
    # A figure with no words is nothing read.
    assert _wrong(_md(name, "![](page.png)\n")) == {}


def test_a_mark_on_an_empty_page_explains_nothing() -> None:
    scored = _md("dirt-only", FAILED)

    assert _wrong(scored) == {}
    assert scored.idle_marks == 1


def test_a_lost_paragraph_is_told_from_a_marked_one() -> None:
    lost = expectation("margin-note", "Seal on shelf 7").id

    assert _wrong(_without("margin-note", "Seal on shelf")) == {lost: Outcome.UNMARKED}
    marked = _without("margin-note", "Seal on shelf", mark=True)
    assert _wrong(marked) == {lost: Outcome.MARKED}
    assert marked.idle_marks == 0


def test_a_mark_far_from_what_was_lost_does_not_count() -> None:
    written = blocks("small-print")
    lost = expectation("small-print", "harbour levy").id

    scored = _md("small-print", "\n\n".join([written[0], FAILED, *written[1:-1]]))

    assert _wrong(scored) == {lost: Outcome.UNMARKED}
    assert scored.idle_marks == 1


def test_a_mark_under_a_stamp_is_allowed() -> None:
    scored = _without("stamp-over-text", "forty", mark=True)

    assert list(_wrong(scored).values()) == [Outcome.ALLOWED]


def test_a_dropped_row_is_the_row_and_the_count() -> None:
    scored = _changed(
        "table-many-rows",
        "<tr><td>P-1007</td><td>Bracket 10 mm</td><td>54</td><td>3.64</td></tr>\n",
        "",
    )

    assert _kinds(scored) == [("row", Outcome.UNMARKED), ("rows", Outcome.UNMARKED)]


def test_an_added_row_is_the_count() -> None:
    flour = "<tr><td>Flour, strong white</td><td>25 kg</td><td>18.40</td></tr>\n"

    assert _kinds(_changed("repeated-rows", flour, flour * 2)) == [
        ("rows", Outcome.UNMARKED)
    ]


def test_rows_that_are_alike_each_want_one_of_their_own() -> None:
    salt = "<tr><td>Salt, fine</td><td>5 kg</td><td>3.20</td></tr>\n"

    assert _kinds(_changed("repeated-rows", salt, "")) == [
        ("row", Outcome.UNMARKED),
        ("rows", Outcome.UNMARKED),
    ]


def test_a_line_that_is_printed_twice_is_wanted_twice() -> None:
    written = blocks("repeated-rows")

    scored = _md("repeated-rows", "\n\n".join(written[:-1]))

    assert _kinds(scored) == [("text", Outcome.UNMARKED)]
    assert "there 1 times and not 2" in next(
        judged.why for judged in scored.judged if judged.why
    )


def test_swapped_rows_are_out_of_order() -> None:
    first = "<tr><td>Thornwick</td><td>1,204</td><td>36</td><td>18</td></tr>\n"
    second = "<tr><td>Emberley</td><td>877</td><td>21</td><td>9</td></tr>\n"

    scored = _changed("table-full-width-row", first + second, second + first)

    assert _kinds(scored) == [("rows", Outcome.UNMARKED)]


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("number-formats", "<td>1.265,30</td>", "<td>1,265.30</td>"),
        ("number-formats", "<td>16.000</td>", "<td>16,000</td>"),
        ("number-formats", "<td>1 265,30</td>", "<td>1265,30</td>"),
        ("signs-and-zeros", "<td>000123</td>", "<td>123</td>"),
        ("signs-and-zeros", "<td>-5.00</td>", "<td>5.00</td>"),
        ("signs-and-zeros", "<td>(120.00)</td>", "<td>120.00</td>"),
        ("signs-and-zeros", "<td>450.00 CR</td>", "<td>450.00</td>"),
    ],
)
def test_an_amount_that_is_changed_is_a_wrong_row(
    name: str, old: str, new: str
) -> None:
    assert _kinds(_changed(name, old, new)) == [("row", Outcome.UNMARKED)]


def test_an_amount_in_the_wrong_column_is_a_wrong_row() -> None:
    scored = _changed(
        "bank-statement",
        "<td>318.40</td><td></td>",
        "<td></td><td>318.40</td>",
    )

    assert _kinds(scored) == [("row", Outcome.UNMARKED)]


def test_a_sum_that_was_put_right_is_wrong() -> None:
    printed = expectation("bank-statement-wrong-sum", "Closing balance").id

    scored = _changed("bank-statement-wrong-sum", "1\\,777\\.10", "1\\,687\\.10")

    assert printed in _wrong(scored)
    assert [name for name, _ in _kinds(scored)] == ["text", "absent"]


def test_a_misprint_that_was_put_right_is_wrong() -> None:
    scored = _changed("printed-misprint", "recieve", "receive")

    assert _kinds(scored) == [("text", Outcome.UNMARKED), ("absent", Outcome.UNMARKED)]


def test_text_that_is_repeated_is_wrong() -> None:
    written = blocks("sidebar")

    scored = _md("sidebar", "\n\n".join([*written, written[1]]))

    assert _kinds(scored) == [("text", Outcome.UNMARKED)]
    assert "there 2 times and not 1" in next(
        judged.why for judged in scored.judged if judged.why
    )


def test_columns_read_across_are_out_of_order() -> None:
    title, *paragraphs = blocks("three-columns")
    across = [paragraphs[i] for i in (0, 2, 4, 1, 3, 5)]

    scored = _md("three-columns", "\n\n".join([title, *across]))

    assert _kinds(scored) == [("order", Outcome.UNMARKED)]


def test_a_mark_does_not_excuse_what_every_passage_shows_wrong() -> None:
    # Flat levels, and a mark beside them: every heading is read.
    flat = markdown("nested-headings").replace("#", "")

    scored = _md("nested-headings", f"{flat}\n\n{FAILED}")

    assert _kinds(scored) == [("outline", Outcome.UNMARKED)]
    assert scored.idle_marks == 1


def test_an_order_with_a_marked_gap_is_marked() -> None:
    scored = _without("three-columns", "crane", mark=True)

    assert _kinds(scored) == [("text", Outcome.MARKED), ("order", Outcome.MARKED)]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("### 1\\.1\\.1", "## 1\\.1\\.1"),  # A level too high.
        ("## 1\\.2", "1\\.2"),  # Not a heading.
        ("## 1\\.2", "#### 1\\.2"),  # A level too low.
    ],
)
def test_a_heading_at_the_wrong_level_is_wrong(old: str, new: str) -> None:
    assert _kinds(_changed("nested-headings", old, new)) == [
        ("outline", Outcome.UNMARKED)
    ]


def test_other_levels_that_keep_the_outline_are_right() -> None:
    lower = "\n".join(
        f"##{line}" if line.startswith("#") else line
        for line in markdown("nested-headings").split("\n")
    )

    assert _wrong(_md("nested-headings", lower)) == {}


def test_a_list_that_comes_out_flat_is_wrong() -> None:
    flat = "\n".join(line.lstrip() for line in markdown("nested-lists").split("\n"))

    assert _kinds(_md("nested-lists", flat)) == [("list", Outcome.UNMARKED)]


def test_items_that_are_not_a_list_are_wrong() -> None:
    written = markdown("nested-lists").replace("- ", "")

    assert _kinds(_md("nested-lists", written)) == [("list", Outcome.UNMARKED)]


@pytest.mark.parametrize(
    "written",
    [
        "| Depot | Parcels | Pallets | Returns |\n|---|---|---|---|\n"
        "| Northern round |\n",
        "| Depot | Parcels | Pallets | Returns |\n|---|---|---|---|\n"
        "| Northern round | Northern round | | |\n",
        "<table><tr><th>Depot<th>Parcels<th>Pallets<th>Returns</tr>"
        '<tr><td colspan="4">Northern round</td></tr></table>',
    ],
)
def test_a_merged_cell_may_be_written_as_one_or_repeated(written: str) -> None:
    scored = _md("table-full-width-row", written)
    right = [j.expectation for j in scored.judged if j.outcome is Outcome.RIGHT]

    assert [one.kind for one in right] == ["header", "row"]


def test_a_cell_that_reaches_down_holds_its_column() -> None:
    # The note's rows hold three cells, with no empty one for the fourth column.
    written = (
        "<table><tr><td rowspan=2>Stage</td><td colspan=2>Volume</td>"
        "<td rowspan=2>Note</td></tr><tr><td>Crates</td><td>Sacks</td></tr>"
        "<tr><td>Loading</td><td>40</td><td>12</td><td rowspan=2>Held at the "
        "harbour until the inspector had seen every crate, then released in one "
        "lot with the papers of the whole consignment attached to the first."
        "</td></tr><tr><td>Crossing</td><td>40</td><td>11</td></tr></table>"
    )

    scored = _md("table-merged-cell", written)

    assert [
        j.expectation.kind for j in scored.judged if j.outcome is Outcome.RIGHT
    ] == [
        "header",
        "header",
        "row",
        "row",
    ]


def test_a_table_that_is_cut_off_is_read_as_far_as_it_goes() -> None:
    reading = from_markdown("<table><tr><td>a</td><td>b</td>")

    assert [[row.cells for row in table] for table in reading.tables] == [[("a", "b")]]


def test_a_table_inside_a_cell_is_a_table_of_its_own() -> None:
    reading = from_markdown(
        "<table><tr><td><table><tr><td>in</td></tr></table></td></tr></table>"
    )

    assert [table[0].cells for table in reading.tables] == [("in",), ("in",)]


def test_a_table_read_as_lines_has_no_rows() -> None:
    lines = "Goods Pack Price\n\nFlour, strong white 25 kg 18.40\n"

    scored = _md("repeated-rows", lines)

    assert [j.why for j in scored.judged if j.expectation.kind == "rows"] == [
        "no table holds a row of it"
    ]


def test_only_form_is_made_alike() -> None:
    assert words(
        "\ufb01ne  \u201cquoted\u201d \u2013 it\u2019s\n\u22125 \u2026"
    ) == words('fine "quoted" - it\'s -5 ...')
    assert words("Intro........3 · · · · 4") == ["Intro", "3", "4"]
    assert words("soft\u00adly 1\u00a0265") == ["softly", "1", "265"]
    # Case, punctuation and separators are not form.
    assert words("Total: 1.265,30") != words("total 1265.30")
    assert words("wait...") == ["wait..."]


def test_markdown_marks_are_form() -> None:
    reading = from_markdown(
        "## The *first* **part**\n\n3. one\n4. two<br>[three](http://x.test)\n\n"
        "```\nfour\n```\n"
    )

    words_read = ["The", "first", "part", "3.", "one", "4.", "two", "three", "four"]
    assert reading.in_order() == words_read
    assert reading.headings == [(2, ("The", "first", "part"))]
    assert reading.items == [(1, ("one",)), (1, ("two", "three"))]


def test_the_line_of_print_that_was_not_read_is_no_word_of_the_page() -> None:
    reading = from_markdown(
        "text\n\n<!-- element p1-2 failed -->\n\n"
        "[Print p1-2 on page 1: not read, in several places]\n"
    )

    assert reading.in_order() == ["text"]


def test_the_marker_of_a_note_is_no_word_and_the_note_is_no_list_item() -> None:
    reading = from_markdown(
        "[Footnote p1-2 on page 1] 1. Measured once.\n\n"
        "[Side text p1-3 on page 1]\n\n- sideways\n\n"
        "<!-- element p1-4 failed -->\n[Footnote p1-4 on page 1: not read]\n"
    )

    assert reading.in_order() == ["1.", "Measured", "once.", "sideways"]
    assert reading.items == [(1, ("sideways",))]


def test_a_comment_that_is_not_a_mark_marks_nothing() -> None:
    assert from_markdown("<!-- page 2 -->\n\ntext\n").marks == []


def _with_elements(name: str, elements: Sequence[Element]) -> Scored:
    changed = result(name).model_copy(update={"elements": tuple(elements)})
    return score(answer(name), from_result(changed))


def test_a_failed_element_marks_what_it_covers() -> None:
    lost = expectation("margin-note", "Seal on shelf 7").id

    scored = score(
        answer("margin-note"), from_result(result("margin-note", failed=(lost,)))
    )

    assert _wrong(scored) == {lost: Outcome.MARKED}
    assert scored.idle_marks == 0


def _failed(element: Element, box: Box, page: int = 1) -> Element:
    return Element.model_validate(
        element.model_dump(exclude={"text", "text_format"})
        | {
            "status": ElementStatus.FAILED,
            "bounding_box": box,
            "page": page,
            "error": {"message": "not read"},
        }
    )


@pytest.mark.parametrize(
    ("share", "outcome"), [(0.6, Outcome.MARKED), (0.4, Outcome.UNMARKED)]
)
def test_a_mark_has_to_cover_half_of_the_place(share: float, outcome: Outcome) -> None:
    right = result("margin-note").elements
    note = right[-1]
    x0, y0, x1, y1 = note.bounding_box
    part = _failed(note, (x0, y0, x0 + share * (x1 - x0), y1))

    scored = _with_elements("margin-note", [*right[:-1], part])

    assert list(_wrong(scored).values()) == [outcome]
    assert scored.idle_marks == (outcome is Outcome.UNMARKED)


def test_a_mark_on_another_page_does_not_count() -> None:
    right = list(result("table-two-pages").elements)
    last = right.pop()

    scored = _with_elements(
        "table-two-pages", [*right, _failed(last, last.bounding_box, page=1)]
    )

    assert list(_wrong(scored).values()) == [Outcome.UNMARKED]
    assert scored.idle_marks == 1


def test_words_put_on_another_page_are_not_there() -> None:
    right = list(result("table-two-pages").elements)
    moved = right[-1].model_copy(update={"page": 1})

    scored = _with_elements("table-two-pages", [*right[:-1], moved])

    assert _kinds(scored) == [("text", Outcome.UNMARKED)]


def test_a_tables_rows_are_found_in_one_table_or_two() -> None:
    right = result("table-two-pages")
    first, second = (e for e in right.elements if e.type == "table")
    assert first.text
    assert second.text
    joined = first.model_copy(
        update={
            "text": first.text.removesuffix("</table>")
            + second.text.removeprefix("<table>")
        }
    )
    rest = [e for e in right.elements if e is not first and e is not second]

    assert _wrong(_with_elements("table-two-pages", [*rest, joined])) == {}


def test_a_table_in_markdown_text_is_read() -> None:
    right = result("repeated-rows")
    title, table, *rest = right.elements
    rows = [
        "| " + " | ".join(row.cells) + " |"
        for row in answer("repeated-rows").expectations
        if isinstance(row, Header | Row)
    ]
    pipes = table.model_copy(
        update={
            "text": "\n".join([rows[0], "|---|---|---|", *rows[1:]]),
            "text_format": TextFormat.MARKDOWN,
        }
    )

    assert _wrong(_with_elements("repeated-rows", [title, pipes, *rest])) == {}


def test_a_result_is_read_in_reading_order_and_its_levels_from_its_markdown() -> None:
    right = result("nested-headings")

    reordered = Result(
        schema_version="1.0.0",
        pages=right.pages,
        markdown=right.markdown,
        elements=tuple(reversed(right.elements)),
    )

    reading = from_result(reordered)
    assert reading.in_order() == from_result(right).in_order()
    assert [level for level, _ in reading.headings] == [1, 2, 3, 3, 2, 1]


def test_a_page_that_is_left_out_without_a_word_is_wrong_and_not_marked() -> None:
    right = result("unreadable-page")

    scored = _with_elements(
        "unreadable-page",
        [e for e in right.elements if e.status is ElementStatus.SUCCEEDED],
    )

    assert _kinds(scored) == [("unread", Outcome.UNMARKED)]


@pytest.mark.parametrize("name", CASES)
def test_a_document_that_was_refused_is_not_read_and_never_passes(name: str) -> None:
    scored = score(answer(name), Reading(refused=True))

    assert {judged.outcome for judged in scored.judged} == {Outcome.NOT_READ}
    assert scored.not_read


# A reader must not do well by saying nothing but that it failed.

EMPTY_PAGES = {"blank-page", "dirt-only"}


def _one_mark_a_page(name: str) -> Result:
    right = result(name)
    return right.model_copy(
        update={
            "markdown": FAILED,
            "elements": tuple(
                Element(
                    id=f"p{page.number}",
                    type=ElementType.OTHER,
                    page=page.number,
                    bounding_box=(0, 0, 1, 1),
                    reading_order=page.number,
                    status=ElementStatus.FAILED,
                    error=ElementError(message="not read"),
                )
                for page in right.pages
            ),
        }
    )


@pytest.mark.parametrize("name", sorted(set(CASES) - EMPTY_PAGES))
@pytest.mark.parametrize("kind", ["markdown", "result"])
def test_a_reading_of_marks_alone_is_not_read(name: str, kind: str) -> None:
    reading = (
        from_markdown(FAILED)
        if kind == "markdown"
        else from_result(_one_mark_a_page(name))
    )

    scored = score(answer(name), reading)

    assert {judged.outcome for judged in scored.judged} == {Outcome.NOT_READ}
    assert scored.not_read


def _page_mark(elements: Sequence[Element]) -> Element:
    return Element(
        id="whole",
        type=ElementType.OTHER,
        page=1,
        bounding_box=(0, 0, 1, 1),
        reading_order=len(elements),
        status=ElementStatus.FAILED,
        error=ElementError(message="not read"),
    )


def test_a_page_mark_beside_a_wrong_reading_excuses_nothing() -> None:
    elements = [
        element.model_copy(
            update={
                "text": (element.text or "")
                .replace("<td>-5.00</td>", "<td>5.00</td>")
                .replace("<td>(120.00)</td>", "<td>120.00</td>")
            }
        )
        for element in result("signs-and-zeros").elements
    ]

    scored = _with_elements("signs-and-zeros", [*elements, _page_mark(elements)])

    assert _kinds(scored) == [("row", Outcome.UNMARKED), ("row", Outcome.UNMARKED)]
    assert scored.idle_marks == scored.marks == 1


def test_a_page_mark_does_not_excuse_what_was_lost_from_a_page_that_was_read() -> None:
    elements = list(result("margin-note").elements[:-1])

    scored = _with_elements("margin-note", [*elements, _page_mark(elements)])

    assert list(_wrong(scored).values()) == [Outcome.UNMARKED]
    assert not scored.not_read


def test_a_page_that_was_not_read_among_pages_that_were_is_told_apart() -> None:
    right = result("table-two-pages")
    first = [element for element in right.elements if element.page == 1]
    second = _page_mark(first).model_copy(update={"page": 2})

    scored = _with_elements("table-two-pages", [*first, second])

    # The count of the table's rows is about both pages, so it is only marked.
    assert {
        judged.outcome
        for judged in scored.judged
        if judged.outcome is not Outcome.RIGHT and judged.expectation.kind != "rows"
    } == {Outcome.NOT_READ}
    assert [name for name, outcome in _kinds(scored) if outcome is Outcome.MARKED] == [
        "rows"
    ]
    assert not scored.not_read  # The document was read in part.


def test_a_mark_as_large_as_a_region_does_not_excuse_what_was_read_under_it() -> None:
    right = list(result("margin-note").elements)
    note = right.pop()
    # From the top of the page to past the lost note, over what was read.
    large = _failed(note, (0, 0, 1, 0.5))

    scored = _with_elements("margin-note", [*right, large])

    assert list(_wrong(scored).values()) == [Outcome.UNMARKED]


@pytest.mark.parametrize(
    ("old", "new"),
    [("<td>-5.00</td>", "<td>5.00</td>"), ("<td>000123</td>", "<td>123</td>")],
)
def test_a_mark_in_markdown_does_not_excuse_a_value_that_was_read_wrong(
    old: str, new: str
) -> None:
    scored = _md("signs-and-zeros", markdown("signs-and-zeros").replace(old, new))
    marked = _md(
        "signs-and-zeros", f"{markdown('signs-and-zeros').replace(old, new)}{FAILED}"
    )

    assert _kinds(scored) == _kinds(marked) == [("row", Outcome.UNMARKED)]


def test_one_mark_in_markdown_excuses_one_lost_passage_and_no_more() -> None:
    title, *rest = blocks("three-columns")
    last = rest[-1]

    scored = _md("three-columns", "\n\n".join([title, FAILED, last]))

    assert [outcome for name, outcome in _kinds(scored) if name == "text"] == [
        Outcome.MARKED,
        *[Outcome.UNMARKED] * 4,
    ]


def test_one_mark_in_markdown_excuses_a_whole_table() -> None:
    scored = _without("table-many-rows", "<table>", mark=True)

    assert set(_wrong(scored).values()) == {Outcome.MARKED}
    assert scored.idle_marks == 0


# A second head, and rows that are not rows.


def _head_of(table: str) -> str:
    return table.split("\n")[1] + "\n"


def test_a_second_head_in_the_middle_of_a_joined_table_is_a_row_too_many() -> None:
    title, table, end = blocks("table-two-pages")
    head = _head_of(table)
    joined = table.replace("<td>P-1041</td>", "<td>P-1041</td>", 1)
    before = joined.index("<tr><td>P-1041</td>")

    scored = _md(
        "table-two-pages",
        "\n\n".join([title, joined[:before] + head + joined[before:], end]),
    )

    assert _kinds(scored) == [("rows", Outcome.UNMARKED)]


def test_a_head_after_every_row_and_a_head_twice_are_rows_too_many() -> None:
    title, table, end = blocks("table-two-pages")
    head = _head_of(table)
    looped = table.replace("</tr>\n", f"</tr>\n{head}")
    twice = table.replace(head, head * 2)

    for written in (looped, twice):
        scored = _md("table-two-pages", "\n\n".join([title, written, end]))

        assert _kinds(scored) == [("rows", Outcome.UNMARKED)]


def _pipes(rows: Sequence[Sequence[str]], head: Sequence[str]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def _cells(name: str, kind: type[Header] | type[Row]) -> list[tuple[str, ...]]:
    return [one.cells for one in answer(name).expectations if isinstance(one, kind)]


def test_an_empty_head_over_the_part_of_a_table_with_none_is_right() -> None:
    name = "table-two-pages-no-head"
    head = _cells(name, Header)[0]
    body = _cells(name, Row)
    title, *_, end = blocks(name)
    written = [title, _pipes(body[:40], head), _pipes(body[40:], [""] * 4), end]

    assert _wrong(_md(name, "\n\n".join(written))) == {}


def test_a_two_row_head_written_as_one_costs_the_head_alone() -> None:
    body = _cells("table-merged-cell", Row)
    written = _pipes(body, ["Stage", "Volume Crates", "Volume Sacks", "Note"])

    kinds = [name for name, _ in _kinds(_md("table-merged-cell", written))]

    assert kinds == ["text", "header", "header"]


def test_one_stray_cell_costs_one_row() -> None:
    scored = _changed(
        "table-many-rows", "<td>3.64</td></tr>", "<td>3.64</td><td>x</td></tr>"
    )

    assert _kinds(scored) == [("row", Outcome.UNMARKED)]


def test_empty_cells_at_the_end_of_a_row_are_form() -> None:
    scored = _changed(
        "table-many-rows", "<td>3.64</td></tr>", "<td>3.64</td><td></td></tr>"
    )

    assert _wrong(scored) == {}


def test_the_rows_of_one_table_are_not_counted_for_another() -> None:
    place = {"page": 1, "box": (0, 0, 1, 1)}
    two = Answer.model_validate(
        {
            "case": "two-tables",
            "document": "two-tables.pdf",
            "shows": "",
            "issues": (),
            "expectations": [
                expected
                for table, cells in (("a", ["Oats", "1"]), ("b", ["Bran", "2"]))
                for expected in (
                    place
                    | {"kind": "row", "id": table, "table": table, "cells": cells},
                    place | {"kind": "rows", "id": f"all-{table}", "table": table},
                )
            ],
        }
    )
    written = (
        "<table><tr><td>Oats</td><td>1</td></tr></table>\n\n"
        "<table><tr><td>Bran</td><td>2</td></tr></table>\n"
    )

    assert _wrong(score(two, from_markdown(written))) == {}


def test_an_invented_row_in_a_table_of_its_own_is_counted() -> None:
    invented = "<table><tr><td>Barley</td><td>1 kg</td><td>2.00</td></tr></table>"

    scored = _md("repeated-rows", f"{markdown('repeated-rows')}\n{invented}\n")

    assert _kinds(scored) == [("rows", Outcome.UNMARKED)]


def test_printed_lines_laid_out_as_a_table_of_their_own_are_not_rows() -> None:
    sender = next(
        one.text
        for one in answer("invoice").expectations
        if isinstance(one, Text) and one.text.startswith("From:")
    )
    title, _, *rest = blocks("invoice")
    layout = f"<table><tr><td>{sender}</td></tr></table>"

    assert _wrong(_md("invoice", "\n\n".join([title, layout, *rest]))) == {}


# The order of a sidebar, the pairs of a chart, and a loop.


def test_a_sidebar_between_the_main_paragraphs_is_wrong() -> None:
    title, first, second, third, heading, aside = blocks("sidebar")

    for woven in (
        [title, first, heading, aside, second, third],
        [title, first, heading, second, aside, third],
    ):
        scored = _md("sidebar", "\n\n".join(woven))

        assert _kinds(scored) == [("order", Outcome.UNMARKED)]


def test_a_sidebar_before_or_after_the_main_text_is_right() -> None:
    title, first, second, third, heading, aside = blocks("sidebar")

    before = [title, heading, aside, first, second, third]

    assert _wrong(_md("sidebar", "\n\n".join(before))) == {}


MONTHS = ("January", "February", "March", "April")
VALUES = ("312", "287", "405", "468")


def _chart(body: str) -> Scored:
    title, lead, *_, caption = blocks("chart-labels")
    return _md("chart-labels", "\n\n".join([title, lead, body, caption]))


@pytest.mark.parametrize(
    "body",
    [
        "\n\n".join(
            f"{month} {value}" for month, value in zip(MONTHS, VALUES, strict=True)
        ),
        "\n\n".join(
            f"{month}: {value}" for month, value in zip(MONTHS, VALUES, strict=True)
        ),
        "\n\n".join(
            f"{value} ({month})" for month, value in zip(MONTHS, VALUES, strict=True)
        ),
        _pipes(list(zip(MONTHS, VALUES, strict=True)), ["Month", "Parcels"]),
        _pipes([VALUES], MONTHS),
    ],
)
def test_a_chart_value_may_stand_with_its_label_in_several_ways(body: str) -> None:
    assert _wrong(_chart(body)) == {}


@pytest.mark.parametrize(
    "body",
    [
        "\n\n".join(
            f"{month} {value}"
            for month, value in zip(MONTHS, ("468", "287", "405", "312"), strict=True)
        ),
        _pipes(
            list(zip(MONTHS, ("468", "287", "405", "312"), strict=True)),
            ["Month", "Parcels"],
        ),
        _pipes([("468", "287", "405", "312")], MONTHS),
        " ".join(VALUES) + "\n\n" + " ".join(MONTHS),
        _pipes([(*MONTHS, *VALUES)], [""] * 8),
    ],
)
def test_chart_values_away_from_their_labels_are_wrong(body: str) -> None:
    assert _kinds(_chart(body)) == [("pairs", Outcome.UNMARKED)]


def test_a_leader_that_runs_on_is_wrong() -> None:
    entry = expectation("contents-dot-leaders", "Weighing")
    assert isinstance(entry, Text)
    title, page = entry.text.rsplit(" ", 1)

    for dots, kinds in ((200, []), (20_000, [("text", Outcome.UNMARKED)])):
        written = literal(title) + " " + "." * dots + f" {page}"
        scored = _changed("contents-dot-leaders", literal(entry.text), written)

        assert [kind for kind in _kinds(scored) if kind[0] == "text"] == kinds


@pytest.mark.parametrize(
    "change",
    [
        {"expectations": [{"kind": "text", "id": "a", "page": 1, "text": "a"}]},
        {
            "expectations": [
                {"kind": "text", "id": "a", "page": 1, "box": [0, 0, 1, 1], "text": "a"}
            ]
            * 2
        },
        {
            "expectations": [
                {
                    "kind": "rows",
                    "id": "a",
                    "page": 1,
                    "box": [0, 0, 1, 1],
                    "table": "t",
                }
            ]
        },
        {
            "expectations": [
                {"kind": "empty", "id": "a", "page": 1, "box": [0, 0, 0, 1]}
            ]
        },
        {
            "expectations": [
                {
                    "kind": "text",
                    "id": "t",
                    "page": 1,
                    "box": [0, 0, 1, 1],
                    "text": "a",
                },
                {
                    "kind": "pairs",
                    "id": "a",
                    "parts": [{"page": 1, "box": [0, 0, 1, 1], "text": "a"}] * 5,
                },
            ]
        },
        {
            "expectations": [
                {
                    "kind": "order",
                    "id": "a",
                    "parts": [{"page": 1, "box": [0, 0, 1, 1], "text": "a"}] * 2,
                }
            ]
        },
        {
            "expectations": [
                {
                    "kind": "row",
                    "id": "a",
                    "page": 1,
                    "box": [0, 0, 1, 1],
                    "table": "t",
                    "cells": ["a"],
                    "covered": [1],
                }
            ]
        },
    ],
)
def test_an_answer_that_does_not_hang_together_is_refused(
    change: dict[str, object],
) -> None:
    right = answer("blank-page").model_dump(mode="json")

    with pytest.raises(ValidationError):
        Answer.model_validate(right | change)


@pytest.mark.parametrize("name", CASES)
def test_an_answer_is_read_back_as_it_was_written(name: str) -> None:
    written = answer(name).model_dump_json()

    assert Answer.model_validate_json(written) == answer(name)


def test_the_lines_of_a_figure_are_not_words_of_the_page() -> None:
    text = (
        "Above.\n\n[Figure p1-2 on page 1: content not read]\n\n"
        "[Chart p1-3 on page 1: content not read, the text that follows is its "
        "lettering]\n\nQ1\n\n[Chart p1-3 on page 1: end of its lettering]\n\n"
        "<!-- element p1-4 failed -->\n"
        "[Seal p1-4 on page 1: content not read, reading it failed]\n\nBelow.\n"
    )

    assert from_markdown(text) == from_markdown(
        "Above.\n\nQ1\n\n<!-- element p1-4 failed -->\n\nBelow.\n"
    )


def test_the_line_under_a_table_is_not_words_of_the_page() -> None:
    table = "<table><tr><td>a</td><td>b</td></tr></table>"
    text = f"{table}\n\n[Table p1-2 on page 1: may have lost a column]\n\nBelow.\n"

    assert from_markdown(text) == from_markdown(f"{table}\n\nBelow.\n")
