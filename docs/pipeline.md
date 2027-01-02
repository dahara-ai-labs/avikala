# The pipeline and `avikala parse`

The **pipeline** turns a **document** (a PDF, PNG or JPEG) into `result.v1` JSON and Markdown. It is a library, `avikala.pipeline`, with a thin command on it, `avikala parse`. It needs no GPU of its own: **recognition** is done by an **engine** it reaches over HTTP, and **layout detection** runs on the CPU. The terms in bold are defined in the [glossary](https://github.com/dahara-ai-labs/avikala/blob/main/GLOSSARY.md), and the choices behind the pipeline (C16 to C30) in the [milestone 3 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-03-pipeline.md).

## The steps

1. **Check the document.** By its signature it is a PDF, PNG or JPEG. It is at most 10 MiB (a library caller may set another limit, `DocumentConfig.max_document_bytes`; the command, the worker and the API may not), it parses, it needs no user password, it has no more pages than the limit, and an image is within [the limits on its size](#the-limits-on-an-image).
2. **Page triage**, page by page. Today every page goes on to be recognised. The signals a later version will decide on go into the parse report.
3. **Rasterise** the page: a PDF page at the configured DPI, an image at its own pixels, either scaled down until its long side is within the cap. Rotation and orientation are applied.
4. **Layout detection** (**two-stage** only): PP-DocLayoutV3 finds and labels the **regions**, and boxes that repeat or nest are dropped. A box gives way to one around it only if that one is sent to the recogniser, and so reads what is in it. Where what gave way to a picture sticks out of it, the picture's crop, and its element's box with it, is widened to the smallest rectangle that holds both, before the margin is added. The added part runs along the whole side of the picture. Whenever anything that is read on its own lies in it, even a page number or a caption at the far end, the crop is not widened and the region that sticks out is read on its own as well: its text, or its table, then comes twice, in the picture's text and in an element of its own. This is so with every recogniser, whether it is sent its pictures or reads one as the page. A box that lies 80 % inside a box that sticks out, and sticks out further still, gives way to that box, and its farthest part is in no crop ([#337](https://github.com/dahara-ai-labs/avikala/issues/337)).
5. **Cut out and prepare** each region, or in a **single-stage** pipeline take the whole page: resize it and encode it as the recogniser profile says. A table that [goes on from the page before](#a-table-that-goes-on-over-the-page) gets the headings above it.
6. **Recognise** each one through the engine, at most `concurrency` requests in flight, and normalise the answer by element type. Where an answer is empty, or layout detection found no region on the page, [the page image's ink is asked](#nothing-read-is-a-failure).
7. **Assemble** the **elements** in reading order, and the Markdown.

Pages go through as a stream: at most two page images are held at once, and no file is written. A parse contacts no host but the engine, and follows a redirect only to the engine's own scheme, host and port (see [an engine on Modal](#against-an-engine-on-modal)). No proxy is taken from the environment, and the engine's certificate is checked against `certifi`'s bundle only, so an engine behind a private certificate authority cannot be reached from the command.

## The limits on an image

Both are judged from the image's header, before a pixel is decoded, and an image over either is `unreadable_document`.

- **At most 89,478,485 pixels**, Pillow's own limit on a decompression bomb.
- **Rows no longer than Pillow can decode.** It counts the bits of a row in a C `int`, and refuses a width over 2,147,483,647 ÷ *bits a pixel* (rounded down) − 7, however much memory there is. Within the pixel limit only these PNGs can have such a row, and only when very wide and very flat:

  | PNG | Bits a pixel | Widest accepted |
  |---|---|---|
  | 8-bit RGB | 24 | 89,478,478 |
  | 8-bit RGBA | 32 | 67,108,856 |
  | 16-bit grey with alpha | 32 | 67,108,856 |
  | 16-bit RGB | 48 | 44,739,235 |
  | 16-bit RGBA | 64 | 33,554,424 |

  An animated PNG whose first frame is narrower than the image is judged on the frame.

One more is met only while the pixels are decoded: libjpeg refuses a JPEG with a side over 65,500 pixels, although its header can say up to 65,535. Such a JPEG is `unreadable_document` too, with the message "the image cannot be decoded". Contract 1.1.0 states both side limits.

A real shortage of memory while the pixels are decoded is not blamed on the document: the `MemoryError` propagates as a fault. The API's [checker](api.md#document-checks) and the worker's [parse process](worker.md#the-parse-process) are the exceptions: each runs under a cap on its memory, so for the checker a document that needs more is unreadable, and the worker gives up on its job as `memory_limit`.

## Read a file of your own

No checkout is needed: [uv](https://docs.astral.sh/uv/getting-started/installation/) installs the command from the [package index](https://pypi.org/project/avikala/), and fetches Python 3.12 itself where there is none.

```sh
uv tool install --python 3.12 avikala
avikala setup
avikala parse my.pdf --markdown my.md --output my.json
```

If the shell then does not find `avikala`, run `uv tool update-shell` and open a new one. `uv tool upgrade avikala` takes a newer release, and `uv tool uninstall avikala` removes the command. uv resolves the dependencies when it installs, within the bounds of [`core/pyproject.toml`](https://github.com/dahara-ai-labs/avikala/blob/main/core/pyproject.toml); it does not use the repository's lock file.

To try a commit that no release holds, install it from the repository instead, which needs Git. The line again with `--reinstall` takes a newer commit. CI installs this way from each commit and reads a page, on Linux and macOS.

```sh
uv tool install --python 3.12 "git+https://github.com/dahara-ai-labs/avikala.git#subdirectory=core"
```

With no `--profile`, the recogniser is PaddleOCR-VL-1.8. **It does not read pictures:** images, charts, seals and header and footer pictures are [not sent](#pictures-a-recogniser-is-not-sent) to it; the Markdown [says where each stands](#figures-in-the-markdown) and the report counts them. On a page with many identical lines its answer can repeat until the token limit: that **element** is marked `failed` and its text is missing ([#242](https://github.com/dahara-ai-labs/avikala/issues/242)).

**Updating from a version that read with GLM-OCR:** run `avikala setup` again, which fetches the new default. To keep GLM-OCR, whose files stay where they are, give `--profile glm-ocr` or set `AVIKALA_PROFILE=glm-ocr`.

### Languages

With the default recogniser, PaddleOCR-VL-1.8, documents in Gujarati, Punjabi, Kannada, Odia, Santali and Manipuri (Meitei Mayek) are not usable yet. For some of them the answer comes in another script, and somebody who cannot read the language would not notice: [name the language](#naming-the-language-of-a-document), and a part of 20 letters or more that is mostly in another script is marked. A shorter part is not, nor one that holds as much English as of the other script. No accuracy by language has been published yet, for these or any other. How well Kokborok is read has not been measured at all.

### Naming the language of a document

```sh
avikala parse my.pdf --language gujarati --markdown my.md --output my.json
```

`--language` takes the English name, the language's own name or its ISO 639 code. A program that uses the library gives it to `Pipeline.parse(data, language="gu")`, and the MCP tool's [local mode](mcp.md) takes it as an argument. The HTTP interface takes none yet. In [the app](app.md#naming-the-language-of-a-document) it can be named for a document before or after it is read, as the check needs only what was read.

It changes nothing of the reading: no other recogniser is chosen, and no element, outcome or exit code of the parse changes. [`avikala check`](table-check.md), run on the saved result, lists these doubts with its own and exits with 3 for them. Afterwards, the letters of each part are counted by script, without a model, with markup taken out:

| What is found | The bound | How it is said |
|---|---|---|
| A part is in a script that is neither the language's nor Latin, the rule `other_script` | At least 20 letters in the part, and more than half of them in such scripts | A finding of the kind *doubtful* for the element, and a line under it |
| A document of a language not written in Latin letters is in Latin letters, the rule `latin_only` | At least 100 letters in the document, and at least 95 in 100 of them Latin | One finding of the kind *doubtful* about the whole document, with no page and no element, and a line above everything |

The findings are in the result's [`findings`](https://github.com/dahara-ai-labs/avikala/blob/main/contracts/README.md#findings-and-checks) with the check `language_script`, `checks` says that the check ran, and an [export](export.md) lists them. The lines in the Markdown are `[Print p1-3 on page 1: in another script, may be misread]`, `[Table …]` for a table, and `[Text of the whole document: in Latin letters, may be misread]`. A [footnote or side text](#footnotes-and-side-text-in-the-markdown) has no such line: its marker says it. These regular expressions find them with the multiline flag. Recognised text cannot write the first; it cannot write the second where a language was named, the only parse that writes that line:

```text
^\[(?:Table|Print) (p[0-9]+-[0-9]+) on page ([0-9]+): in another script, may be misread\]$
^\[Text of the whole document: in Latin letters, may be misread\]$
```

Where the language is one marked \* below, `avikala parse` says before it reads that documents in it are not usable yet, and goes on.

**What it cannot see.** It tells scripts apart and nothing else:

- **A wrong reading in the right script** is not marked by this check. No finding is no proof that a part was read well.
- **Languages that share a script** cannot be told apart: Hindi, Marathi, Nepali, Sanskrit and the others written in Devanagari; Bengali and Assamese; the languages written in the Arabic script.
- **Short parts** of fewer than 20 letters are not judged.
- **A part with more English in it** passes: one is marked only where more than half of its letters are in other scripts than the language's and Latin, so a misread table cell beside as much English, or a misread line in an English paragraph, is not.
- **A single part read as Latin letters** passes, as Latin letters are taken in any part. Only a document that is nearly all in them is marked, and never one said to be in Kokborok, Konkani or Santali, which are also written in Latin letters: an all-Latin reading of those is not marked.
- **Letters only** are counted: not digits, of any script, vowel signs and other marks, punctuation or the danda, nor a Greek letter that stands alone, as of a coefficient. Tags, comments and the addresses of links are taken out first. Formulas, pictures, their lettering and failed parts are left out. Headers, footers and page numbers are looked at too; the Markdown does not show page numbers, nor a [header or footer that repeats](#running-headers-and-footers), so a finding there has no line.
- **A document in two Indian languages** has its parts in the other one marked, such as Hindi headings in a Gujarati form. Name a language only for a document in it and in English.
- **A document in a script that is not listed** for its language, such as Sanskrit printed in Telugu letters, or Santali in Bengali or Devanagari letters, is marked.
- **A script that is rare in answers** may not be listed [in the code](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/scripts.py), and its letters are then not counted.

The languages that can be named, with the scripts taken as theirs (Latin letters are taken in every language):

| Language | Also | Codes | Scripts |
|---|---|---|---|
| Assamese | অসমীয়া | `as`, `asm` | Bengali |
| Bengali | Bangla, বাংলা | `bn`, `ben` | Bengali |
| Bodo | बड़ो, बर' | `brx` | Devanagari |
| Dogri | डोगरी | `doi` | Devanagari |
| English | – | `en`, `eng` | Latin |
| Gujarati \* | ગુજરાતી | `gu`, `guj` | Gujarati |
| Hindi | हिन्दी, हिंदी | `hi`, `hin` | Devanagari |
| Kannada \* | ಕನ್ನಡ | `kn`, `kan` | Kannada |
| Kashmiri | کٲشُر, कॉशुर | `ks`, `kas` | Arabic, Devanagari |
| Kokborok | Kok Borok, Tripuri, Tiprakok, ককবরক | `trp` | Bengali, Latin |
| Konkani | कोंकणी | `kok` | Devanagari, Kannada, Malayalam, Latin |
| Maithili | मैथिली | `mai` | Devanagari |
| Malayalam | മലയാളം | `ml`, `mal` | Malayalam |
| Manipuri \* | Meitei, Meiteilon, ꯃꯤꯇꯩꯂꯣꯟ, মণিপুরী | `mni` | Meitei Mayek, Bengali |
| Marathi | मराठी | `mr`, `mar` | Devanagari |
| Nepali | नेपाली | `ne`, `nep` | Devanagari |
| Odia \* | Oriya, ଓଡ଼ିଆ | `or`, `ori`, `ory` | Odia |
| Punjabi \* | Panjabi, ਪੰਜਾਬੀ, پنجابی | `pa`, `pan` | Gurmukhi, Arabic |
| Sanskrit | संस्कृतम्, संस्कृत | `sa`, `san` | Devanagari |
| Santali \* | ᱥᱟᱱᱛᱟᱲᱤ | `sat` | Ol Chiki, Latin |
| Sindhi | سنڌي, सिन्धी, सिंधी | `sd`, `snd` | Arabic, Devanagari |
| Tamil | தமிழ் | `ta`, `tam` | Tamil |
| Telugu | తెలుగు | `te`, `tel` | Telugu |
| Urdu | اردو | `ur`, `urd` | Arabic |

### What setup fetches

`avikala setup` lists each file with its address, size and licence, asks once, downloads what is missing and checks each file's SHA-256. `--yes` answers the question. It contacts the hosts it lists and the download hosts they redirect to. A stopped download is resumed by running it again: what arrived is kept, also when the server answers that it is busy (429 or a 5xx), which is asked again a few times first. Only a file with the wrong size or SHA-256 is removed. Nothing is written into a folder that another user can write to, nor through a link, and what is made, the unpacked engine included, has no wider permissions than your own umask gives, and never more than others reading it. Folders of your own that others can write to, such as an earlier version made under umask 002, are named all at once with the `chmod` that closes them; for a shared folder such as `/tmp`, name another folder.

| What | Download | Licence | Kept in |
|---|---|---|---|
| The layout model, PP-DocLayoutV3 | 131 MB | Apache-2.0 | `~/.cache/avikala/models` |
| The engine, llama.cpp's `llama-server` b13681 | 18 MB | MIT | `~/.cache/avikala/mac-engine` |
| PaddleOCR-VL-1.8 in GGUF form, the default | 1.82 GB | Apache-2.0 | `~/.cache/avikala/mac-engine` |
| `--profile glm-ocr` instead: GLM-OCR in GGUF form | 2.27 GB | MIT | `~/.cache/avikala/mac-engine` |
| `--profile qwen3.5-4b` instead: Qwen 3.5 4B in GGUF form | 9.10 GB | Apache-2.0 | `~/.cache/avikala/mac-engine` |
| `--kind` instead: Kev-4B in GGUF form, for [the kind of a document](#the-kind-of-a-document), with the engine | 3.03 GB | Apache-2.0 | `~/.cache/avikala/mac-engine` |

It ends by saying where the files are and the command that removes them.

A folder of `~/.cache/avikala` that is not there is taken, where it is there, from the cache that 0.7.0a1 and earlier used, `~/.cache/slm-ocr`, and used where it lies, so nothing is downloaded again.

### Where it runs

| Machine | What works |
|---|---|
| Apple-silicon Mac, macOS 14 or later, 8 GB of memory or more | All of it: `setup` fetches the engine and `parse` starts it. `qwen3.5-4b` asks for 24 GB. |
| Apple-silicon Mac with less memory | `parse` with the address of an engine elsewhere. |
| Linux on x86_64 or arm64 (glibc), Windows on x86_64 | `parse` with the address of an engine. `setup` says that there is no local engine for the machine and fetches the layout model only. CI covers Linux on x86_64; arm64 and Windows are not tested. |
| Intel Mac, Linux with musl such as Alpine | Not supported: ONNX Runtime has no build the install can use, and `uv tool install` fails saying so. |

The memory figures are the least the command asks for before it starts an engine, not measurements. The engine of an address is any [engine](#configuration) that serves one of the recogniser profiles:

```sh
avikala parse my.pdf --engine-url http://HOST:PORT --model NAME --profile paddleocr-vl-1.8
```

### The local engine

Given no `--engine-url`, `parse` starts `llama-server` for the profile (`paddleocr-vl-1.8` unless `--profile` says otherwise) on a free port of `127.0.0.1`, with a key and a second name of its own, and sends no page until the server on that port answers with the name, so that another program on the port is not taken for the engine. It ends the engine when the parse ends: on success, on an error, on Ctrl-C, and also if the command itself is killed, or the small process that supervises the engine is. On macOS, if both of those are killed outright at the same moment, the engine stays, and its `llama-server` process has to be ended by hand. `--concurrency` is then 2 and the two timeouts 1800 s unless they are given, and `--wait-ready` is how long the engine may take to start (600 s). Before it starts one it checks the machine, the memory, the layout model and each file's SHA-256, and says what to do about the first that fails. If the engine does not start, or stops during the parse, what it wrote stays in `~/.cache/avikala/mac-engine/engine-*.log`, and the message names the file.

The default has no prompt for a whole page, so `--shape single-stage` with no `--profile` is refused, naming `glm-ocr` and `qwen3.5-4b`. A profile you name is used as it is: with `paddleocr-vl-1.8` a single-stage parse sends each page with its text prompt, and no table is marked.

It reads with converted weights, GLM-OCR's partly quantised ([what differs](#what-differs-from-the-measured-engines)). No accuracy, speed or cost of it has been published.

## Running it

The layout model's weights, about 130 MB, are downloaded once, by a command of their own:

```sh
just fetch-models          # or: uv run avikala models fetch
```

They go to `~/.cache/avikala/models`, or `--models-dir` / `AVIKALA_MODELS_DIR`, which must not be a folder that other users can write to, from a URL that names the revision by commit, and are used only if their SHA-256 is the one written in the code. `parse` downloads nothing: without the weights it fails and names the command.

Then, from the repository root, with the [simulator](simulator.md) running in another terminal (`just sim`):

```sh
uv run avikala parse core/tests/documents/text-page.pdf \
  --engine-url http://127.0.0.1:18000 --model test/recogniser --profile glm-ocr \
  --max-tokens 1000000 \
  --output result.json --markdown result.md --report
```

Standard error holds only what the command has to say: the parse report, why a parse failed, what is wrong with the command line, or that an engine said it had died (the engine client's warnings, which hold no address). ONNX Runtime's native logger can write a warning there as it is imported, on some virtual machines, so the command discards what is written to standard error during that one import. A program that uses the library sees it.

The result goes to standard output unless `--output` names a file. It is UTF-8 JSON that validates against [`result.v1.schema.json`](https://github.com/dahara-ai-labs/avikala/blob/main/contracts/result.v1.schema.json). `--markdown` also writes the result's `markdown` to a file.

## Configuration

Flags and `AVIKALA_*` variables, and nothing else. A flag wins over its variable, and a variable that is empty counts as not set. A wrong value of either is a usage error that names it. The [worker](worker.md#configuration) reads the same variables, with the same messages.

| Flag | Variable | Default | |
|---|---|---|---|
| `--engine-url` | `AVIKALA_ENGINE_URL` | [the local engine](#the-local-engine) | Where the engine is, `http` or `https`, without `/v1`. |
| `--model` | `AVIKALA_MODEL` | required with `--engine-url` | The name the engine serves the **recogniser** under. Refused without an address. |
| `--profile` | `AVIKALA_PROFILE` | required with `--engine-url`, else `paddleocr-vl-1.8` | The recogniser profile: `glm-ocr`, `paddleocr-vl-1.8` or `qwen3.5-4b`. |
| `--shape` | `AVIKALA_SHAPE` | `two-stage` | `two-stage` or `single-stage`. |
| `--concurrency` | `AVIKALA_CONCURRENCY` | 32 | The most recognition requests in flight. |
| `--dpi` | `AVIKALA_DPI` | 200 | The resolution a PDF page is rendered at. |
| `--max-long-side` | `AVIKALA_MAX_LONG_SIDE` | 3500 | The most pixels the longer side of a page image has, up to 100,000. |
| `--max-pages` | `AVIKALA_MAX_PAGES` | 500 | A document with more pages is refused. |
| `--models-dir` | `AVIKALA_MODELS_DIR` | `~/.cache/avikala/models` | Where the layout model's weights are. |
| `--rescue` | `AVIKALA_RESCUE` | `on` | Reads [a region under the score threshold](#print-that-no-region-covers) that holds print no other covers. A single-stage pipeline refuses `off`. |
| `--rescue-score` | `AVIKALA_RESCUE_SCORE` | 0.1 | The lowest score at which such a region is read, from 0.1 to 1. A single-stage pipeline refuses any other than the default. |
| `--read-pictures` | `AVIKALA_READ_PICTURES` | `off` | `on` sends [the pictures a profile does not](#pictures-a-recogniser-is-not-sent). It takes `1`, `true`, `yes`, `on` or `0`, `false`, `no`, `off`, and a single-stage pipeline refuses `on`. |
| `--max-tokens` | `AVIKALA_MAX_TOKENS` | the profile's | The token limit of a response. |
| `--engine-header` | `AVIKALA_ENGINE_HEADERS` | none | `Name: value`, sent with every request. |
| `--wait-ready` | `AVIKALA_WAIT_READY` | do not wait | Seconds to wait for the engine first. |
| `--read-timeout` | `AVIKALA_READ_TIMEOUT` | 180 | Seconds to wait for the engine to send more. |
| `--overall-timeout` | `AVIKALA_OVERALL_TIMEOUT` | 300 | Seconds one recognition request may take, its retries and redirects included. |
| `--report` | `AVIKALA_REPORT` | off | `1`, `true`, `yes` or `on`, or `0`, `false`, `no` or `off`. |

`--output`, `--markdown`, `--figures DIR` ([saving the pictures](#saving-the-pictures)), `--tables` and `--tables-csv` ([the tables as files](export.md)), `--html`, `--docx` and `--page-breaks` ([the whole document](export.md#the-whole-document-as-html-or-word)) and the document itself have no variable. Two of them that would write one thing over another, as `--output`, `--markdown` or `--tables` naming the same file, however spelled, are refused before the parse.

- **Headers can be secrets**, such as the credentials of an authenticating proxy, so prefer the variable, which holds one header a line and keeps them off the command line. If any `--engine-header` is given, the variable is not read. A value is never quoted in an error, and the report masks every one. A header with nothing after its colon is a usage error, and a document that cannot be read is reported without its path, because a value left out of the quotes can be read as the document. An argument the command does not recognise can be a header that was mistyped or not quoted, so it is named by its flag alone, or not at all.
- **A single-stage pipeline** detects no layout and crops nothing, so it refuses `--models-dir`. `AVIKALA_MODELS_DIR` can stay set: a single-stage parse does not read it.
- **`--wait-ready`** is for a **cold start**. It asks the engine's `GET /health` each second, through connection errors and server errors, until it answers with success. It gives up once the next question would be later than the given time, so it can return up to a second early, and at once on a 4xx other than 408 and 429, or on any redirect it does not follow: a 3xx other than a 303 with a `Location`, a 303 to another origin, the 21st of one question, or a `Location` that is not a URL.
- **Retries.** A request is sent again, up to four times in all, after a connection error, a 429, 502, 503 or 504, or an answer of a vLLM that is stopping: a success with `finish_reason: "abort"`, or a 500 that says it is shutting down, or, once only, a 500 that says its engine died. It goes over a new connection, and one that answered 503 is closed, so that behind one address with several engines a request can leave an engine that is being removed ([what each engine does](kubernetes.md#scaling-on-the-engines-queue), read from their sources; [what vLLM did on Modal](modal.md#what-vllm-with-glm-ocr-did-on-modal)). After a 503 or one of those answers of a vLLM, the last of the four is not sent until 30 s after the first of them, the longest the Kubernetes target's engine drains, where `--overall-timeout` leaves that time and the engine named no wait in `Retry-After`. So against an engine that keeps answering 503, a request fails after about 30 s. Retries are not configurable from the command.
- **Timeouts** are numbers of seconds above 0. `--overall-timeout` bounds each recognition request, not the parse, and not `--wait-ready`, which has its own time. A connection has 10 s to open. A request that stays quiet for longer than `--read-timeout` fails and is not sent again.

The library's `PipelineConfig` has more than the command offers: the layout thresholds and thread count, the label table, the crop margin and the number of page images held. See [`config.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/config.py) and [`layout.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/layout.py).

## Against an engine on Modal

An **engine** served on Modal stands behind Modal's proxy, which answers 401 to a request without the headers `Modal-Key` and `Modal-Secret` of a proxy auth token, and it may have no container running until a request arrives (a **cold start**). `parse` needs three things for that. Give the headers in `AVIKALA_ENGINE_HEADERS`, so that they stay off the command line:

```sh
export AVIKALA_ENGINE_HEADERS="Modal-Key: $MODAL_PROXY_TOKEN_ID
Modal-Secret: $MODAL_PROXY_TOKEN_SECRET"

uv run avikala parse document.pdf \
  --engine-url "$ENGINE_URL" --model PaddlePaddle/PaddleOCR-VL-1.8 --profile paddleocr-vl-1.8 \
  --wait-ready 900 --overall-timeout 900
```

`ENGINE_URL` is the address Modal gives the engine, and the two token variables are your own names for the token's ID and secret. The 900 s are an example, not a measured figure.

- **`--wait-ready`** waits for the engine before the first document is sent to it, for as long as you allow the cold start to take.
- **`--overall-timeout`** matters for a call that outlasts 300 s, the default.
- **`--read-timeout`** is best left above 150 s, as the default of 180 s is, for the reason below.

Modal [ends a web request after 150 s](https://modal.com/docs/guide/webhook-timeouts) with a 303 redirect to the same URL, with a query that names the call still running (Modal's figures, not measured here). The client follows it with a `GET`, which waits for that call's answer and is redirected again every 150 s. It does not send the document again, which would start a second generation, and a retry after a redirect repeats the `GET`. It follows only to the scheme, host and port of `--engine-url`, so that no header and no document goes elsewhere, and at most 20 redirects for one request, about 50 minutes. So the default overall timeout of 300 s ends a call at about its second redirect. No other redirect is followed. With a read timeout under 150 s, a call that Modal would have redirected fails instead.

## Try it on a Mac

### Not a benchmark

The [local engine](#the-local-engine) lets the pipeline run against a real recogniser on an Apple-silicon Mac, with no GPU account and no spend. From a checkout it can also be run by itself, to see the pipeline work from end to end. It is a smoke test. Nothing it shows says how accurate, fast or costly the pipeline is, and its output may differ from that of the engines the project measures (vLLM and SGLang on an L4) and is not compared with it.

The local engine is llama.cpp's `llama-server`: the official build of release b13681 for macOS on arm64, with GGUF conversions of three recognisers: PaddleOCR-VL-1.8's from its publisher, the other two from `ggml-org`. Licences and revisions are in [`NOTICE`](https://github.com/dahara-ai-labs/avikala/blob/main/NOTICE); the choices are C63 to C66 of the [milestone 4 breakdown](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-04-inference-on-modal.md).

### The commands

```sh
just fetch-models             # the layout model, once
just mac-engine paddleocr-vl-1.8   # or glm-ocr, or qwen3.5-4b
```

`just mac-engine` stays in the foreground until Ctrl-C, listening on `127.0.0.1:18080` only, with no key. On its first run it downloads, without asking, the engine and the profile's weights into `~/.cache/avikala/mac-engine/`, the directory `avikala setup` uses. On each run it checks the size and SHA-256 of every file before using it and unpacks the engine afresh, and anything but macOS on arm64 is refused before a download. Stop one `just mac-engine` before starting another: all profiles use the same port and the same unpacked copy. The downloads are those of [the table above](#what-setup-fetches), and the unpacked engine takes a little more disk.

Then, in another terminal, from the repository root:

```sh
uv run avikala parse core/tests/documents/text-page.pdf \
  --engine-url http://127.0.0.1:18080 --model PaddlePaddle/PaddleOCR-VL-1.8 --profile paddleocr-vl-1.8 \
  --concurrency 2 --wait-ready 900 --read-timeout 1800 --overall-timeout 1800 \
  --output result.json --markdown result.md
```

For another recogniser give `--model zai-org/GLM-OCR --profile glm-ocr` or `--model Qwen/Qwen3.5-4B --profile qwen3.5-4b`. Either of those two also has a prompt for a whole page: add `--shape single-stage` for a single-stage pipeline.

Keep `--concurrency 2`: the engine takes two requests at once, and a third would wait in its queue while its timeouts run. An answer is not streamed, so the client hears nothing until the whole of it is ready; the timeouts above are generous for that reason, and can be raised further.

### What differs from the measured engines

The [recogniser profiles](#recogniser-profiles) run unchanged, and the engine is set to match them: served under the recogniser's repository name, with a context that holds the largest page and the longest answer (never lowered to fit the memory there is), image sizes bounded as the profile bounds them, prompt caching off, no speculative decoding and, for Qwen 3.5, thinking off. What stays different:

- **The weights.** PaddleOCR-VL-1.8's files are its publisher's own, at bfloat16. GLM-OCR's text model is cast from bfloat16 to float16 and its vision projector is quantised to 8 bits, the only projector that repository offers. Qwen 3.5 4B is converted at bfloat16. The measured engines run the original weights.
- **Where PaddleOCR-VL-1.8's conversion comes from.** Its repository names revision `a8037ff7` of the model, whose weights and chat template are the same files as at the revision the profile is written from.
- **Where GLM-OCR's conversion comes from.** Its repository records no source revision. That it was converted from the weights of the pinned revision is inferred, because they have not changed since the first upload.
- **The image path.** llama.cpp decodes and preprocesses images its own way, and runs on Apple's Metal through its own kernels.
- **The chat templates.** PaddleOCR-VL-1.8's GGUF file embeds a template of its own, which renders the request the pipeline sends as the pinned revision's does. Qwen 3.5's GGUF file embeds the template of the recogniser's pinned revision. GLM-OCR's does not: the one in its file has no tool calling and no thinking switch. For the request the pipeline sends, this engine's rendering of the two differs by one line break, at the end of the prompt: the pinned template ends it after `<|assistant|>`, the embedded one does not. The embedded one is used.
- **The engine's own settings.** It runs two slots, has its built-in chat app and its slots endpoint off, answers browser requests from the engine's own origin only, and downloads no model files (`--offline`).

## Recogniser profiles

A **recogniser profile** holds what depends on the recogniser: one prompt for each **recognition kind**, the sampling fields, the sizes it takes an image at, the image encoding, the table format asked for, the token limit, the pictures it is not sent and whether it reads a whole page. Nothing tuned for one recogniser is applied to another. The profiles ship as TOML in [`recogniser_profiles/`](https://github.com/dahara-ai-labs/avikala/tree/main/core/src/avikala/pipeline/recogniser_profiles/), each saying which model card it was written from.

| Profile | Image sides a multiple of | Pixels | Sampling | Token limit |
|---|---|---|---|---|
| `glm-ocr` | 28 | 12,544 to 4,816,896 | greedy | 8,192 |
| `paddleocr-vl-1.8` | 28 | 112,896 to 1,003,520 | greedy | 4,096 |
| `qwen3.5-4b` | 32 | 65,536 to 16,777,216 | greedy, thinking off | 8,192 |

None is tuned: that waits for milestone 5.

`paddleocr-vl-1.8` is written from [its model card](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8/blob/7ce6ff8e4aac449e61f6086641912161b09216ae/README.md) and its makers' toolkit, PaddleX 3.8.0. It is the default recogniser ([ADR 0013](adr/0013-paddleocr-vl-1-8-is-the-default-recogniser.md)). Its card has no prompt for a whole page, so it is for the two-stage shape: read whole, a page comes as text with no table marked.

### Pictures a recogniser is not sent

`paddleocr-vl-1.8` does not send regions labelled `image`, `header_image`, `footer_image`, `chart` or `seal` to the engine. Nor does its makers' toolkit, PaddleX 3.8.0, by default: it keeps images as pictures, and has chart and seal recognition off. The other profiles are sent every picture.

Such a picture is **not read by choice**. That is no failure, and it does not make a parse `partial`. Its element keeps its type and box and is `succeeded` with empty `text`, and its [line in the Markdown](#figures-in-the-markdown) says that its content was not read. The [parse report](#the-parse-report) counts these pictures, and how many of them hold [print](#nothing-read-is-a-failure) that no other region reads.

- **What lies inside one is read.** Text, tables and formulas that layout detection finds in an unsent picture are elements of their own, as in a photographed page or a chart with a table in it.
- **A picture that is the page's content is sent after all:**
  - where no region of the page's body would be read (page numbers, running headers and footers, footnotes and side text are not its body, nor is a region on bare paper), as for a photographed letter with a page number under it;
  - an `image` of half of the page or more, where most of the print in it lies in no region that would be read, as for a photographed page on which only a line or two was found. It is read whole, and what was found inside it gives way, so that it is read once; a caption (below) and what sticks out (step 4 above) can come twice;
  - a chart or a seal of half of the page or more, with print that no other region reads and no region of the body read inside it, so that a table found in a chart stays a table.

  A picture sent so is read like any other region, so an empty answer for one with print is a `failed` element, and so is a request that fails. Where no print is seen on it, an empty answer is no failure, and the report counts it (`pictures_read_empty`).
- **A picture read as the page is no figure where paragraphs came back from it.** An `image` of half of the page or more, most of whose print nothing else reads, is an element of the type `other`, as a page read whole by one recogniser is, where at least half of the characters read in it, spaces aside, stand in lines of 25 or more and those lines hold 300 or more, and no caption (`figure_title` or `vision_footnote`) lies in it or right above or below it. Otherwise it stays a `figure`: a diagram's labels, a map's names or a slide's bullets are a figure's lettering. So a photographed page with little text, or only short lines, stays a `figure`, a very wordy slide can come out as text, and so can labels that the recogniser joins into one long line; a short letter can stay a `figure`. Either way every word read is in the result. The rule does not look at `--read-pictures`, and a chart, a seal or a smaller picture is always a `figure`.
- **A table found in a picture that is read as the page comes as text,** in the page's element. Where it sticks out of the picture and anything read on its own lies along that side (step 4 above), it is read as a table besides, and its amounts stand twice. A table found in a picture that is not sent stays a table.
- **A caption found in such a picture keeps its own reading** as well, so that the figure can be told by it: where the picture's text holds its words too, they come twice.
- **To send them all,** give `--read-pictures on` or set `AVIKALA_READ_PICTURES`: it reads the lettering in charts. What layout detection found inside a picture is then read with it, as for the other profiles. In the library it is `recognition.read_pictures`, and a label mapped in `layout.label_mappings` otherwise than the shipped table has it is read as that says.

So lettering in a figure that is less than half a page is not in the result, nor is that of a chart or a seal with a region read inside it; in an image of half a page or more it is in the result only where it is most of the print there. The Markdown names every such picture where it stands. A crop more than 200 times as long as it is wide, which the recogniser's image processor refuses, is padded with white before it is sent.

### Tables in OTSL

PaddleOCR-VL answers its table prompt in OTSL, a notation of one token for each cell, which [`otsl.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/otsl.py) turns into HTML with `colspan` and `rowspan`. It has no header cells. A cell's text is escaped, so that it can add no markup, but for `<sup>`, `<sub>`, `<s>`, `<strike>` and `<del>` tags that open and close in order: those [raise, lower or strike out](#a-tables-marks-and-line-breaks) the text, as in an HTML table. It is read strictly: an answer that is not one whole table (no table token, a row cut off, rows of different lengths, a merged cell that is not a rectangle, no text in any cell, or more than a [table's grid](table-check.md) is read to) is a failed element with that reason, and nothing is padded or cut.

The tokens reach the client with no request field and no engine flag, so the requests carry none. In the model's tokenizer they are not special tokens, so vLLM and SGLang, whose `skip_special_tokens` drops only those, keep them (checked by decoding them with Transformers 5.18.0 and 5.25.0 from the pinned tokenizer, not yet on a running engine). In the makers' GGUF file they are user-defined tokens, which llama.cpp writes out. The makers' toolkit sends `skip_special_tokens: false` for tables; if a real engine drops the tokens, every table fails with "it has no table token", and that field is what to send.

## Outcomes and exit codes

| Exit code | Outcome | What is written |
|---|---|---|
| 0 | `succeeded`: no element failed. A blank document is one, with no elements. | The result. |
| 3 | `partial`: at least one element failed and at least one that was sent was read. Or, with `--figures`, a picture, `figures.json` or the Markdown file's links could not be saved; or, with `--html` or `--docx`, a picture could not be put into the file. | The result, in which a failed element has `status` `failed`, a message and no text. |
| 1 | `failed`: the document was refused, or an element failed and nothing that was sent was read. | The code and a message on standard error, and no result. |
| 1 | The parse could not be made: the file could not be read or written, the weights are missing, the engine was not ready in time, or the local engine could not be started or stopped during the parse. | A message on standard error, and no result. |
| 130 | Stopped with Ctrl-C. | No result. With `--figures`, a stop while the pictures are saved leaves the result and the Markdown, which are written first. |
| 2 | A wrong command line or variable. | The usage and what is wrong, on standard error. |

The codes of a `failed` parse are the contract's: `document_too_large`, `unsupported_document_type`, `unreadable_document`, `too_many_pages` and `processing_failed`.

An element fails when its request to the engine fails, its answer is cut off by the token limit, or [nothing was read of ink](#nothing-read-is-a-failure), and only then. Any other fault ends the command with a traceback and is never reported as a failed region. A response that was cut off is not kept as text.

A region whose label mapping has `kind = None` is not sent to the recogniser and becomes a `succeeded` element with empty `text` (with the format `html` for a table and `latex` for a formula). That claims there was nothing to read, whatever the region holds, because `result.v1` has no way to say "not read". No label of the default table uses it. So do [pictures a recogniser is not sent](#pictures-a-recogniser-is-not-sent), which the report counts. The [Markdown says of each picture that its content was not read](#figures-in-the-markdown).

## A table's marks and line breaks

A table is reduced to its table tags, and what another tag leaves is a space, with two exceptions that keep a figure from becoming another.

**Raised, lowered and struck-out text keeps its tag.** Flattened, a power or a footnote's mark is part of the figure beside it: `10<sup>6</sup>` would read `106`, and `1,200<sup>2</sup>` `1,2002`. So a table keeps `<sup>`, `<sub>`, `<s>` and `<del>`, with no attributes, in the element's `text` and in the Markdown (`<strike>` is written `<s>`).

In the grid that `read_table` gives, which the table checks and the exports read, a cell **says the mark in its text**, `10^6`, `1,200^2`, `H_2O`, `~~850.00~~ 900.00`, and lists its pieces with how each is printed (`Cell.parts`). The same holds for a mark that a recogniser writes as LaTeX (`1,200$^{2}$`, `$10^{6}$`), as `~~` or as a raised or lowered Unicode character; the element's `text` keeps those as written. A formula that is more than marks, as `$1.2 \times 10^{-3}$`, stays as written in both. Such a notation is read inside one of those tags too, so that `<sup>a²</sup>` is said `^a^2` and `<s>10²</s>` `~~10^2~~`: no raised or lowered character is run into what stands before it.

No such text reads as a number. What a number may be read from is `Cell.figure`: the whole text where nothing is marked, what stands before a mark that **can only be a footnote's**, and nothing else. Such a mark is raised and is stars, daggers, `§`, `#`, or one letter `a` or `b`, alone or in brackets. A raised `c` may be cents, so it gives no figure. **The limit:** a raised `a` or `b` that is in truth a unit, as `b` for billion, is taken for a note; units are usually printed on the line, and these two are the commonest footnote letters.

**No cell with a raised or lowered digit has a figure.** A raised digit may be a note's number, a power, pence or tenths of a penny, and nothing in the cell says which. The cell keeps its text with the mark, `1,200^1`, so nothing is lost, and a total that would add it says that it is **not summed because of raised digits**: in the check's report, on standard error without `--unjudged`, and in an export's findings. Lowered and struck text, any other letter and a formula give no figure either. A heading or a label with a raised mark at its end is read without it, so `£000` with a note still heads its column. In a table that marks no header, a first row that holds a bare figure which a mark keeps from being read may be a heading, as a year with a note, or a value, as `45` with a raised digit or letter or beside a struck figure: it is not decided, and a total of that column that does not add up without it is left unjudged.

**Money is not a formula.** A closing dollar sign before a digit or a mark, or a space on one side only, makes none; and where a cell holds two amounts, a dollar sign is a printed character. No character of a cell is lost.

Not seen: a mark that the recogniser wrote as a plain character, `1,2002`; a lone `_{…}` outside a formula, which is taken for printed text; and in a Markdown table a mark written as `<sup/>`, which stays as written.

**A line break between two digits stays one.** Where a `<br>` or another tag that starts a new line stands between two digits, it is a line break in the element's `text` and in the Markdown: `12<br>500` is two numbers, not `12 500`. A browser shows a line break as a space, so the two look alike there.

## Nothing read is a failure

A failure is never told as empty text. So where something came back with nothing, the pipeline looks at the page image, and reports a failed element if there is ink that was not read:

- **An empty answer.** A region whose answer is empty, or only space, once normalised, and whose box has ink, is a `failed` element: "the recogniser's answer was empty, although there is ink to read". A figure, chart or seal, and the image of a page header or footer, need hold no lettering, so their empty text stands. A single-stage pipeline judges the whole page.
- **A page with no region.** A page on which layout detection finds no region, but which has ink, gets one `failed` element of type `other` over the whole page, with no `layout_label`: "layout detection found no region on this page, which has ink on it". The report counts it in `failures`, not in `regions`, with `attempts` 0.

A blank page is a clean success, as before. Nothing is asked again, and looking for ink changes no request.

**What counts as ink** depends on whether layout detection has found something there. Both rules are guards against a silent loss and not detectors of text. Each looks at the page image in grey at about 100 DPI, at dark ink on a light ground and light on a darker one.

**In a region**, something has been found, so little ink is enough: any mark as large as small print, unless it is a ruled line. A lone page number, a bullet, a formula's number or a single letter counts. So do marks that are not print, such as a speck, a punched hole, an empty checkbox, a dotted line to write on, the broken edge of a scan or the show-through of a sheet's other side. Those fail an element only where layout detection puts a region on them and the recogniser answers it with nothing.

**On a page with no region**, nothing says there is anything to read, so it asks for evidence of print: two marks of a letter's size and shape side by side on a line, or a word whose letters have run into one, in ink that stands well out from what is around it. One mark alone never counts, whatever it is. Nor do paper and its grain, a faint background or watermark, show-through, a shadow, fine specks, round spots, punched and binder holes, a staple, empty boxes and fields, ruled, dashed, dotted and perforated lines, empty tables and frames, crop and registration marks, corner ornaments, the dark edge a scanner leaves, or what reaches into a margin of 3% of each side. Where the two pull against each other it prefers not to fail a page with nothing to read, so such a page is told as blank, as before, when all it holds is:

- a single character on its own, or one character repeated, such as a page number `7` or `11`;
- pale or light print: grey lighter than about 150 of 255, orange, yellow, light blue, white on light grey, or black on a strong red or blue;
- print of 5 points and under, at times, grey print of 3 points, or a page number set between dashes;
- a short word that is underlined, of up to about five letters;
- print that reaches into the 3% margin;
- a photograph or a drawing with no lettering.

The other way, a drawing or a stain in several different pieces can count, as can irregular dirt where there is much of it, a hundred or more specks of a millimetre and over, and now and then a blot with a soft edge. Such a page is reported as failed.

Neither rule notices print that differs from its ground by less than about a fifth of the grey range, such as very pale grey or a colour as light as its ground.

The code is [`ink.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/ink.py).

### Print that no region covers

Layout detection scores what it finds, and drops what scores under the threshold of 0.3. Print in no region that is kept would be lost without a word, so on a page with kept regions it is read after all or marked. A page on which none is kept is judged as a whole, as above. Everything else that is decided about a page, which pictures are sent among it, looks at the kept regions alone.

**A dropped region is read after all** if it scored 0.1 or more, holds print that no kept region covers and shares little with the kept regions. A picture, a page number (`number`) and a formula's number (`formula_number`) are not taken back. What a kept region covers of one of its sides is cut off it first, and the box is drawn in to the print it holds; what a cut leaves lower than a line of that print is not read. Of two on the same print the better score wins. It is read as its label says and takes its place in the reading order, and the parse report counts it in `regions_rescued`.

- An answer of fewer than three letters or digits is not written, as a blot, a fleck or a mark of the hand is answered so: the region is then a `failed` element, with its box and its label, that says it was not read. So is a short real label such as `OK`. A table's tags do not count, and a LaTeX command in a formula counts as one character.
- What is taken back is often faint or handwritten, so its reading can be wrong in the ordinary way too: a digit of faint print, or the names in a pencil note.
- Where a region cuts through a line that its reading still holds, the line can come twice: with the region, and again from what is above or below the cut.
- Boxes are looked at, the best scored first, until they come to five times the page, as each look takes as long as its box is large. A page reaches this only with many large boxes over one another: print under the rest is then marked, not read.
- `--rescue off` turns this off, and `--rescue-score` raises the lowest score.

**What is still not covered is marked.** Print counts as covered where half of it or more lies in what is sent of a region, its box with the crop margin. Of what lies outside:

- **a line of print** is marked: a word whose letters run together, or three letters or more side by side. Not every short word is found so (see below);
- **in a region of text that was dropped for its score**, of 0.1 or more and of a kind that can be taken back, anything that could be a letter is marked, however little, as layout detection says there is text there. A lone outline, such as the square that ends a proof, and a lone solid bar, such as the edge of a frame, are not.

Each group of marks that stand together is a `failed` element of the type `other`, with no label and its own box, after the page's regions. A page with more than 8 such groups has one, around them all. The Markdown says it where it is rendered too, after the element's comment, as `[Print p1-7 on page 1: not read]`, or `[Print p1-7 on page 1: not read, in several places]`; so does the Markdown of a region whose short answer was not written. This regular expression, with the multiline flag, finds these lines, and recognised text that would be read as one gets a space after the bracket, as for [a figure's line](#figures-in-the-markdown):

```text
^\[Print (p[0-9]+-[0-9]+) on page ([0-9]+): (not read|not read, in several places)\]$
```

**The outcome.** A mark, or a region taken back and not read, makes a parse `partial` that would have succeeded: the command exits with 3, and a worker's job ends as `partial`. Neither ever makes a parse `failed`, which is decided by the kept regions alone. `result.v1` does not change, each being a failed element like any other.

**What is not marked:**

- where layout detection has nothing there at all: a word of one or two letters on its own, such as a page number; a short word in bold whose letters touch, such as `Due`; and a short amount in a thin monospaced face, such as `45.00`, which its point splits into two pairs;
- print turned on its side or stacked downwards, letters spaced very wide, and very large type, such as a word 200 pixels high, whose strokes are taken for ruled lines;
- pale print: on white paper, grey lighter than about 155 of 255 is silent, also inside a region that was dropped for its score;
- print in the margin of 3% of each side, and print that lies mostly inside a region, which is taken to have been read with it.

It is no detector of text the other way either: three or more irregular marks in a row can count as a line, and a stain or a speck in a region dropped for its score as a letter. On an old scan, a fleck, a crease, a torn edge or a shadow at the sheet's edge can be marked in this way. A clean page can be marked too where a box dropped for its score lies badly, over a ticked box, a filled radio button, the corners of a rounded frame or a short thick bar.

## A table that goes on over the page

Each page is read alone, so a later part of a long table that has no headings has only its own lines to say which column is which, and two that are seldom filled together, as money out and money in, can come back as one. So a table that **goes on** from the page before is sent with the headings of the page where they stand set above it, and that picture is read in place of the other ([#252](https://github.com/dahara-ai-labs/avikala/issues/252)). Its element is still the page's own table, in its own box, and the added row is taken out of its text again. The Markdown and the exports give each page's table as before: the parts are not joined into one.

**Whether it goes on is told from boxes and pictures**, without a model and before the later table is read, and in doubt it does not:

- on its page nothing but page headers, page numbers and side text stands before it, and after the table on the page before nothing but page footers, page numbers and side text: no title, caption or paragraph, and no [print that no region covers](#print-that-no-region-covers);
- the two tables' left edges are within 2 % of the page's width of one another, and their widths within 3 %;
- the columns that writing covers are as many, and at the same places;
- none of its first three lines is the headings again;
- the headings, set above, do not shrink what the recogniser is shown by more than 5 %, by the pixels its profile allows.

A page that is upside down is not looked for as such: where its columns lie has refused each one tried.

The headings are carried from the page where they stand, over any number of pages.

**The answer is taken only if** it is one table whose first row is those headings, with no amount or date among them, whose columns are as many as the first table's, whose next row is not the first table's own first line, and of which nothing but the added row goes when it is taken out. A table that repeats its headings in another layout, so that it is joined all the same, keeps them. Else the table is read by itself, as it would have been, and that page is sent twice. Headings are carried only from a first row that holds no amount or date and has a figure in the row under it, so not from two rows of headings.

**What it costs.** Where no table ends one page and another starts the next, nothing: no picture is looked at. Where they do, the two pictures are looked at, and the later one is sent at once: its answer waits for the first table's, so the two are read side by side as before. Once the first table has been read with no headings to carry, a later one is sent by itself.

**What it misses.** A later page without headings that is not recognised as going on, or whose reading with the headings is not taken, is read by itself: it can lose amounts, or have them under the wrong heading, without a mark. Among those not recognised: a later page whose columns are counted otherwise than the first table's, as where one of them has nothing, or nearly nothing, in it, ruled or not; a last page with only the totals; a table after which, or before which, a stamp or a note stands. And a table of the same shape without headings, right after another that is not the same table, is taken to go on from it: its text is still that of its own lines, as the added row is taken out.

The [parse report](#the-parse-report) lists, in `headings_carried`, each table sent with the headings of another, the element and page they stand on, and whether that answer is the one in the result (`used`). `result.v1` says nothing of it. It is on by default; a program that uses the library turns it off with `PipelineConfig(carry_headings=False)`, and the command has no flag for it. A single-stage pipeline cuts no table out and refuses the setting.

## A table that may have lost a column

A recogniser can leave a whole column out of a wide table and answer with a table of a regular shape. Nothing in the text shows it, and [the checks of a table](table-check.md) see it only where a total no longer adds up. So each table's picture is asked how many columns it shows, without a model: by its ruled lines, by the columns that writing covers, and by the pieces of writing in a line against the filled cells in a row. Where most of these see exactly one column more than the text has, and the ruled lines, if there are any, do not say otherwise, the table **may have lost a column**.

**This changes no element, nor the outcome or the exit code.** The table was read; it is only suspect. It is said:

- in the Markdown, by a line under the table, `[Table p1-3 on page 1: may have lost a column]`, which this regular expression finds with the multiline flag, and which recognised text cannot write:

  ```text
  ^\[Table (p[0-9]+-[0-9]+) on page ([0-9]+): may have lost a column\]$
  ```

- in an export to [Excel or CSV](export.md), in the table's status and as a finding of the kind *doubtful*;
- in the result's [`findings`](https://github.com/dahara-ai-labs/avikala/blob/main/contracts/README.md#findings-and-checks), with the check `lost_column`, the page and the table's element, while `checks` says that the check ran, so that no finding can be told from nobody having looked. A program that uses the library has both as `ParseOutcome.findings` and `ParseOutcome.checks`, and [the parse report](#the-parse-report) holds them too.

It names the table, not the column, as it cannot tell which one is missing.

**It is a guess, and both ways.** It finds many lost columns and not all of them, and now and then says it of a table that is whole. Two columns read as one are mostly not marked. A whole table without ruled lines can be marked where the cells of one column stand in two pieces, as a currency sign apart from its amount. **No finding is no proof that a table is whole.**

**What it does not look at, it says.** A table read with fewer than three rows or two columns, one that lies on its side, a picture too grainy or with too little writing, a table in a part that was not found as one, and a part that holds more than one table each have a finding of the kind `could_not_be_judged`, with the reason; the Markdown says nothing of them. Where nothing was read of a page, `checks` says that the check is `incomplete`; where a single-stage recogniser reads each page whole, or nothing at all was read, that it `could_not_run`; and why. [The rules](https://github.com/dahara-ai-labs/avikala/blob/main/contracts/README.md#findings-and-checks) are listed with the contract.

The code is [`table_columns.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/table_columns.py).

## A reading the recogniser was unsure of

With the default recogniser, a part that the reader itself was unsure of is marked ([#311](https://github.com/dahara-ai-labs/avikala/issues/311)). **It misses badly read print more often than not, single wrong letters, a wrong figure in a table, and most bad English handwriting. A part without a mark is not proven right.**

**Where it was confirmed.** With the local engine: llama.cpp with the weights `avikala setup` fetches. With another engine, such as vLLM on the [Modal target](modal.md) or one of your own, or with other weights, the numbers can differ: the check runs there too, and has not been confirmed there. The `glm-ocr` and `qwen3.5-4b` profiles ask for nothing and list no such check. There is no flag to turn it off; in the library, `RecognitionConfig(mark_unsure=False)` does, and the [benchmarks](benchmarks.md) run so.

A recogniser profile with `token_probabilities` asks the engine for the probability of each token it writes (`logprobs`, with `top_logprobs: 1`, the fewest that llama.cpp gives any for). Of each answer a few numbers are kept and no token: how many entries, the mean of their probabilities and of their logarithms, the lowest, and how many are under one half. Every entry counts, spaces, markup and the token that ends the answer among them. The element's `confidence` is not filled.

A part is unsure where the mean probability of its tokens is too low. Figures, pictures and formulas are not judged; a part cut off at the token limit is a failed element. A part that the check of the named language has marked has no second mark.

The check is `unsure_reading`, beside the result and never in an element:

| `rule` | Where | `reason` |
|---|---|---|
| `unsure_part` | An element | The reader was not sure of this part. Compare it with the page. |
| `several_unsure` | A page | The reader was not sure of 11 parts of this page, and only the first 10 are marked. Compare the whole page with what was read. |
| `mostly_unsure` | A page | The reader was not sure of much of this page. Compare what was read with the page. |
| `mostly_unsure` | The document | The reader was not sure of much of this document. Compare what was read with the document. |

Each is `doubtful`. A page has one finding and none for its parts where most of its text, by characters, was read unsurely, in at least 3 parts. With more than 10 unsure parts and not most of its text, the first 10 are marked as single parts are, and one finding for the page says how many there are. The document has one and nothing else where most of its text, and of most of its pages, was read unsurely. In the Markdown a part has a line under it (`[Print p1-2 on page 1: may be read wrongly]`, `Table` for a table), a footnote or side text says it in its marker, a page has a line above it (`[Page 1: much of its text may be read wrongly]` or `[Page 1: several of its parts may be read wrongly]`) and the document at its top (`[Text of the whole document: much of it may be read wrongly]`).

Where the check is not listed, or `could_not_run`, nothing is known of the reading: that is not the same as `done` with no finding. It is `could_not_run` where no probabilities came, and `incomplete` where they came for some parts alone, or past 1,000 findings. An engine that gives none, or gives them in another form, fails no parse. One that refuses the question, by 400, 403, 404, 422, 500 or 501, is sent the request once more without it, within the same `--overall-timeout` and the same four attempts; if that fails too, the part fails. Where that has been answered at once twice in one document, the engine is taken to refuse: the rest of the document is not asked, and the check says that it refused.

The code is [`certainty.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/certainty.py) and [`unsure_check.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/unsure_check.py).

## Figures in the Markdown

A reader of the Markdown alone, a person or a program that passes it to a language model, is told where a picture stands, so that the text around it is not read as the whole page. Each figure, chart and seal has a line in its place in the reading order, and its caption stays beside it. So has a picture of a page's header or footer (`header_image`, `footer_image`): a logo, but also a seal or a signature at the foot of a page. Its line says [where it stands, and nothing of its lettering](#pictures-of-headers-and-footers).

With no lettering read in it:

```text
[Figure p1-2 on page 1: content not read]
```

With lettering, which may be any number of paragraphs, a line before it and a line after it:

```text
[Chart p1-3 on page 1: content not read, the text that follows is its lettering]

Units shipped, 2031

[Chart p1-3 on page 1: end of its lettering]
```

Where reading it failed, the line stands with the comment of every failed element:

```text
<!-- element p2-1 failed -->
[Seal p2-1 on page 2: content not read, reading it failed]
```

- **The words.** `Figure`, `Chart` or `Seal` is the layout model's label (`image` is a `Figure`), `p1-3` is the element's `id` in the JSON and the number after `on page` is its `page`. A line holds nothing of the document.
- **Finding them.** This regular expression, with the multiline flag, finds every line and nothing else. It gives the kind, the ID, the page and what the line says:

```text
^\[(Figure|Chart|Seal) (p[0-9]+-[0-9]+) on page ([0-9]+): (content not read|content not read, the text that follows is its lettering|content not read, reading it failed|end of its lettering|content not read, in the header or footer|content not read, in the header or footer, its lettering is in the result, not here|content not read, in the header or footer, reading it failed)\](?:\([^()\s]*\))?$
```

  The optional part in parentheses is the link to [the saved picture](#saving-the-pictures), when pictures were asked for: the words stay the same, and a reader that drops links keeps them. A result's own `markdown` has none.
- **Recognised text is never one.** Where the page's own words would be read as a line, a space is added after the bracket (`[ Chart p1-9 on page 1…`), wherever they are: in a paragraph, a table, a formula or a code block. It is judged by what comes out: what a renderer or a conversion to plain text shows, with character references and backslash escapes decoded, marks of emphasis and code gone, and full-width forms, unusual spaces and characters of no width made plain. What looks like a tag or a comment is judged both ways: shown, as a code block shows it, and gone, as in HTML. This changes the Markdown only. The element's `text` is as it was read, and the parse report counts the places as `figure_line_lookalikes`. Not covered: letters of another script that look like these, and what a math renderer draws.
- **Every figure is named, however small.** A document with many icons gets a line for each.

### Pictures of headers and footers

The lettering of the pictures of headers and footers is left out of the Markdown: it is in the result, in the element's `text`. Their words are [written once](#running-headers-and-footers). The picture itself has one line, so a logo that repeats has a line on each page. A stamp or a seal at the foot of a page that reads "APPROVED" is named where it stands, and its words are in the JSON and not in the Markdown.

```text
[Figure p1-8 on page 1: content not read, in the header or footer]
[Figure p1-8 on page 1: content not read, in the header or footer, its lettering is in the result, not here]
<!-- element p1-8 failed -->
[Figure p1-8 on page 1: content not read, in the header or footer, reading it failed]
```

The first is a picture in which no lettering was read, or that was not sent to the recogniser. These are elements with the label `header_image` or `footer_image`. A profile that maps one of these labels to a type of the body has it read as that type, words and all.

A page read as one picture is an element of type `other` once text comes back for it, and is no figure. A single-stage pipeline detects no layout, and names no figure.

The Markdown stays a function of the result's elements alone, so it can be written again from a saved `result.v1`, with `avikala.pipeline.markdown.to_markdown`.

## Running headers and footers

A letterhead, an address at a page's foot or a carried total is often labelled a header or footer. So a **header or footer is written** where it stands in the reading order, and **left out only if a header or footer of an earlier page is written with the same words at the same height**. A letterhead on ten pages is there once. **Page numbers are always left out.**

- **The same words** are the text as it is, with each run of space counted as one: every letter, digit, sign, punctuation mark and capital counts, so `A-` is not `A` and `(500)` is not `500`.
- **The page's own number does not count** in two cases only: right after a word for a page or a sheet in English, Hindi or Bengali, where a space, a `|`, the end or `/` and a total follows it (`Page 3`, `Sheet 3/12`, `पृष्ठ ३`, `পৃষ্ঠা ৩`, but not `Page 3-4` nor `Sheet 3½`), and where the whole header or footer is that number, with dashes around it or a total after it (`- 3 -`, `3 of 12`). Any other number counts, so `Copy 2 of 3` and `Carried forward 13,150.00` are written.
- **The same height** is the middle of the box within 2 % of the page's height.
- **It cuts no sentence that runs over a page.** A header or footer never stands between the text of one page and the text of the next, not even after a full stop, as a reader can write one that the page does not have. It waits until the paragraph before it has ended and the text after it is on the same page, or stands at the end. So the foot of one page often comes after the first paragraph of the next. It keeps its place where no paragraph or list is before it, or no text after it, and where a table, a figure or a caption is directly before it and one of these, a heading or nothing directly after it, as between the pages of a long statement.
- **Where in doubt, it is written.** A head such as `Annual report | 3` or `Page no. 3` is written on each page, as is a repeat that is read a little differently or stands elsewhere. The Markdown of one page (`page_markdown`) has all of its headers and footers, as does a document of one page.
- **A header or footer that [was not read](#outcomes-and-exit-codes)** has the comment of every failed element, and no words, so it leaves no other out.
- The words are written as the body's are, with no marker. All headers and footers, repeats too, are elements of the result.

## Footnotes and side text in the Markdown

Page numbers, and [repeated headers and footers](#running-headers-and-footers), are left out of the Markdown. **Footnotes** (the layout label `footnote`) and **side text** (`aside_text`, text beside the body, such as a stamp down the margin) are not: they stand after the body of their page, before its footer, in reading order, each with a marker before it that says what it is.

```text
A page is read by first finding its regions.

[Side text p1-4 on page 1] Preprint, not reviewed

[Footnote p1-6 on page 1] 1. Measured on one machine.
```

- **The marker** is `Footnote` or `Side text`, the element's `id` in the JSON and its page. It is all that is added: what follows was read of the page. The note under a table or figure (`vision_footnote`) stays where it stands in the body, with no marker.
- **Finding them.** This regular expression, with the multiline flag, finds every marker. It gives the kind, the ID, the page and, where the marker says something of the note, what:

```text
^\[(Footnote|Side text) (p[0-9]+-[0-9]+) on page ([0-9]+)(?:: (not read|in another script, may be misread|may be read wrongly))?\](?: |$)
```

- **A note is one paragraph on one line.** The lines it was read in are joined with a space, so that none of them can turn the marker into a heading or start a list, a quote or a table: a `---`, `##`, `1.`, `-` or `>` that was printed stays text. The element's `text` keeps its lines. A note that is a table, a formula or code stands after its marker, a blank line between.
- **A note that [was not read](#outcomes-and-exit-codes)** has the comment of every failed element and, under it, a line that a reader who sees no comment can see:

```text
<!-- element p2-5 failed -->
[Footnote p2-5 on page 2: not read]
```

  Where the note is a mark of [print that no region covers](#print-that-no-region-covers), the line of that print stands instead.

- **A note that came back in another script** than the [named language's](#naming-the-language-of-a-document) says so in its marker, `[Footnote p1-4 on page 1: in another script, may be misread]`, and has no line beside it.

- **A sentence that runs on over the page is not cut.** Where the last paragraph of a page's body does not end as a sentence does, and the next page's body starts with a paragraph, the page's notes wait until after that paragraph. Figures, captions, tables and formulas between the two do not count. **It is a guess** from how the paragraph ends: a line that ends a page without a full stop, such as a signature, moves the notes one paragraph down, and a sentence that stops at an abbreviation's full stop at the foot of a page is taken to end there. **They wait no longer than that:** a page's notes always come before the next page's, so a sentence that runs over a whole page is cut after it. [A header or footer](#running-headers-and-footers) waits longer. The Markdown of one page (`page_markdown`) has that page's notes at its end.
- **They are not Markdown footnotes** (`[^1]`): the mark in the body and the note are not matched.
- Recognised text is never a marker: text of the page that imitates one gets a space after its bracket, as with [a figure's line](#figures-in-the-markdown), so that no page can forge it.

## Saving the pictures

The pictures are saved only when asked for, one PNG for each figure that has a line:

```sh
uv run avikala parse document.pdf --engine-url "$ENGINE_URL" --model "$MODEL" \
  --profile glm-ocr --markdown result.md --figures pictures
```

- **What is cut.** Each figure's box, from a fresh rendering of its page at the parse's resolution, turned as the page is shown. A picture of more than 4,000,000 pixels is scaled down (an A4 page at 200 DPI has fewer).
- **Names** are the page's number and the element's position, `p1-2.png`: nothing of the document is in them.
- **The folder** is new, or holds no figures of an earlier parse. One that does is refused before the document is read, and so is a symbolic link that points at nothing. No file in it is written over, and a picture or `figures.json` is written whole or not at all. `--output` and `--markdown` may be in the folder; one that names the folder itself, its `figures.json` or a name a picture can have (`p1-2.png`) is refused before the document is read.
- **The order.** The result and the Markdown, still without links, are written first, the pictures after, and the Markdown file again with the links. So what goes wrong with a picture does not cost the parse.
- **`figures.json`**, in the folder, ties each file to its `element_id`, `page`, `bounding_box`, `kind` (`figure`, `chart` or `seal`), `caption_element_id` (the caption just before or after it in the reading order, the nearer of two, or `null`), `width`, `height` and `scaled_down`. The pictures of headers and footers are saved with the others, as they have lines. `not_saved` lists each figure that has no file and why.
- **The links.** The file that `--markdown` writes links each figure's line to its picture, by a path from that file, percent-encoded, with symbolic links followed. A pipe, a device or `/dev/stdout` gets the Markdown once, without links, and standard error says so. The JSON result and its `markdown` are as without `--figures`: `result.v1` has no field for a file, so `figures.json` is what ties the pictures to the elements.
- **Limits.** A page has at most 100 pictures. A document has at most 2,000, and they take at most 1,000,000,000 bytes together; the figures past a limit are in `not_saved`.
- **A picture that cannot be saved** is named on standard error and in `not_saved`, and the command exits with 3. It also exits with 3 if `figures.json` cannot be written, or the links cannot be put into the Markdown file, which then keeps the Markdown without them.
- **Colours.** A picture is RGB. It keeps the document image's colour profile only if that is an RGB one.

A single-stage pipeline finds no figure and refuses `--figures`. From Python:

```python
from pathlib import Path

from avikala.pipeline.figure_files import figure_links, save_figures
from avikala.pipeline.markdown import to_markdown

figures = save_figures(document_bytes, result, Path("pictures"))
links = figure_links(figures, Path("pictures"), Path("result.md"))
Path("result.md").write_text(to_markdown(result.elements, links), encoding="utf-8")
```

`save_figures` takes the parse's `DocumentConfig` if it was not the default. A caller with less room or less time can hold it to `max_bytes` together and to `max_seconds`, as the app does for its downloads: once the time is up no page is drawn and no picture cut, and what either limit leaves out is in `not_saved` with why. The command takes no such limits. The job API, stored jobs, and limits on size and age there are not covered: the pictures are of the library and the command only.

## The kind of a document

`avikala kind` says what kind of **document** each result is of, to help sort them:

```sh
avikala setup --kind
avikala kind invoice.json letter.json
```

```text
invoice.json: invoice (0.97)
letter.json: not known (0.41)
```

A parse that fails leaves an earlier result file where it is, so look that the file you name is of this reading.

It asks Kev-4B, a small **decision model**, which `setup --kind` downloads: 3.03 GB (Apache-2.0), and the engine if it is not there. Nothing of it is fetched, started or asked unless you ask for it. It runs where [the local engine does](#where-it-runs), with 8 GB of memory or more, and takes several gigabytes of memory while it runs. However many results you name, the engine is started once. The text stays on your computer: it goes to that engine alone.

It does not run beside another engine that Avikala started: while a document is being read, while the app keeps the engine it has read with, or while another `avikala kind` runs, `kind` says that another engine is running and ends; and while `kind` runs, `parse` says the same. An engine you started yourself, and gave with `--engine-url`, is not counted.

| Kind | What it covers |
|---|---|
| `invoice` | an invoice, a bill, a cash memo or a payment receipt |
| `statement` | a statement of a bank or card account, with movements and balances |
| `legal` | a contract, agreement, deed, insurance policy, affidavit, law, regulation or court order |
| `letter` | a letter or a notice, such as a circular, a memo or a public notice |
| `form` | a form, blank or filled in |
| `certificate` | a certificate or an identity paper |
| `report` | a report of findings or of a period's work |
| `paper` | a scientific article |
| `slides` | a presentation slide |
| `manual` | instructions for use, a user guide or a handbook of procedures |
| `other` | anything else, such as a quotation, a payslip, an exam paper or a newspaper |
| `not_known` | the model was not sure enough |

It answers from the first page's text: the first 3,000 characters of the result's Markdown, which can end part way down a page or reach into the next. A kind is given from a probability of 0.60; below that the answer is not known. A result of which hardly any text was read, fewer than ten letters, is not asked about: it is not known, with no probability. It is a help for sorting and no proof: a kind can be wrong, and a document's text can be written to sway its own label, though no other.

The model was made for English and also answers for Hindi and Bengali text; try it on your own papers first.

It often answers `not_known`: a filter for one kind should look at those too.

`--json` writes a list with, for each file, `file` (its name as you gave it), `document_kind` (always there, `not_known` included), the `probability` of the likeliest kind (`null` where the model gave none), `by` (`model`) and a `version`, which changes when the model, the engine's build or settings, the question or the limit does, so that an answer you kept can be told from one of today. If the engine fails part way, the list holds the answers there are, and the exit status is 1.

In Python:

```python
from pathlib import Path

from avikala.document_kind import document_kinds
from avikala.result import Result

results = [Result.model_validate_json(Path("invoice.json").read_bytes())]
for answer in document_kinds(results):
    print(answer.document_kind, answer.probability)
```

## The parse report

`--report` writes one line of JSON to standard error, for a failed parse too, ahead of its error. It holds the package version, the profile, the layout model's revision (`null` if the layout model did not run), the configuration with secrets removed, the seconds spent in each stage, the counts of pages, regions, requests and retries, the pictures not read by choice (`pictures_not_read`), those of them with print that nothing else read (`pictures_not_read_with_print`), the pictures read as the page's content that came back empty with no print seen on them (`pictures_read_empty`), each failed element and why, [the tables sent with the headings of an earlier page](#a-table-that-goes-on-over-the-page) (`headings_carried`), [what the checks found and which of them ran](#a-table-that-may-have-lost-a-column) (`findings`, `checks`), the count of [places changed so that they cannot pass for a figure's line](#figures-in-the-markdown), the count of [places where what is not seen was written so that it shows](#what-the-markdown-is-safe-against) (`unseen_characters_shown`), and each page's triage signals. It holds no text of the document. The stages run side by side, so their sum can be more than the total. No report is written when no parse was made, as when the file cannot be read, the weights are missing or the engine was not ready in time.

## Watching a parse

A program that uses the library can be told what is read as it is read, to show pages before the document is finished. It gives `parse` an **observer**, a function that is called with each event:

```python
from avikala.pipeline.events import ElementDone, ParseEvent


def observer(event: ParseEvent) -> None:
    if isinstance(event, ElementDone):
        print(event.id, event.status)


outcome = await pipeline.parse(data, observer=observer)
```

The command, the worker and the targets give none. The events are frozen values, in [`events.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/events.py), and their fields are named as in `result.v1`:

| Event | When | What it holds |
|---|---|---|
| `DocumentOpened` | Once, when the document has passed its checks. | `pages`: each page's number, size and unit. |
| `PageLaidOut` | When a page's regions are found and cut out, before any of them is read. | `page`, and `elements`: every element the page will have, in reading order, each with its `id`, `page`, `type`, `layout_label` and `bounding_box`. |
| `ElementDone` | When an element is read, has failed, or is one that is not sent. | The same fields, and `status`, `text`, `text_format` and `error`. |
| `PageDone` | When every element of the page is done. | `page`. |

**The order.** `DocumentOpened` comes first. Each page is laid out once, then each element it lists is done once, then the page is done once. Pages are read side by side, so their events come between one another, a later page can be done before an earlier one, and the elements of a page are done in any order. In a two-stage pipeline a blank page is laid out with no element, and a page on which [layout detection found no region](#nothing-read-is-a-failure), and which has ink, with the one element over the whole page, which is then done as failed. A single-stage pipeline lays out every page, a blank one too, with one element over the whole page.

**What is told stays true.** An element is told once everything that can change it has happened, the look for ink among it, so it is the element of the result, field by field. So is what `PageLaidOut` said of it, but for the `type`: the type told at layout is provisional, and the one in `ElementDone` holds. So it is for a photographed page, a [picture read as the page](#pictures-a-recogniser-is-not-sent): what it is depends on what was read in it, so it is laid out as a `figure` and done as `other` where text came back. One field is left out: `reading_order` counts across pages, and is not known until every page before has been laid out. It is the element's place when the elements of all pages are put one after another, in page order, each page's as `PageLaidOut` lists them. The result's `markdown` is made at the end and is not told.

**How it ends.** `parse` returning or raising is the end; no event says so, and none comes after it.

- A refused document tells nothing.
- A parse that fails part-way, as on a page that cannot be rendered, leaves pages that were never laid out or never done.
- A parse in which nothing could be read is `failed` and has no result, although every element was told: as failed, but for one that is not sent to the recogniser, which is told as `succeeded` with empty `text`.
- Once the parse is asked to stop, by cancelling its task or by a time limit around it, nothing more is told. What was told before stays true.

**The observer's side.** It is called on the event loop, one event at a time, and never from another thread. It is an ordinary function, not an `async` one, and it has to return at once: while it runs, no request is sent or answered and no page moves on, and the time it takes counts against [the time limits of the requests](#configuration) and in the report's total. Whatever can block, such as writing to a pipe or a disk, it hands to a queue. It is given copies of what was found, and cannot change the result through them. Whatever it raises, a cancellation among it, ends the parse: no further request is sent, `parse` raises that same object, also if something else failed meanwhile, and the observer is not called again. An event's representation leaves the text of the document out, but the `text` field holds it, so what an observer logs is its own care.

## Tables as a grid, and their checks

Checking tables is a step of its own over a finished result, not part of a parse: [`avikala check`](table-check.md), or from Python. An export or a financial check reads a result's tables with the same functions, so that all read a cell alike.

```python
from avikala.pipeline.table_check import check_result
from avikala.pipeline.tables import column_reading, tables_of

report = check_result(result)  # a avikala.result.Result

for found in tables_of(result):
    if found.table is not None:
        for number in range(found.table.column_count):
            column = column_reading(found.table, number)
```

| Function | Gives |
|---|---|
| `tables.tables_of(result)` | An `ElementTable` for each element that is a table or holds one, in reading order: the `element` (its `id`, `page` and `bounding_box`) and its `table`, `None` if it was not read. A table is an element of type `table`, or one of HTML that starts with a table's tag. |
| `table_grid.read_table(text, text_format)` | The `Table` of an HTML or Markdown text, or `None`. |
| `tables.column_reading(table, column)` | The `Column`: what one column holds, read as numbers. |
| `tables.heading_rows(table)` | How many rows at the top head the columns. |
| `numbers.read_number(text)` | A `Number`, an `Ambiguous` one, or `None`. |
| `numbers.decimal_mark_of(table, columns)` | `.` or `,` if the numbers of those columns show which is the decimal mark. |
| `table_check.check_result(result)`, `check_table(table)` | The findings and totals, for a result or one table. |

Rows and columns of a table count from 0, and those of a finding or a total from 1. None of these raises for what a table holds.

### A table

`table_grid.Table` is its `cells`, `row_count`, `column_count`, `header_rows`, `caption` and `left_out`, the pieces of the element's text that are in none of these. A cell has its `row`, `column`, `row_span`, `column_span`, its `text` as read and whether it is a `header`. `at(row, column)` gives the cell that covers a place and `grid()` the whole of it; no two cells cover one place. A span that would have, or that runs past the last row, is cut and its row listed in `clipped` or `overhanging`.

### A number, and a column

A `Number` has its `value` (a `Decimal`, as written: `12 %` is 12), `places`, `percent`, `currency` (the sign or code, or empty) and `marker` (`CR` or `DR`, which does not sign the value). An `Ambiguous` one has the two readings, `grouped` and `decimal`, and its `mark`.

| A column's field | |
|---|---|
| `heading` | The texts of the heading rows over it. |
| `cells` | Each cell that starts in it below the headings: `row`, `text`, `certainty` and `number`. |
| `certainty` | `certain`, `ambiguous` (its mark or its unit is not settled, or it is one number only by a guess, as `12 500` or `(1)` with nothing in the column to bear it out: `tables.unproven`), `not_a_number` or `blank`. There is a `number` only for `certain`: **write anything else as text.** |
| `decimal_mark` | `.` or `,` if the column settles it. |
| `currency` | The sign or code written with the numbers, or else in the heading; empty if none, `None` if several. |
| `percent` | Whether the numbers are all percentages. |
| `scale` | What the heading or the caption says to multiply the values by: `1`, `1000`, `1000000` and so on, as for *in thousands*, `€m` or `₹ Cr`; `None` if they say something that is not understood. The values are as written, not multiplied. |

### The report

It holds `tables` (how many were checked), `not_read` (the IDs of the elements that hold a table that was not), `findings` and `totals`. Each entry has its `element_id`, `page` and `bounding_box`.

| A finding's field | |
|---|---|
| `reason` | The kind: `total_does_not_add_up`, `row_length`, `header_mismatch`, `cut_off`, `span_overlap` or `two_numbers`. |
| `rows`, `columns` | Where; `columns` is empty for a finding about a row. |
| `message` | The sentence. It quotes no words of the document. |
| `expected`, `found` | What would be right, and what is there. |

| A stated total's field | |
|---|---|
| `answer` | `holds`, `does_not_hold` (also a finding) or `not_judged`. |
| `sums` | `rows` for a total of values above or below it, `columns` for one of values beside it. |
| `row`, `column` | The cell that states it. |
| `stated`, `sum` | Plain decimal numbers as text; `sum` is `null` if nothing was added. `stated` is `null` where the total's own cell has raised or lowered digits. |
| `stated_text` | The text of that cell, where `stated` is `null`; else `null`. |
| `added` | The rows, or columns, of the values in `sum`. |
| `why`, `why_not` | Why it was not judged, as a code of `table_check.Why` and as a sentence; `null` otherwise. |

The command's JSON leaves out the totals that are `not_judged` unless `--unjudged` is given, but for those not summed because of raised digits. None of this is part of `result.v1` or of a target's contract.

The same tables and findings are written to a spreadsheet by [`avikala tables`](export.md).

## What the Markdown is safe against

Recognised text is untrusted: it is whatever was on the page. In the document's `markdown` it cannot add raw HTML or a link to it. `<` and the brackets of link syntax are escaped (inside math a space is added instead, which LaTeX ignores; [which text is math](#which-text-is-math) is below), and a code block's fence is longer than any run of backticks in it. In a list item, a sign at the start of a line that a renderer would take for its own, as of `- 5,000`, `+ 12 %`, `1999. A year` or `> 40`, has a backslash before it, so that it is shown. In other text that did not come as Markdown, `>` and a heading's `#` at the start of a line have one, and `-`, `+` and `*` where a figure or a currency follows: `- item` stays an item. Inside math nothing is added. The only raw HTML is a table made of nothing but table tags, and the comment `<!-- element <id> failed -->` that stands for a failed element. Nor can it [imitate the line of a figure](#figures-in-the-markdown). Page numbers and [repeated headers and footers](#running-headers-and-footers) are left out, and those that are written are escaped as the body is; [footnotes and side text](#footnotes-and-side-text-in-the-markdown) stand after their page's body, escaped as the body is, and nor can the page's own words imitate their markers. Of a header's or footer's pictures only their lines are there. They are still elements of the result.

**What is not seen is written so that it shows.** Some characters are not seen where text is shown, or change the order in which the text around them is shown, while a program still reads them: control characters other than the tab and the ends of lines, format characters such as those of no width and of the direction of text, and tags. The `markdown` writes each by its number, as `⟨U+202E⟩`, wherever it stands, code and math included. A character reference to one is shown as it is printed: `&rlm;` is written `&amp;rlm;`, or, in math, `& rlm;`; in a code block a reference is shown as written anyway. Between backticks in a paragraph a renderer decodes no reference, so what is shown there is `&amp;rlm;`. In a table that a recogniser answers as HTML, a reference is read as its character before the Markdown is written, so `&rlm;` there comes as `⟨U+200F⟩`. The joiners U+200C and U+200D, which words of Hindi, Bengali and many other languages are written with, stay, as do the signs of Arabic writing that are format characters, the tags that write the flags of England, Scotland and Wales, and U+180E between two Mongolian letters. The marks of direction (U+200E, U+200F, U+061C) are written by number too, in text written from right to left as well. This changes the Markdown only. The element's `text` is as it was read, and the parse report counts the places as `unseen_characters_shown`.

It is **not** safe against:

- an element's own `text`, which is what was recognised and is for you to escape before rendering it;
- characters that show as nothing and are neither control nor format characters, such as variation selectors and the combining grapheme joiner;
- a bare URL that your renderer turns into a link by itself;
- the commands with which a math renderer makes links.

In a table that a recogniser answers as HTML, a numbered character reference of more than 640 digits is kept as text; elsewhere any number of leading zeros reads the same. The module's [docstring](https://github.com/dahara-ai-labs/avikala/blob/main/core/src/avikala/pipeline/markdown.py) lists what is shown as text rather than as recognised.

### Which text is math

A formula element is a `$$` block. In other text a math span is kept as math: `\(…\)`, `\[…\]`, `$$…$$`, and two kinds of single-dollar span.

| Written | Read as | The rule |
|---|---|---|
| `$a < b$` | math | No space just inside either dollar, and no digit after the closing one, as in pandoc's [`tex_math_dollars`](https://pandoc.org/MANUAL.html#extension-tex_math_dollars). |
| `$ a < b $` | math | A space or tab just inside both dollars, on one line. Neither dollar is half of a `$$`, and the closing one is before no digit and does not open a span of the first kind. |
| `$5 and $10` | text | The second dollar has a space before it and none after it. |
| `$ 5 and $ 10` | text | A spaced span does not run from one amount, a dollar, a space and a digit, to another. |
| `$ a < b$` | text | A space on one side only. |

Dollars pair in the order they are read, so a stray `$` before a spaced span can take its opening dollar, and the span is then escaped as text. Renderers differ on the spaced kind: pandoc and [markdown-it-texmath](https://github.com/goessner/markdown-it-texmath) do not read it as math, [mdit-py-plugins' dollarmath](https://mdit-py-plugins.readthedocs.io/en/latest/) does by default, and the math tests of olmOCR-bench take whatever is between two dollars. Reading a span as math changes only how its `<` and link brackets are made safe, never whether they are.

The same spans are math when an element's text is normalised: no rule that removes a recogniser's markup alters one. A `**…**` pair in prose between two dollars that read as a span is therefore kept.

## ONNX Runtime's telemetry

ONNX Runtime's official builds send telemetry to Microsoft by default, and only `ORT_DISABLE_TELEMETRY=1`, set before ONNX Runtime starts, stops it. The layout adapter sets it before it imports ONNX Runtime, which covers the command. A process that imported ONNX Runtime first can only be warned. So every image of a **target** sets `ORT_DISABLE_TELEMETRY=1` in its environment, as the API's, the worker's and [the Modal target's](modal.md#the-modal-target) do. A program that uses the library beside other users of ONNX Runtime should set it too. See [ADR 0007](adr/0007-layout-detection-on-onnx-runtime.md).

In the repository, the layout adapter is the only module that imports ONNX Runtime, and the test session sets the variable; [a test](https://github.com/dahara-ai-labs/avikala/blob/main/core/tests/test_onnx_runtime_imports.py) fails on an import elsewhere in the project's Python files, code kept in a string included, and imports what each command that runs the pipeline imports, in a fresh process. The scan cannot see a module run with `-m`, a command in a shell string, or what the `justfile` and the workflows run, which are not Python files. No test sees a one-off command: before one such as `python -c "import onnxruntime"`, set the variable. To read the installed version, `importlib.metadata.version("onnxruntime")` imports nothing.

## What the simulator can and cannot show

The [simulator](simulator.md) answers with what it was sent: each element's text is the data URL of its region's image and the prompt, not the words on the page.

**It shows** that a document goes through every step to a schema-valid result, that each region's image reaches the engine and the answer reaches its own element, and that failures, limits and retries are handled. The end-to-end tests are [`test_parse_simulator.py`](https://github.com/dahara-ai-labs/avikala/blob/main/core/tests/test_parse_simulator.py).

**It cannot show** recognition quality, speed or cost, or that an engine could read what it was sent: it does not decode images. Its echo is as long as the image sent, so at a profile's token limit the echo of a large image, such as a whole page in a single-stage pipeline, is cut off and its element fails. Pass a high `--max-tokens`, as the example above does. That says nothing about how often a real recogniser is cut off.
