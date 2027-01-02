# avikala

Turns PDF, PNG and JPEG documents into Markdown and structured elements, with small open-weight models that you run yourself. Pictures of pages go to the engine that reads them and nowhere else: by default one on your own computer, or the one whose address you give.

This is early software, before version 1.0: the command line, the settings and the result format can change. No accuracy or speed figure is claimed on this page.

## What you get

- The document's **Markdown**.
- A **result** in JSON that follows a versioned schema: each element with its type, page, bounding box, place in the reading order and status.
- The tables as an Excel file or as CSV files.
- The whole document as one HTML file or a Word file (`--html`, `--docx`).
- A region that could not be read is marked as failed. It is never passed off as an empty success.

## Read a file

It needs Python 3.12, the version it is tested on. Install it as a tool with uv or pipx, or into an environment with pip. With uv, pass `--python 3.12`, as uv may otherwise choose a newer Python:

```sh
uv tool install --python 3.12 avikala
avikala setup      # lists what it will download, about 2 GB on a Mac, and asks
avikala parse my.pdf --markdown my.md --output my.json
```

- **Apple-silicon Mac** (macOS 14 or later, 8 GB of memory or more): `parse` starts a local engine with PaddleOCR-VL-1.8 in its publisher's converted form, reads the document and ends the engine.
- **Linux**: `parse` reads with an engine you already run; give its address with `--engine-url`, and name the model and its profile. Windows is meant to work the same way and is not tested.

`avikala setup --kind`, then `avikala kind my.json`, says what kind of document a result is of, with a model of 3 GB fetched only then: [a help for sorting, not proof](https://github.com/dahara-ai-labs/avikala/blob/main/docs/pipeline.md#the-kind-of-a-document).

`avikala parse --help` lists every option. [Where it runs, what `setup` fetches and under which licence](https://github.com/dahara-ai-labs/avikala/blob/main/docs/pipeline.md).

## What it does not do

- It does not read pictures: images, charts, seals and header and footer pictures are [not sent](https://github.com/dahara-ai-labs/avikala/blob/main/docs/pipeline.md#pictures-a-recogniser-is-not-sent) to the default recogniser. The Markdown says where each stands.
- Some print can be missed with no mark, such as very pale print or a short word on its own ([which print](https://github.com/dahara-ai-labs/avikala/blob/main/docs/pipeline.md#print-that-no-region-covers)).
- On a page with many identical lines an element can fail: it is marked and its text is missing ([#242](https://github.com/dahara-ai-labs/avikala/issues/242)).
- It is [not usable yet for documents in Gujarati, Punjabi, Kannada, Odia, Santali or Manipuri](https://github.com/dahara-ai-labs/avikala/blob/main/docs/pipeline.md#languages). With [`--language`](https://github.com/dahara-ai-labs/avikala/blob/main/docs/pipeline.md#naming-the-language-of-a-document), a part of 20 letters or more that is mostly in another script is marked; a shorter one, or one with as much English in it, is not.

## The app and the spreadsheet

Two extras add to the package, together written `avikala[app,excel]`:

```sh
uv tool install --python 3.12 "avikala[app,excel]"
avikala setup
avikala app                                  # then drop a document on the page
avikala parse my.pdf --tables tables.xlsx    # the tables as an Excel file
```

- `app`: a web app, served to your own computer alone, that reads a document and shows it beside what was read on it. [What it does today](https://github.com/dahara-ai-labs/avikala/blob/main/docs/app.md).
- `excel`: what `--tables` needs to write an Excel file. `--tables-csv` writes CSV files without it. [What is in them](https://github.com/dahara-ai-labs/avikala/blob/main/docs/export.md).

## Licence

The code is under the Apache License, Version 2.0. No model is in this package: `setup` names each file's licence before it downloads it, and `NOTICE` records what the project takes from others.

[Source, documentation and issues](https://github.com/dahara-ai-labs/avikala)
