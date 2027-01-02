# The app

`avikala app` opens a web app over the **pipeline**, served to your own computer alone. It is in [`clients/app/`](https://github.com/dahara-ai-labs/avikala/tree/main/clients/app/) (`avikala_app`) and is being built in [milestone 14](https://github.com/dahara-ai-labs/avikala/blob/main/plans/milestone-14-app.md). Terms in **bold** are defined in [`GLOSSARY.md`](https://github.com/dahara-ai-labs/avikala/blob/main/GLOSSARY.md). Why it has a server of its own is in [ADR 0012](adr/0012-the-app-has-a-local-server-of-its-own.md).

**What it does today:** you drop a **document** on it, it reads it with your **engine**, and you watch it being read: the page on the left, what was read on the right, tables, formulas and pictures among it. It also shows a document beside a result you already have, and the samples. It checks what was read, draws each **finding** on the page and in the text, takes you through them, keeps what you [correct](#corrections), and lets you [download](#downloads) the document as a Word file, a PDF, a web page, Excel, CSV, Markdown or JSON.

## Running it

It needs [uv](https://docs.astral.sh/uv/) and does not need Node. Install it from the [package index](https://pypi.org/project/avikala/), as the extra `app` of `avikala`. To read documents it needs the layout model's weights and an engine, which `avikala setup` fetches on a Mac with Apple silicon:

```sh
uv tool install --python 3.12 "avikala[app]"
avikala setup      # the layout model, the engine and the recogniser, once
avikala app        # then drop a document on the page
```

To try a commit that no release holds, install it from the repository instead, which needs Git:

```sh
uv tool install --python 3.12 "avikala[app] @ git+https://github.com/dahara-ai-labs/avikala.git#subdirectory=core"
```

In a checkout of the repository, run the commands with `uv run`, as below:

```sh
uv run avikala setup             # the layout model, the engine and the recogniser, once
uv run avikala app               # then drop a document on the page
```

The app starts that engine for the first document it reads, and says so on the document while it does, and ends it when the app stops; [what setup fetches](pipeline.md#what-setup-fetches) says what it needs and downloads. What already listens at `http://127.0.0.1:18080`, where [`just mac-engine`](pipeline.md#try-it-on-a-mac) listens, is used instead only if its list of models (`/v1/models`) names the one the profile reads with, and the page then says that the document was read by the engine there. Anything else there is sent no page: the app starts its own engine, or, where none is installed, says that something else listens there. It asks again as each reading begins. Any other engine that `avikala parse` can use can be named with `--engine-url`. The samples, and a document shown with its result, need neither.

```sh
uv run avikala app statement.pdf                          # read this one
uv run avikala app statement.pdf --result statement.json  # show a result you have
uv run avikala app --forget                               # keep nothing
```

It listens on a free port of `127.0.0.1`, opens your browser and prints the address. Ctrl-C stops it.

| Option | Variable | What it does |
| --- | --- | --- |
| `DOCUMENT` | | Take in a PDF, PNG or JPEG and read it, as dropping it on the page does. |
| `DOCUMENT --result RESULT.json` | | Show the document beside a [`result.v1`](contract.md) of it, as [`avikala parse`](pipeline.md) or a target made it. Nothing is read or kept. |
| `--forget` | | Keep what is taken in only until the app stops, in a temporary folder that it then removes. |
| `--port N` | | Listen on this port instead of a free one. |
| `--no-open` | | Open no browser; only say where the app is. |
| `--engine-url URL` | `AVIKALA_ENGINE_URL` | Where the engine is, without `/v1`. By default one that listens at `http://127.0.0.1:18080` and serves the model, or else the one `avikala setup` installed, which the app starts. |
| `--remote-engine` | | Allow an engine on another computer. |
| | `AVIKALA_APP_DIR` | Where what is taken in and its [corrections](#corrections) are kept: `~/.local/share/avikala/app` if not set. |
| | `AVIKALA_ENGINE_HEADERS` | Headers sent to an engine that you named with `--engine-url` or `AVIKALA_ENGINE_URL`, one `Name: value` a line, as for [`avikala parse`](pipeline.md). No flag takes them, as others on the computer can read a command line. |

What a document is read with are the settings of [`avikala parse`](pipeline.md), by the same flags and variables: `--profile`, `--model`, `--shape`, `--concurrency`, `--max-pages` and the rest, listed by `avikala app --help`. The model's name is by default the one the local engine serves the profile's recogniser under, and an engine on your own computer is asked for two parts at once, with half an hour for a request. A document can be at most 100 MB.

It exits with 0 once stopped, 1 if it could not start, such as when the port is taken or a file it was given is not there, and 2 for a wrong command line or variable.

## Reading a document

Drop a file anywhere on the page, or choose one. A file that is too large, has too many pages, needs a password, is empty or is not a PDF, PNG or JPEG is refused at once, with the reason.

The pages appear in the strip as soon as the document is opened, as blank sheets. A page shows its picture and the outlines of its parts once layout detection has found them, and the text fills in part by part. Pages finish in any order, each in its own place, and what you are looking at does not move as text arrives. A reading says which page it is at and has a button to stop it.

One document is read at a time. Another waits its turn and says which is being read. Closing the tab does not stop a reading; reloading the page shows it where it is. Stopping the app does stop it: the next start shows it as stopped, with what had been read. A reading that was stopped, or that failed, keeps every page and part already read, says that it is not finished, and can be read again from the start. What had been found and was not read stays where it stands, marked as not read because the reading ended, which is not the same as a part that failed. When a reading ends, to the end or not, the [checks](#what-is-checked) run on what was read, and their marks appear without moving what you are looking at; while it is read nothing is said to be checked, and what a reading ended before is neither a failure nor said to have no problem. Reading again takes the place of what was read before once it has something to show: until the parts of a first page are found, what was read before stays on the screen.

While an engine loads its model the page says that it is starting, and goes on by itself. A reading that cannot run says why and what to do: no engine is running, the local engine could not be started, the engine does not answer or stopped part-way, it serves another model than the profile names, something else listens where the engine would, or the layout model's weights are not there.

## What is kept

The documents you give it, what was read on them, and the languages you name are kept in `AVIKALA_APP_DIR`, or `~/.local/share/avikala/app` where that is not set, in folders and files that only you can read. Folders are named by the hash of the content; no file name is part of a path. They stay until you delete them: each in the list has **Delete**, and **Delete all** removes every one. Deleting removes the document, what was read on it and your corrections of it, after a question; nothing else is ever deleted. Two copies of the app can use one folder. A document that one is reading, or has waiting, the other can only be shown: it writes nothing of it, and says that the other copy is reading it. Each copy that starts an engine starts its own, so two that read at once hold the model in memory twice.

With `--forget` they are kept in a temporary folder, which is removed when the app stops. A process that is killed outright cannot remove it.

## A result you already have

```sh
uv run avikala parse statement.pdf --engine-url http://127.0.0.1:18080 --output statement.json
uv run avikala app statement.pdf --result statement.json
```

The browser opens at the document. Nothing of either file is copied or kept: the app reads them where they are, and writes to neither. It is refused, with the reason on the screen and in the terminal, when the document cannot be opened, is over 100 MB or has more than 500 pages, or when the result is over 64 MB (judged before it is read), is not a `result.v1`, or has other pages or page sizes than the document. If the document is moved or changed while the app runs, its pages are no longer shown, and the app says so.

## Looking at it

Choosing a part on either side, by pointer or by keyboard, marks it on both and brings the other into view; the arrow keys go from part to part, and Escape lets go. A part that was not read says why, with that part of the page enlarged beside it. On a narrow screen the two sides are two tabs.

What was read is shown as text, never as markup: [How it is shown](#how-what-was-read-is-shown), below.

If the app is stopped, the page it opened says so, keeps what it shows and how far you had come, and says how to go on: start the app again and open the address it prints, which has a new key.

Without any files the app lists the **samples**: five documents of our own, with invented names, and what a reader might have read from them written by hand, planted mistakes among it. They come with the package and need no engine and no model.

## How what was read is shown

Every string of a document and of its result is shown as text. None becomes markup, a link, an address, or the name of anything in the web page, and a character that would reorder the text, one with no width, a soft hyphen or a tag is shown as a mark with its name or number, so that it is neither obeyed nor passed over unseen. Not every character that is not seen has a mark: U+200C and U+200D, which words of many scripts are written with, stay as they are, and so do the marks of direction (U+200E, U+200F, U+061C), which honest Urdu and Arabic text holds, the Mongolian vowel separator between two Mongolian letters, and the flags that tags spell. The Excel and CSV files write them the same way, between square brackets; the Markdown is [the command's](pipeline.md), which writes each by its number between angle brackets.

- **Tables**, written as HTML or as Markdown, are drawn as tables, with their header cells, spans and caption, and figures to the right. A table is read by the same function as [the table checks](table-check.md), so that a cell has the same row and column in both. Few readers mark a table's headings, so its head is the rows at the top that the values below show to be one, by the rule [an export](export.md) uses, and a table that shows none has none. Heading cells are said as headings by a screen reader, name their column as you move through it, and stay in view as a long table is scrolled; a long table that is also wider than the text scrolls both ways in a frame of its own. No row can be added among the heading rows. It is drawn as a grid only where the grid holds all of its text: text around it is shown before or after it, and a table is shown as it was read, saying why, where it cannot be read as a grid, or holds markup that is not a table's. Raised, lowered and struck-out text in a cell is drawn so, and said so to a screen reader, so that 10 with a raised 6 is never taken for 106; where the cell is typed, and in what is kept of a change, it stands in plain characters, as `10^6`, `H_2O` and `~~850.00~~ 900.00`. The app sees such a mark only where the result still holds it. A table with a cell that reaches past its header rows has no head of its own, so that every value stands under its own column. A wide table scrolls in its frame and keeps its first column; a side that holds more fades away, so that part of a figure is not read as a whole one, and in "One at a time" the frame is scrolled to the marked cell. A right-to-left one starts at its right. A cell is chosen by clicking it, or from its part by Enter or the right arrow, or reached by Tab, then moved with the arrows, Home and End; Escape goes back to the part. The ribbon ties a chosen cell's row to the box of the whole table, since no place on the page is known for a row.
- **Formulas**, and math in text, are drawn as MathML by [Temml](https://temml.org/), loaded at the first one, which screen readers read. One that cannot be drawn shows its source and why.
  - A formula is kept to its own place: the app does not draw one with a command that moves, hides, overlaps or paints over what is written (such as `\raisebox`, `\rule`, `\kern`, `\hspace`, `\phantom`, `\llap`, `\smash`, `\colorbox` or `\cancel`), and each drawn one is clipped to a little around its own box. A negative space such as `\!` is left out. Nor does it draw one that defines commands of its own, uses `\label`, `\ref`, `\eqref` or `\sideset`, holds a `%` after which LaTeX would read nothing, or asks for a size far out of place. A formula's own colours are not used.
  - Between dollars, only what reads as math is drawn, since money and prose use dollars too: a span with words in it, an amount or a currency (such as `US$` or `$5-10m$`), or no sign of math is shown as it was read, dollars and all. Which text the pipeline [takes for math](pipeline.md#which-text-is-math) is not changed. This leaves some math as its source: a number alone (`$2$`), letters run together (`$abc$`), and math that holds a word outside `\text{}`.
- **Charts, pictures and seals**, those of a header or footer such as a logo or an emblem among them, show their picture, cut from the page's picture by their box, in their place in the reading order, with what was not read of them: what they show was not read, or only their lettering, which follows as text. Under it, where the app has the document's own file (not for a sample), **Save as PNG** saves that one picture, named by the document, the page and its number among the page's pictures, and **Copy**, in a browser that can, puts it on your computer's clipboard. Both are reached by the keyboard from its part, with Tab. A button says **Making it…** until the picture is there, which can take a while where another file is being made, and is not pressed twice; you can go on elsewhere meanwhile. That it was copied or saved is said of one picture at a time, until the next such press; why a picture could not be had stays at it until it is tried again. Another reading takes both away. The buttons keep their places whatever they say. One at a time, a picture that has a mark has both above the page's picture.
- **A page read whole** by a single-stage recogniser is shown as its headings, paragraphs, tables, code and formulas. Nothing says where on the page each stands.

What is very large is cut for its size, so that the page keeps answering, and says so: at most 500 parts of a page and 50,000 characters of one text, 200,000 of a page, 5,000 places of its tables and 200 formulas. The result file is never changed and holds all of it.

## Going through the marks

A finding is drawn as a **mark**: on the page an outline and a sign around its part, in the text a sign and a word on the cell, row or part it is about, and on the small page in the strip a sign. Each of the four kinds has a colour, a sign and an outline of its own, so that they are told apart without colour. A box stands only where a place is known: a table has one as a whole, and not its rows. A finding about a page as a whole, or about a part that is not on it, stands under the page's number.

**Side by side**, choosing a mark brings its page, part and row into view, ties the row to the part of the page with a ribbon, and shows below the text its kind, the row by its own words, the reason, what was read and expected, and that part of the page enlarged. The enlarged picture is scrolled near the row by the row's share of the table's height, as where a row stands on the page is not known. **One at a time** lists the places that need a look and shows one at a time: the kind as a headline, the page's picture, and what was read below it. The switch in the masthead, or V, changes between the two and keeps the place.

The button in the masthead counts the places and opens the list of all that was found: by page and kind, with a filter by kind, the pages to look at first, what could not be judged, and what was and was not checked. What could not be judged is stepped through only if you ask for it, there or beside the mark at hand. Where a check could not run, or did not look at all it should, both views say so first. Tables that a check of a result could not judge, small ones above all, are not marked one by one: a line under what was checked counts them and opens to their places, and the app then says "No problem found in what was checked". "No problem found" is said only of a document that was read to its end.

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

What a check says about one place that you should look at is a **finding**. Its kind is one of four: a part that *failed*, something *doubtful*, a figure that *does not add up*, or something that *could not be judged*, which claims nothing and is only counted and listed. Two checks run over a result: an opened one, and one read here once its reading has ended; a third, of the letters, where you [name the language](#naming-the-language-of-a-document). The last row below is not run by the app: it is what the reading itself says. A sample shows findings written by hand.

| Check | What it gives |
| --- | --- |
| Every part found was read | A finding for each element of the result that failed, with the reason the result holds. Print for which layout detection found no part is marked as not read where the pipeline notices it, with its place; [some is not noticed](pipeline.md#print-that-no-region-covers). |
| Shape and stated totals of tables | The [table checks](table-check.md): a row, a row of headings or an end of a table that looks wrong is doubtful; a stated total that is not the sum of its figures does not add up, at the cell where it is stated; a total that cannot be judged says why. A table that states no total is checked for its shape alone. A stated total is recognised by the words *total*, *subtotal*, *grand total*, *sum* and their German, French, Dutch, Italian and Spanish forms, and figures written in the digits 0 to 9: a total under another word, or in other digits such as those of Hindi or Bengali, is not recognised. What was checked says how many stated totals add up, are marked or could not be judged; where tables hold figures and no total is recognised in them, or where some are summed and another, with no total, has two amounts or more under one another (figures with decimals, with thousands set apart by commas, or with a currency sign; not the codes of goods under a heading such as "HSN", nor a column headed as numbers of something, such as "Khasra No."), it says so, and not everything is said to be checked; after a change it says only that none was recognised in the tables as they were read. A finding names its cell where the table is drawn as a grid, and the table as a whole where it is shown as it was read. |
| Parts the reader was not sure of | Where the reader gives its own certainty, a part it was unsure of is doubtful, and so is a page or a document with much of that; the headline says so while such a mark is open. It marks parts the reader was itself unsure of. It does not find a single wrong letter, a wrong figure in a table, most badly read print or bad English handwriting. There, a reading that does not hold it is listed, quietly, as not checked for it. |

Every table that is shown is checked, in a part of any type, but for those of a page read whole. The app never says that something is correct. A check that did not look at all it should have says so: a page read whole, a page that was not read, a table that cannot be read as rows and columns, and lines that look like a table's rows but stand outside one (after a blank line, say) are named, and the check counts as run in part where it looked at other tables, and else as not run; either way the app does not say "No problem found". No finding means only that these checks found nothing: they [find a part of the faults](table-check.md#what-it-catches).

A table with raised, lowered or struck text is checked like any other: a cell says the mark in plain characters, as `10^6` or `~~12~~`, such a figure is not summed, and a total that needs it is said not to be judged.

Each check but the first runs in a process of its own, like the ones that [open documents](#documents-are-opened-apart), which is ended once it has answered, with a limit of 30 seconds. One that raises, takes too long, crashes, needs too much memory or gives back too much counts as not run, with the reason, and the document and the other checks are not affected. The first check only reads which parts failed, so it runs in the server, and what it marks cannot be lost with a process. A document is shown with its findings once its checks have run or have run out of time. What they said of one read here is kept beside it, and they run again in another version of the app.

## Naming the language of a document

The reader can give a part back in the letters of another language and say nothing of it. Where you say which language a document is in, the parts that are in other letters are marked: it is [the pipeline's own check](pipeline.md#naming-the-language-of-a-document), with its bounds and with what it cannot see. It does not change how anything is read, and the language is never handed to the reading.

- **Where you give documents**, a line says *Language: not named*, with **Change**. What you choose holds for all the files given at once, and is offered again the next time.
- **At a document** the same line stands below the text while no part is chosen, and **Language** is always behind **More**. Naming it, or another, does not read the document again: what you changed and answered stays, and a mark that goes comes back, with your answer to it, when the language is named again. While something you typed is not saved, you are asked first.
- **At a mark** for letters, **Change the language** stands beside **Right as read**.
- A language that is [not usable yet](pipeline.md#languages) says so in the list and under the line, before anything is read.
- A language that was only *remembered* from before is set aside for a document that comes back wholly in Latin letters: nothing is marked for it, and the line says so. Not so for Kokborok, Konkani and Santali, which are written in Latin letters too: they stay named, as nobody can tell such a document from an English one, and the headline is **Nothing was marked**.
- Where no language is named and the text is in two kinds of letters besides Latin, each with 40 letters or more in parts that are chiefly in it, one line above the text asks which language the document is in. It takes no focus and can be closed; a document is asked about once. A form in two Indian languages is asked about too.

**No check reads the words.** So where a language other than English is named, or more than one, or most of a document's letters are not Latin, "No problem found" is not said: the headline is **Nothing was marked**, with a line that says to compare the words with the page.

The letters are counted in a process of their own, with a limit of 30 seconds, after each reading and each change of language. A document is shown without waiting for it longer than a second, saying *Checking the letters…*, and its marks follow; where it cannot be done, the check is said not to have run, and nothing else suffers. A file that you download waits for it.

## Corrections

Nothing is corrected while a document is being read; once the reading has ended, to the end or not, it can be. Opening a document fetches what you changed before first: E or U pressed before that is here, or before the first place is shown, is done once both are, if you are still at that place, and other keys do nothing until then, so type once the field is open. A answers only a mark that is shown: it waits for what you changed before, and pressed before the mark is shown it answers nothing and says so. Escape, or choosing another place, takes it back. Where a key cannot do what it asks, the top of the window says why for a few seconds. Choose a cell, a text, a formula or a table's caption, or go to a mark, then press **Change it** (or E), type, and press Enter. What was read stays beside what you put, struck through, and the app waits: once the change is saved it says that it is kept and [what was checked again](#checked-again-after-a-change), or that it was not checked, and one more Enter goes to the next mark. Escape leaves it as it was. Going anywhere else keeps what you typed, and looking at the page does not end the typing. A changed place says **Changed by you** and, where no check has looked at it since, **Not checked since you changed it**, and the checks that did not look at it are listed as not run on it. A part that was not read can be typed out, and so can print that no layout region covers. A cell is typed in plain characters, with a raised figure or a struck one written as `10^6` or `~~850.00~~ 900.00`. Where a row may be missing, **Add the missing row** puts it above the row where the sums show it; a row can be added above any other row below the headings too, below the last row of a table, and above or below one that was added, which can be taken out; the arrows reach the cells of an added row as they do any other. A mark of a check that did not run again, still open on a table where you changed something else, says that it was worked out before your change. **Right as read** (or A) answers a mark without changing anything, and is as good an answer as a change. U takes back the last change and ⇧U makes it again, as the buttons **Undo** and **Redo** do, and **Put back what was read** restores one place. A change is saved as it is made; the masthead says *Saved*, and says so plainly if it could not be. What is not saved yet is kept when you leave the document, the list of documents says so and says nothing of the checks of that document meanwhile, and the browser asks before the page is closed. Where the app's answer to a save is lost, nothing is called saved until the app has been asked what its file holds.

What you put in place of something that was read is a **correction**: a text, a formula, a cell of a table, a table's caption (which holds the text written ahead of the table, and can hold figures), a row that was lost, or a finding you looked at and left as read. They are kept apart from the result, in `corrections.json`, which is described by [its JSON Schema](https://github.com/dahara-ai-labs/avikala/blob/main/clients/app/src/avikala_app/corrections.schema.json) and [an example](https://github.com/dahara-ai-labs/avikala/blob/main/clients/app/src/avikala_app/corrections.example.json). Each names its place and what was read there before. A place is a part, one of its blocks and, in a table, a row and a column, as the app shows them; a table's block with no row or column is its caption, corrected as a whole. A text with math in it is corrected in its source form. Boxes, the order and the types of parts cannot be corrected, and a caption that was not read cannot be added. The result file is never changed.

They are kept in `AVIKALA_APP_DIR`, or `~/.local/share/avikala/app`, readable by you alone, in a folder for each document and, inside it, for each result, both named by the hash of their content. So a document that is read again has a new, empty file, and the old corrections stay beside the old result; of one that was not read to its end, what was read stands for the result. Where a second reading gives the same result to the letter, it is that result, and its corrections are there. A sample's corrections are kept there too, never in the sample's folder.

A save replaces the whole file, and is on the disk before the app answers, so ending the app loses nothing that was answered as saved. If the disk takes the new file and then cannot confirm its folder, the change is in the file and is answered as saved, and the terminal says that it may not survive a power cut. Two windows on one document cannot overwrite each other: a save from one that did not see the latest is refused, with what is kept, and you are asked what to keep. What that came to stays on the screen until you close it, with each change of yours that was not kept. A save that is under way while its document is deleted is refused, and nothing is made anew for it.

**Read it again** is offered on every document that the app read, also one with nothing left to read, as a later version may read it better: below the text while no part is chosen, with **Delete** beside it, and at any time behind the three dots at the top, **More**; a sample and a result that you opened have none. A file that you give it again and that was read to its end is not read again by itself: its kept reading opens, and the page says so, with **Read it again** beside it. So does one of which a new reading stopped or failed before it had read anything: what is shown then is still the whole reading of before, and **Read it again** asks before giving that up. A window that has not heard that another one had the document read again is told so when it asks from the reading it still shows, and shows the one that stands. **Read it again** first saves what is typed. Where a reading came to its end with every part read, the app always asks before it gives it up: the new one takes its place, and if it stops part way, only what it had read by then is there. A new reading starts without your changes, unless it reads exactly as the one before did, so where there are any the app asks first and says how many, also when you give it a file again whose reading stopped or failed (one named on the command line is then opened as it stands); after it, the document lists them, each with its page, what was read there and what you had put, with a button that copies your text. The list stays until you close it, also after a reload or a new start of the app; it can be folded to one line that says how many, which closes nothing, and the list of documents says meanwhile that changes of an earlier reading are not on this one. Closing it deletes nothing. A change you took back counts as a change until the taking back is saved; what cannot be saved is listed only while the page stays open. If another window has the document read again meanwhile, what was not saved in this one is listed, what you were still typing too, each with a button that copies it. **Delete** takes the corrections with the document, saved or not, after its own question; a window that still held a change of it says that the document was deleted, on whatever page you are, until you close that word. A document that is only not listed, because the app was started without it, is not said to be deleted: what was not saved of it is held while the page stays open. A full disk, or a folder that cannot be written, is said, and the file stays as it was. A file that cannot be read is left alone, and nothing is saved over it.

### Checked again after a change

The check of [tables](table-check.md) runs again on a table of which you changed a cell or added a row, once the change is saved, with your figures in place of the read ones. A mark goes only where something shows that it is settled. A sum says **Adds up now**, and is no longer counted, only where the same total was judged again and holds; one that still fails says what is found on your figures; one that can no longer be judged, as with words where a figure was, or is no longer a total, as with its label changed, says so and stays open. A doubt about a place goes only where you changed that place and the check, able to judge it, finds nothing there now; every other mark stays open, even where you may have put right what it was about, as with a row that has too few cells: you can say that it is right as read. A fault that your change made is marked. No table of a page read whole is checked. It runs in a process of its own, like the other checks, and until it has answered, or where it could not, the table is said not to be checked. No other check runs again, the one for a lost column among them: beside a mark and in the list of what was found, each that did not is named. What it does not look at, a text, a formula, a caption or a part that was not read and you typed out, stays **not checked**. It adds up what a table states and nothing more: it is not accounting advice, two mistakes can cancel each other out, and a sum that fails can be the document's own.

## Downloads

**Download**, in the masthead, is there once a document's reading has ended, with anything read. What you typed is saved first. The screen says, before you take anything, what the files will not hold or still hold open: parts and pages that were not read, marks that are still open and those you answered, checks that did not run or ran on only part of the document, changes that are not saved, and changes of an earlier reading. The files say the same.

The files stand in three groups, to read and send, the figures, and for programs and notes, and each row has one main button; a second button beside it gives the same another way.

| File | What it holds |
| --- | --- |
| Word | A `.docx` of every page: headings, lists, tables with their merged cells and repeated heading rows, pictures, and the same lines as the Markdown. It is written by the pipeline's own [writer](export.md): what is as simple as a subscript or a Greek letter is set as text, and other formulas are kept as LaTeX, as they were read. It carries the language you named, as the web page does. |
| PDF | Not a file of the app's: [your browser prints it](#printing-and-pdf). |
| Web page | One `.html` file that holds its pictures and loads nothing, for a browser or a phone: no script and no link, and a content security policy that lets it fetch nothing. It says what the Word file says, and sets a fraction, a root or a sum of a fair size as maths, which the Word file keeps as LaTeX. |
| Excel | The workbook of [the export](export.md): a sheet for each table, with the figures as numbers where that is certain, and sheets that list every finding, those said under a check among them, every correction with its page and place, and each check with how far it ran. A finding that holds with your change, or that you answered, is listed with that; it marks no cell and is counted as settled, not among those to look at. Text that starts like a formula is text. Offered where a table was read and one workbook can hold them all; else the screen says why. |
| CSV | The second button beside Excel: the same tables as CSV files in one zip, with the lists beside them; the list of checks is `extra-1-checks.csv`. |
| Markdown | Every page in reading order, as [the command](pipeline.md) writes it, its footnotes and its lines for a table that may have lost a column, a text in another script or one the reader was not sure of among them, starting with the same notes and each open finding with its place and reason, then each you answered, fifty of each and the rest counted. A part or a page that was not read says so where it stands, a part you typed says that you typed it, and a finding you answered says what you answered. Text that stands for a character that would reorder the text around it is shown as it is written. |
| Markdown with pictures | The second button beside Markdown: a zip of the Markdown and a folder `figures` of its pictures, which it links, with `figures.json` that says which picture is which element: the files, names and list that [`avikala parse --figures`](pipeline.md#saving-the-pictures) writes, cut from the document's own file at the pipeline's resolution. Offered where there are pictures and the app has the document's file. |
| Pictures | Those pictures and `figures.json` alone, in one zip. |
| JSON | The result as read, [`result.v1`](api.md): the file as it is, byte for byte, of a document that was read to its end. Your changes and answers are a second file, in the shape of [corrections](#corrections): what a machine read and what a person wrote are never mixed. |

Where you changed something, Word, the web page, Excel, CSV and Markdown, with pictures or without, hold your changes; **As read** gives them without: nothing you typed is in any sheet or file of it, it says how many of your changes are not in it, and its name and top say so. The marks you left as read are still said. In the Word file and the web page the notes name a place in words, by its page, what it is and, in a table, the row's own first words; the identifiers of elements are in the Markdown, Excel and CSV, which programs read. Of a reading that did not reach the end, each part and page that was not read stands in the JSON as a failed element with why, as the command writes what it could not read; its name says *partly read*, the screen names the unread pages and parts before you take it, and the other files name them in their text. The names of the files are the document's, without what a system could take for a path or a command, in any script.

Word and the web page hold at most 200 MiB of pictures, within the same 90 seconds, and say in the file and on the screen what is left out; a sample's say that they hold none. A document too long for one of them, past the pipeline's limits, is said on the screen, and the other files can still be had.

The pictures of one zip take at most 300 MiB, and cutting them at most 90 seconds, within the limits below; past either, or past the [limits of the pipeline](pipeline.md#saving-the-pictures), `figures.json` and the Markdown in the zip name what is left out and why, and the screen says how many of how many the zip holds, and how many are not in it by each of those reasons. A zip holds only what the text shows: of a part that was found and not read, as where a reading was stopped, no picture is cut, and `figures.json` names it so. Before, it says where there are so many that a zip may not hold them all. The time of the pictures is looked at between pages and pictures, so a single page that takes longer to draw than the process is given ends the process: the screen says that it took too long, nothing is handed over, the pictures cut until then are removed, and the other files can still be had. They are cut in a folder of the system's temporary folder, which is removed with the request. An app that is killed while it cuts, or loses its power, cannot remove it: a later start of the app does, once the folder was last written over an hour ago. It removes it only where nothing speaks against it: a folder of exactly that name, of the same user, open to no other, holding nothing but pictures and `figures.json`, and of no app that runs; not on Windows.

The files are made in a process of their own, with a limit of 120 seconds, so that a large document holds nothing else up and cannot stop the app; only the JSON of a document that was read to its end is sent as it is. A file that could not be made is said under its button or, where you have closed that screen, in a line on the page that stays until you close it and takes nothing from what you are typing.

### Printing and PDF

**Print…**, the row "PDF", opens your browser's print window, where you choose "Save as PDF" (in Safari on a Mac, the PDF button of the system's window). Before the window opens, the app first brings the screen up to what it keeps, as another window may have saved a change or read the document again, then brings the text of every page, every picture and every formula, saying how far it is, with **Stop**. Where one of them cannot be had, where your change and another window's are still to be put together, or where the document changes while the pages are gathered, it prints nothing and says why: no sheet is missing without a word, and the notes and the figures are of one moment. The notes of the download screen stand at the top of the first sheet, and after the text, on the last sheet, **Places to look at** lists each open mark and each that you answered, with its page, place and reason, and a small number stands at its cell or words; and the window's title, which browsers give the file as its name, is the document's name. It prints what the screen shows, with your changes: there is none of the document as read. A table or a formula that is wider than a sheet is printed smaller, and where that would be smaller than 6 pt a line beside it says so and names the file that has all of it, and what the screen [cuts for its size](#how-what-was-read-is-shown) is cut on paper too, and says so. The app promises no more than the print window: whether the file is saved, what it looks like beside the original and whether it is accessible are the browser's.

Printing a document that is open with the browser's own command prints what was read, with its marks, in dark ink on white whatever the theme, but without that care: a page or a picture that the app has not fetched yet can be missing.

## The pictures of the pages

The pictures come from the pipeline's own renderer, the code that draws the pages layout detection sees, so that a box of a result lies where it was found, on turned and cropped pages and turned images too. A browser test holds every outline to within 1 CSS pixel of a printed rectangle at 50, 100 and 200 %. Only the pages near the screen, and the one holding what you chose, have a picture, at most 12 at once, however long the document is. The page on the screen is drawn first, and nothing is drawn for a page you have scrolled past. A page that cannot be drawn says so and offers to try again; where drawing it took too long or ended the process, the app does not try it again unless you ask, so that it cannot hold up the other pages.

A picture is sent as JPEG at quality 90 with full colour resolution, not as PNG. Looked at 200 %, the two cannot be told apart, on a scan or on small print, and on a scan JPEG is several times smaller and many times faster:

| Page | JPEG | PNG |
| --- | --- | --- |
| A scan, 2339 x 1653 | 665 kB, written in 12 ms | 2,169 kB, written in 305 ms |
| Small print, 1653 x 2339 | 397 kB, written in 11 ms | 371 kB, written in 36 ms |

Measured on an Apple M6 with macOS 27.3.1, Python 3.12.16 and Pillow 13.0.0, the machine busy with other work, by `uv run --locked python clients/app/scripts/compare_pictures.py <folder>`, which also writes the parts to look at.

## What leaves your computer

The one host the app contacts is the engine. As the page opens it asks the engine's `/health` whether it is ready, without any proxy of the environment and without following a redirect; to read a document it asks which models the engine serves and sends it pictures of the document's parts, or of its pages where a page is read whole. The headers of `AVIKALA_ENGINE_HEADERS`, which can hold a secret, go only to an engine that you named, and only the server and the process that reads hold them: where you named none, whatever listens at the default address gets no header, and the app says in one line that they are not sent. The page loads nothing from anywhere but the app: the typefaces and the two libraries it uses are part of the package. It checks for no update and sends no usage figures.

An engine that is not on your computer, by `localhost` or a loopback address, is refused unless you give `--remote-engine`, and then the page names it all the time, beside each document it reads, can read again or has read: pictures of its regions go there. Where a document was read by another engine before, both are named. A document opened with its result, and a sample, are not read, and nothing of them goes anywhere. The start page asks such an engine whether it is ready once as it is opened, and does not ask again by itself, since each request can start a machine that was stopped to save money; opening a document or a sample asks it nothing, and a reading asks before it begins.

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

The server never decodes a document. That is done in processes of their own: one draws the pictures of the pages, each reading has one, and the one that makes the downloads opens the document to cut its pictures. They cap themselves as the [document check](api.md#document-checks) and the worker's [parse process](worker.md#the-parse-process) do, serve one document each, have time limits and a bound on what they send (a reading has a limit of its own for each step on the document, such as rendering a page, which the wait for the engine is no part of), and are ended when they pass one, crash, send what is not an answer or are refused memory. A reading that ends so is shown as not finished, and the next one starts with a new process. A document can fail, but cannot stop the app. macOS refuses the cap on address space, so on a Mac the time limits are what holds.

## Changing it

The files in `clients/app/src/avikala_app/web/` are the files the browser runs: plain JavaScript modules and CSS, with no build step. Their types are written as JSDoc.

- `just check-app` checks types (TypeScript), format and lint (Biome) and runs Node's tests. It needs [Node.js](https://nodejs.org/) 22 or later.
- `just app-browsers` downloads the browsers for the tests, and `just test-app` runs all of the app's tests, in Chromium, WebKit and Firefox. `AVIKALA_APP_BROWSERS` names fewer. Those that read documents use the layout model's weights and are skipped without them; the engine is always a stand-in. `just test-app-loopback` reads one in a network namespace with only a loopback interface, on Linux. Screenshots of each state, in both themes and at three widths, the browser's traces and a drawing of any box that does not fit are written to `clients/app/test-results/`. The accessibility check there uses [axe-core](https://github.com/dequelabs/axe-core) (MPL-2.0, unmodified, in tests only), which `just check-app` installs.
- The shapes of the interface are the models of `avikala_app.shapes`; the browser's types of them are in `web/types.js`, and the sample recordings are held to both. A recording is a folder with `document.json`, `pages/1.json` and so on, and a picture beside each page.
- `vendor/` and `fonts/` hold files of the packages that [`NOTICE`](https://github.com/dahara-ai-labs/avikala/blob/main/NOTICE) names, byte for byte. To take a new version, change it in `package.json`, run `npm install --ignore-scripts` in `clients/app/`, copy the files again and update `NOTICE`; a test fails until they agree.

The design and its words are in [`DESIGN.md`](https://github.com/dahara-ai-labs/avikala/blob/main/clients/app/DESIGN.md).

## What it will not do

Out of milestone 14: uploads by strangers, accounts, several people on one document; submitting to a target's job API; office formats; adding a region that was missed, or changing a box, a type or the reading order; a box for each cell of a table; an interface in other languages than English, though documents may be in any (not all of them are read well: see [languages](pipeline.md#languages)); an installer or a desktop application; testing on Windows.
