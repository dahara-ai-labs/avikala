"""The filters that docs/langchain.md gives, run on the loader's own pieces, the
piece of a document that was not read among them: in the vector stores that need
no server, and in LangChain's store in memory.

Those stores are in an environment of their own, ``clients/langchain/stores/``,
which ``just test-langchain-stores`` installs; without it their tests are
skipped, and fail where that recipe runs them."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.vectorstores import InMemoryVectorStore

from langchain_avikala import AvikalaLoader, _details
from langchain_avikala._pieces import pieces
from langchain_support import element, result_of

ROOT = Path(__file__).resolve().parents[3]
STORES = ROOT / "clients" / "langchain" / "stores"
PYTHON = STORES / ".venv" / ("Scripts" if sys.platform == "win32" else "bin") / "python"

IN_STORES = pytest.mark.skipif(
    not (PYTHON.with_suffix(".exe").exists() or PYTHON.exists())
    and "AVIKALA_REQUIRE_STORES" not in os.environ,
    reason="the stores are not installed: run just test-langchain-stores",
)

# A page from the second on, or a document that was not read.
FROM_PAGE_2: dict[str, Any] = {
    "faiss": {"$or": [{"status": "failed"}, {"page": {"$gte": 2}}]},
    "chroma": {"$or": [{"status": "failed"}, {"page": {"$gte": 2}}]},
    "milvus": 'status == "failed" or page >= 2',
    "qdrant": {
        "should": [
            {"key": "metadata.status", "match": {"value": "failed"}},
            {"key": "metadata.page", "range": {"gte": 2}},
        ]
    },
}


def _found(store: str, given: list[Document], *wanted: object) -> list[set[str]]:
    """The IDs that each filter of ``wanted`` finds in ``store``."""
    request = {
        "pieces": [
            {"id": p.id, "text": p.page_content, "metadata": p.metadata} for p in given
        ],
        "filters": wanted,
    }
    ran = subprocess.run(  # noqa: S603 - our own driver, in its environment
        [PYTHON, STORES / "driver.py", store],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert ran.returncode == 0, ran.stderr[-2000:]
    return [set(found) for found in json.loads(ran.stdout)]


@pytest.fixture(scope="module")
def given() -> list[Document]:
    """Ten documents of four pages, and one that was not read, in the middle: so
    that a store that looks at the first piece alone, or at the last, is seen."""
    of_all: list[Document] = []
    for number in range(10):
        read = result_of(
            [
                element(page, 1, "paragraph", f"Document {number}, page {page}.")
                for page in range(1, 5)
            ]
            # Its piece has remarks, which those before it do not have.
            + [element(4, 2, "figure", failed="processing_failed")],
            pages=4,
        )
        of_all += pieces(read, source=f"{number}.pdf", sha=f"{number:064}", mode="page")
    unread = AvikalaLoader("unread.pdf", on_error="mark").load()
    return [*of_all[:20], *unread, *of_all[20:]]


@IN_STORES
@pytest.mark.parametrize("store", FROM_PAGE_2)
def test_the_documented_filter_finds_every_piece_it_should(
    store: str, given: list[Document]
) -> None:
    wanted = {
        p.id
        for p in given
        if p.metadata["status"] == "failed" or p.metadata["page"] >= 2
    }
    assert len(wanted) == 31

    assert _found(store, given, FROM_PAGE_2[store]) == [wanted]


@pytest.mark.parametrize("store", ["faiss", "milvus"])
def test_the_page_gives_the_filter_that_is_tested(store: str) -> None:
    page = (ROOT / "docs" / "langchain.md").read_text(encoding="utf-8")
    wanted = FROM_PAGE_2[store]
    written = f"expr='{wanted}'" if isinstance(wanted, str) else json.dumps(wanted)

    assert f"`{written}`" in page


# The filters by date, taken from the page itself, so that what is run is what a
# reader copies. For March 2026.


def _on_the_page() -> dict[str, Any]:
    page = (ROOT / "docs" / "langchain.md").read_text(encoding="utf-8")
    blocks = re.findall(r"^```python\n(.*?)^```$", page, re.MULTILINE | re.DOTALL)
    [block] = [b for b in blocks if "careful_milvus" in b]
    names: dict[str, Any] = {}
    exec(block, names)  # noqa: S102 - our own page
    return names


# The names on the page of the careful and the strict filter of each store, and
# of LangChain's store in memory, whose filters are functions.
BY_DATE = {
    "faiss": ("careful", "strict_faiss"),
    "chroma": ("careful", "strict_chroma"),
    "milvus": ("careful_milvus", "strict_milvus"),
    "qdrant": ("careful_qdrant", "strict_qdrant"),
}


def _of_the_piece(wanted: object) -> object:
    """A filter on the document's dates as the same filter on the piece's own."""
    if isinstance(wanted, str):
        return wanted.replace("document_", "")
    return json.loads(json.dumps(wanted).replace("document_", ""))


def _dated(name: str, *texts: str, failed: bool = False) -> list[Document]:
    """A document called ``name`` with a page for each of ``texts``."""
    elements = [
        element(page, 1, "paragraph", f"Document {name}, page {page}. {text}")
        for page, text in enumerate(texts, 1)
    ]
    if failed:
        elements.append(element(1, 2, "paragraph", failed="processing_failed"))
    read = result_of(elements, pages=len(texts))
    return pieces(read, source=f"{name}.pdf", sha=name.ljust(64, "0"), mode="page")


@pytest.fixture(scope="module")
def dated() -> list[Document]:
    """Documents with a date in March 2026, outside it, one that reads two ways,
    one of which a part was not read, one with no date, one that was not read,
    and one whose details could not be taken out."""

    def broken(*given: object, **named: object) -> None:
        raise RuntimeError("made to fail")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_details, "find_details", broken)
        lost = _dated("lost", "Signed 2026-05-01.")
    unread = AvikalaLoader("unread.pdf", on_error="mark").load()
    return [
        # Its first page has no date, and so none of the keys of a range.
        *_dated("inside", "Payment terms.", "Signed 2026-03-12."),
        *_dated("outside", "Signed 2026-05-01."),
        *unread,
        # The third of April or the fourth of March.
        *_dated("either", "Dated 03/04/2026."),
        # May or June, either way.
        *_dated("neither", "Dated 05/06/2026."),
        *lost,
        *_dated("open", "Signed 2026-05-01.", failed=True),
        *_dated("undated", "Payment terms."),
    ]


def _expected(dated: list[Document]) -> dict[str, list[set[str]]]:
    """What the careful and the strict filter find, on the dates of the document
    and on those of the piece."""

    def named(*names: str) -> set[str]:
        return {
            str(p.id) for p in dated if Path(str(p.metadata["source"])).stem in names
        }

    (first_of_inside,) = {
        str(p.id)
        for p in dated
        if p.metadata["source"] == "inside.pdf" and p.metadata["page"] == 1
    }
    careful = named("inside", "either", "open", "undated", "unread", "lost")
    strict = named("inside", "either")
    # The paragraph on payment terms states no date itself.
    return {
        "document": [careful, strict],
        "piece": [careful, strict - {first_of_inside}],
    }


@IN_STORES
@pytest.mark.parametrize("unread_first", [False, True], ids=["as-read", "unread-first"])
@pytest.mark.parametrize("store", BY_DATE)
def test_the_documented_filters_by_date_hide_no_document_they_should_not(
    store: str, unread_first: bool, dated: list[Document]
) -> None:
    # A store may make its columns from the first piece.
    given = sorted(
        dated, key=lambda p: unread_first and p.metadata["status"] != "failed"
    )
    on_page = _on_the_page()
    of_the_document = [on_page[name] for name in BY_DATE[store]]
    of_the_piece = list(map(_of_the_piece, of_the_document))

    found = _found(store, given, *of_the_document, *of_the_piece)

    expected = _expected(dated)
    assert found == expected["document"] + expected["piece"]


def test_the_documented_filters_by_date_of_the_store_in_memory(
    dated: list[Document],
) -> None:
    on_page = _on_the_page()
    store = InMemoryVectorStore.from_documents(
        dated, DeterministicFakeEmbedding(size=64)
    )

    found = [
        {
            str(p.id)
            for p in store.similarity_search("question", k=len(dated), filter=wanted)
        }
        for wanted in (on_page["careful_in_memory"], on_page["strict_in_memory"])
    ]

    assert found == _expected(dated)["document"]
