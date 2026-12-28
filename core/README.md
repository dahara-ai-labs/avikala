# avikala

Turns PDF, PNG and JPEG documents into Markdown and structured elements, with small open-weight models that you run yourself. Pictures of pages go to the engine that reads them and nowhere else: by default one on your own computer, or the one whose address you give.

This is early software, before version 1.0: the command line, the settings and the result format can change. No accuracy or speed figure is claimed on this page.

## What you get

- The document's **Markdown**.
- A **result** in JSON that follows a versioned schema: each element with its type, page, bounding box, place in the reading order and status.
- A region that could not be read is marked as failed. It is never passed off as an empty success.
- A known limit: on a page where layout detection finds regions but puts none around some print, that print is missing from the result and nothing marks it ([#241](https://github.com/daharalabs/avikala/issues/241)).

## Read a file

It needs Python 3.12, the version it is tested on. Install it as a tool with uv or pipx, or into an environment with pip. With uv, pass `--python 3.12` to `uv tool install`, which may otherwise choose a newer Python. Then:

```sh
avikala setup      # lists what it will download, about 2.4 GB on a Mac, and asks
avikala parse my.pdf --markdown my.md --output my.json
```

- **Apple-silicon Mac** (macOS 14 or later, 8 GB of memory or more): `parse` starts a local engine with GLM-OCR in converted and partly quantised form, reads the document and ends the engine.
- **Linux**: `parse` reads with an engine you already run; give its address with `--engine-url`, and name the model and its profile. Windows is meant to work the same way and is not tested.

`avikala parse --help` lists every option. [Where it runs, what `setup` fetches and under which licence](https://github.com/daharalabs/avikala/blob/main/docs/pipeline.md).

## The app

A web app that shows a document beside what was read on it, served to your own computer alone, comes with the extra `app`, written `avikala[app]`. Then run `avikala app`. [What it does today](https://github.com/daharalabs/avikala/blob/main/docs/app.md).

## Licence

The code is under the Apache License, Version 2.0. No model is in this package: `setup` names each file's licence before it downloads it, and `NOTICE` records what the project takes from others.

[Source, documentation and issues](https://github.com/daharalabs/avikala)
