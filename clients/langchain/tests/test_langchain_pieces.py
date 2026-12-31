"""The pieces of a result: their text, their metadata and their IDs (C402,
C408 to C412)."""

import math
import uuid
from collections.abc import Sequence
from pathlib import Path

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.indexing import InMemoryRecordManager, index
from langchain_core.load import dumps, loads
from langchain_core.vectorstores import InMemoryVectorStore

from avikala.result import SCHEMA_VERSION, Result
from langchain_avikala._pieces import Mode, not_read, pieces
from langchain_support import MODES, element, finding, ran, result_of

ROOT = Path(__file__).resolve().parents[3]
RESULTS = [
    *sorted(ROOT.glob("contracts/examples/valid/*.json")),
    *sorted(ROOT.glob("core/tests/golden/*/expected.json")),
]
SHA = "0" * 64


def made(path: Path) -> Result:
    return Result.model_validate_json(path.read_bytes())


def of(result: Result, mode: Mode, source: str = "a.pdf") -> list[Document]:
    return pieces(result, source=source, sha=SHA, mode=mode)


def named(path: Path) -> str:
    return path.parent.name if path.name == "expected.json" else path.stem


def check(found: Sequence[Document], result: Result, mode: str) -> None:
    assert found
    for piece in found:
        assert piece.page_content.strip()
        assert all(
            isinstance(value, str)
            or (type(value) in (int, float) and math.isfinite(value))
            for value in piece.metadata.values()
        ), piece.metadata
        assert uuid.UUID(piece.id)
    ids = [piece.id for piece in found]
    assert len(set(ids)) == len(ids)
    if mode != "document":
        assert {piece.metadata["page"] for piece in found} == {
            page.number for page in result.pages
        }
    # Every failed element can be found from the metadata alone.
    told = "\n".join(str(piece.metadata.get("remarks", "")) for piece in found)
    for failed in (e for e in result.elements if e.status == "failed"):
        assert f"page {failed.page}, {failed.id}: not read" in told
    assert sum(piece.metadata["failed_elements"] for piece in found) == sum(
        e.status == "failed" for e in result.elements
    )


def test_there_are_results_to_check() -> None:
    assert len(RESULTS) >= 17
    assert any(e.status == "failed" for path in RESULTS for e in made(path).elements)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("path", RESULTS, ids=named)
def test_every_result_becomes_pieces_that_lose_nothing(path: Path, mode: Mode) -> None:
    result = made(path)

    found = of(result, mode)

    check(found, result, mode)
    # The same for the same reading: no time and no job ID.
    assert found == of(made(path), mode)


# LangChain calls its own `loads` beta.
@pytest.mark.filterwarnings(
    "ignore::langchain_core._api.beta_decorator.LangChainBetaWarning"
)
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("path", RESULTS, ids=named)
def test_the_metadata_comes_back_from_langchain_s_own_round_trips(
    path: Path, mode: Mode
) -> None:
    found = of(made(path), mode)

    back = loads(dumps(found), allowed_objects=[Document])
    assert back == found

    store = InMemoryVectorStore(DeterministicFakeEmbedding(size=8))
    store.add_documents(found)
    store.add_documents(of(made(path), mode))
    assert len(store.store) == len(found)
    for piece in store.get_by_ids([str(piece.id) for piece in found]):
        assert piece.metadata == next(p for p in found if p.id == piece.id).metadata


@pytest.mark.parametrize("mode", MODES)
def test_indexing_the_same_reading_again_adds_nothing(mode: Mode) -> None:
    every = [
        piece
        for path in RESULTS
        for piece in of(made(path), mode, source=str(path.relative_to(ROOT)))
    ]
    manager = InMemoryRecordManager(namespace="test")
    manager.create_schema()
    store = InMemoryVectorStore(DeterministicFakeEmbedding(size=8))

    def again() -> dict[str, object]:
        return dict(
            index(
                every,
                manager,
                store,
                cleanup="incremental",
                source_id_key="source",
                key_encoder="sha256",
            )
        )

    assert again()["num_added"] == len(every)
    assert again() == {
        "num_added": 0,
        "num_updated": 0,
        "num_skipped": len(every),
        "num_deleted": 0,
    }


# A document that says everything the metadata table names.

_PAGES = [
    element(1, 1, "page_header", "Bank of Examples", label="header"),
    element(1, 2, "title", "Statement", label="doc_title"),
    element(1, 3, "section_heading", "Account\n  activity", label="paragraph_title"),
    element(1, 4, "paragraph", "One."),
    element(2, 1, "paragraph", "Goes on over the page."),
    element(2, 2, "section_heading", label="paragraph_title", failed="cut off"),
    element(2, 3, "paragraph", "Under a heading nobody read."),
    element(3, 1, "paragraph", "Still under it."),
    element(3, 2, "section_heading", "x" * 250, label="paragraph_title"),
    element(3, 3, "table", "<table><tr><td>1</td></tr></table>", label="table"),
    element(3, 4, "figure", "", label="image"),
    element(3, 5, "page_number", "3", label="number"),
]


def test_an_element_names_the_heading_it_stands_under() -> None:
    result = result_of(_PAGES, pages=3)

    sections = {
        piece.metadata["element_id"]: piece.metadata.get("section")
        for piece in of(result, "element")
    }

    assert sections == {
        "p1-1": None,
        "p1-2": None,
        "p1-3": "Statement",
        "p1-4": "Account activity",
        "p2-1": "Account activity",  # Over the end of a page.
        "p2-2": "Account activity",
        "p2-3": None,  # The heading before it was not read.
        "p3-1": None,
        "p3-2": None,
        "p3-3": "x" * 200,
        "p3-4": "x" * 200,
        "p3-5": "x" * 200,
    }


def test_a_page_of_which_nothing_was_found_ends_the_section() -> None:
    result = result_of(
        [
            element(1, 1, "section_heading", "Before", label="paragraph_title"),
            element(2, 1, "other", label=None, failed="no region on this page"),
            element(3, 1, "paragraph", "After."),
        ],
        pages=3,
    )

    after = of(result, "element")[-1]

    assert "section" not in after.metadata


def test_only_an_element_piece_has_a_section() -> None:
    result = result_of(_PAGES, pages=3)

    for mode in ("document", "page"):
        assert all("section" not in piece.metadata for piece in of(result, mode))


def test_the_metadata_of_an_element_is_as_the_breakdown_says() -> None:
    result = result_of(_PAGES, pages=3)

    table = next(p for p in of(result, "element") if p.metadata["type"] == "table")

    assert list(table.metadata.items()) == [
        ("source", "a.pdf"),
        ("document_sha256", SHA),
        ("mode", "element"),
        ("schema_version", SCHEMA_VERSION),
        ("pages", 3),
        ("page", 3),
        ("page_width", 612.0),
        ("page_height", 792.123457),
        ("page_unit", "point"),
        ("element_id", "p3-3"),
        ("type", "table"),
        ("layout_label", "table"),
        ("text_format", "html"),
        ("confidence", 0.333333),
        ("reading_order", 9),
        ("section", "x" * 200),
        ("x0", 0.1),
        ("y0", 0.333333),
        ("x1", 0.9),
        ("y1", 0.666667),
        ("status", "succeeded"),
        ("failed_elements", 0),
        ("elements_without_text", 0),
        ("findings", 0),
        ("not_judged", 0),
        ("checks", "unknown"),
        ("words", 1),
        ("characters", 1),
        ("tables", 1),
        ("pictures", 0),
        ("charts", 0),
        ("headings", 0),
        ("formulas", 0),
        ("code_blocks", 0),
        ("pictures_not_read", 0),
        ("page_empty_percent", 73),
        ("page_pictures_percent", 27),
    ]
    assert table.page_content == "<table><tr><td>1</td></tr></table>\n"


def test_a_page_has_the_result_s_markdown_of_its_elements_and_counts_them() -> None:
    result = result_of(_PAGES, pages=3)

    first, second, third = of(result, "page")

    assert first.page_content == (
        "Bank of Examples\n\n# Statement\n\n## Account activity\n\nOne.\n"
    )
    assert "<!-- element p2-2 failed -->" in second.page_content
    assert second.metadata["status"] == "partial"
    assert second.metadata["failed_elements"] == 1
    assert second.metadata["remarks"] == "page 2, p2-2: not read: cut off"
    assert third.metadata["status"] == "succeeded"
    assert third.metadata["elements_without_text"] == 1
    assert third.metadata["remarks"] == (
        "page 3, p3-4: figure: no text was read from it"
    )


def test_a_whole_document_has_the_result_s_own_markdown() -> None:
    result = result_of(_PAGES, pages=3)

    (whole,) = of(result, "document")

    assert whole.page_content == result.markdown
    assert whole.metadata["failed_elements"] == 1
    assert whole.metadata["elements_without_text"] == 1
    assert whole.metadata["status"] == "partial"
    assert "page" not in whole.metadata


def test_an_element_the_markdown_leaves_out_has_its_text_as_recognised() -> None:
    result = result_of(_PAGES, pages=3)

    content = {p.metadata["element_id"]: p.page_content for p in of(result, "element")}

    assert content["p1-1"] == "Bank of Examples\n"
    assert content["p3-5"] == "3\n"
    assert content["p3-4"] == "[Figure p3-4 on page 3: content not read]\n"


@pytest.mark.parametrize(
    ("type", "label", "text", "written"),
    [
        ("page_header", "header", "<b> [x](y)", "\\<b> [x\\](y)\n"),
        ("page_footer", "footer", "```\nrun", "\\```\nrun\n"),
        ("page_number", "number", "[Seal p1-1 on page 1: content not read]", None),
    ],
    ids=["header", "footer", "a figure s line"],
)
def test_what_the_markdown_leaves_out_is_written_as_safely_as_the_rest(
    type: str,  # noqa: A002 - the result's own name for it
    label: str,
    text: str,
    written: str | None,
) -> None:
    result = result_of([element(1, 1, type, text, label=label)])

    (piece,) = of(result, "element")

    body = result_of([element(1, 1, "paragraph", text)])
    assert piece.page_content == body.markdown
    if written is not None:
        assert piece.page_content == written
    assert piece.metadata["type"] == type


@pytest.mark.parametrize(
    ("type", "label", "marker"),
    [("footnote", "footnote", "Footnote"), ("paragraph", "aside_text", "Side text")],
)
def test_a_note_has_its_marker_in_each_mode(
    type: str,  # noqa: A002 - the result's own name for it
    label: str,
    marker: str,
) -> None:
    result = result_of([element(1, 1, type, "<b> see [1](x)", label=label)])

    for mode in MODES:
        (piece,) = of(result, mode)

        assert piece.page_content == result.markdown
        assert piece.page_content.startswith(f"[{marker} p1-1 on page 1] \\<b>")
        assert "remarks" not in piece.metadata


def test_a_heading_is_given_in_section_as_recognised() -> None:
    result = result_of(
        [
            element(1, 1, "section_heading", "A <b> [1]", label="paragraph_title"),
            element(1, 2, "paragraph", "Text."),
        ]
    )

    assert of(result, "element")[1].metadata["section"] == "A <b> [1]"


def test_a_failed_element_and_one_with_no_text_say_so() -> None:
    result = result_of(
        [
            element(1, 1, "paragraph", failed="cut off"),
            element(1, 2, "paragraph", ""),
            element(1, 3, "page_footer", label="footer", failed="cut off"),
            element(1, 4, "figure", label="chart", failed="cut off"),
            element(1, 5, "page_number", " ", label="number"),
        ]
    )

    content = [piece.page_content for piece in of(result, "element")]

    assert content[0] == "[p1-1 on page 1 was not read]"
    assert content[1] == "[p1-2 on page 1 has no text: its content was not read]"
    assert content[2] == "[p1-3 on page 1 was not read]"
    assert "reading it failed" in content[3]
    assert content[4] == "[p1-5 on page 1 has no text: its content was not read]"


@pytest.mark.parametrize(
    ("elements", "types"),
    [
        ([], None),
        ([element(1, 1, "page_number", "1", label="number")], "page_number"),
        (
            [
                element(1, 1, "figure", "Stamp", label="aside_text"),
                element(1, 2, "page_number", "1", label="number"),
                element(1, 3, "page_number", "one", label="number"),
            ],
            "side text, page_number",
        ),
    ],
    ids=["blank", "number", "several"],
)
def test_no_piece_is_empty_and_what_is_left_out_is_named(
    elements: list[dict[str, object]], types: str | None
) -> None:
    result = result_of(elements)

    (page,) = of(result, "page")
    (whole,) = of(result, "document")

    assert page.page_content == "[Page 1 has nothing in its Markdown]"
    assert whole.page_content == "[This document has nothing in its Markdown]"
    if types is None:
        assert "remarks" not in page.metadata | whole.metadata
        return
    left_out = f"read, but left out of the Markdown: {types}; element mode has it"
    assert page.metadata["remarks"] == f"page 1: {left_out}"
    assert whole.metadata["remarks"] == left_out
    assert page.metadata["status"] == "succeeded"


def test_a_repeated_header_is_once_in_a_document_and_on_each_of_its_pages() -> None:
    result = result_of(
        [
            element(1, 1, "page_header", "Head", label="header"),
            element(1, 2, "page_footer", "Foot", label="footer"),
            element(2, 1, "page_header", "Head", label="header"),
            element(2, 2, "page_footer", "Foot", label="footer"),
        ],
        pages=2,
    )

    (whole,) = of(result, "document")
    pages = of(result, "page")

    assert whole.page_content == "Head\n\nFoot\n"
    assert [page.page_content for page in pages] == ["Head\n\nFoot\n"] * 2
    assert not any("remarks" in piece.metadata for piece in (whole, *pages))


@pytest.mark.parametrize("beside", [[], [element(1, 2, "paragraph", "Body.")]])
def test_a_failed_page_header_is_marked_in_the_text_and_said(
    beside: list[dict[str, object]],
) -> None:
    header = element(1, 1, "page_header", label="header", failed="cut off")
    result = result_of([header, *beside])

    for mode in ("document", "page"):
        (piece,) = of(result, mode)

        assert piece.metadata["status"] == "partial"
        assert piece.metadata["failed_elements"] == 1
        assert piece.metadata["remarks"] == "page 1, p1-1: not read: cut off"
        assert (
            piece.page_content
            == "\n\n".join(
                ["<!-- element p1-1 failed -->", *(["Body."] if beside else [])]
            )
            + "\n"
        )


def test_a_page_with_no_element_has_a_piece_in_element_mode() -> None:
    result = result_of([element(2, 1, "paragraph", "Two.")], pages=2)

    blank, two = of(result, "element")

    assert blank.metadata["type"] == "page"
    assert blank.metadata["page"] == 1
    assert "element_id" not in blank.metadata
    assert "x0" not in blank.metadata
    assert blank.page_content == "[Page 1 has nothing in its Markdown]"
    assert two.metadata["element_id"] == "p2-1"
    assert blank.id != two.id


def test_an_id_is_of_the_source_the_bytes_the_mode_and_the_place() -> None:
    result = result_of(_PAGES, pages=3)

    def ids(source: str, sha: str, mode: Mode) -> list[str | None]:
        return [p.id for p in pieces(result, source=source, sha=sha, mode=mode)]

    pages = ids("a.pdf", SHA, "page")
    assert pages == ids("a.pdf", SHA, "page")
    for other in (
        ids("b.pdf", SHA, "page"),
        ids("a.pdf", "1" * 64, "page"),
        ids("a.pdf", SHA, "element"),
    ):
        assert not set(pages) & set(other)


def test_remarks_have_at_most_twenty_lines_and_say_how_many_more() -> None:
    result = result_of(
        [
            *(element(1, n, "paragraph", failed="cut\noff") for n in range(1, 31)),
            element(1, 31, "figure", label="image"),
        ]
    )

    (whole,) = of(result, "document")

    lines = str(whole.metadata["remarks"]).split("\n")
    assert len(lines) == 20
    assert lines[0] == "page 1, p1-1: not read: cut off"
    assert lines[18] == "page 1, p1-19: not read: cut off"
    assert lines[19] == (
        "more not shown: 11 failed elements, 1 element without text; element mode "
        "has a piece for each"
    )
    assert whole.metadata["failed_elements"] == 30


def test_twenty_remarks_are_all_given() -> None:
    result = result_of(
        [element(1, n, "paragraph", failed="cut off") for n in range(1, 21)]
    )

    (whole,) = of(result, "document")

    lines = str(whole.metadata["remarks"]).split("\n")
    assert len(lines) == 20
    assert lines[19] == "page 1, p1-20: not read: cut off"


# Findings and checks, of result.v1 1.1.0.

COLUMN_LINE = "[Table p1-1 on page 1: may have lost a column]"
LATIN_LINE = "[Text of the whole document: in Latin letters, may be misread]"
TABLE = "<table><tr><td>1</td></tr></table>"


def lost_column(page: int, position: int) -> dict[str, object]:
    return finding(
        page,
        position,
        check="lost_column",
        rule="one_column_more",
        reason="This table may have lost a column in reading.",
    )


def latin_only() -> dict[str, object]:
    """The one finding of the whole document, which names no page."""
    return finding(
        None,
        check="language_script",
        rule="latin_only",
        reason="Nearly all of this document is in Latin letters.",
    )


@pytest.mark.parametrize("version", ["1.0.0", "1.1.0"])
def test_without_a_check_nobody_is_known_to_have_looked(version: str) -> None:
    result = result_of([element(1, 1, "paragraph", "One.")], version=version)

    for mode in MODES:
        (piece,) = of(result, mode)

        assert piece.metadata["schema_version"] == version
        assert piece.metadata["checks"] == "unknown"
        assert "checks_named" not in piece.metadata
        assert "remarks" not in piece.metadata


@pytest.mark.parametrize(
    ("checks", "says"),
    [
        ([ran("a"), ran("b")], "done"),
        ([ran("a"), ran("b", "incomplete", "Part of it.")], "incomplete"),
        (
            [
                ran("a", "incomplete", "Part of it."),
                ran("b", "could_not_run", "Not at all."),
                ran("c"),
            ],
            "could_not_run",
        ),
    ],
    ids=["done", "incomplete", "could not run"],
)
def test_checks_is_the_least_that_can_be_said_of_all(
    checks: list[dict[str, object]], says: str
) -> None:
    result = result_of(
        [element(1, 1, "paragraph", "One."), element(2, 1, "paragraph", "Two.")],
        pages=2,
        checks=checks,
    )
    unfinished = [c for c in result.checks if c.state != "done"]

    for mode in MODES:
        for piece in of(result, mode):
            assert piece.metadata["checks"] == says
            assert piece.metadata["checks_named"] == ", ".join(
                c.id for c in result.checks
            )
            remarks = str(piece.metadata.get("remarks", "")).split("\n")
            for check, line in zip(unfinished, remarks, strict=False):
                assert line.startswith(f"check {check.id}, of the whole document, ")
                assert line.endswith(f": {check.why}")
            assert bool(unfinished) == ("remarks" in piece.metadata)


def test_a_finding_of_an_unknown_kind_counts_as_a_doubt() -> None:
    result = result_of(
        [element(1, 1, "paragraph", "One.")],
        findings=[
            finding(1, 1, kind="of_a_later_version"),
            finding(1, 1, kind="does_not_add_up"),
            finding(1, 1, kind="could_not_be_judged", reason="Not seen."),
        ],
    )

    for mode in MODES:
        (piece,) = of(result, mode)

        assert piece.metadata["findings"] == 2
        assert piece.metadata["not_judged"] == 1
        assert str(piece.metadata["remarks"]).split("\n")[-1] == (
            "page 1, p1-1: Not seen."
        )


def test_a_finding_about_a_page_is_found_in_each_mode() -> None:
    result = result_of(
        [element(1, 1, "paragraph", "One."), element(2, 1, "paragraph", "Two.")],
        pages=2,
        findings=[finding(2, reason="About page two.")],
    )

    (whole,) = of(result, "document")
    first, second = of(result, "page")
    elements = of(result, "element")

    assert whole.metadata["findings"] == second.metadata["findings"] == 1
    assert first.metadata["findings"] == 0
    assert "remarks" not in first.metadata
    assert second.metadata["remarks"] == "page 2: About page two."
    assert [p.metadata["type"] for p in elements] == ["paragraph", "paragraph", "page"]
    assert elements[-1].metadata["findings"] == 1
    assert elements[-1].metadata["remarks"] == "page 2: About page two."
    assert elements[-1].page_content == (
        "[Page 2: see the remarks on the page as a whole]"
    )
    # Each part of the page carries it, so that none passes for undoubted.
    assert elements[0].metadata["findings"] == 0
    assert elements[1].metadata["findings"] == 1
    assert elements[1].metadata["remarks"] == "page 2: About page two."
    assert elements[1].page_content == "Two.\n"


@pytest.mark.parametrize(
    ("kind", "key"),
    [("doubtful", "findings"), ("could_not_be_judged", "not_judged")],
)
def test_a_part_of_a_doubted_page_counts_the_page_s_finding_beside_its_own(
    kind: str, key: str
) -> None:
    result = result_of(
        [element(1, 1, "paragraph", "One."), element(1, 2, "paragraph", "Two.")],
        findings=[
            finding(1, 1, kind=kind, reason="About the part."),
            finding(1, kind=kind, reason="About the page."),
        ],
    )

    first, second, page = of(result, "element")

    assert [p.metadata[key] for p in (first, second, page)] == [2, 1, 1]
    assert first.metadata["remarks"] == (
        "page 1: About the page.\npage 1, p1-1: About the part."
    )
    assert second.metadata["remarks"] == "page 1: About the page."
    (by_page,) = of(result, "page")
    (whole,) = of(result, "document")
    assert by_page.metadata[key] == whole.metadata[key] == 2


def lines_about_doubts(text: str) -> list[str]:
    return [
        line
        for line in text.split("\n")
        if line.endswith(("may have lost a column]", "may be misread]"))
    ]


def doubted() -> Result:
    return result_of(
        [
            element(1, 1, "table", TABLE, label="table"),
            element(1, 2, "paragraph", "Body one."),
            element(1, 3, "footnote", "A note.", label="footnote"),
            element(2, 1, "paragraph", "Another script, it is said."),
            element(2, 2, "table", TABLE, label="table"),
        ],
        pages=2,
        findings=[
            latin_only(),
            lost_column(1, 1),
            finding(1, 3, check="language_script", rule="other_script"),
            finding(2, 1, check="language_script", rule="other_script"),
            lost_column(2, 2),
        ],
        checks=[ran("lost_column"), ran("language_script")],
    )


def test_the_texts_of_pages_and_elements_have_the_document_s_lines() -> None:
    result = doubted()
    expected = lines_about_doubts(result.markdown)
    assert len(expected) == 4
    assert COLUMN_LINE in expected
    assert LATIN_LINE in expected

    for mode in ("page", "element"):
        found = [
            line
            for p in of(result, mode)
            for line in lines_about_doubts(p.page_content)
        ]
        assert sorted(found) == sorted(expected)
    # And the note's marker says what the document's says.
    marker = next(x for x in result.markdown.split("\n") if x.startswith("[Footnote"))
    for mode in ("page", "element"):
        assert any(marker in p.page_content for p in of(result, mode))


WHOLE = "whole document: Nearly all of this document is in Latin letters."


def test_what_is_of_the_whole_document_is_said_in_every_piece() -> None:
    result = doubted()

    (whole,) = of(result, "document")
    first, second = of(result, "page")
    elements = of(result, "element")

    # The text has its line where the Markdown has it: once.
    assert first.page_content.startswith(LATIN_LINE)
    assert LATIN_LINE not in second.page_content
    for piece in (whole, first, second, *elements):
        lines = str(piece.metadata["remarks"]).split("\n")
        assert lines.count(WHOLE) == 1, piece.metadata
    # In element mode it has the piece of the first page.
    (page_piece,) = [p for p in elements if p.metadata["type"] == "page"]
    assert page_piece.metadata["page"] == 1
    assert page_piece.page_content == f"{LATIN_LINE}\n"
    assert page_piece.metadata["remarks"] == WHOLE
    # It says something of each piece, and is counted in each.
    assert whole.metadata["findings"] == 5
    assert (first.metadata["findings"], second.metadata["findings"]) == (3, 3)
    assert page_piece.metadata["findings"] == 1
    assert [p.metadata["findings"] for p in elements] == [2, 1, 2, 1, 2, 2]


def test_what_is_of_the_whole_document_is_never_cut_nor_among_the_twenty() -> None:
    result = result_of(
        [element(1, 1, "paragraph", "One."), element(2, 1, "paragraph", "Two.")],
        pages=2,
        findings=[
            latin_only(),
            *(finding(2, 1, reason=f"Doubt {n}.") for n in range(30)),
        ],
        checks=[ran("made_up"), ran("language_script", "incomplete", "Part of it.")],
    )

    (whole,) = of(result, "document")
    second = of(result, "page")[1]

    for piece in (whole, second):
        lines = str(piece.metadata["remarks"]).split("\n")
        assert lines[:2] == [
            "check language_script, of the whole document, did not look at "
            "everything: Part of it.",
            WHOLE,
        ]
        assert len(lines) == 2 + 20
        assert lines[-1].startswith("more not shown: 11 findings")


def of_the_document(kind: str) -> dict[str, object]:
    """A finding of the whole document, whose rule's name tells nothing: the
    absent page alone does."""
    return finding(None, rule="a_later_rule", kind=kind, reason="Latin letters.")


@pytest.mark.parametrize(
    ("kind", "key"),
    [("doubtful", "findings"), ("could_not_be_judged", "not_judged")],
)
def test_a_finding_of_the_whole_document_is_in_every_piece(kind: str, key: str) -> None:
    result = result_of(
        [
            # More than the twenty lines hold.
            *(element(1, n, "paragraph", failed="cut off") for n in range(1, 26)),
            element(3, 1, "paragraph", "Three."),
        ],
        pages=3,
        findings=[of_the_document(kind)],
    )

    for mode in MODES:
        found = of(result, mode)
        for piece in found:
            assert piece.metadata[key] == 1, (mode, piece.metadata)
            lines = str(piece.metadata["remarks"]).split("\n")
            assert lines.count("whole document: Latin letters.") == 1
        if mode != "document":
            assert {piece.metadata["page"] for piece in found} == {1, 2, 3}
    (whole,) = of(result, "document")
    assert len(str(whole.metadata["remarks"]).split("\n")) == 1 + 20


def test_a_finding_of_the_whole_document_that_has_no_line_adds_no_piece() -> None:
    result = result_of(
        [element(1, 1, "paragraph", "One.")],
        findings=[of_the_document("doubtful")],
    )

    (only,) = of(result, "element")

    assert only.metadata["type"] == "paragraph"
    assert only.metadata["findings"] == 1


def test_a_page_with_nothing_keeps_the_line_of_the_whole_document() -> None:
    result = result_of(
        [element(2, 1, "paragraph", "Two.")],
        pages=2,
        findings=[latin_only()],
        checks=[ran("language_script")],
    )

    page = of(result, "page")[0]
    blank = next(p for p in of(result, "element") if p.metadata["page"] == 1)

    for piece in (page, blank):
        assert piece.page_content == (
            f"{LATIN_LINE}\n\n[Page 1 has nothing in its Markdown]"
        )
        assert piece.metadata["findings"] == 1


def test_an_element_with_no_text_keeps_the_line_of_its_doubt() -> None:
    result = result_of(
        [element(1, 1, "table", "", label="table")],
        findings=[lost_column(1, 1)],
        checks=[ran("lost_column")],
    )

    (piece,) = of(result, "element")

    assert piece.page_content == (
        f"[p1-1 on page 1 has no text: its content was not read]\n\n{COLUMN_LINE}\n"
    )


@pytest.mark.parametrize(
    ("type", "label", "found", "line"),
    [
        ("table", "table", lost_column(1, 1), COLUMN_LINE),
        (
            "paragraph",
            "text",
            finding(1, 1, check="language_script", rule="other_script"),
            "[Print p1-1 on page 1: in another script, may be misread]",
        ),
    ],
    ids=["a column", "a script"],
)
def test_a_failed_element_with_a_doubt_says_that_it_was_not_read(
    type: str,  # noqa: A002 - the result's own name for it
    label: str,
    found: dict[str, object],
    line: str,
) -> None:
    result = result_of(
        [element(1, 1, type, label=label, failed="cut off")],
        findings=[found],
        checks=[ran(str(found["check"]))],
    )

    (piece,) = of(result, "element")

    assert piece.page_content == f"[p1-1 on page 1 was not read]\n\n{line}\n"


@pytest.mark.parametrize(
    ("type", "label"),
    [
        ("paragraph", "text"),
        ("page_header", "header"),
        ("page_header", "header_image"),
        ("footnote", "footnote"),
    ],
)
@pytest.mark.parametrize("mode", ["page", "element"])
def test_the_writer_knows_the_checks_that_ran(
    type: str,  # noqa: A002 - the result's own name for it
    label: str,
    mode: Mode,
) -> None:
    """Where a language was named, recognised text must not pass for the line
    about the whole document: the writer only knows that from the checks."""
    result = result_of(
        [element(1, 1, type, LATIN_LINE, label=label)],
        checks=[ran("language_script")],
    )

    (piece,) = of(result, mode)

    assert LATIN_LINE not in piece.page_content
    if mode == "element" or label == "text" or label == "footnote":
        assert f"[ {LATIN_LINE[1:-1]}" in piece.page_content


def test_five_thousand_findings_give_twenty_lines_and_the_right_count() -> None:
    # A check that could not run has no finding, so it is another one.
    result = result_of(
        [element(1, 1, "paragraph", "One.")],
        findings=[finding(1, 1, reason=f"Doubt {n}.") for n in range(5000)],
        checks=[
            ran("made_up"),
            ran("other", "could_not_run", "It did not start."),
        ],
    )

    (whole,) = of(result, "document")

    lines = str(whole.metadata["remarks"]).split("\n")
    assert lines[0] == (
        "check other, of the whole document, could not run: It did not start."
    )
    assert len(lines) == 1 + 20
    assert lines[-1] == (
        "more not shown: 4981 findings; element mode has a piece for each"
    )
    assert whole.metadata["findings"] == 5000


def test_checks_that_were_not_finished_are_never_cut() -> None:
    unfinished = [ran(f"c{n}", "could_not_run", "No.") for n in range(25)]
    result = result_of(
        [
            element(1, 1, "paragraph", "One."),
            element(1, 2, "paragraph", failed="cut off"),
        ],
        findings=[
            finding(
                1,
                1,
                kind="doubtful" if n % 2 == 0 else "could_not_be_judged",
                reason=f"Doubt {n}.",
            )
            for n in range(30)
        ],
        checks=unfinished,
    )

    (whole,) = of(result, "document")

    lines = str(whole.metadata["remarks"]).split("\n")
    assert [line.split(",")[0] for line in lines[:25]] == [
        f"check c{n}" for n in range(25)
    ]
    assert len(lines) == 25 + 20
    # Failures before doubts, and what was judged before what could not be.
    assert lines[25] == "page 1, p1-2: not read: cut off"
    assert lines[26] == "page 1, p1-1: Doubt 0."
    assert lines[-1] == (
        "more not shown: 12 places not judged; element mode has a piece for each"
    )
    assert whole.metadata["findings"] == 15
    second = of(result, "element")[0]
    assert str(second.metadata["remarks"]).endswith("11 places not judged")


@pytest.mark.parametrize("mode", MODES)
def test_the_piece_of_a_document_that_was_not_read_replaces_no_other(
    mode: Mode,
) -> None:
    good = of(result_of([element(1, 1, "paragraph", "One.")]), mode)

    bad = not_read(source="a.pdf", sha=SHA, mode=mode, code="timed_out", reason="late")

    assert bad.id not in {piece.id for piece in good}
    store = InMemoryVectorStore(DeterministicFakeEmbedding(size=8))
    store.add_documents(good)
    store.add_documents([bad])
    assert len(store.store) == len(good) + 1


def test_the_lettering_of_a_header_picture_is_in_element_mode_and_said_elsewhere() -> (
    None
):
    result = result_of(
        [
            element(1, 1, "paragraph", "Body."),
            element(1, 2, "page_header", "SEAL <b> [x](y)", label="header_image"),
            element(1, 3, "page_footer", " ", label="footer_image"),
        ]
    )

    elements = of(result, "element")

    # As the Markdown writes a figure of the body that has lettering.
    assert elements[1].page_content == (
        "[Figure p1-2 on page 1: content not read, the text that follows is its "
        "lettering]\n\n"
        "SEAL \\<b> [x\\](y)\n\n"
        "[Figure p1-2 on page 1: end of its lettering]\n"
    )
    # A picture with no lettering has its line alone.
    assert elements[2].page_content.count("\n") == 1
    said = (
        "read, but left out of the Markdown: lettering of a picture in the header "
        "or footer; element mode has it"
    )
    (page,) = of(result, "page")
    (whole,) = of(result, "document")
    assert "SEAL" not in page.page_content + whole.page_content
    assert page.metadata["remarks"].split("\n")[0] == f"page 1: {said}"
    assert whole.metadata["remarks"].split("\n")[0] == said


@pytest.mark.parametrize("note", [False, True], ids=["alone", "with what is left out"])
@pytest.mark.parametrize("lines", [20, 21])
def test_twenty_lines_are_given_and_one_more_is_not(note: bool, lines: int) -> None:
    failed = lines - note
    header = [element(1, 99, "page_header", "SEAL", label="header_image")]
    result = result_of(
        [
            *(
                element(1, n, "paragraph", failed="cut off")
                for n in range(1, failed + 1)
            ),
            *(header if note else []),
        ]
    )

    (whole,) = of(result, "document")

    remarks = str(whole.metadata["remarks"]).split("\n")
    assert len(remarks) == 20
    if lines == 20:
        assert remarks[-1] == f"page 1, p1-{failed}: not read: cut off"
    else:
        assert remarks[-1] == (
            "more not shown: 2 failed elements; element mode has a piece for each"
        )


@pytest.mark.parametrize("beside", ["before", "after"])
def test_print_that_was_not_read_and_has_no_label_ends_the_section(
    beside: str,
) -> None:
    lost = "print here is in no region that layout detection found: not read"
    result = result_of(
        [
            element(1, 1, "section_heading", "First", label="paragraph_title"),
            element(1, 2, "paragraph", "On the first page."),
            element(2, 1, "paragraph", "Above the print, or beside it."),
            element(2, 2, "other", label=None, failed=lost),
            element(3, 1, "paragraph", "After."),
            element(3, 2, "section_heading", "Second", label="paragraph_title"),
            element(3, 3, "paragraph", "Under the second."),
        ]
        if beside == "before"
        else [
            element(1, 1, "section_heading", "First", label="paragraph_title"),
            element(1, 2, "paragraph", "On the first page."),
            element(2, 1, "section_heading", "Read on page 2", label="paragraph_title"),
            element(2, 2, "paragraph", "Under it."),
            element(2, 3, "other", label=None, failed=lost),
            element(3, 1, "paragraph", "After."),
        ],
        pages=3,
    )

    sections = {
        p.metadata["element_id"]: p.metadata.get("section")
        for p in of(result, "element")
    }

    assert sections["p1-2"] == "First"
    # The print is listed after its page's regions, and may lie above any.
    assert sections["p2-1"] is None
    assert sections["p3-1"] is None
    if beside == "before":
        assert sections["p3-3"] == "Second"
    else:
        # Under a heading that was read on the page itself.
        assert sections["p2-2"] == "Read on page 2"


def test_a_failed_part_of_a_known_kind_ends_no_section() -> None:
    result = result_of(
        [
            element(1, 1, "section_heading", "Results", label="paragraph_title"),
            element(1, 2, "paragraph", label=None, failed="cut off"),
            element(1, 3, "table", label=None, failed="cut off"),
            element(2, 1, "paragraph", "Goes on."),
        ],
        pages=2,
    )

    assert of(result, "element")[-1].metadata["section"] == "Results"
