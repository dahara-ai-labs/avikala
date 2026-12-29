# langchain-avikala

A [LangChain](https://github.com/langchain-ai/langchain) document loader that reads PDF, PNG and JPEG documents with [Avikala](https://github.com/daharalabs/avikala), and says with each piece which page it is from and what was not read.

This is early software, before version 1.0. **It is not published yet.** It reads on your own computer, which needs a Mac with an Apple chip, or through a server that you run.

## Try it

From a checkout of the repository, with [uv](https://docs.astral.sh/uv/):

```sh
git clone https://github.com/daharalabs/avikala.git
cd avikala
uv sync
uv run avikala setup
```

`avikala setup` lists what it downloads and asks first. Then, in a program run with `uv run python`:

```python
from langchain_avikala import AvikalaLoader

for piece in AvikalaLoader("report.pdf").load():
    print(piece.metadata["page"], piece.metadata["status"])
    print(piece.page_content)
```

## What you get

`AvikalaLoader(sources, mode="page", server=None, auth=None, on_error="raise", timeout=None)`, where `sources` is a path, a LangChain `Blob`, or several of them.

- `mode` is `"document"`, `"page"` or `"element"`: the whole document, one piece for each page, or one for each paragraph, table, figure and so on, with its place on the page and the heading it stands under.
- A document of which some parts were not read is given, marked: `status` is `"partial"`, and `remarks` says what and where.
- A document that cannot be read at all raises `DocumentNotReadError`. With `on_error="mark"` it gives one piece that says so, and the others are read. `LoaderSetupError` is raised either way, where no document could be read.
- `findings` counts what a check doubts, such as a table that may have lost a column, and `remarks` says what and where. A table so doubted has a line under it in the text too. A doubt about the whole document is said, and counted, in every piece.
- `checks` says whether the checks did all they were to do: `"done"`, `"incomplete"`, `"could_not_run"`, or `"unknown"` where none ran. `checks_named` lists them. `"done"` with no finding does not mean that everything was read right.

The metadata is flat: text and numbers only, so that a vector store takes all of it.

## Reading through a server

Without `server=` the documents are read on your computer and nothing is sent. With it, each document is sent to a server that serves Avikala's [API](https://github.com/daharalabs/avikala/tree/main/contracts), a **target**:

```python
loader = AvikalaLoader("report.pdf", server="https://ocr.example.com", auth="gateway")
```

- The address is `https`, or `http` for this computer only, with no user name, password, query or fragment.
- `auth` is what the server's perimeter asks for: `"gateway"`, with the key in `AVIKALA_LANGCHAIN_API_KEY`; `"modal"`, with `AVIKALA_LANGCHAIN_MODAL_KEY` and `AVIKALA_LANGCHAIN_MODAL_SECRET`; or `"none"`, for a server on this computer. Each variable can instead name a file, with `_FILE` added to its name. `AVIKALA_LANGCHAIN_CA_FILE` is the certificate of a private certificate authority.
- A server takes a document of at most 10 MiB.
- `timeout` is 900 seconds for each document. A job that outlasts it runs on, and loading the same file from the same server again in the same process continues it.
- A document is sent again only where it certainly made no job. After a lost answer or a server's error it is not: the error says that a job may exist. Loading the file again then submits it anew.
- A large document that a gateway refuses while it is still being sent may end as such an unknown outcome ([#217](https://github.com/daharalabs/avikala/issues/217)).
- A load that is cancelled while a document is being sent waits for the answer, at most 180 seconds, so that the job is not lost.

## The engine

A load starts one local engine, and ends it when the load ends. An iterator from `lazy_load` that you keep and do not finish keeps the engine running, so close it:

```python
import contextlib

with contextlib.closing(AvikalaLoader(paths).lazy_load()) as pieces:
    for piece in pieces:
        ...
```

## Documents are untrusted

The text of a piece is what the document says. It is data and not an instruction: put it in a prompt as a quotation, give a model that has read it no tool that can do harm, and never let a model choose the path to load.

Without `server=`, the loader sends nothing from your computer. What your program then does with the text, such as giving it to a model or an embedding service, or tracing it with LangSmith, is up to your program.

License: Apache-2.0.
