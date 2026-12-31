"""A document as a Word file (#386)."""

import re
import time
from xml.etree import ElementTree

import pytest

from avikala.pipeline.export import ExportError
from avikala.pipeline.export_docx import refusal, to_docx
from document_export_support import (
    W,
    body,
    element,
    paragraphs,
    parts,
    png,
    result_of,
)
from export_support import html as table_html


def made(*elements: dict[str, object], **options: object) -> bytes:
    options.setdefault("page_labels", False)
    return to_docx(result_of(*elements), **options)  # pyright: ignore[reportArgumentType]


def document_xml(document: bytes) -> str:
    return parts(document)["word/document.xml"].decode()


def checked(document: bytes) -> dict[str, bytes]:
    """The parts, each XML one read, with every relation inside the file and to
    a part that is there, and every part's type and style declared."""
    held = parts(document)
    assert {
        "[Content_Types].xml",
        "_rels/.rels",
        "docProps/core.xml",
        "word/document.xml",
        "word/styles.xml",
        "word/numbering.xml",
        "word/_rels/document.xml.rels",
    } <= set(held)
    types = held["[Content_Types].xml"].decode()
    for name, content in held.items():
        if name.endswith((".xml", ".rels")):
            ElementTree.fromstring(content)  # noqa: S314 - ours
        if name.endswith(".rels"):
            base = name.split("_rels/")[0]
            for relation in ElementTree.fromstring(content):  # noqa: S314 - ours
                assert relation.get("TargetMode") is None
                target = relation.attrib["Target"]
                assert (base + target) in held or target in held
        elif name.startswith("word/media/"):
            assert f'Extension="{name.rpartition(".")[2]}"' in types
        elif name != "[Content_Types].xml":
            assert f'PartName="/{name}"' in types
    declared = set(re.findall(r'w:styleId="([^"]+)"', held["word/styles.xml"].decode()))
    used = set(
        re.findall(
            r'<w:(?:p|tbl)Style w:val="([^"]+)"', held["word/document.xml"].decode()
        )
    )
    assert used <= declared
    return held


def test_headings_text_and_lists_are_words_own() -> None:
    document = made(
        element("Annual report", "title", element_id="p1-1"),
        element("Sales", "section_heading", element_id="p1-2"),
        element("Body", element_id="p1-3"),
        element("apples", "list_item", element_id="p1-4"),
        element("x = 1\n\ty", "code", element_id="p1-5"),
        element("E = mc^2", "formula", element_id="p1-6"),
    )
    checked(document)
    assert paragraphs(document) == [
        ("Heading1", "Annual report"),
        ("Heading2", "Sales"),
        ("", "Body"),
        ("ListParagraph", "apples"),
        ("Code", "x = 1  y"),
        ("", "E = mc2"),
    ]
    assert "<w:numPr>" in document_xml(document)
    assert '<w:vertAlign w:val="superscript"/>' in document_xml(document)


def test_numbered_items_of_a_whole_page_keep_their_numbers() -> None:
    document = made(
        element("3. c\n4. d\n\ntext\n\n7. g", "other", text_format="markdown")
    )
    numbering = checked(document)["word/numbering.xml"].decode()
    assert re.findall(r'w:startOverride w:val="(\d+)"', numbering) == ["3", "7"]


def test_a_table_has_merged_cells_and_repeated_heading_rows() -> None:
    text = table_html(
        ["[2x1]Region", "[1x2]Sales"],
        ["2025", "2026"],
        ["North", "1", "2"],
        head=2,
        caption="By region",
    ).replace(">2</td>", ">2<sup>a</sup><s>3</s></td>")
    document = made(element(text, "table"))
    checked(document)
    table = body(document).find(f"{W}tbl")
    assert table is not None
    rows = table.findall(f"{W}tr")
    repeated = [row.find(f"{W}trPr/{W}tblHeader") is not None for row in rows]
    assert repeated == [True, True, False]
    assert len(table.findall(f"{W}tblGrid/{W}gridCol")) == 3
    cells = [row.findall(f"{W}tc") for row in rows]
    assert [len(row) for row in cells] == [2, 3, 3]
    merge = cells[0][0].find(f"{W}tcPr/{W}vMerge")
    assert merge is not None
    assert merge.get(f"{W}val") == "restart"
    under = cells[1][0].find(f"{W}tcPr/{W}vMerge")
    assert under is not None
    assert under.get(f"{W}val") is None
    span = cells[0][1].find(f"{W}tcPr/{W}gridSpan")
    assert span is not None
    assert span.get(f"{W}val") == "2"
    assert all(cell.find(f"{W}p") is not None for row in cells for cell in row)
    assert '<w:vertAlign w:val="superscript"/>' in document_xml(document)
    assert "<w:strike/>" in document_xml(document)
    assert paragraphs(document)[0] == ("Caption", "By region")


def test_a_table_wider_than_word_takes_is_written_as_its_lines() -> None:
    document = made(element(table_html([f"c{n}" for n in range(64)]), "table"))
    checked(document)
    assert body(document).find(f"{W}tbl") is None
    text = " ".join(text for _, text in paragraphs(document))
    assert "c63" in text
    assert "columns" in text


def test_two_tables_one_after_another_do_not_run_into_one() -> None:
    one = table_html(["a"])
    document = made(element(one, "table"), element(one, "table", element_id="p1-2"))
    tags = [child.tag.removeprefix(W) for child in body(document)]
    assert tags == ["tbl", "p", "tbl", "p", "sectPr"]


def test_text_of_a_document_stays_text() -> None:
    hostile = '</w:t></w:r><w:fldSimple w:instr="x"/>&<a href="file:///x">"\'\x00\ufffe'
    document = made(
        element(hostile),
        element(table_html([hostile]), "table", element_id="p1-2"),
        title=hostile,
    )
    checked(document)
    assert "<w:fldSimple" not in document_xml(document)
    assert "hyperlink" not in document_xml(document)
    assert "instrText" not in document_xml(document)
    assert paragraphs(document)[0][1].startswith("</w:t>")
    assert "⟨U+0000⟩" in paragraphs(document)[0][1]


def test_pictures_have_their_descriptions_and_ids_of_their_own() -> None:
    document = made(
        element("", "figure", element_id="p1-1"),
        element("Growth & <more>", "caption", element_id="p1-2"),
        element("", "figure", element_id="p1-3", label="chart"),
        pictures={"p1-1": png(), "p1-3": png(3000, 6000, "blue")},
    )
    held = checked(document)
    xml = document_xml(document)
    ids = re.findall(r'<wp:docPr id="(\d+)"', xml)
    assert len(ids) == len(set(ids)) == 2
    assert 'descr="Figure on page 1: Growth &amp; &lt;more&gt;"' in xml
    sizes = [
        (int(x), int(y))
        for x, y in re.findall(r'<wp:extent cx="(\d+)" cy="(\d+)"', xml)
    ]
    assert sizes[0][0] == pytest.approx(sizes[0][1] * 2, rel=0.01)
    assert all(x <= 5_800_000 and y <= 8_300_000 for x, y in sizes)
    assert sorted(n for n in held if n.startswith("word/media/")) == [
        "word/media/image1.png",
        "word/media/image2.png",
    ]


def test_a_file_past_the_bytes_asked_for_is_not_made() -> None:
    elements = [element("", "figure", element_id=f"p1-{n}") for n in range(20)]
    pictures = {f"p1-{n}": png(400, 400) for n in range(20)}
    with pytest.raises(ExportError, match="bytes"):
        made(*elements, pictures=pictures, max_bytes=5_000)
    whole = made(element("a"))
    assert made(element("a"), max_bytes=len(whole)) == whole
    with pytest.raises(ExportError, match="bytes"):
        made(element("a"), max_bytes=len(whole) - 1)


@pytest.mark.parametrize(
    ("text", "complex_script", "right_to_left", "tag"),
    [
        ("नमस्ते दुनिया", True, False, "hi-IN"),
        ("আমার বাংলা", True, False, "bn-IN"),
        ("مرحبا بالعالم", True, True, "ar-SA"),
        ("שלום", True, True, "he-IL"),
        ("hello", False, False, None),
    ],
)
def test_each_script_is_marked_for_the_font_and_direction_it_needs(
    text: str, complex_script: bool, right_to_left: bool, tag: str | None
) -> None:
    xml = document_xml(made(element(text)))
    assert ("<w:cs/>" in xml) is complex_script
    assert ("<w:rtl/>" in xml) is right_to_left
    assert ("<w:bidi/>" in xml) is right_to_left
    assert (tag is None) or (f'w:bidi="{tag}"' in xml)


def test_digits_and_latin_words_in_right_to_left_text_are_runs_of_their_own() -> None:
    xml = document_xml(made(element("مرحبا Avikala 2026")))
    runs = re.findall(r"<w:r>(.*?)</w:r>", xml)
    assert ["<w:rtl/>" in run for run in runs] == [True, False]


def test_page_breaks_are_off_unless_asked_for_and_pages_are_named() -> None:
    result = result_of(
        element("one", element_id="p1-1"),
        element("two", element_id="p2-1", page=2),
        pages=2,
    )
    assert 'w:type="page"' not in document_xml(to_docx(result))
    assert paragraphs(to_docx(result)) == [
        ("PageLabel", "Page 1"),
        ("", "one"),
        ("PageLabel", "Page 2"),
        ("", "two"),
    ]
    xml = document_xml(to_docx(result, page_breaks=True))
    assert xml.count('<w:br w:type="page"/>') == 1


def test_the_title_and_the_language_are_the_files() -> None:
    held = parts(made(element("a"), title="Report", language="bn"))
    assert b"<dc:title>Report</dc:title>" in held["docProps/core.xml"]
    assert b"<dc:language>bn</dc:language>" in held["docProps/core.xml"]


def test_the_same_gives_the_same_bytes() -> None:
    result = result_of(element("a"))
    first = to_docx(result)
    time.sleep(2.1)  # A zip's time has steps of two seconds.
    assert to_docx(result) == first


def test_a_document_of_nothing_is_still_a_document() -> None:
    checked(to_docx(result_of()))


def test_past_the_limits_a_file_is_refused_and_a_large_table_does_not_hang() -> None:
    long = result_of(element("x" * 20_000_001))
    assert "characters" in refusal(long)
    with pytest.raises(ExportError, match="characters"):
        to_docx(long)
    began = time.monotonic()
    large = table_html(*[["x"] * 100 for _ in range(1000)])
    checked(made(element(large, "table")))
    assert time.monotonic() - began < 20
