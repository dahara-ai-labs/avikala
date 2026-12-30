# The app's design

How the app looks and behaves, as the owner answered the clickable design on 2026-12-27 ([milestone 14](../../plans/milestone-14-app.md), task 14.1). That design's scripts went when the app took their place (task 14.3); pictures of the screens are in [`design/screens/`](design/screens/), those of the marks, of correcting, the list of what was found, the turned scan, the page read whole, the download screen, a table that may have lost a column, a mark about the whole document and a total that can no longer be judged as the app now shows them and the rest as that design drew them, and its style files, for the parts not built yet, in [`design/css/`](design/css/). Whom the app serves and what it may never claim is in [`PRODUCT.md`](PRODUCT.md).

The values are in [`src/avikala_app/web/tokens.css`](src/avikala_app/web/tokens.css), which the app uses. That file is the record of them, and this one says what they are for.

## The idea

Checking a page is what an editor does, so the app is an **editor's desk**: white paper, a red pencil, a highlighter, a blue pencil, and what was blacked out. It speaks with the large, sure voice of a magazine, and only where it has something to say. Everything else is quiet, so that the page is the evidence.

The one thing to remember is the **ribbon**: a mark's colour runs from its part of the page, across the fold, to the very row it is about.

## Colour

The greys have no tint and the paper is white, so that a page keeps its own colours. A colour is there only with a meaning. It is used as a full field, with a sign and a word, so that it can be told without colour.

| Meaning | The desk | Field | Sign | Outline on the page |
|---|---|---|---|---|
| Does not add up | red pencil | red, `#cf280f` | crossed equals sign in a diamond | double line |
| Doubtful | highlighter | yellow, `#ffd60a` | question mark in a circle | dashed |
| Not read | blacked out | black; white in the dark | cross in a square | solid, hatched |
| Could not be judged | – | grey | bar in a dotted circle | dotted |
| Changed by you | blue pencil | blue, `#1b3fe0` | pencil | thin line |
| Chosen, with no mark | – | none | none | thick line |

- Green is not used, as nothing is ever said to be right.
- What was found and not read because the reading ended is not a part that failed: it is grey and dashed, on both sides, with a minus and the words why.
- A mark that was looked at and left is neutral, with a tick. While something is being corrected, the mark keeps its colour until it is saved.
- A document with marks of several kinds has a neutral sign for their count.
- On the page's picture the colours are those of the light theme in both themes, as a page is never dark.

The app's name stands in the masthead of the start page, in both scripts and in the colours of the logo: ink and gold on white, ivory and gold on dark. The colours are the logo's alone. Beside a document they would read as a mark, since yellow is for what is doubtful, so the logo does not stand there. The files are copies of those in `docs/assets/logo/`, and a test holds them the same.

## Type

| Face | For | Never for |
|---|---|---|
| **Redaction** | the document's name, headlines, the names of marks, page numbers | a sentence with a figure, or anything that was read: its 1 looks like an I |
| **Redaction 35, 50, 70** | the name "Doubtful" (35) and "Not read" (70), and the headline of the first screen, which comes into focus as one reads it | anything longer than a few words |
| **Atkinson Hyperlegible Next** | what was read, the reason for a mark, every control | – |

Atkinson Hyperlegible Next is there for a reason: its 0 and O, and its 1, l and I, cannot be taken for one another. What was read is 17 px, in lines under 70 characters, and 16 px in a table; on a phone a table is 13 px, so that its figures fit side by side. Figures have equal widths, and stand to the right.

A headline with a count says it in words, "Four places need a look". One that must hold a figure is set in the sans.

Both are under the SIL Open Font License 1.1 ([ADR 0005](../../docs/adr/0005-licence-and-terms-constraints.md), [`NOTICE`](../../NOTICE)).

## The two views

A switch in the masthead, or the key V, leads from one to the other. The corrections go along, and so does the place: a mark leads to the same mark, and a page to the first mark from that page on. The masthead is the same in both, but that only side by side has Find, and there the count of places opens the list of all that was found.

- **Side by side**, which opens first. The page left, what was read right, and the ribbon across, for the part that is chosen or pointed at; it starts at the part itself. The two sides scroll together. Below the text a panel in the mark's colour holds its name, the row by its own words, the reason, that part of the page's picture enlarged, and what one can do. After a change, the word that it is kept and "Next mark" stay at the panel's foot, and what is above them scrolls to the changed line; where there is no room for the line in both halves of its picture, they get lower and keep it. In a window less than 700 px high the enlarged picture is left out, as the text needs the room; "Show larger" has it.
- **One at a time.** Left, the places that need a look, as a list of contents with their page numbers. Right, the mark as a headline, the page's own picture, and what was read right below it, with the columns about where the page has them.

On a phone there are three tabs: the text, the page, and one at a time. The picture beside a mark is then in two halves, the row's name above and its figures below.

## Rules of behaviour

1. **Choosing on either side shows the other at once**, and never opens anything.
2. **A box is drawn only where the place is known.** A table's place is known as a whole, and not that of its rows, so the ribbon starts at the whole table. The enlarged picture is only scrolled near the row.
3. **A change is saved with Enter, and the app then waits**, saying that it is kept only once it is, and then what the check of its table says of your figures, or that it was not checked. One more Enter goes to the next mark.
4. **What was read stays in sight:** struck through beside the new figure.
5. **A row that was lost can be added**: above the row where the sums show that it is missing, above any other row below the headings, below the last row of a table, and above or below a row that was added. It is typed where it will stand. An added row is reached and changed as any other row is.
6. **"Right as read" is as good an answer as a change.** The button for a change says "Change it", and not "Correct", which could be read as a claim.
7. **Where a check could not run, or ran on only part of the document, that is said first**, in both views, and never "No problem found" or "Every mark is dealt with". A part that was left unread, or a sum that was kept as read, still says so when it is chosen. After a change, each check is listed as not run on what it has not looked at since.
8. **Sums run over the whole document.** While a page is not read, none are shown, and the app says which page is missing.
9. **Motion answers an action**, in under 200 ms. The one thing that moves by itself is text appearing as it is read. With `prefers-reduced-motion` nothing moves.
10. **Every action works by keyboard**, and the focus is always to be seen: after each step it is on the mark, or on what comes next. Single letters can be turned off as keys, for both views at once.
11. **What is being typed is not lost** by looking at the page, and going elsewhere saves it, as leaving a table's cell does everywhere. While it is typed, no key answers, undoes or starts it over. What could not be saved is kept when the document is left, and the list of documents says so. Nothing is called kept that was not: after another window saved first, or had the document read again, the app says what became of each change until the person closes the note. A reading that left no part unread is not given up without a question. Before a document is read again, also by giving the file again, the app says how many changes the new reading starts without, and lists them afterwards until the person closes the list, which can be folded to one line meanwhile. A change taken back and not saved counts like one typed and not saved. "Deleted" is said only of what the app says was deleted.
12. **A figure shows its picture** (asked for by the owner on 2026-12-28). A chart, a photograph, a drawing or a seal stands in the text where it is read, cut from the page's picture by its box, at about its size on the page, so that a logo stays small. Under it the app says what was not read: what it shows, or all but its lettering, which follows as text; and its caption follows as the reading order has it. It keeps its room before the picture is there, and is never inverted. A logo or an emblem in a header or footer is shown the same way, in its place. Under each, two plain buttons save it as a PNG or copy it, where the app has the document's file to cut it from (#372). A button that is at work says "Making it…", as on the download screen. Each keeps the room of the longest it says, so that none moves. What was had, copied or saved, is said of one picture at a time, until the next press; why one could not be had stays at it until it is tried again; another reading takes both.
13. **A changed place says so for as long as it is true:** "Changed by you", and, until a check has looked at it again, "Not checked since you changed it.", in both views, in the list and to a screen reader. A mark left open on a table where something else was changed says "Worked out before your change, and not again since." A mark is answered only by an answer to it: a change of all that it names, a row added where one is missing, or "Right as read".
14. **A table keeps its headings** as it is scrolled: at the top of the text's side where it fits, and else at the top of its own frame, which for a long table takes three quarters of the height, so that the headings and the sideways scrollbar are both in sight. Headings that would take more than about a third of the height scroll with their rows.
15. **A column that may be missing is a gap**, ruled and widened between the two columns where the place is known, and no column that was read is coloured for it. Where the place is not known the mark is on the table as a whole. It is always "may have lost": no check can tell that one has.
16. **A side that holds more fades away.** Of a table wider than its place, what is cut at the edge or goes under the first column fades out, so that no part of a figure is read as a whole one; a line below says that there is more. What is gone to in such a table, and what was just put there, is brought clear of that fade and of the column that stays.
17. **What a check could not judge in small tables makes no marks.** One line under what was checked says how many tables were not checked, and the headline is "No problem found in what was checked". A table that lies on its side, is too grainy or has no picture is named there with its reason; the others open from the line; each is a way to its table, which says why when it is chosen.
18. **A sum that holds after a change says so.** Its mark turns to the blue of a change, says "Adds up now", and is no longer counted; what it said of the read figures stays, as what was found in what was read.
19. **Taking a document away is one screen**, opened by one button: a sheet over the desk headed "Take it with you.", which says first what the files will not hold and what is still open in them, and only then offers the files, as a list of contents with one button each. It is no menu. A file is offered only where there is something to put in it; the pictures, and the Markdown with them, with how many. A zip that could not take every picture says how many it holds and why, on the screen and in its list. On a phone it fills the screen.

## Words

Plain, in sentence case, and about the document: "178.60 was read as paid out, but the balance falls by 118.60 on this row." A row is named by its own words, "9 Mar, Water, Eastmere Supply", and not by a number. The app says "No problem found", with what was checked, and never that something is correct.

## The answers

Given by the owner on 2026-12-27.

| Question | Answer |
|---|---|
| Which of the two directions? | Both, in one app, with a switch. Side by side opens first |
| The look | Not the plain first round: one with more character, like an editorial magazine. The editor's desk was then agreed |
| Colours and signs | Agreed as above |
| The wording of the marks | Agreed as above |
| How correcting feels | It waits after each change, in both views |
| A row that was lost | It can be added; the plan has it since |
| The typefaces | Redaction and Atkinson Hyperlegible Next, with the amendment of ADR 0005 |
| Formulas | Temml |

## Known weaknesses

- Side by side has less of the desk's character than one at a time.
- On a phone a mark's panel takes about half of the screen.
- Not yet tried: a screen reader; task 14.10 does so. The app's frame runs in the WebKit and Firefox that its tests drive (14.2); the design's screens were not tried in either, and Safari itself not at all.
