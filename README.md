<p align="center">
  <picture>
    <source media="(max-width: 640px) and (prefers-color-scheme: dark)" srcset="docs/assets/hero-narrow-dark.svg">
    <source media="(max-width: 640px)" srcset="docs/assets/hero-narrow-light.svg">
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
    <img alt="Avikala, अविकल: Reads your documents, and says what it could not read. अविकल: Sanskrit for whole, with nothing missing. That is the aim. The logo's one shape, a ring and a stem, is the a of avikala and, hung from a line, the व of अविकल. An animated page is scanned, its regions are outlined, and Markdown and JSON come out; one region is marked as not read." src="docs/assets/hero-light.svg" width="100%">
  </picture>
</p>

<p align="center">
  <a href="#01--in-one-minute">In one minute</a> ·
  <a href="#02--use-it-yourself">Use it yourself</a> ·
  <a href="#03--what-it-cannot-do-yet">What it cannot do yet</a> ·
  <a href="#04--what-comes-out">What comes out</a> ·
  <a href="#05--how-it-reads">How it reads</a> ·
  <a href="#06--on-your-own-servers">Servers</a> ·
  <a href="#07--where-it-comes-from">Where it comes from</a> ·
  <a href="#08--what-is-measured">Measured</a> ·
  <a href="#09--status">Status</a> ·
  <a href="#10--the-stack">Stack</a> ·
  <a href="#11--contributing">Contributing</a>
</p>

**Avikala reads PDFs, scans and pictures of pages on your own computer, and says what it could not read.** You get Markdown, a structured result with the place of everything on the page, and the tables as an Excel file. Use it as an app, a command, a tool for an AI assistant, a Python library, or a service on your own servers. It is free and open source, and reads with small open-weight models.

**For engineers:** a self-hosted document reader with a Rust API, a crash-safe queue and Kubernetes autoscaling, that marks the parts it knows it could not read. [Section 06](#06--on-your-own-servers) says what of this has been shown, and what has not.

*Avikala* (अविकल) is Sanskrit for *whole, with nothing missing*. That is the aim, not a claim: [section 03](#03--what-it-cannot-do-yet) says where it falls short.

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/assets/recordings/app-reading-still-dark.webp">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/recordings/app-reading-still-light.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/recordings/app-reading-dark.webp">
  <img alt="The app in a browser. A made-up two-page invoice is dropped on the page. Its first page appears on the left, the parts found on it are outlined, and the text and a table fill in on the right. A mark then says that the printed total does not add up, and ties the row to its place on the page." src="docs/assets/recordings/app-reading-light.webp" width="100%">
</picture>

<sub>The app reading a made-up invoice on an Apple M6; the reading is played back faster than it ran. The invoice's own total is wrong, so the mark is right. [How this was recorded](docs/assets/README.md).</sub>

> **Version 0.9.0 is early software**, before 1.0. Commands, settings and the app can still change. No accuracy or reading speed has been published yet, so look at what it gives you before you rely on it.

---

## 01 · In one minute

<table>
<tr>
<th width="33%" align="left">What it does</th>
<th width="33%" align="left">Who it is for</th>
<th width="33%" align="left">What it holds itself to</th>
</tr>
<tr>
<td valign="top">

Reads a PDF, PNG or JPEG: text, tables, formulas, headings, in reading order. It writes **Markdown**, a **result** in JSON with each piece's type, page, place and status, the tables as **Excel** or CSV, and the whole document as **HTML** or **Word**.

</td>
<td valign="top">

**People** with documents they do not want to upload anywhere. **Developers** who feed documents to a search index, a language model or a spreadsheet. **Teams** who want to run document reading on servers of their own.

</td>
<td valign="top">

A part it knows it could not read is **named where it stands**, never passed off as empty. Documents go to **no one's server** unless you name one. Every figure it publishes is **measured**, with the hardware and the command.

</td>
</tr>
</table>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/named-dark.svg">
  <img alt="Figure 1, what was not read is named. On the left a made-up page with a paragraph, a chart, a smudged paragraph and a note in the margin. On the right the Markdown written for it, part by part. p1-1: Deliveries rose in the spring, mostly to the two northern depots. The chart below shows them month by month.; p1-2: [Chart p1-2 on page 1: content not read]; p1-3: &lt;!-- element p1-3 failed --&gt;; p1-4: &lt;!-- element p1-4 failed --&gt; [Print p1-4 on page 1: not read]. Below: the command then exits with 3, so a script notices too." src="docs/assets/named-light.svg" width="100%">
</picture>

Text can look complete and have a gap in it. In Avikala's Markdown, a gap that it noticed looks like this:

```text
[Chart p1-2 on page 1: content not read]

<!-- element p1-3 failed -->

<!-- element p1-4 failed -->

[Print p1-4 on page 1: not read]
```

- **A picture, chart or seal** has a line where it stands.
- **A part whose reading failed** is marked, with the reason in the result.
- **Print that the layout step passed over** is read after all, or marked.
- **A table that may have lost a column** has a line under it. This is a guess, and it [misses some](#03--what-it-cannot-do-yet).
- **A table's total that does not add up** is pointed out by `avikala check`, in the Excel file and in the app.

It cannot notice everything. A word read wrongly looks like a word read rightly, and [some print is missed without a mark](docs/pipeline.md#print-that-no-region-covers).

---

## 02 · Use it yourself

| You want to | Take | You need | Download |
|---|---|---|---|
| Drop in a document and look | [**(a)** the app](#a--the-app) | An Apple-silicon Mac, or [an engine you run](#not-on-an-apple-silicon-mac) | 1.97 GB, once |
| Turn files into Markdown, JSON, Excel, Word or a web page | [**(b)** the command](#b--the-command) | An Apple-silicon Mac, or [an engine you run](#not-on-an-apple-silicon-mac) | 1.97 GB, once |
| Let an AI assistant read your files | [**(c)** the MCP tool](#c--an-ai-assistant-by-mcp) | The same, and a client that speaks MCP | the same files |
| Use your documents in a LangChain application | [**(d)** the LangChain loader](#d--langchain) | Python 3.12, and an Apple-silicon Mac or your own server | the same files on a Mac; none with a server |
| Read documents from your own code | [**(e)** Python](#e--python) | Python 3.12 | the same files |
| Run it for a team | [**(f)** your own server](#f--your-own-server) | Docker; for real reading, a GPU | see there |

### First, once: install and set up

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python programs and fetches the right Python by itself. For the local reader you need an **Apple-silicon Mac with macOS 14 or later and 8 GB of memory or more**. In a terminal:

```sh
uv tool install --python 3.12 "avikala[app,excel]"
avikala setup
```

`avikala setup` lists every file with its address, size and licence, and asks before it downloads anything. It ends by saying where the files are and how to remove them.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/terminal/setup-still.png">
  <img alt="A terminal running avikala setup. It lists five files with their sizes and licences, 1.97 GB in all, from github.com and huggingface.co, asks Download 1.97 GB, is answered y, downloads each file, and ends with where the files are, the command that removes them and the command that reads a document." src="docs/assets/terminal/setup.gif" width="100%">
</picture>

<sub>Recorded from [`docs/assets/recordings/setup.tape.in`](docs/assets/recordings/setup.tape.in); the download is played back faster than it ran.</sub>

| What is downloaded | Size | Licence |
|---|---|---|
| PaddleOCR-VL-1.8, which reads the text, in its publisher's converted form | 1.82 GB | Apache-2.0, [as its page declares](docs/adr/0013-paddleocr-vl-1-8-is-the-default-recogniser.md) |
| PP-DocLayoutV3, which finds the parts of a page | 131 MB | Apache-2.0 |
| llama.cpp's `llama-server`, the engine that runs the reading | 18 MB | MIT |


If the terminal does not find `avikala`, run `uv tool update-shell` and open a new one. To take a newer version, run `uv tool upgrade avikala`. To remove it, run the `rm` line that `avikala setup` printed, then `uv tool uninstall avikala`.

### (a) · The app

```sh
avikala app
```

Your browser opens. Drop a PDF, PNG or JPEG on the page, or choose one. You can drop several: one is read at a time, and the others wait.

1. **The first document starts the reader**, which takes a moment. The page says so and goes on by itself.
2. **You watch it being read**: the page on the left, with the parts found on it outlined, and the text, tables and formulas filling in on the right.
3. **What needs a look is marked**: a part whose reading failed, a total that does not add up, a table that may have lost a column, a part the reader was unsure of. A picture or chart stands in the text with a line that says what of it was not read. A single misread word or figure mostly gets no mark unless it breaks a sum in a table. <kbd>J</kbd> and <kbd>K</kbd> go from one to the next, and each shows the place on the page beside what was read.

No document at hand? Five made-up samples are on the start page. They need no `avikala setup`.

- **What it keeps.** The documents you drop in, and what was read, stay in a folder of yours until you delete them there or in the app. With `avikala app --forget` everything is removed when the app stops.
- **Putting it right, and taking it away.** What was read can be [corrected where it is read](docs/app.md#corrections), where a table you change is added up again, and a document downloaded as Word, a web page, Excel, CSV, Markdown or JSON, with your corrections or as read, or [printed to PDF](docs/app.md#printing-and-pdf).
- **Who can open it.** Only this computer, with a key made at each start. [What leaves your computer](docs/app.md#what-leaves-your-computer): nothing, unless you name an engine on another computer and allow it with `--remote-engine`.

[Everything about the app](docs/app.md).

### (b) · The command

```sh
avikala parse my.pdf --output my.json --markdown my.md --tables my.xlsx --figures my-pictures
```

It says that it starts the local engine, is quiet while it reads, ends the engine and writes the files.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/terminal/parse-still.png">
  <img alt="A terminal running avikala parse on a made-up two-page invoice with the local reader. It prints that it starts the local engine and how many tables it wrote; the first lines of the Markdown show the headings, the first row of the table of items, and the line Chart p2-4 on page 2: content not read. avikala check then says that the stated total does not add up." src="docs/assets/terminal/parse.gif" width="100%">
</picture>

<sub>Recorded from [`docs/assets/recordings/parse.tape.in`](docs/assets/recordings/parse.tape.in) on an Apple M6; the reading is played back faster than it ran. The invoice is made up, and its total is wrong on purpose.</sub>

Each option adds a file; take the ones you want.

| Option | What you get |
|---|---|
| `--markdown my.md` | The text, headings, lists, tables, formulas and footnotes, ready for a reader or a language model |
| `--output my.json` | Everything, with types, places and statuses. Without it the JSON goes to the terminal |
| `--tables my.xlsx` | A sheet for each table, merged cells kept, and a list of what does not add up. `--tables-csv FOLDER` writes CSV |
| `--figures FOLDER` | Each picture and chart as an image file, linked from the Markdown |
| `--html my.html`, `--docx my.docx` | The whole document as one HTML file or a Word file, pictures inside, with the lines for what was not read |

A script can go by the exit code: **0** nothing failed as far as Avikala can tell, **3** the reading of a part failed or a picture could not be saved, **1** no result, or a table, HTML or Word file could not be written, **2** a mistake in the command. A picture or chart whose content is not read is named in the Markdown and does not change the code.

From a result you have, without reading again:

```sh
avikala tables my.json --tables my.xlsx    # the tables, as Excel
avikala export my.json --docx my.docx      # the document, as Word (or --html)
avikala check my.json                      # what does not add up, and what is in doubt
avikala details my.json                    # its dates, numbers with a check digit and counts
```

A number becomes a number in Excel only where its column proves it; anything doubtful stays text, as it was read. [What the workbook holds](docs/export.md). The files are checked by tests, and a sample was opened in Excel 16 on a Mac without a warning.

A document can have 500 pages and 10 MiB with the command, 100 MB in the app. [Every option](docs/pipeline.md#configuration).

#### Not on an Apple-silicon Mac

`avikala setup` has no local reader for other machines yet. There, `avikala parse` reads with an **engine** you run: any OpenAI-compatible server, such as vLLM, that serves one of [the models it has a profile for](docs/pipeline.md#recogniser-profiles).

```sh
avikala setup      # here it fetches the layout model only, 131 MB
avikala parse my.pdf --engine-url http://HOST:PORT --model NAME --profile paddleocr-vl-1.8 --markdown my.md --output my.json
```

Pictures of your pages then go to that engine. Linux on x86_64 is tested; Linux on arm64 and Windows are meant to work and are not tested; an Intel Mac and Alpine Linux are not supported. [Which machine can do what](docs/pipeline.md#where-it-runs).

### (c) · An AI assistant, by MCP

With the [Model Context Protocol](https://modelcontextprotocol.io), an assistant on your computer gets one tool, `parse_document`. You name one folder; it can read documents in that folder and nowhere else.

**1. Install the tool**, after [the set-up above](#first-once-install-and-set-up), whose downloads it uses:

```sh
uv tool install --python 3.12 "avikala-mcp[local]"
which avikala-mcp
```

**2. Tell your client.** For one that reads an `mcpServers` list, such as Claude Desktop (*Settings → Developer → Edit Config*), with the path that `which` printed and a folder of yours:

```json
{
  "mcpServers": {
    "avikala": {
      "command": "/Users/you/.local/bin/avikala-mcp",
      "env": {
        "AVIKALA_MCP_WORKSPACE": "/Users/you/Documents/to-read"
      }
    }
  }
}
```

For Claude Code, in a terminal:

```sh
claude mcp add avikala -e AVIKALA_MCP_WORKSPACE="$HOME/Documents/to-read" -- avikala-mcp
```

**3. Restart the client, put a PDF in the folder and ask**: *"Read invoice.pdf and list what we owe."*

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/terminal/mcp-still.png">
  <img alt="A terminal running a small MCP client, written on the official Python SDK, which starts avikala-mcp and calls parse_document with the file invoice.pdf. It prints the tool's name, the call and the first lines of the answer: succeeded, 2 pages; the line Not read, 1 element has no text, such as a picture, page 2." src="docs/assets/terminal/mcp.gif" width="100%">
</picture>

<sub>Recorded from [`docs/assets/recordings/mcp.tape.in`](docs/assets/recordings/mcp.tape.in), with [a small client of our own](docs/assets/recordings/mcp_client.py) on the official Python SDK.</sub>

- **The answer begins with what was not read**, and names the places a check doubts, so that the assistant can tell you.
- **The first call takes longer**, as it starts the reader. The reader stops after 10 minutes without a call, and with the client.
- **The document stays on your computer. The text that was read goes to your assistant**, and so to whoever runs its model.
- A long document can need more than the 15 minutes a call has: set `AVIKALA_MCP_TIMEOUT`, in seconds.

On Linux or Windows the tool sends the file to [a server you run](docs/mcp.md#sending-to-a-target). [Everything about the MCP tool](docs/mcp.md).

### (d) · LangChain

`langchain-avikala` is a document loader for [LangChain](https://github.com/langchain-ai/langchain). It gives your application a document page by page, and with each page its number and what on it is known not to have been read or is in doubt.

It needs Python 3.12, and reads on an Apple-silicon Mac, or through [a server you run](docs/langchain.md#read-through-a-server). In a new folder, for the Mac:

```sh
uv init --python 3.12
uv add langchain-avikala
uv run avikala setup          # downloads nothing that is there already
```

Save this as `read.py`, beside a document `my.pdf`, and run it with `uv run python read.py`:

```python
from langchain_avikala import AvikalaLoader

for piece in AvikalaLoader("my.pdf").load():
    print("--- page", piece.metadata["page"], "---")
    print(piece.page_content)
    if "remarks" in piece.metadata:
        print("Not read, or in doubt:", piece.metadata["remarks"])
```

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/assets/terminal/langchain-still-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/terminal/langchain-still-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/terminal/langchain-dark.gif">
  <img alt="A terminal. First it shows the program read.py: it loads my.pdf with AvikalaLoader and prints, for each piece, the page number, the text, and the remarks where there are any. Then python read.py runs. Under page 1 stand the made-up invoice's supplier and address, the heading Invoice 2027-0142, the customer and the dates, the table of items as HTML with the total 663.70, and a note on payment. Under page 2 stand the heading Deliveries this quarter, a paragraph, the line Sacks of flour delivered, and Chart p2-4 on page 2: content not read. The last line says Not read, or in doubt: page 2, p2-4: figure: no text was read from it." src="docs/assets/terminal/langchain-light.gif" width="100%">
</picture>

<sub>Recorded from [`docs/assets/recordings/langchain.tape.in`](docs/assets/recordings/langchain.tape.in), on the made-up invoice saved as `my.pdf`; played three times faster than it ran.</sub>

No remark does not mean that nothing is missing: [some print is missed without a mark](docs/pipeline.md#print-that-no-region-covers). [Everything about the loader](docs/langchain.md).

### (e) · Python

```sh
uv init --python 3.12   # for a new project: uv would otherwise take a newer Python
uv add avikala          # or, in an environment with Python 3.12: pip install avikala
```

The shortest way is to let the command read, and take its result as typed Python objects:

```python
from pathlib import Path

from avikala.result import Result

result = Result.model_validate_json(Path("my.json").read_bytes())
for element in result.elements:
    if element.status == "failed":
        print(f"page {element.page}: a part was not read")
    else:
        print(element.page, element.type, element.bounding_box, element.text)
```

With an engine at an address, the whole pipeline runs inside your program. Build one `Pipeline` and keep it:

```python
import asyncio
from pathlib import Path

from avikala.pipeline.config import EngineConfig, PipelineConfig, RecognitionConfig
from avikala.pipeline.parsing import Pipeline

config = PipelineConfig(
    engine=EngineConfig(base_url="http://HOST:PORT", model="NAME"),
    recognition=RecognitionConfig(profile="paddleocr-vl-1.8"),
)


async def main() -> None:
    async with Pipeline(config) as pipeline:
        outcome = await pipeline.parse(Path("my.pdf").read_bytes())
    print(outcome.outcome)  # succeeded, partial or failed
    if outcome.result is not None:
        Path("my.md").write_text(outcome.result.markdown, encoding="utf-8")


asyncio.run(main())
```

It needs the layout model, which `avikala setup` fetches. Starting the Mac's local reader from Python has no documented call yet: use the command for that.

### (f) · Your own server

For a team, Avikala is a service: send a document over HTTP, get a job, fetch its result. It runs on Kubernetes, with a queue that survives a crashed worker, API keys, rate limits, scaling from zero, and dashboards.

**Try the whole stack on your own computer**, macOS or Linux, with [uv](https://docs.astral.sh/uv/), [just](https://just.systems/), [kubectl](https://kubernetes.io/docs/tasks/tools/) and Docker with about 8 GiB of memory:

```sh
git clone https://github.com/dahara-ai-labs/avikala.git
cd avikala
just kind-up         # a small cluster in Docker
just kind-secrets    # passwords, a certificate and test keys
just kind-deploy     # build the images and start the service
```

`just kind-up` prints an `export KUBECONFIG=…` line; run it, then submit a document:

```sh
kubectl port-forward --namespace avikala service/api 8080:8080     # leave it running
curl -F document=@contracts/examples/documents/two-page-text.pdf http://127.0.0.1:8080/v1/jobs
```

You get `202` and the job's ID; `/v1/jobs/{id}` tells its status and `/v1/jobs/{id}/result` gives the result. `just kind-down` removes it all.

**On this trial cluster a stand-in answers in place of a model**, so the text is not what is on the page. No real GPU has run in this cluster yet, and no images are published: you build them. [The Kubernetes target](docs/kubernetes.md) has the rest, and [section 06](#06--on-your-own-servers) says what is proven.

---

## 03 · What it cannot do yet

| | |
|---|---|
| **A reader of its own beyond the Mac** | The local reader runs on Apple-silicon Macs only. Elsewhere you name an engine. |
| **Languages** | Documents in **Gujarati, Punjabi, Kannada, Santali, Manipuri** (Meitei Mayek) **and Odia** are not usable yet. For some of them the text comes back in another script: with `--language` a part of 20 letters or more that is mostly in another script is marked (a shorter one, or one with as much English in it, is not), and without it nothing is. The language check does not mark a wrong reading in the right script. In the app you can name it too, also after a document was read; a server and the LangChain loader take none yet. No accuracy has been published for any language. [More](docs/pipeline.md#languages) |
| **Headers and footers** | One that repeats is left out of the Markdown only where the same text is read again at the same height, so it can stand on every page, as one like `Annual report \| 3` does. A document of one page keeps all of its own. |
| **Columns and sidebars** | The order of the text can be wrong on pages with columns, sidebars or side headings, and no mark says so. The order has not been measured ([#247](https://github.com/dahara-ai-labs/avikala/issues/247)). |
| **Tables over several pages** | Such a table comes as one table for each page, and the later ones can have no heading row. Nothing joins them, so a total is checked only against its own page's table, and a right one at the end can be marked as wrong. A later page without headings is read with those of the page before [where it is seen to go on](docs/pipeline.md#a-table-that-goes-on-over-the-page). Where that does not happen, it can lose amounts, or have them under the wrong heading, without a mark ([#252](https://github.com/dahara-ai-labs/avikala/issues/252)). |
| **Sideways and tilted scans** | A page scanned sideways or at a slant is read as it lies, without a mark, and a value in a tilted table can land in the row above or below. A rotation that the PDF itself states is applied ([#246](https://github.com/dahara-ai-labs/avikala/issues/246)). |
| **Pictures and charts** | The default reader does not read what they show. Each is named in the Markdown, the app shows it, and `--figures` saves it. [The lettering in them](docs/pipeline.md#pictures-a-recogniser-is-not-sent) can be asked for with `--read-pictures on`. Words under a stamp, a seal or a watermark can be lost ([#248](https://github.com/dahara-ai-labs/avikala/issues/248)). |
| **Handwriting, photographs of pages** | Handwriting is often read badly, in Indian scripts above all; a part the reader was unsure of is marked. Nothing has been published on how well they are read, and [our own test pages](docs/failure-set.md) cover neither. |
| **Columns of a table** | The reader can leave a whole column out of a wide table. A check of the table's picture finds many such cases and says that the table may have lost a column; it does not find all of them, and can say so of a whole table. Two columns read as one are mostly not marked. In a dense table a description can slip to the line beside its own while every figure is right. [More](docs/pipeline.md#a-table-that-may-have-lost-a-column) |
| **Marks of an unsure part** | The default reader marks a part that it was itself unsure of. It misses badly read print more often than not, single wrong letters, a wrong figure in a table, and most bad English handwriting. A part without a mark is not proven right. With an engine other than the local one [it has not been confirmed](docs/pipeline.md#a-reading-the-recogniser-was-unsure-of). |
| **Wrong words** | A single misread word or digit is mostly not marked, unless it breaks a table's sum. The reader can also correct a typing error that is on the page, without saying so. [What the table check finds](docs/table-check.md) is only a part of the faults. |
| **Dates and other details** | What is listed is what the document says, not that it is true. **A date can be somebody's birth date** where nothing near it says so, so the LangChain loader gives no dates unless you ask for them. [More](docs/details.md#for-which-papers) |
| **Sums in Indian languages** | A stated total is recognised by its word in a few languages, not yet in any Indian one (`कुल`, `মোট`), nor where its figures are in native digits. The sum of such a table is not checked. |
| **Many identical lines** | On such a page the reader can repeat itself until it is cut off. The part is marked as failed and its text is missing ([#242](https://github.com/dahara-ai-labs/avikala/issues/242)). |
| **Headings of tables** | The default reader does not say which row is a table's heading. In Excel a heading is shown only where the values prove one. |

Found something else? [Tell us](https://github.com/dahara-ai-labs/avikala/issues/new?template=bug.yml), with a made-up page if the real one is private.

---

## 04 · What comes out

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/output-dark.svg">
  <img alt="Figure 2, one result, from the contract's hand-written example, not pipeline output. Page 1 is drawn from its elements' bounding boxes: a page header, the title Quarterly report, a section heading, a paragraph, a list item, a table, a caption, a footnote and a page number, each labelled with its type. Beside it, the Markdown the pipeline renders from those elements, and the title element as JSON with its id, type, page, bounding box, reading order, status, text, layout label and confidence." src="docs/assets/output-light.svg" width="100%">
</picture>

A result is a list of **elements**, pieces of the document in reading order. The figure is drawn from [an example written by hand](contracts/examples/valid/two-stage-pdf.json), not from a reading; its `confidence`, for one, is made up, and the pipeline sets none today.

- **Every element has a place**: its page and a box, as fractions of the page, so it does not depend on the resolution.
- **Every element has a status.** A failed one carries an error and no text, so a failure cannot pass for empty content.
- **Headers, footers and page numbers** are kept as elements. The Markdown has each header and footer [once, where it first stands](docs/pipeline.md#running-headers-and-footers), and no page numbers. **Footnotes and side text** stand in the Markdown [after their page's body](docs/pipeline.md#footnotes-and-side-text-in-the-markdown), each marked as what it is.
- **The format has a version** and a [JSON Schema](contracts/result.v1.schema.json). A field that does not apply is absent, never null.
- **Text from a document is treated as untrusted**: in the Markdown it cannot add HTML or links, and in Excel it cannot become a formula.

The full rules are in [`contracts/README.md`](contracts/README.md#the-result). Terms in **bold** are defined in the [glossary](GLOSSARY.md).

---

## 05 · How it reads

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/pipeline-dark.svg">
  <img alt="Figure 3, the pipeline. Six steps, left to right: document (PDF, PNG or JPEG, checked by signature), page triage (signals per page; every page goes on), layout (PP-DocLayoutV3 on ONNX Runtime, CPU), recognition (a request per region, through the engine, on your Mac or yours elsewhere), assembly (typed elements in reading order) and output (Markdown plus result.v1 JSON). A single-stage recogniser skips layout and reads the whole page. Below, three guarantees: a failed region is a failed element (fixes R8); no file written and no host contacted but the engine (fixes R9 and S3); one limit on requests in flight (fixes P1)." src="docs/assets/pipeline-light.svg" width="100%">
</picture>

A small model finds the parts of each page, a second one reads each part, and the pieces are put together in reading order. The first runs on the processor; the second runs in an **engine**, on your Mac or wherever you name one. A parse contacts no host but the engine.

| Step | What happens | Where |
|---|---|---|
| Document | Judged by its content, not its name; pages drawn one at a time at 200 DPI | [`documents.py`](core/src/avikala/pipeline/documents.py) |
| Page triage | Notes what a later version needs to read digital pages directly; today every page is read as a picture | [`triage.py`](core/src/avikala/pipeline/triage.py) |
| Layout detection | PP-DocLayoutV3's official ONNX export, on the processor | [`layout_onnx.py`](core/src/avikala/pipeline/layout_onnx.py), [`layout.py`](core/src/avikala/pipeline/layout.py) |
| Recognition | Each part cut out and sent to the engine as the **recogniser profile** says, under one limit on requests in flight | [`recognition.py`](core/src/avikala/pipeline/recognition.py), [`engine_recogniser.py`](core/src/avikala/pipeline/engine_recogniser.py) |
| Assembly | The answers made into elements, and the Markdown from them | [`assembly.py`](core/src/avikala/pipeline/assembly.py), [`markdown.py`](core/src/avikala/pipeline/markdown.py) |

Three models have a profile: PaddleOCR-VL-1.8, the default, GLM-OCR and Qwen 3.5 4B. `avikala setup --profile glm-ocr` and `avikala parse my.pdf --profile glm-ocr` take another; the last two can also read a page in one piece. [The pipeline in full](docs/pipeline.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/numbers-dark.svg">
  <img alt="By the numbers, each measured or counted: 1.97 GB downloaded once (the reader, the layout model and the engine, on a Mac); 0.57–1.16 s layout detection per page (on CPU, pre-processing included, 4-vCPU CI runners); 143 MB layout runtime installed (ONNX Runtime, against 902 MB for PyTorch and transformers); 43 deviations from the reference (each with what it does instead, and why)." src="docs/assets/numbers-light.svg" width="100%">
</picture>

<!-- gen:sources -->
<sub>**Sources.** Download: the sizes pinned in [`pins.py`](core/src/avikala/local/pins.py) and [`models.py`](core/src/avikala/pipeline/models.py), as `avikala setup` adds them up. Time per page and install size: [ADR 0007](docs/adr/0007-layout-detection-on-onnx-runtime.md), which gives the hardware, versions and runs. Deviations: the 43 rows of [`docs/deviations.md`](docs/deviations.md).</sub>
<!-- /gen:sources -->

---

## 06 · On your own servers

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/targets-dark.svg">
  <img alt="Figure 4, two targets behind one contract. In the middle, the contract: POST /v1/jobs, GET /v1/jobs/{id}, GET /v1/jobs/{id}/result, result.v1, JSON Schema and Problem Details, in place since milestone 2, with one contract suite for both targets. On the left, the Kubernetes target (in place: M7, M8, M9 · current: M12): Envoy Gateway, a Rust API on Axum, Redis Streams, a worker running the pipeline and an engine, with the simulator on kind. On the right, the Modal target (in place: M4 · current: M6): proxy authentication, a Modal app that spawns and polls, the pipeline in a function, and an engine on a GPU that scales to zero. Both share the contract and the pipeline." src="docs/assets/targets-light.svg" width="100%">
</picture>

One interface, the **contract**, and two **targets** behind it ([why](docs/adr/0001-two-targets-one-contract.md)). A client submits a document, gets `202` with a job ID, asks for the status until it is finished, and fetches the result. One [contract suite](docs/contract.md) checks any running target over HTTP.

| | Kubernetes | Modal |
|---|---|---|
| **What it is** | A Rust API, a job queue and Python workers, behind a gateway with TLS, API keys and rate limits | The same interface on rented GPUs that are off when idle |
| **What is shown** | In CI, on a real cluster with fake GPUs: [from no worker and no engine to several and back](docs/kubernetes.md#from-zero-and-back), every job finished; a killed worker's job [finished by another](docs/worker.md#what-the-exit-evidence-shows) | The engines ran on real GPUs, with [cold starts and costs recorded](docs/modal.md#cold-starts-and-spend). The service ran there with a real engine and [passed the contract suite](docs/modal.md#what-the-modal-target-did-on-modal) |
| **What is not** | No real engine or GPU has run in the cluster | Milestone 6 is not closed. With a real engine, the suite's partly failed and failed outcomes were not run, and one limit on stopping was missed by a second |

Read on: [the Kubernetes target](docs/kubernetes.md), [the API](docs/api.md), [the worker](docs/worker.md), [the job store](docs/job-store.md), [Modal](docs/modal.md).

---

## 07 · Where it comes from

Avikala began as an independent re-implementation, from scratch, of the system taught in the [Production-Grade SLM-Powered OCR Course](https://github.com/neural-maze/production-ocr-course), here called the **reference**. The service of section 06 follows its architecture; the app, the local reader, the checks and the Excel export are additions.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/defects-dark.svg">
  <img alt="Figure 5, the reference's defect register: 32 defects in 5 categories, reliability (R1 to R10), autoscaling (A1 to A5), performance (P1 to P6), security (S1 to S6) and process (Q1 to Q5), each tile showing the milestones that fix it. As of 2027-01-02: 24 fixed, 2 partly fixed, 3 in a current milestone, 1 planned, 2 not scheduled. 30 of 32 are assigned to a milestone; P6 and Q4 have none yet. Marked inferred in the register: R9, A1, A2, A4, P4 and P5." src="docs/assets/defects-light.svg" width="100%">
</picture>

<!-- gen:defects -->
The reference is a well-made course, and its architecture is the one followed here. Reading its code at commit [`3271469`](https://github.com/neural-maze/production-ocr-course/tree/3271469) and the code of the SDK it uses turned up 32 defects ([the register](plans/00-reference-analysis.md#5-defect-and-gap-register)). The **Fixes** lines of the [plan](plans/02-milestones.md) give 29 of them a milestone; deviation V17 covers Q3; P6 and Q4 have none yet. Nothing was run against a GPU, so effects at run time are inferences until measured; the register marks R9, A1, A2, A4, P4 and P5 as inferred outright.
<!-- /gen:defects -->

<details>
<summary><b>What this project does differently</b>, with where each point stands</summary>

<!-- gen:comparison -->
| | The reference at `3271469` | This project | Where it stands |
|---|---|---|---|
| **Delivery** | Job IDs go on a Redis list (`LPUSH`) and are popped off it (`BRPOP`), so a worker that dies mid-batch loses its jobs, and one exception marks the whole batch `failed`<br><sub>[`main.rs` 151](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_producer/src/main.rs#L151), [`worker.py` 105](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_consumer/worker.py#L105), [86–90](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_consumer/worker.py#L86-L90); defects R1, R2</sub> | Redis Streams with a consumer group: acknowledgement on completion, reclaim from dead workers, a dead-letter stream after repeated failure (V6) | **In place** (M7, M8, M9) |
| **Failures** | A region whose request fails comes back as empty text, and the document is still `done`<br><sub>in the SDK it calls: [analysis §2.3](plans/00-reference-analysis.md#23-what-the-glm-ocr-sdk-actually-does-inside-parse-sdk); defects R8</sub> | A failed element carries an error and no text, and a result with one is `partial` or `failed` (V5) | **In place** (M2, M3) |
| **Storage** | Each document is stored base64-encoded in a Redis hash that never expires; a status poll fetches the whole hash, payload included, until the job succeeds<br><sub>[`main.rs` 128–146](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_producer/src/main.rs#L128-L146), [188](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_producer/src/main.rs#L188), [`worker.py` 79–83](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_consumer/worker.py#L79-L83); defects R3, R5</sub> | Raw bytes behind a storage interface, an expiry on every per-job key, and a status read that never touches the payload (V7) | **In place** (M7) |
| **Input** | The file type is taken from the file name<br><sub>[`main.rs` 119](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_producer/src/main.rs#L119); defects R7</sub> | The type judged by file signature (PDF, PNG or JPEG), within 10 MiB: the contract states it, the pipeline does it and both targets serve it (V18) | **In place** (M2, M6, M7) |
| **Layout** | PP-DocLayoutV3 on PyTorch and `transformers`, on a GPU<br><sub>[`config.yaml` 194](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_consumer/config.yaml#L194), [`Dockerfile` 16–22](https://github.com/neural-maze/production-ocr-course/blob/3271469/client_rt_consumer/Dockerfile#L16-L22)</sub> | The model's ONNX export on ONNX Runtime, on CPU: about a sixth of the install size and two thirds of the memory (V19) | **In place** (M3) |
| **Checks** | No tests, CI or lint configuration<br><sub>none in [the tree](https://github.com/neural-maze/production-ocr-course/tree/3271469); defects Q1, Q2</sub> | A protected `main`, with lint, strict types and tests required on every change, and a budget guard in front of GPU runs (V16) | **In place** (M1, M4) |
| **Figures** | The README's throughput figure is one published for a different model, GLM-OCR, not a measurement of its own stack<br><sub>[`README.md` 147](https://github.com/neural-maze/production-ocr-course/blob/3271469/README.md#L147), [analysis §4](plans/00-reference-analysis.md#4-claims-versus-what-the-code-does)</sub> | Each published figure measured, with its hardware, versions and command, and charts generated from committed result files (V11) | Planned (M5, M10, M13) |
<!-- /gen:comparison -->

**In place** means built and merged; **Planned** names the milestone that builds it.

</details>

Every deviation, with its reason, is in [`docs/deviations.md`](docs/deviations.md). Verified defects will be reported to the reference repository with reproductions.

---

## 08 · What is measured

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/benchmarks-dark.svg">
  <img alt="Figure 6, benchmarks: an empty accuracy-versus-cost chart marked no figures yet, with first scores in milestone 5 and the full chart in milestone 10. To be measured: accuracy on OmniDocBench v1.6 and olmOCR-bench with their official scorers (milestones 5 and 10); throughput (milestone 5); cost per 1,000 pages (milestones 5 and 10); cold start end to end (milestone 6). The harness is trusted only after it reproduces one published score." src="docs/assets/benchmarks-light.svg" width="100%">
</picture>

**No accuracy, throughput or cost per page is published yet.** What has been measured is how long an engine takes to start from nothing on a rented GPU, what those sessions cost ([cold starts and spend](docs/modal.md#cold-starts-and-spend)), and how long [a job sent to the Modal service](docs/modal.md#what-the-modal-target-did-on-modal) takes from nothing.

| What | How | When |
|---|---|---|
| Accuracy | OmniDocBench v1.6 and olmOCR-bench with their official scorers, plus permissively licensed documents of our own; the harness must first reproduce one published score | Milestone 5, then 10 |
| Throughput and latency | Pages per second and latency percentiles at a stated concurrency | Milestone 5 |
| **Cost per 1,000 pages** | The compute consumed, at a stated GPU, concurrency and warm state | Milestones 5 and 10 |
| **Cold start** | Container start, weights load and first token, per engine: [measured](docs/modal.md#cold-starts-and-spend). End to end, from a job sent to its result: [measured](docs/modal.md#what-the-modal-target-did-on-modal) for the Modal service | Milestones 4 (done) and 6 |
| Comparisons | Recognisers on vLLM and SGLang; other open pipelines, such as Docling, MinerU and olmOCR, on the same GPU; four hosted services on a 500-page subset | Milestone 10 |

The aim is the lowest measured cost per accurately read page among open self-hosted pipelines ([ADR 0004](docs/adr/0004-compete-on-accuracy-versus-cost.md)). Every figure will state its hardware, versions and command. The [failure set](docs/failure-set.md), our own made pages with the right answer beside each, shows what a reader gets wrong without saying so; you can run it on any reader.

---

## 09 · Status

> <!-- gen:status -->
> **Where it stands, 2027-01-02.** Milestones 1 to 4, 7 to 9 and 16 are released (`v0.1.0`, `v0.2.0`, `v0.3.0`, `v0.4.0`, `v0.5.0`, `v0.6.0`, `v0.7.0`, `v0.8.1`); milestone 5, Evaluation harness (track B), milestone 6, Modal target (track B), milestone 12, Gateway and MCP tool (track A), milestone 14, App (track A), milestone 15, Decisions (track A), and milestone 18, Details (track A), are current.
> <!-- /gen:status -->

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/milestones-dark.svg">
  <img alt="Figure 7, status by milestone as of 2027-01-02: 8 of 17 milestones shipped. After milestone 3 the plan splits into two tracks, Track A (no GPU): 7 then 8 then 9 then 12 then 14 then 15 then 16 then 18; Track B (on Modal): 4 then 5 then 6 then 10 then 11, and both lead to milestone 13. 1 Foundation: done (v0.1.0); 2 Contracts: done (v0.2.0); 3 Pipeline: done (v0.3.0); 4 Inference on Modal: done (v0.7.0); 5 Evaluation harness: current; 6 Modal target: current; 7 Rust API: done (v0.4.0); 8 Worker: done (v0.5.0); 9 Kubernetes target and autoscaling: done (v0.6.0); 10 Benchmark campaign: planned; 11 Efficiency and accuracy experiments: planned; 12 Gateway and MCP tool: current; 13 Showcase: planned; 14 App: current; 15 Decisions: current; 16 LangChain integration: done (v0.8.1); 18 Details: current. Milestones 4, 5, 6, 10 and 11 run real GPUs." src="docs/assets/milestones-light.svg" width="100%">
</picture>

The app, the first accuracy figures and the service on Modal are being worked on. Each milestone starts with its task breakdown and ends with a tagged release: [the plan](plans/02-milestones.md) gives the scope and the evidence that ends each one, and [GitHub's milestones](https://github.com/dahara-ai-labs/avikala/milestones) are the live record.

---

## 10 · The stack

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/stack-dark.svg">
  <img alt="Figure 8, the stack. The pipeline: Python 3.12 (pipeline, tooling, in use), ONNX Runtime (layout on CPU, in use), PDFium (via pypdfium2, in use), Pillow (image decoding, in use), NumPy (model input, in use), Pydantic (result types, in use), HTTPX (engine client, in use), Hugging Face (pinned weights, in use), llama.cpp (local engine, in use); The app and the MCP tool: JavaScript (the app's pages, in use), Starlette (the app's server, in use), MCP SDK (the MCP tool, in use), XlsxWriter (Excel files, in use), Playwright (browser tests, in use); Contracts and tests: OpenAPI 3.1 (HTTP contract, in use), JSON Schema (result.v1, in use), pytest (tests, suite, in use), Schemathesis (generated requests, in use), Docker (runs the simulator, in use); Toolchain: uv (Python, lock file, in use), Ruff (lint, format, in use), Pyright (strict types, in use), Rust (the API, in use), Axum (the HTTP API, in use), Tokio (async runtime, in use), just (task runner, in use), pre-commit (hooks, secrets, in use), GitHub Actions (CI, releases, in use); Serving and targets: vLLM (engine, in use), SGLang (second engine, in use), Modal (GPUs, a target, in use), Valkey (job streams, in use), Kubernetes (a target, on kind, in use), KEDA (scales on the queue, in use), Prometheus (metrics, in use), Grafana (dashboards, in use), Envoy Gateway (TLS, keys, limits, in use)." src="docs/assets/stack-light.svg" width="100%">
</picture>

Python for the pipeline, the worker, the app's local server and the tools; Rust for the Kubernetes target's API; plain JavaScript, with no build step, for the app's pages. Each new dependency is checked against the licence rules in [ADR 0005](docs/adr/0005-licence-and-terms-constraints.md), and the models' licences and every adapted source are recorded in [`NOTICE`](NOTICE).

---

## 11 · Contributing

**Start here:** pick one of the [open issues](https://github.com/dahara-ai-labs/avikala/issues), or open one with the [task](https://github.com/dahara-ai-labs/avikala/issues/new?template=task.yml), [bug](https://github.com/dahara-ai-labs/avikala/issues/new?template=bug.yml) or [experiment](https://github.com/dahara-ai-labs/avikala/issues/new?template=experiment.yml) form.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/contributing-dark.svg">
  <img alt="Figure 9, the path of a change, in seven steps: 1 Issue, acceptance criteria, by the author; 2 Branch, type/N-slug from main, by the author; 3 Change, test first; just check, by the author; 4 Pull request, ci-ok and pr-title green, by the author; 5 Review, inline, cold, by another session; 6 Answers, every comment, by the author; 7 Merge, by squash, by the owner." src="docs/assets/contributing-light.svg" width="100%">
</picture>

- **One issue, one pull request**, with each acceptance criterion backed by a test or captured evidence.
- **Review happens in a different session** from the one that wrote the change, as inline comments; the owner merges.
- **Only measured figures.** Anything adapted from another project is recorded in `NOTICE`.
- **This page is held to the code.** Its figures, counts and status are generated, its links are checked, and its commands are run by tests. [How](docs/assets/README.md).

<details>
<summary><b>Work on the code</b>: eight steps, no GPU and no account</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/replicate-dark.svg">
  <img alt="Figure 10, work on the code in eight steps with no GPU: 1 git clone; 2 install the tools (uv, rustup, just and Docker); 3 uv sync; 4 just fetch-models; 5 just check; 6 just sim; 7 avikala parse; 8 just contract." src="docs/assets/replicate-light.svg" width="100%">
</picture>

With [uv](https://docs.astral.sh/uv/), [rustup](https://rustup.rs/), [just](https://just.systems/) and [Docker](https://docs.docker.com/get-started/get-docker/) installed and Docker running, in bash or zsh:

```sh
git clone https://github.com/dahara-ai-labs/avikala.git
cd avikala
rustup install
uv sync --locked
just fetch-models     # the layout model, about 130 MB
just check            # lint, types and tests, as CI runs them
docker compose up --detach --wait
uv run avikala parse contracts/examples/documents/two-page-text.pdf --engine-url http://127.0.0.1:18000 --model test/recogniser --profile glm-ocr --output result.json --markdown result.md
docker compose down
```

The engine here is the [simulator](docs/simulator.md), a stand-in that loads no model and sends back what it is sent: the text in the result is not what is on the page. To check a target against the contract, run `just serve-memory` in one terminal and `just contract http://127.0.0.1:18010` in another ([more](docs/contract.md)).

</details>

[`CONTRIBUTING.md`](CONTRIBUTING.md) has the whole path, the local checks, CI and releases. [`CLAUDE.md`](CLAUDE.md) gives the same workflow as instructions for AI coding agents.

---

## 12 · Documents

| To | Read |
|---|---|
| Use the app | [The app](docs/app.md) |
| Use the command, its options and exit codes | [The pipeline](docs/pipeline.md) |
| Take a document as HTML or Word, or its tables to Excel or CSV, and check their sums | [Export](docs/export.md), [checking tables](docs/table-check.md) |
| List the dates and the numbers with a check digit that a result states; a date can be somebody's birth date where nothing near it says so | [Details of a document](docs/details.md) (`avikala details`) |
| Say what kind of document a result is of, to sort documents: an answer helps to sort and proves nothing | [The kind of a document](docs/pipeline.md#the-kind-of-a-document) (`avikala kind`) |
| Connect an assistant | [The MCP tool](docs/mcp.md) |
| Use it from LangChain | [The LangChain loader](docs/langchain.md) |
| Run the service | [Kubernetes](docs/kubernetes.md), [API](docs/api.md), [worker](docs/worker.md), [job store](docs/job-store.md), [Modal](docs/modal.md) |
| Build against the interface | [Contracts](contracts/), [contract suite](docs/contract.md) |

<details>
<summary>All project documents</summary>

| Document | What it holds |
|---|---|
| [Glossary](GLOSSARY.md) | The project's vocabulary |
| [Milestone plan](plans/02-milestones.md) | The seventeen milestones: their order, scope and the evidence that ends each one; the breakdown of each is beside it in [`plans/`](plans/) |
| [Settled decisions](plans/01-decisions.md), [decision records](docs/adr/) | Every design decision agreed so far, and why the surprising ones were made |
| [Deviations from the reference](docs/deviations.md), [reference analysis](plans/00-reference-analysis.md) | Where this project deliberately differs, and the study behind it |
| [Benchmarks](docs/benchmarks.md), [result files](results/README.md), [failure set](docs/failure-set.md) | How it is measured, what a run records, and our own test pages |
| [Testing typed decisions](docs/decisions.md) | How a rule is compared with a small decision model |
| [Simulator](docs/simulator.md) | The engine stand-in that tests and CI use instead of a GPU |
| [Publishing](docs/publishing.md) | How the packages reach PyPI |
| [README assets](docs/assets/README.md) | How every figure and recording here is made, and the sources and licences of the logos |
| [`CLAUDE.md`](CLAUDE.md) | The workflow as instructions for AI coding agents; [`AGENTS.md`](AGENTS.md) is a symbolic link to it |

</details>

---

## Credits and licence

The service follows the architecture and learning path of the [Production-Grade SLM-Powered OCR Course](https://github.com/neural-maze/production-ocr-course) by The Neural Maze (Miguel Otero Pedrido and Antonio Zarauz Moreno). Where it departs from the course's design, the reason is recorded.

Avikala stands on the open models and programs of others: PaddleOCR-VL and PP-DocLayoutV3 by PaddlePaddle, GLM-OCR by Z.ai, Qwen by the Qwen team, and llama.cpp by ggml-org.

The logos in the figures come from [Simple Icons](https://simpleicons.org/) and are used only to name the technologies the project uses; each belongs to its owner. The Rust logo is by the Rust Foundation, used under CC BY ([logo policy](https://rustfoundation.org/policies/logo-policy-and-media-guide/)); the dark figures recolour it, with its shape unaltered. Sources and licences are in [`docs/assets/README.md`](docs/assets/README.md).

Apache-2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).

Part of [Dahara AI Labs](https://daharalabs.com), an independent AI research lab. Read about [this project on the lab's site](https://daharalabs.com/work/avikala/).
