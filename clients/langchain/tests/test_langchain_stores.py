"""The filters that docs/langchain.md gives for the vector stores that need no
server, run in those stores on the loader's own pieces, the piece of a document
that was not read among them.

The stores are in an environment of their own, ``clients/langchain/stores/``,
which ``just test-langchain-stores`` installs; without it the tests are skipped,
and fail where that recipe runs them."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document

from langchain_avikala import AvikalaLoader
from langchain_avikala._pieces import pieces
from langchain_support import element, result_of

ROOT = Path(__file__).resolve().parents[3]
STORES = ROOT / "clients" / "langchain" / "stores"
PYTHON = STORES / ".venv" / ("Scripts" if sys.platform == "win32" else "bin") / "python"

pytestmark = pytest.mark.skipif(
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


def _found(store: str, given: list[Document], wanted: object) -> set[str]:
    request = {
        "pieces": [
            {"id": p.id, "text": p.page_content, "metadata": p.metadata} for p in given
        ],
        "filter": wanted,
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
    return set(json.loads(ran.stdout))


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

    assert _found(store, given, FROM_PAGE_2[store]) == wanted


@pytest.mark.parametrize("store", ["faiss", "milvus"])
def test_the_page_gives_the_filter_that_is_tested(store: str) -> None:
    page = (ROOT / "docs" / "langchain.md").read_text(encoding="utf-8")
    wanted = FROM_PAGE_2[store]
    written = f"expr='{wanted}'" if isinstance(wanted, str) else json.dumps(wanted)

    assert f"`{written}`" in page
