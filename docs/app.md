# The app

`slm-ocr app` opens a web app over the **pipeline**, served to your own computer alone. It is in [`clients/app/`](https://github.com/daharalabs/slm-ocr-pipeline/tree/main/clients/app/) (`slm_ocr_app`) and is being built in [milestone 14](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/plans/milestone-14-app.md). Terms in **bold** are defined in [`GLOSSARY.md`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/GLOSSARY.md). Why it has a server of its own is in [ADR 0012](adr/0012-the-app-has-a-local-server-of-its-own.md).

**What it does today:** it shows a **document** beside what was read on it, tables, formulas and pictures among it: one you give it with its result, or a sample. It checks an opened result, draws each **finding** on the page and in the text, takes you through them, and keeps what you [correct](#corrections). The app does not read a document itself yet, and does not yet download anything. Those follow, task by task.

## Running it

It needs [uv](https://docs.astral.sh/uv/) and a checkout of the [repository](https://github.com/daharalabs/slm-ocr-pipeline); no package is published. It does not need Node.

```sh
uv run slm-ocr app                                        # the samples
uv run slm-ocr app statement.pdf --result statement.json  # a document and its result
```

It listens on a free port of `127.0.0.1`, opens your browser and prints the address. Ctrl-C stops it.

| Option | Variable | What it does |
| --- | --- | --- |
| `DOCUMENT --result RESULT.json` | | Open a PDF, PNG or JPEG beside its [`result.v1`](contract.md), as [`slm-ocr parse`](pipeline.md) or a target made it. The two go together. |
| `--port N` | | Listen on this port instead of a free one. |
| `--no-open` | | Open no browser; only say where the app is. |
| `--engine-url URL` | `SLM_OCR_ENGINE_URL` | Where the engine is, without `/v1`. By default `http://127.0.0.1:18080`, where [`just mac-engine`](pipeline.md#try-it-on-a-mac) listens. |
| `--remote-engine` | | Allow an engine on another computer. |
| | `SLM_OCR_APP_DIR` | Where [corrections](#corrections) are kept: `~/.local/share/slm-ocr/app` if not set. |
| | `SLM_OCR_ENGINE_HEADERS` | Headers sent to an engine that you named with `--engine-url` or `SLM_OCR_ENGINE_URL`, one `Name: value` a line, as for [`slm-ocr parse`](pipeline.md). |

It exits with 0 once stopped, 1 if it could not start, such as when the port is taken or a file it was given is not there, and 2 for a wrong command line or variable.

## A document and its result

To make a result and look at it, with an engine running and the layout model fetched ([the pipeline](pipeline.md)):

```sh
uv run slm-ocr parse statement.pdf --engine-url http://127.0.0.1:18080 -o statement.json
uv run slm-ocr app statement.pdf --result statement.json
```

The browser opens at the document. The page is on the left and what was read on the right. Choosing a part on either side, by pointer or by keyboard, marks it on both and brings the other into view; the arrow keys go from part to part, and Escape lets go. A part that was not read says why, with that part of the page enlarged beside it. On a narrow screen the two sides are two tabs.

What was read is shown as text, never as markup: [How it is shown](#how-what-was-read-is-shown), below.

Nothing of either file is copied or kept: the app reads them where they are, and writes to neither. A document or result is refused, with the reason on the screen and in the terminal, when the document cannot be opened, is over 100 MiB or has more than 500 pages, or when the result is over 64 MiB (judged before it is read), is not a `result.v1`, or has other pages or page sizes than the document. If the document is moved or changed while the app runs, its pages are no longer shown, and the app says so.

If the app is stopped, the page it opened says so, keeps what it shows and how far you had come, and says how to go on: start the app again and open the address it prints, which has a new key.

Without any files the app lists the **samples**: five documents of our own, with invented names, and what a reader might have read from them written by hand, planted mistakes among it. They need no engine and no model. An installed package has none; they are in the checkout.

## How what was read is shown

Every string of a document and of its result is shown as text. None becomes markup, a link, an address, or the name of anything in the web page, and a character that would reorder the text is shown as a mark with its name.

- **Tables**, written as HTML or as Markdown, are drawn as tables, with their header cells, spans and caption, and figures to the right. A table is read by the same function as [the table checks](table-check.md), so that a cell has the same row and column in both. It is drawn as a grid only where the grid holds all of its text: text around it is shown before or after it, and a table is shown as it was read, saying why, where it cannot be read as a grid, holds markup that is not a table's, or has raised, lowered or struck text in a cell, which a grid would run into what stands beside it ([issue #319](https://github.com/daharalabs/slm-ocr-pipeline/issues/319)). The app sees such markup only where the result still holds it. A table with a cell that reaches past its header rows has no head of its own, so that every value stands under its own column. A wide table scrolls in its frame and keeps its first column; a right-to-left one starts at its right. A cell is chosen by clicking it, or from its part by Enter or the right arrow, or reached by Tab, then moved with the arrows, Home and End; Escape goes back to the part. The ribbon ties a chosen cell's row to the box of the whole table, since no place on the page is known for a row.
- **Formulas**, and math in text, are drawn as MathML by [Temml](https://temml.org/), loaded at the first one, which screen readers read. One that cannot be drawn shows its source and why.
  - A formula is kept to its own place: the app does not draw one with a command that moves, hides, overlaps or paints over what is written (such as `\raisebox`, `\rule`, `\kern`, `\hspace`, `\phantom`, `\llap`, `\smash`, `\colorbox` or `\cancel`), and each drawn one is clipped to a little around its own box. A negative space such as `\!` is left out. Nor does it draw one that defines commands of its own, uses `\label`, `\ref`, `\eqref` or `\sideset`, holds a `%` after which LaTeX would read nothing, or asks for a size far out of place. A formula's own colours are not used.
  - Between dollars, only what reads as math is drawn, since money and prose use dollars too: a span with words in it, an amount or a currency (such as `US$` or `$5-10m$`), or no sign of math is shown as it was read, dollars and all. Which text the pipeline [takes for math](pipeline.md#which-text-is-math) is not changed. This leaves some math as its source: a number alone (`$2$`), letters run together (`$abc$`), and math that holds a word outside `\text{}`.
- **Charts, pictures and seals** show their picture, cut from the page's picture by their box, in their place in the reading order, with what was not read of them: what they show was not read, or only their lettering, which follows as text.
- **A page read whole** by a single-stage recogniser is shown as its headings, paragraphs, tables, code and formulas. Nothing says where on the page each stands.

What is very large is cut for its size, so that the page keeps answering, and says so: at most 500 parts of a page and 50,000 characters of one text, 200,000 of a page, 5,000 places of its tables and 200 formulas. The result file is never changed and holds all of it.

## Going through the marks

A finding is drawn as a **mark**: on the page an outline and a sign around its part, in the text a sign and a word on the cell, row or part it is about, and on the small page in the strip a sign. Each of the four kinds has a colour, a sign and an outline of its own, so that they are told apart without colour. A box stands only where a place is known: a table has one as a whole, and not its rows. A finding about a page as a whole, or about a part that is not on it, stands under the page's number.

**Side by side**, choosing a mark brings its page, part and row into view, ties the row to the part of the page with a ribbon, and shows below the text its kind, the row by its own words, the reason, what was read and expected, and that part of the page enlarged. The enlarged picture is scrolled near the row by the row's share of the table's height, as where a row stands on the page is not known. **One at a time** lists the places that need a look and shows one at a time: the kind as a headline, the page's picture, and what was read below it. The switch in the masthead, or V, changes between the two and keeps the place.

The button in the masthead counts the places and opens the list of all that was found: by page and kind, with a filter by kind, the pages to look at first, what could not be judged, and what was and was not checked. What could not be judged is stepped through only if you ask for it, there or beside the mark at hand. Where a check could not run, or did not look at all it should, both views say so first. "No problem found" is said only of a document that was read to its end.

| Key | What it does |
| --- | --- |
| J, K | The next mark, the mark before |
| ], [ | Side by side: the next page, the page before |
| Z | Show larger on the page, or the whole page |
| O | Everything that was found |
| V | Side by side, or one at a time |
| E | Change what is chosen, or add the missing row |
| A | Right as read, or leave it unread |
| U, ⇧U | Take back, make again |
| ? | The list of the keys |
| Arrows | From part to part, and in a table from cell to cell |
| Enter, Escape | Choose; close or let go |

The keys of a single letter or sign can be turned off, in the list of the keys, for both views; the arrows, Enter and Escape work either way. A screen reader is told each mark once as it is reached: its kind, its place, its reason and what was expected.

What a page draws is bounded, as above: at most five names of marks on one part are written out, the list draws 100 places at a time, and 20 of those that could not be judged, with the way to the ones before and after, and a mark on a part or row that is not drawn is still counted, listed and explained.

The browser knows the four kinds and nothing of any check, so a new check is added on the server alone. A finding that says a row may be missing above its first row has a dashed line drawn there.

## What is checked

What a check says about one place that you should look at is a **finding**. Its kind is one of four: a part that *failed*, something *doubtful*, a figure that *does not add up*, or something that *could not be judged*, which claims nothing and is only counted and listed. Two checks run over an opened result. A sample shows findings written by hand.

| Check | What it gives |
| --- | --- |
| Every part found was read | A finding for each element of the result that failed, with the reason the result holds. Print for which layout detection found no part is not in the result, and no check sees it. |
| Shape and stated totals of tables | The [table checks](table-check.md): a row, a row of headings or an end of a table that looks wrong is doubtful; a stated total that is not the sum of its figures does not add up, at the cell where it is stated; a total that cannot be judged says why. A table that states no total is checked for its shape alone. A finding names its cell where the table is drawn as a grid, and the table as a whole where it is shown as it was read. |

Every table that is shown is checked, in a part of any type, but for those of a page read whole. The app never says that something is correct. A check that did not look at all it should have says so: a page read whole, a page that was not read, a table that cannot be read as rows and columns or has raised, lowered or struck text, and lines that look like a table's rows but stand outside one (after a blank line, say) are named, and the check counts as not run, so that the app does not say "No problem found". No finding means only that these checks found nothing: they [find a part of the faults](table-check.md#what-it-catches).

Raised, lowered and struck text is caught only where a result still holds its tags. This project's own pipeline drops them before it stores a table, so in its results 10 to the sixth is already stored as 106, and is judged as that number ([issue #319](https://github.com/daharalabs/slm-ocr-pipeline/issues/319)).

Each check but the first runs in a process of its own, like the ones that [open documents](#documents-are-opened-apart), which is ended once it has answered, with a limit of 30 seconds. One that raises, takes too long, crashes, needs too much memory or gives back too much counts as not run, with the reason, and the document and the other checks are not affected. The first check only reads which parts failed, so it runs in the server, and what it marks cannot be lost with a process. An opened document is shown once its checks have run or have run out of time.

## Corrections

Choose a cell, a text, a formula or a table's caption, or go to a mark, then press **Change it** (or E), type, and press Enter. What was read stays beside what you put, struck through, and the app waits: once the change is saved it says that it is kept and was not checked, and one more Enter goes to the next mark. Escape leaves it as it was. Going anywhere else keeps what you typed, and looking at the page does not end the typing. A changed place says **Changed by you** and **Not checked since you changed it**, and the checks that ran are listed as not run on it. A part that was not read can be typed out. Where a row may be missing, **Add the missing row** puts it above the row where the sums show it; a row can be added above any other row too, and one that was added can be taken out; the arrows reach the cells of an added row as they do any other. A mark that is still open, on a table where you changed something else, says that it was worked out before your change. **Right as read** (or A) answers a mark without changing anything, and is as good an answer as a change. U takes back the last change and ⇧U makes it again, as the buttons **Undo** and **Redo** do, and **Put back what was read** restores one place. A change is saved as it is made; the masthead says *Saved*, and says so plainly if it could not be. What is not saved yet is kept when you leave the document, the list of documents says so and says nothing of the checks of that document meanwhile, and the browser asks before the page is closed. Where the app's answer to a save is lost, nothing is called saved until the app has been asked what its file holds.

What you put in place of something that was read is a **correction**: a text, a formula, a cell of a table, a table's caption (which holds the text written ahead of the table, and can hold figures), a row that was lost, or a finding you looked at and left as read. They are kept apart from the result, in `corrections.json`, which is described by [its JSON Schema](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/clients/app/src/slm_ocr_app/corrections.schema.json) and [an example](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/clients/app/src/slm_ocr_app/corrections.example.json). Each names its place and what was read there before. A place is a part, one of its blocks and, in a table, a row and a column, as the app shows them; a table's block with no row or column is its caption, corrected as a whole. A text with math in it is corrected in its source form. Boxes, the order and the types of parts cannot be corrected, and a caption that was not read cannot be added. The result file is never changed.

They are kept in `SLM_OCR_APP_DIR`, or `~/.local/share/slm-ocr/app`, readable by you alone, in a folder for each document and, inside it, for each result, both named by the hash of their content. So a document that is read again has a new, empty file, and the old corrections stay beside the old result. A sample's corrections are kept there too, never in the sample's folder.

A save replaces the whole file, and is on the disk before the app answers, so ending the app loses nothing that was answered as saved. If the disk takes the new file and then cannot confirm its folder, the change is in the file and is answered as saved, and the terminal says that it may not survive a power cut. Two windows on one document cannot overwrite each other: a save from one that did not see the latest is refused, with what is kept, and you are asked what to keep. What that came to stays on the screen until you close it, with each change of yours that was not kept. A save that is under way while its document is deleted is refused, and nothing is made anew for it. A full disk, or a folder that cannot be written, is said, and the file stays as it was. A file that cannot be read is left alone, and nothing is saved over it.

The checks do not yet run again on corrected figures.

## The pictures of the pages

The pictures come from the pipeline's own renderer, the code that draws the pages layout detection sees, so that a box of a result lies where it was found, on turned and cropped pages and turned images too. A browser test holds every outline to within 1 CSS pixel of a printed rectangle at 50, 100 and 200 %. Only the pages near the screen, and the one holding what you chose, have a picture, at most 12 at once, however long the document is. The page on the screen is drawn first, and nothing is drawn for a page you have scrolled past. A page that cannot be drawn says so and offers to try again; where drawing it took too long or ended the process, the app does not try it again unless you ask, so that it cannot hold up the other pages.

A picture is sent as JPEG at quality 90 with full colour resolution, not as PNG. Looked at 200 %, the two cannot be told apart, on a scan or on small print, and on a scan JPEG is several times smaller and many times faster:

| Page | JPEG | PNG |
| --- | --- | --- |
| A scan, 2339 x 1653 | 665 kB, written in 12 ms | 2,169 kB, written in 305 ms |
| Small print, 1653 x 2339 | 397 kB, written in 11 ms | 371 kB, written in 36 ms |

Measured on an Apple M6 with macOS 27.3.1, Python 3.12.16 and Pillow 13.0.0, the machine busy with other work, by `uv run --locked python clients/app/scripts/compare_pictures.py <folder>`, which also writes the parts to look at.

## What leaves your computer

The one host the app contacts is the engine. It asks the engine's `/health` whether it is ready, without any proxy of the environment and without following a redirect. The headers of `SLM_OCR_ENGINE_HEADERS`, which can hold a secret, go only to an engine that you named: where you named none, whatever listens at the default address gets no header, and the app says in one line that they are not sent. The page loads nothing from anywhere but the app: the typefaces and the two libraries it uses are part of the package. It checks for no update and sends no usage figures.

An engine that is not on your computer, by `localhost` or a loopback address, is refused unless you give `--remote-engine`, and then the page names it all the time: pictures of the regions of a document that the app reads go there. A document opened with its result, and a sample, are not read again, and nothing of them goes anywhere. Opening the page asks such an engine once whether it is ready, and the page does not ask again by itself, since each request can start a machine that was stopped to save money.

## Who else can reach it

A server on your own computer can be asked by a web page you happen to visit, and by other users of the computer. So:

- It listens on `127.0.0.1` only. There is no option for another address.
- It answers only requests whose `Host` is its own address and port, which defeats a web site that points its own name at your computer.
- It refuses a call from a browser that does not come from its own page, by `Origin` and `Sec-Fetch-Site`. A page on another port of your computer is refused too.
- Every call but for the page's own files needs a key, 256 random bits made at each start. The page's files can be read by anybody on the computer and hold nothing.

The browser gets the key in the fragment of the address, the part after `#`, which a browser sends to no server. The page takes it out of the address bar and keeps it for the tab. The browser is opened through a file that only you can read, so that the key is in no list of processes; the file is removed when the app stops. A terminal is shown the address with the key, so that you can open it by hand. Where the output goes anywhere else, which may be a log, the app names the file instead. Your browser's history can keep the first address with its key, which is of no use once the app has stopped.

A browser that is kept in a sandbox may not be able to read the file. Open the printed address then.

## What the page is held to

Every answer carries a content security policy that lets the page load only the app's own files, run no inline script or style and no `eval`, and ask nothing of another host. It requires [Trusted Types](https://developer.mozilla.org/en-US/docs/Web/API/Trusted_Types_API), so that the browser itself refuses a string where markup is expected; the one policy named is the one of [lit-html](https://lit.dev/docs/libraries/standalone-templates/), which writes every value as text. No answer is cached, and none has a header that would let another origin read it.

## Documents are opened apart

The server never decodes a document. That is done in processes of their own, one of which draws the pictures of the pages. They cap themselves as the [document check](api.md#document-checks) and the worker's [parse process](worker.md#the-parse-process) do, serve one document each, have a time limit for each request and a bound on each answer, and are ended and replaced when they pass one, crash, send what is not an answer or are refused memory. A document can fail, but cannot stop the app. macOS refuses the cap on address space, so on a Mac the time limits are what holds.

## Changing it

The files in `clients/app/src/slm_ocr_app/web/` are the files the browser runs: plain JavaScript modules and CSS, with no build step. Their types are written as JSDoc.

- `just check-app` checks types (TypeScript), format and lint (Biome) and runs Node's tests. It needs [Node.js](https://nodejs.org/) 22 or later.
- `just app-browsers` downloads the browsers for the tests, and `just test-app` runs all of the app's tests, in Chromium, WebKit and Firefox. `SLM_OCR_APP_BROWSERS` names fewer. Screenshots of each state, in both themes and at three widths, the browser's traces and a drawing of any box that does not fit are written to `clients/app/test-results/`. The accessibility check there uses [axe-core](https://github.com/dequelabs/axe-core) (MPL-2.0, unmodified, in tests only), which `just check-app` installs.
- The shapes of the interface are the models of `slm_ocr_app.shapes`; the browser's types of them are in `web/types.js`, and the sample recordings are held to both. A recording is a folder with `document.json`, `pages/1.json` and so on, and a picture beside each page.
- `vendor/` and `fonts/` hold files of the packages that [`NOTICE`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/NOTICE) names, byte for byte. To take a new version, change it in `package.json`, run `npm install --ignore-scripts` in `clients/app/`, copy the files again and update `NOTICE`; a test fails until they agree.

The design and its words are in [`DESIGN.md`](https://github.com/daharalabs/slm-ocr-pipeline/blob/main/clients/app/DESIGN.md).

## What it will not do

Out of milestone 14: uploads by strangers, accounts, several people on one document; submitting to a target's job API; office formats; adding a region that was missed, or changing a box, a type or the reading order; a box for each cell of a table; an interface in other languages than English, though documents may be in any; an installer or a desktop application; testing on Windows.
