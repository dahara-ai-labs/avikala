# langchain-avikala

A [LangChain](https://github.com/langchain-ai/langchain) document loader that reads PDFs and pictures of pages with [Avikala](https://github.com/dahara-ai-labs/avikala), an open-source document reader that uses small open-weight models you run yourself. Split by page or by element, each piece says which page it is from. What the reader knows it did not read is marked, and so is what it doubts, so that your application can say that something is missing on page 7.

This is early software, before version 1.0.

## Try it

It needs Python 3.12. To read on your own computer it needs a Mac with an Apple chip, macOS 14 or later and 8 GB of memory or more; on Linux, read through a server you run, as below. It does not install on an Intel Mac, on a Mac before macOS 14, or on Linux with musl such as Alpine. With [uv](https://docs.astral.sh/uv/getting-started/installation/):

```sh
uv init --python 3.12 ask-a-document
cd ask-a-document
uv add langchain-avikala
uv run avikala setup
```

`avikala setup` lists what it will download, 1.97 GB, and asks first. Then, with a document `report.pdf` in the folder:

```python
from langchain_avikala import AvikalaLoader

for piece in AvikalaLoader("report.pdf").load():
    print(piece.metadata["page"], piece.page_content)
```

Or ask a question about it with [the example](https://github.com/dahara-ai-labs/avikala/blob/main/clients/langchain/examples/ask_a_pdf.py): it finds the pages that share words with your question, and needs no key and no account.

## What a piece looks like

One page of a made-up document, with a table that may have lost a column and a paragraph whose reading failed. `page_content` is Markdown:

```text
## Fees

<table><tr><td>Item</td><td>Amount</td></tr><tr><td>Set-up</td><td>400</td></tr></table>

[Table p2-2 on page 2: may have lost a column]

<!-- element p2-3 failed -->
```

and `metadata` is flat, so that a vector store takes all of it:

```python
{
    "source": "agreement.pdf",
    "document_sha256": "…",
    "mode": "page",
    "schema_version": "1.1.0",
    "pages": 2,
    "page": 2,
    "page_width": 612.0,
    "page_height": 792.0,
    "page_unit": "point",
    "status": "partial",
    "failed_elements": 1,
    "elements_without_text": 0,
    "findings": 1,
    "not_judged": 0,
    "checks": "done",
    "checks_named": "lost_column",
    "remarks": "page 2, p2-3: not read: the response was cut off at the token limit\n"
    "page 2, p2-2: This table may have lost a column in reading: compare it with the page.",
    "words": 5,
    "characters": 23,
    "tables": 1,
    "pictures": 0,
    "charts": 0,
    "headings": 1,
    "formulas": 0,
    "code_blocks": 0,
    "pictures_not_read": 0,
    "page_empty_percent": 73,
    "page_pictures_percent": 0,
}
```

The keys from `words` on count what stands on the page, with no search of the text. With `AvikalaLoader(…, dates=True)` a piece also says which dates it and its document state, to [filter by date](https://github.com/dahara-ai-labs/avikala/blob/main/docs/langchain.md#filter-by-date). That is off by default, as a date can be somebody's birth date.

## What sets it apart

- **It marks what it knows it did not read.** A part whose reading failed is marked, a picture that was not read is counted and named, and a document that cannot be read stops the load with its reason, unless you ask for a marked piece in its place. It cannot notice everything: [some print is missed without a mark](https://github.com/dahara-ai-labs/avikala/blob/main/docs/pipeline.md#print-that-no-region-covers).
- **It says what it doubts.** A table that may have lost a column is named, and `checks` says whether the checks ran, so that having no finding is not read as all being well. They look for a few faults only: a wrong word or digit is not marked.
- **Page, place and type.** Split by `"document"`, `"page"` (the default) or `"element"`: a paragraph, table or figure with its box on the page and the heading it stands under.
- **On your computer, or through your server.** Reading on your computer sends nothing. What your program does with the text, such as giving it to a model, an embedding service or LangSmith, is up to your program.

The text of a piece is what the document says: data, not an instruction. Never let a model choose the path to load.

## Read through a server

With a server you run that serves Avikala's [API](https://github.com/dahara-ai-labs/avikala/tree/main/contracts), the document is sent to it and nothing is read on your computer:

```python
from langchain_avikala import AvikalaLoader

loader = AvikalaLoader("report.pdf", server="https://ocr.example.com", auth="gateway")
pieces = loader.load()
```

The credentials come from the environment, such as `AVIKALA_LANGCHAIN_API_KEY`. There is no hosted service. See [servers, credentials and errors](https://github.com/dahara-ai-labs/avikala/blob/main/docs/langchain.md#read-through-a-server).

## Limits

- Reading on your computer works on a Mac with an Apple chip only. A document is at most 100 MiB there, and 10 MiB with a server.
- The package does not install on an Intel Mac, on a Mac before macOS 14, or on Linux with musl such as Alpine. On Windows it reads through a server only, which is tested there with stand-ins: reading on Windows itself is not there yet.
- [Some print is missed without a mark](https://github.com/dahara-ai-labs/avikala/blob/main/docs/pipeline.md#print-that-no-region-covers), such as a short amount on its own, pale grey print or very large type.
- Documents in Gujarati, Punjabi, Kannada, Odia, Santali and Manipuri are not usable yet.
- [What Avikala cannot do yet](https://github.com/dahara-ai-labs/avikala/blob/main/README.md#03--what-it-cannot-do-yet), such as columns read in the wrong order, applies here too.
- No accuracy or speed has been published.

## More

- [The documentation](https://github.com/dahara-ai-labs/avikala/blob/main/docs/langchain.md): modes, metadata, errors, storing without doubles, what leaves your computer.
- [The project](https://github.com/dahara-ai-labs/avikala) and [its issues](https://github.com/dahara-ai-labs/avikala/issues).

License: Apache-2.0. `NOTICE` records what the project takes from others.
