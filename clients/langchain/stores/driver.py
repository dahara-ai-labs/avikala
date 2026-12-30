"""Put pieces into a vector store and give the IDs of those that a filter finds.

It runs only inside this environment. It imports nothing of the repository, and
the repository imports nothing of the stores.

    driver.py STORE < REQUEST > ANSWER

The request is ``{"pieces": [{"id", "text", "metadata"}], "filter": FILTER}``,
with the filter as the store's own page of the documentation writes it: JSON for
FAISS and Chroma, an expression for Milvus, and the fields of a
``models.Filter`` for Qdrant. The answer is the list of the IDs found. The
vectors are stand-ins, as many pieces are asked for as there are, and no two may
have the same text, by which they are told apart.
"""

import importlib
import json
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

# Before anything imports a store.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["DO_NOT_TRACK"] = "1"

type Found = list[Any]


def _imported(module: str, name: str) -> Any:
    """``name`` of ``module``, which the type checker, outside this environment,
    cannot see."""
    return getattr(importlib.import_module(module), name)


def faiss(pieces: list[Any], vectors: Any, wanted: Any) -> Found:
    store = _imported("langchain_community.vectorstores", "FAISS").from_documents(
        pieces, vectors
    )
    return store.similarity_search(
        "question", k=len(pieces), filter=wanted, fetch_k=store.index.ntotal
    )


def chroma(pieces: list[Any], vectors: Any, wanted: Any) -> Found:
    store = _imported("langchain_chroma", "Chroma").from_documents(pieces, vectors)
    return store.similarity_search("question", k=len(pieces), filter=wanted)


def milvus(pieces: list[Any], vectors: Any, wanted: Any) -> Found:
    with tempfile.TemporaryDirectory() as folder:
        store = _imported("langchain_milvus", "Milvus").from_documents(
            pieces,
            vectors,
            connection_args={"uri": str(Path(folder, "milvus.db"))},
            index_params={"index_type": "FLAT", "metric_type": "L2"},
            enable_dynamic_field=True,
        )
        return store.similarity_search("question", k=len(pieces), expr=wanted)


def qdrant(pieces: list[Any], vectors: Any, wanted: Any) -> Found:
    store = _imported("langchain_qdrant", "QdrantVectorStore").from_documents(
        pieces, vectors, location=":memory:", collection_name="pieces"
    )
    conditions = _imported("qdrant_client.models", "Filter").model_validate(wanted)
    return store.similarity_search("question", k=len(pieces), filter=conditions)


STORES: dict[str, Callable[[list[Any], Any, Any], Found]] = {
    "faiss": faiss,
    "chroma": chroma,
    "milvus": milvus,
    "qdrant": qdrant,
}


def main() -> None:
    request = json.load(sys.stdin)
    document = _imported("langchain_core.documents", "Document")
    vectors = _imported("langchain_core.embeddings", "DeterministicFakeEmbedding")
    pieces = [
        document(id=piece["id"], page_content=piece["text"], metadata=piece["metadata"])
        for piece in request["pieces"]
    ]
    text_of = {piece.page_content: piece.id for piece in pieces}
    if len(text_of) != len(pieces):
        sys.exit("two pieces have the same text")
    # A store may write to the standard output, which is the answer's alone.
    answer, sys.stdout = sys.stdout, sys.stderr
    found = STORES[sys.argv[1]](pieces, vectors(size=64), request["filter"])
    json.dump(sorted(text_of[piece.page_content] for piece in found), answer)


if __name__ == "__main__":
    main()
