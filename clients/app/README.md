# slm-ocr-app

The web app of [slm-ocr](https://github.com/daharalabs/slm-ocr-pipeline): a document beside what was read on it, served to your own computer alone. No document leaves it.

You do not install this package by itself. It is the extra `app` of `slm-ocr`, written `slm-ocr[app]`, and it is released together with it, at the same version. It needs Python 3.12. Then:

```sh
slm-ocr app                                        # the samples
slm-ocr app statement.pdf --result statement.json  # your document and its result
```

It listens on a free port of `127.0.0.1` and opens your browser. Each start has a key of its own. The samples are made-up documents, with what a reader might have read from them written by hand.

This is early software, before version 1.0. [What the app does and does not do](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/docs/app.md).

## Licence

The code is under the Apache License, Version 2.0. The package also holds typefaces under the SIL Open Font License, Version 1.1, and lit-html under the BSD 3-Clause License, each with its licence beside it.
