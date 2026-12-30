"""The check of the pieces' text that the tests against servers use: it passes
every valid example and golden result, and fails a text that is not there."""

import json
import unicodedata
from pathlib import Path

import pytest
from langchain_core.documents import Document

from avikala.result import Result
from langchain_avikala._pieces import Mode, pieces
from langchain_support import MODES, element, result_of
from langchain_text_check import assert_the_text_is_the_result_s

ROOT = Path(__file__).resolve().parents[3]
RESULTS = [
    *sorted(ROOT.glob("contracts/examples/valid/*.json")),
    *sorted(ROOT.glob("core/tests/golden/*/expected.json")),
]


def read(result: Result, mode: Mode) -> list[Document]:
    return pieces(result, source="a.pdf", sha="0" * 64, mode=mode)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    "path", RESULTS, ids=lambda path: f"{path.parent.name}-{path.stem}"
)
def test_the_pieces_of_every_result_pass(path: Path, mode: Mode) -> None:
    written = path.read_bytes()

    found = read(Result.model_validate_json(written), mode)

    assert_the_text_is_the_result_s(found, json.loads(written), mode)


def two_pages() -> Result:
    return result_of(
        [element(1, 1, "paragraph", "alpha"), element(2, 1, "paragraph", "beta")],
        pages=2,
    )


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("text", ["", "[nothing]", "gamma"])
def test_a_text_that_is_not_the_result_s_fails(mode: Mode, text: str) -> None:
    result = two_pages()
    found = [
        Document(page_content=text, metadata=piece.metadata)
        for piece in read(result, mode)
    ]

    with pytest.raises(AssertionError):
        assert_the_text_is_the_result_s(found, result.model_dump(mode="json"), mode)


@pytest.mark.parametrize("mode", ["page", "element"])
def test_two_pages_exchanged_fail(mode: Mode) -> None:
    result = two_pages()
    first, second = read(result, mode)
    found = [
        Document(page_content=second.page_content, metadata=first.metadata),
        Document(page_content=first.page_content, metadata=second.metadata),
    ]

    with pytest.raises(AssertionError):
        assert_the_text_is_the_result_s(found, result.model_dump(mode="json"), mode)


@pytest.mark.parametrize("mode", MODES)
def test_a_text_that_is_there_twice_fails(mode: Mode) -> None:
    result = two_pages()
    found = [
        Document(
            page_content=f"{p.page_content}\n\n{p.page_content}", metadata=p.metadata
        )
        for p in read(result, mode)
    ]

    with pytest.raises(AssertionError, match="more than its own"):
        assert_the_text_is_the_result_s(found, result.model_dump(mode="json"), mode)


@pytest.mark.parametrize("mode", ["page", "element"])
def test_the_text_of_another_piece_beside_its_own_fails(mode: Mode) -> None:
    result = two_pages()
    first, second = read(result, mode)
    first.page_content += f"\n\n{second.page_content}"

    with pytest.raises(AssertionError, match="more than its own"):
        assert_the_text_is_the_result_s(
            [first, second], result.model_dump(mode="json"), mode
        )


@pytest.mark.parametrize("mode", MODES)
def test_hindi_without_its_vowel_signs_fails(mode: Mode) -> None:
    result = result_of([element(1, 1, "paragraph", "हिन्दी की किताब")])
    [piece] = read(result, mode)
    piece.page_content = "".join(
        c for c in piece.page_content if not unicodedata.category(c).startswith("M")
    )

    with pytest.raises(AssertionError):
        assert_the_text_is_the_result_s([piece], result.model_dump(mode="json"), mode)


@pytest.mark.parametrize("kind", ["page_header", "page_footer"])
def test_a_page_without_its_header_or_footer_fails(kind: str) -> None:
    whole = result_of(
        [element(1, 1, kind, "running"), element(1, 2, "paragraph", "alpha")]
    )
    [piece] = read(whole, "page")
    assert "running" in piece.page_content
    piece.page_content = "alpha\n"

    with pytest.raises(AssertionError, match="not where it should be"):
        assert_the_text_is_the_result_s([piece], whole.model_dump(mode="json"), "page")
