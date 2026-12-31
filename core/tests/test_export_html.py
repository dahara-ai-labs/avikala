"""A document as one HTML file (#386)."""

import base64
import re
import time
from collections.abc import Iterator, Mapping

import pytest

from avikala.pipeline.export import ExportError
from avikala.pipeline.export_html import refusal, to_html
from document_export_support import element, png, result_of, visible, words
from export_support import html as table_html


def made(*elements: dict[str, object], **options: object) -> str:
    options.setdefault("page_labels", False)
    return to_html(result_of(*elements), **options).decode()  # pyright: ignore[reportArgumentType]


def test_headings_text_lists_and_code_are_written_as_what_they_are() -> None:
    page = made(
        element("Annual report", "title", element_id="p1-1"),
        element("Sales", "section_heading", element_id="p1-2"),
        element("First line\nsecond line", element_id="p1-3"),
        element("apples", "list_item", element_id="p1-4"),
        element("pears", "list_item", element_id="p1-5"),
        element("x = 1 < 2\n  y", "code", element_id="p1-6"),
        element("E = mc^2", "formula", element_id="p1-7"),
    )
    assert re.search(r"<h1[^>]*>Annual report</h1>", page)
    assert re.search(r"<h2[^>]*>Sales</h2>", page)
    assert "First line<br>second line" in page
    assert page.count("<ul") == 1
    assert page.count("<li") == 2
    assert "x = 1 &lt; 2\n  y" in page
    assert '<math display="block">' in page
    assert "<msup><mi>c</mi><mn>2</mn></msup>" in page
    assert "$$" not in page


def test_the_file_is_whole_and_runs_and_loads_nothing() -> None:
    page = made(element("hello"), title="A <b> title", language="hi")
    assert page.startswith("<!DOCTYPE html>")
    assert '<html lang="hi">' in page
    assert "<title>A &lt;b&gt; title</title>" in page
    assert "default-src 'none'" in page
    for wanted in (
        "prefers-color-scheme: dark",
        "@media print",
        "table-header-group",
        "break-inside: avoid",
    ):
        assert wanted in page
    assert not re.search(r"<script|<link|<iframe|@import|url\(", page)


HOSTILE = (
    '<script>alert(1)</script> <a href="javascript:alert(1)">x</a> '
    "[link](file:///etc/passwd) <img src=http://example.com/a.png> &lt;b&gt; "
    "</table></main>"
)


@pytest.mark.parametrize(
    "kind", ["paragraph", "title", "list_item", "code", "formula", "footnote"]
)
def test_text_of_a_document_stays_text(kind: str) -> None:
    page = made(element(HOSTILE, kind))
    assert not re.search(r"<script|<a |<img", page)
    assert page.count("</main>") == 1
    assert "javascript:alert(1)" in visible(page)


def test_a_table_of_other_tags_is_shown_as_text() -> None:
    page = made(element('<table><tr><td><a href="x">y</a></td></tr></table>', "table"))
    assert "<a " not in page
    assert "<table" not in page
    assert '<a href="x">y</a>' in visible(page)


def test_a_table_has_its_spans_heading_rows_caption_and_marks() -> None:
    text = table_html(
        ["[2x1]Region", "[1x2]Sales"],
        ["2025", "2026"],
        ["North", "1", "2"],
        head=2,
        caption="By region",
    ).replace(">2</td>", ">2<sup>a</sup> <s>3</s></td>")
    page = made(element(text, "table"))
    assert re.search(r"<caption[^>]*>By region</caption>", page)
    head = page[page.index("<thead>") : page.index("</thead>")]
    assert head.count("<tr>") == 2
    assert re.search(r'<th[^>]* rowspan="2"[^>]*>Region</th>', head)
    assert re.search(r'<th[^>]* colspan="2"[^>]*>Sales</th>', head)
    assert "<sup>a</sup>" in page
    assert "<s>3</s>" in page


def test_a_heading_of_a_table_never_cuts_a_cell_in_two() -> None:
    text = (
        "<table><thead><tr><th rowspan='2'>a</th><th>b</th></tr></thead>"
        "<tbody><tr><td>c</td></tr></tbody></table>"
    )
    assert "<thead>" not in made(element(text, "table"))


def test_a_table_of_markdown_and_the_text_around_it_keep_their_order() -> None:
    text = "before\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nafter"
    page = made(element(text, "table", text_format="markdown"))
    assert "<table" in page
    assert words(visible(page)) == ["before", "a", "b", "1", "2", "after"]


def test_two_tables_of_one_element_stay_two_with_what_is_between() -> None:
    one = "<table><tr><td>a</td></tr></table>"
    page = made(element(f"{one}between{one}", "table"))
    assert page.count("<table") == 2
    assert words(visible(page)) == ["a", "between", "a"]


def test_a_page_read_as_one_keeps_its_headings_lists_tables_and_code() -> None:
    text = (
        "# Title\n\nSome text\nand more\n\n## Part\n\n- one\n- two\n\n3. three\n\n"
        "<table><tr><td>cell</td></tr></table>\n\n```\ncode <b>\n```\n\n"
        "$$\nx<\\unknown y\n$$\n\n| h |\n|---|\n| v |\n"
    )
    page = made(element(text, "other", text_format="markdown"))
    for found in (
        r"<h1[^>]*>Title</h1>",
        r"<h2[^>]*>Part</h2>",
        r"<li[^>]*>one</li>",
        r'<li value="3"[^>]*>three</li>',
        r"<td[^>]*>cell</td>",
        r"<code>code &lt;b&gt;</code>",
        r'class="latex"[^>]*><code>x&lt;\\unknown y</code>',
        r"<th[^>]*>h</th>",
    ):
        assert re.search(found, page), found


def test_what_was_not_read_and_what_is_in_doubt_is_said() -> None:
    result = result_of(
        element(None, element_id="p1-1"),
        element(None, "table", element_id="p1-2"),
        element("", "figure", element_id="p1-3", label="chart"),
        element(table_html(["a"]), "table", element_id="p1-4"),
        element("A footnote", "footnote", element_id="p1-5"),
        findings=[
            {
                "check": "lost_column",
                "rule": "x",
                "kind": "doubtful",
                "page": 1,
                "element": "p1-4",
                "reason": "may have",
            }
        ],
    )
    text = visible(to_html(result).decode())
    assert "This part of page 1 was not read." in text
    assert "This table on page 1 was not read." in text
    assert "A chart on page 1 was not read." in text
    assert "The table above, on page 1, may have lost a column." in text
    assert re.search(r"\[Footnote, page 1\]\s+A footnote", text)
    assert not re.search(r"p1-[0-9]", text)


def test_characters_that_are_not_seen_are_shown_wherever_they_are() -> None:
    page = made(
        element("a\u202eb\x00c\x0cd\ufffee"),
        element(
            table_html(["x&#x202E;y"]).replace("&amp;", "&"), "table", element_id="p1-2"
        ),
        element("z", element_id="p1-3"),
        notes=["n\u2066"],
        after={"p1-3": ["m\u2067"]},
        title="t\u202d",
    )
    for character in "\u202e\x00\ufffe\u2066\u2067\u202d":
        assert character not in page
    for named in ("⟨U+202E⟩", "⟨U+0000⟩", "⟨U+2066⟩", "⟨U+2067⟩", "⟨U+202D⟩"):
        assert named in page
    assert "x⟨U+202E⟩y" in page


def test_a_caller_puts_lines_at_the_top_and_under_an_element() -> None:
    page = made(
        element("body", element_id="p1-3-1", kind="other"),
        notes=["With your 2 changes.", "1 <part> was not read."],
        after={"p1-3-1": ["Typed by you."], "p9-9": ["Never shown"]},
    )
    assert words(visible(page)) == words(
        "With your 2 changes. 1 <part> was not read. body Typed by you."
    )


def test_a_picture_is_in_the_file_with_its_description() -> None:
    picture = png(80, 40)
    page = made(
        element("", "figure", element_id="p1-1"),
        element("Fig. 1 <growth>", "caption", element_id="p1-2"),
        pictures={"p1-1": picture},
    )
    assert f'src="data:image/png;base64,{base64.b64encode(picture).decode()}"' in page
    assert 'alt="Figure on page 1: Fig. 1 &lt;growth&gt;"' in page
    # Half the page, never tiny on a phone, nor past its own 80 pixels by much.
    assert 'style="width:50%;min-width:min(240px,100%,120px)"' in page
    assert "The picture above was not read." in visible(page)
    assert "p1-1" not in page


class _Asked(Mapping[str, bytes]):
    """Pictures that are read as they are asked for."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def __getitem__(self, key: str) -> bytes:
        self.asked.append(key)
        return png()

    def __iter__(self) -> Iterator[str]:
        raise AssertionError("the pictures are not gone through")

    def __len__(self) -> int:
        raise AssertionError("the pictures are not counted")


def test_each_picture_is_asked_for_once_as_it_is_written() -> None:
    pictures = _Asked()
    made(
        element("", "figure", element_id="p1-1"),
        element("words", element_id="p1-2"),
        element("", "figure", element_id="p1-3"),
        pictures=pictures,
    )
    assert pictures.asked == ["p1-1", "p1-3"]


def test_a_file_past_the_bytes_asked_for_is_not_made() -> None:
    pictures = _Asked()
    elements = [element("", "figure", element_id=f"p1-{n}") for n in range(50)]
    with pytest.raises(ExportError, match="bytes"):
        made(*elements, pictures=pictures, max_bytes=6_000)
    assert len(pictures.asked) < 50  # It stopped, and was not ended from outside.
    whole = made(element("a"))
    assert made(element("a"), max_bytes=len(whole.encode())) == whole


def test_something_else_than_a_picture_is_refused() -> None:
    with pytest.raises(ValueError, match="PNG or JPEG"):
        made(element("", "figure"), pictures={"p1-1": b"<svg onload=alert(1)>"})


def test_a_language_that_is_no_tag_is_refused() -> None:
    with pytest.raises(ValueError, match="language"):
        made(element("a"), language='x" onload="alert(1)')


def test_page_breaks_are_given_where_asked_for_and_pages_are_named() -> None:
    result = result_of(
        element("one", element_id="p1-1"),
        element("two", element_id="p2-1", page=2),
        pages=2,
    )
    plain = to_html(result).decode()
    assert words(visible(plain)) == ["Page", "1", "one", "Page", "2", "two"]
    assert '<hr class="page-break">' not in plain
    broken = to_html(result, page_breaks=True, page_labels=False).decode()
    assert broken.count('<hr class="page-break">') == 1
    assert words(visible(broken)) == ["one", "two"]


def test_elements_alone_are_written_as_their_result_is() -> None:
    result = result_of(element("a"))
    assert to_html(result.elements) == to_html(result)


def test_past_the_limits_a_file_is_refused_without_reading_a_table() -> None:
    long = result_of(element("x" * 20_000_001))
    assert "characters" in refusal(long)
    with pytest.raises(ExportError, match="characters"):
        to_html(long)
    assert refusal(result_of(element("a"))) == ""


def test_a_table_too_large_to_be_read_is_written_as_its_lines() -> None:
    table = table_html(*[[f"c{row}-{n}" for n in range(100)] for row in range(1000)])
    began = time.monotonic()
    text = visible(made(element(table, "table")))
    assert time.monotonic() - began < 20
    assert "c999-99" in text
    assert "too large" in text


def test_past_the_cells_that_are_laid_out_the_tables_are_lines() -> None:
    table = table_html(*[["x"] * 100 for _ in range(190)])
    page = made(*[element(table, "table", element_id=f"p1-{n}") for n in range(15)])
    assert page.count("<table") == 13
    assert visible(page).count("too large") == 2


def test_five_hundred_pages_are_written_in_good_time() -> None:
    elements = [
        element(f"Line {page} {n} of text.", element_id=f"p{page}-{n}", page=page)
        for page in range(1, 501)
        for n in range(30)
    ]
    result = result_of(*elements, pages=500)
    began = time.monotonic()
    to_html(result, page_breaks=True)
    assert time.monotonic() - began < 20
