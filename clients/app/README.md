# avikala-app

The web app of [avikala](https://github.com/dahara-ai-labs/avikala): drop a PDF, PNG or JPEG on it, watch it being read, and see the document beside what was read on it, served to your own computer alone. No document leaves your computer, unless you name an engine on another one.

You do not install this package by itself. It is the extra `app` of `avikala`, and it is released together with it, at the same version. It needs Python 3.12:

```sh
uv tool install --python 3.12 "avikala[app]"
avikala setup      # once: lists what it will download, about 2 GB on a Mac, and asks
avikala app        # then drop a document on the page
```

`setup` installs the engine on an Apple-silicon Mac (macOS 14 or later, 8 GB of memory or more). Elsewhere, name an engine you run with `--engine-url`.

It also shows a document beside a result you already have (`avikala app statement.pdf --result statement.json`), and samples: made-up documents, with what a reader might have read from them written by hand. Neither needs an engine.

It listens on a free port of `127.0.0.1`, opens your browser and prints the address; Ctrl-C stops it. What you give it is kept on your computer, in `~/.local/share/avikala/app`, unless you start it with `--forget`.

This is early software, before version 1.0. [What the app does and does not do](https://github.com/dahara-ai-labs/avikala/blob/main/docs/app.md).

## Licence

The code is under the Apache License, Version 2.0. The package also holds typefaces under the SIL Open Font License, Version 1.1, lit-html under the BSD 3-Clause License and Temml under the MIT License, each with its licence beside it.
