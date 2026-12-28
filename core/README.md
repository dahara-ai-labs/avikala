# slm-ocr

Turns PDF, PNG and JPEG documents into Markdown and structured elements, with small open-weight models that you run yourself. No page is sent to a hosted service.

This is early software, before version 1.0: the command line, the settings and the result format can change. No accuracy or speed figure is claimed on this page.

## What you get

- The document's **Markdown**.
- A **result** in JSON that follows a versioned schema: each element with its type, page, bounding box, place in the reading order and status.
- A region that could not be read is marked as failed. It is never passed off as an empty success.

## Read a file

It needs Python 3.12, the version it is tested on. Install it as a tool with uv or pipx, or into an environment with pip. With uv, pass `--python 3.12` to `uv tool install`, which may otherwise choose a newer Python. Then:

```sh
slm-ocr setup      # lists what it will download, about 2.4 GB on a Mac, and asks
slm-ocr parse my.pdf --markdown my.md --output my.json
```

- **Apple-silicon Mac** (macOS 14 or later, 8 GB of memory or more): `parse` starts a local engine with GLM-OCR in converted and partly quantised form, reads the document and ends the engine.
- **Linux**: `parse` reads with an engine you already run; give its address with `--engine-url`, and name the model and its profile. Windows is meant to work the same way and is not tested.

`slm-ocr parse --help` lists every option. [Where it runs, what `setup` fetches and under which licence](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/docs/pipeline.md).

## The app

A web app that shows a document beside what was read on it, served to your own computer alone, comes with the extra `app`, written `slm-ocr[app]`. Then run `slm-ocr app`. [What it does today](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/docs/app.md).

## Licence

The code is under the Apache License, Version 2.0. No model is in this package: `setup` names each file's licence before it downloads it, and `NOTICE` records what the project takes from others.

[Source, documentation and issues](https://github.com/daharalabs/slm-ocr-pipeline)
