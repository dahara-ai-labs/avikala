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

from langchain_avikala import _details
from langchain_avikala._details import Stated
from langchain_avikala._pieces import Mode, not_read, pieces
from langchain_support import MODES, element, result_of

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
        # The ID in the text too: the driver tells the pieces apart by it.
        "pieces": [
            {
                "id": p.id,
                "text": f"{p.id} {p.page_content}",
                "metadata": p.metadata,
            }
            for p in given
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


def _unread(mode: Mode, *, dates: bool = False) -> Document:
    """The piece of a document that was not read, made here as the loader makes
    it, since the loader reads on a Mac alone."""
    return not_read(
        source="unread.pdf",
        sha=None,
        mode=mode,
        code="cannot_open",
        reason="the file cannot be opened",
        dates=dates,
    )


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
    unread = [_unread("page")]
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
# reader copies. For March 2026, in two groups: what fits, and what perhaps does.

START, END = 20260301, 20260331


def _on_the_page() -> dict[str, Any]:
    page = (ROOT / "docs" / "langchain.md").read_text(encoding="utf-8")
    blocks = re.findall(r"^```python\n(.*?)^```$", page, re.MULTILINE | re.DOTALL)
    names: dict[str, Any] = {}
    for one in ("\nperhaps_milvus", "has_table_milvus", "\nperhaps_invoices_milvus"):
        [block] = [b for b in blocks if one in b]
        exec(block, names)  # noqa: S102 - our own page
    assert (names["start"], names["end"]) == (START, END)
    return names


# And of the filter for the pieces with a table.
BY_COUNT = {
    "faiss": "has_table_faiss",
    "chroma": "has_table",
    "milvus": "has_table_milvus",
    "qdrant": "has_table_qdrant",
}

# And of the two for the invoices.
BY_KIND = {
    "faiss": ("invoices", "perhaps_invoices"),
    "chroma": ("invoices", "perhaps_invoices"),
    "milvus": ("invoices_milvus", "perhaps_invoices_milvus"),
    "qdrant": ("invoices_qdrant", "perhaps_invoices_qdrant"),
}

# The names on the page of the two filters of each store.
BY_DATE = {
    "faiss": ("fits", "perhaps"),
    "chroma": ("fits", "perhaps"),
    "milvus": ("fits_milvus", "perhaps_milvus"),
    "qdrant": ("fits_qdrant", "perhaps_qdrant"),
}


def _of_the_piece(wanted: object) -> object:
    """A filter on the document's dates as the same filter on the piece's own."""
    if isinstance(wanted, str):
        return wanted.replace("document_", "")
    return json.loads(json.dumps(wanted).replace("document_", ""))


def _dated(
    mode: Mode,
    name: str,
    *texts: str,
    failed: bool = False,
    table: bool = False,
    dates: bool = True,
) -> list[Document]:
    """A document called ``name`` with a page for each of ``texts``; an empty
    text is a page with nothing on it. Its pieces have the keys on dates unless
    ``dates`` is off, as by default in the loader."""
    elements = [
        element(page, 1, "paragraph", f"Document {name}, page {page}. {text}")
        for page, text in enumerate(texts, 1)
        if text
    ]
    if failed:
        elements.append(element(1, 2, "paragraph", failed="processing_failed"))
    if table:
        cells = f"<table><tr><td>{name}</td></tr></table>"
        elements.append(element(1, 3, "table", cells))
    read = result_of(elements, pages=len(texts))
    source = f"{name}.pdf"
    stated = Stated(read, source=source, dates=dates)
    sha = name.ljust(64, "0")
    return pieces(read, source=source, sha=sha, mode=mode, stated=stated)


# The documents by the group that the dates of the document put them in.
FITS = ("inside", "either", "spans", "unfinished")
PERHAPS = ("open", "undated", "century", "unread", "lost")
NEITHER = ("outside", "neither")


@pytest.fixture(scope="module", params=MODES)
def dated(request: pytest.FixtureRequest) -> list[Document]:
    """One document for each case, in one mode of the loader."""
    mode: Mode = request.param

    def broken(*given: object, **named: object) -> None:
        raise RuntimeError("made to fail")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_details, "find_details", broken)
        lost = _dated(mode, "lost", "Signed 2026-05-01.")
    unread = [_unread(mode, dates=True)]
    return [
        # Its first page has no date of its own.
        *_dated(mode, "inside", "Payment terms.", "Signed 2026-03-12."),
        *_dated(mode, "outside", "Signed 2026-05-01.", table=True),
        *unread,
        # The third of April or the fourth of March.
        *_dated(mode, "either", "Dated 03/04/2026."),
        # May or June, either way.
        *_dated(mode, "neither", "Dated 05/06/2026."),
        # From before March to after it, with no date in it.
        *_dated(mode, "spans", "From 2026-01-10.", "Ends on 2026-06-10."),
        *lost,
        # A part of each was not read: one has a date outside March, one within.
        *_dated(mode, "open", "Signed 2026-05-01.", failed=True),
        *_dated(mode, "unfinished", "Signed 2026-03-12.", failed=True),
        *_dated(mode, "undated", "Payment terms.", ""),
        # No date of it is in a range: the century of its year is open.
        *_dated(mode, "century", "Dated 12/05/20 and paid."),
    ]


def _without_keys_on_dates() -> list[Document]:
    """The pieces of two documents with no key on dates: one loaded without the
    switch, and one as version 0.8.1 stored it, with no count either."""
    released = ("source", "document_sha256", "mode", "schema_version", "pages")
    released += ("page", "page_width", "page_height", "page_unit", "status")
    released += ("failed_elements", "elements_without_text", "findings")
    released += ("not_judged", "checks", "remarks")
    return [
        *_dated("page", "counted", "Signed 2026-03-12.", table=True, dates=False),
        *(
            Document(
                id=piece.id,
                page_content=piece.page_content,
                metadata={k: v for k, v in piece.metadata.items() if k in released},
            )
            for piece in _dated("page", "earlier", "Signed 2026-03-12.", dates=False)
        ),
    ]


def _with_a_table(given: list[Document]) -> set[str]:
    return {str(p.id) for p in given if int(p.metadata.get("tables", 0)) > 0}


def _named(given: list[Document], *names: str) -> set[str]:
    return {str(p.id) for p in given if Path(str(p.metadata["source"])).stem in names}


def _check_the_groups(
    given: list[Document], prefix: str, fits: set[str], perhaps: set[str]
) -> None:
    """The three things that the page says of the two groups, by the dates of the
    document, or with no ``prefix`` by those of the piece."""
    together, neither = set[str](), set[str]()
    for piece in given:
        of = {
            key.removeprefix(prefix): value
            for key, value in piece.metadata.items()
            if key.startswith(f"{prefix}date")
        }
        meets = of["dates"] > 0 and of["date_first"] <= END and of["date_last"] >= START
        if meets or of["dates"] == 0 or of["dates_open"] == 1:
            together.add(str(piece.id))
        else:
            # A closed range that lies outside.
            assert of["date_first"] > END or of["date_last"] < START
            neither.add(str(piece.id))

    assert fits | perhaps == together
    assert not fits & perhaps
    assert {str(p.id) for p in given} - fits - perhaps == neither


def _check_the_documents(
    given: list[Document], fits: set[str], perhaps: set[str]
) -> None:
    assert fits == _named(given, *FITS)
    assert perhaps == _named(given, *PERHAPS)
    assert {str(p.id) for p in given} - fits - perhaps == _named(given, *NEITHER)


# Milvus alone makes columns from the first piece, so it is given other orders
# too: with the unread piece first, and with one with no key on dates first, as in
# a collection made without the switch or by an earlier version.
ORDERS = [
    *((store, "as-read") for store in BY_DATE),
    ("milvus", "unread-first"),
    ("milvus", "without-first"),
]


@IN_STORES
@pytest.mark.parametrize(("store", "order"), ORDERS)
def test_the_documented_filters_give_the_two_groups_and_the_tables(
    store: str, order: str, dated: list[Document]
) -> None:
    on_page = _on_the_page()
    of_the_document = [on_page[name] for name in BY_DATE[store]]
    of_the_piece = list(map(_of_the_piece, of_the_document))
    without = _without_keys_on_dates()
    without_ids = {str(p.id) for p in without}
    given = [*dated, *without]
    if order == "unread-first":
        given.sort(key=lambda p: p.metadata["status"] != "failed")
    elif order == "without-first":
        given.sort(key=lambda p: str(p.id) not in without_ids)

    *found, tables = _found(
        store, given, *of_the_document, *of_the_piece, on_page[BY_COUNT[store]]
    )

    assert tables == _with_a_table(given)
    # What has no key on dates cannot be ruled out, in any store.
    for fits, perhaps in (found[:2], found[2:]):
        assert not fits & without_ids
        assert perhaps >= without_ids
    fits, perhaps, own_fits, own_perhaps = (group - without_ids for group in found)
    _check_the_groups(dated, "document_", fits, perhaps)
    _check_the_documents(dated, fits, perhaps)
    _check_the_groups(dated, "", own_fits, own_perhaps)


def test_the_documented_filters_of_the_store_in_memory(
    dated: list[Document],
) -> None:
    on_page = _on_the_page()
    without = _without_keys_on_dates()
    given = [*dated, *without]
    store = InMemoryVectorStore.from_documents(
        given, DeterministicFakeEmbedding(size=64)
    )

    fits, perhaps, tables = (
        {
            str(p.id)
            for p in store.similarity_search("question", k=len(given), filter=wanted)
        }
        for wanted in (
            on_page["fits_in_memory"],
            on_page["perhaps_in_memory"],
            on_page["has_table_in_memory"],
        )
    )

    assert tables == _with_a_table(given)
    without_ids = {str(p.id) for p in without}
    assert not fits & without_ids
    assert perhaps >= without_ids
    perhaps -= without_ids
    _check_the_groups(dated, "document_", fits, perhaps)
    _check_the_documents(dated, fits, perhaps)


KINDS = ("letter", "invoice", "not_known", "statement")


def _with_kinds() -> list[Document]:
    """A document of two pages for each kind, one that was not read, and one
    whose pieces were stored without the key."""
    given = [p for kind in KINDS for p in _dated("page", kind, "One.", "Two.")]
    given.append(_unread("page"))
    for piece in given:
        kind = str(piece.metadata["source"]).removesuffix(".pdf")
        piece.metadata["document_kind"] = kind if kind in KINDS else "not_known"
    return [*given, *_dated("page", "earlier", "One.")]


def _of_kind(given: list[Document], kind: str) -> set[str | None]:
    return {p.id for p in given if p.metadata.get("document_kind") == kind}


@IN_STORES
@pytest.mark.parametrize("store", BY_KIND)
def test_the_documented_filters_find_what_is_an_invoice_and_what_may_be(
    store: str,
) -> None:
    given = _with_kinds()
    names = _on_the_page()

    found = _found(store, given, *(names[name] for name in BY_KIND[store]))

    assert found == [_of_kind(given, "invoice"), _of_kind(given, "not_known")]
    assert [len(group) for group in found] == [2, 3]


def test_the_documented_filters_by_kind_of_the_store_in_memory() -> None:
    given = _with_kinds()
    names = _on_the_page()
    store = InMemoryVectorStore.from_documents(
        given, DeterministicFakeEmbedding(size=64)
    )

    found = [
        {p.id for p in store.similarity_search("question", k=99, filter=names[name])}
        for name in ("invoices_in_memory", "perhaps_invoices_in_memory")
    ]

    assert found == [_of_kind(given, "invoice"), _of_kind(given, "not_known")]
