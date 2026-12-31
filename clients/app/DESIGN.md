# The app's design

How the app looks and behaves, and why. The look is the owner's choice of 2026-12-30, out of two that ran in the app beside the one before them; the behaviour is as the owner answered the clickable design on 2026-12-27 ([milestone 14](../../plans/milestone-14-app.md), task 14.1), and as it has grown since. Pictures of the screens are in [`design/screens/`](design/screens/), made from the running app by [`scripts/make_screens.py`](scripts/make_screens.py). Whom the app serves and what it may never claim is in [`PRODUCT.md`](PRODUCT.md).

The values are in [`src/avikala_app/web/tokens.css`](src/avikala_app/web/tokens.css). That file is the record of them, and this one says what they are for.

## The idea

Checking a page is what an editor does, so the app is an **editor's desk, cleared**. Two sheets lie on it: the person's page, and what was read from it. Everything else is the room round them, and keeps quiet.

Three things follow from it.

- **The light is on the page.** It is white, in full ink, in either theme and at every mark: it is the evidence, and a person compares with all of it. Nothing is laid over it but the frames of what was found. At a mark the room steps back a little, and never the page.
- **The ribbon joins the sheets.** It is the one thing to remember: a mark's colour runs in full from its part of the page, across the fold, to the very row it is about, with an edge that is seen where its field is as light or as dark as the desk.
- **The marks are done with the desk's own tools:** a red pencil, a blue pencil, a highlighter, and black tape for what was not read. So a colour is there only with a meaning, and what is pressed is ink.

By day the desk stands in a cool north light; by night it is dark. The system's setting chooses, and a switch in the app overrules it.

## Surfaces

A change of surface divides, and not a line. There are five, and each says of itself what stands on it.

| Surface | Token | What it is |
|---|---|---|
| The room | `--room`, and `--room-at-mark` | Behind everything, with the bars, the list of marks and the panel of the mark at hand, which lie on the desk and in no frame |
| A shelf below | `--room-deep` | The samples, once a person has documents of their own |
| The page | white | The picture of the person's page, always white |
| A sheet | `--sheet` | What was read. White by day; dark by night, as a second white sheet glares there |
| Laid over | `--raised` | Questions, menus, the list of what was found, the screen to take a document away. What is let into one of these or into a sheet is `--well` |

There are two shadows: `--lit`, under paper, and `--lift`, under what is laid over the desk. Buttons, bars and panels have none. Blur is on two small bars that content passes under, the start page's masthead and the page's size; where a browser has none, or less of it is asked for, they are whole.

## Colour

The greys of the sheets have no tint, and the room's by day has a little blue, as north light has; the page is white, so that it keeps its own colours. A colour with a meaning is always there with a sign and a word, and on the page with an outline of its own, so that it can be told without colour.

| Meaning | The tool | Field | Its name in the panel | Sign | Outline on the page |
|---|---|---|---|---|---|
| Does not add up | red pencil | red, `#cc2a10` | written in red | crossed equals sign in a diamond | double line |
| Doubtful | highlighter | yellow, `#ffd60a` | in ink, highlighted | question mark in a circle | dashed |
| Not read | black tape | black, `#0a0a0a`, with an edge in the dark | white on the tape | cross in a square | solid, hatched |
| Could not be judged | none | grey | written in grey | bar in a dotted circle | dotted |
| Changed by you | blue pencil | blue, `#1b3fe0` | written in blue | pencil | thin line |
| Chosen, with no mark | none | none | none | none | thick line |

- **How loud a mark is.** The ribbon, the cell and the entry in the list are full fields. The panel is not: it stands on the desk, with its name in the mark's colour, so that a person who goes through forty marks is not shouted at forty times. A row is tinted (`--tint`).
- **Blue is the pencil's alone.** What is pressed is ink by day and white by night, never blue, so that nothing to press can be taken for a change.
- Green is not used, as nothing is ever said to be right.
- What was found and not read because the reading ended is not a part that failed: it is grey and dashed, on both sides, with a minus and the words why.
- A mark that was looked at and left is neutral, with a tick. While something is being corrected, the mark keeps its colour until it is saved.
- A document with marks of several kinds has a neutral sign for their count. On the start page each document shows the signs of the kinds it holds, before the words.
- What stands on the page's picture, and the signs at the small pages, have the page's own colours in both themes.

The app's name stands in the masthead of the start page, in both scripts and in the colours of the logo: ink and gold by day, ivory and gold by night. The colours are the logo's alone. Beside a document they would read as a mark, since yellow is for what is doubtful, so the logo does not stand there. The files are copies of those in `docs/assets/logo/`, and a test holds them the same.

Where the system chooses the colours, lines say what surfaces and fields said: round the sheets, the chosen view and the page at hand.

Measured in both themes: text has at least 4.5:1 against what it stands on, and signs, frames and rings at least 3:1.

## Type

| Face | For | Never for |
|---|---|---|
| **Redaction** | the document's name, headlines, the names of marks, page numbers | a sentence with a figure, or anything that was read: its 1 looks like an I |
| **Redaction 35, 50, 70** | the start page's headline, for about a second as the app opens | anything that stays: letters that break up would read as a fault of ours |
| **Atkinson Hyperlegible Next** | what was read, the reason for a mark, every control | none |

Atkinson Hyperlegible Next is there for a reason: its 0 and O, and its 1, l and I, cannot be taken for one another. What was read is 17 px, in lines under 70 characters, and 16 px in a table; on a phone a table is 13 px, so that its figures fit side by side. Figures have equal widths, and stand to the right.

A headline with a count says it in words, "Four places need a look". One that must hold a figure is set in the sans.

Both are under the SIL Open Font License 1.1 ([ADR 0005](../../docs/adr/0005-licence-and-terms-constraints.md), [`NOTICE`](../../NOTICE)).

## Shape, space and motion

- **A pill is pressed.** The one way on is filled with ink, others are paper or a shade, and the least of them have no ground until they are pointed at. The name of a mark in the text is a pill too, as it is pressed.
- **Paper has the corners of paper** (`--cut-corner`, 2 px); what is let into a sheet, and a marked row, has soft ones (`--soft`, 8 px); a menu 14 px.
- **Two things to choose between are one shape:** the two views, and which files to take.
- The key of a button stands beside its words without a frame, for who looks for it.
- On a phone what is pressed is at least 44 px high.
- **Motion** answers a press, in under 200 ms: a button pales, the room steps back. Two things move by themselves: text appears as it is read, and the start page's headline comes into focus once, out of letters that cannot be made out, in 1.2 seconds. With `prefers-reduced-motion` nothing moves, and the headline stands clean.

## The start page

The documents lie in one row below the words, and **the one to open next is the large one** beside the headline: a person's latest, or, while there is none, the first sample, with "Open this sample". So there is never a second thing as large, and the headline, the button and the row stand still whether there are no documents, one or many, and the large page all but still: with one document it begins lower, by the height of its heading; what changes is what lies in the row. With one document of a person's own the row is the samples', and "Your documents" stands right above the large page, with how long it is kept and "Delete all", so that it is not taken for one of ours; with more the row is their own, latest first, and the samples lie on a shelf below.

Each page is shown from its top, with its name, its pages, and what is to be said of it. A name can be in any script and is cut after three lines. "Delete" is a small grey sign beside the name, always there, as a person who does not know of it would not look for it by pointing; a screen reader is given the document's name with it. The picture of a page is asked for as large as it is shown, and only once it is near the window. A document that is held over the window draws a frame round all of it, as it can be dropped anywhere. One that is refused is said on black tape in the headline's place.

## The two views

A switch in the masthead, or the key V, leads from one to the other. The corrections go along, and so does the place: a mark leads to the same mark, and a page to the first mark from that page on. The masthead is the same in both, but that only side by side has Find, and there the count of places opens the list of all that was found. What can be done with the document as a whole, "Read it again" and "Delete", stands quietly at the foot of the panel while nothing in the document is at hand, and is always behind the three dots at the top, which say "More" from 1,100 px on.

- **Side by side**, which opens first. The page left, what was read right, and the ribbon across, for the part that is chosen or pointed at; it starts at the part itself. The two sides scroll together. Below the text a panel holds the mark's name, the row by its date and its words, the reason, that part of the page's picture enlarged, and what one can do. **What one can do stays at the panel's foot**, and what is above it scrolls, so that no button is ever cut. Of what is said beside the reason the first sentence stands with it, and the rest below the buttons. After a change, the word that it is kept and "Next mark" stand first at the foot, and what is above them scrolls to the changed line. **The row in question is whole above the panel**, also once the panel has grown, and until the person scrolls away. In a window less than 700 px high the enlarged picture is left out, as the text needs the room; "Show larger" has it.
- **One at a time.** Left, the places that need a look, as a list of contents with their page numbers. Right, the mark as a headline, the page's own picture, and below it, on a sheet as wide, what was read, so that the two are compared column by column. A picture with a mark has its own ways, "Save as PNG" and "Copy", in the line above it, on a phone too, as what comes of a press is said there.

On a phone there are three tabs: the text, the page, and one at a time. A mark's panel takes less than half of the screen, so that the row in question is seen whole above it: the name, the reason, one strip of the page twice as large, with the half that holds the named cell, and the buttons. Where a row is missing, and while a cell or a row is typed, both halves are shown, one under the other, as the date and the words are to be copied from the page too; the panel is then up to three fifths of the screen, and the row being typed stays above it. In a window less than 700 px high the strip is left out, but for these two halves, and in one less than 600 px high, as of a phone held sideways, they are too: what is to be copied is then under "Show larger" or on the page's own tab. Below 520 px the panel may be three fifths of the screen at any mark. What is done less often is in a menu at the end of that line. The theme and the keys are behind the three dots. In "One at a time" the picture is in two halves, the row's name above and its figures below.

On paper, printing gives what was read, by day's colours, with its marks and without the desk; a table wider than the sheet is printed smaller, as paper cannot scroll, and one that would print below 6 pt says so beside it. Paper says what is wrong too: the app's PDF lists the places to look at on its last sheet, each with a small number at its cell or words, and nothing chosen on the screen is outlined.

## Rules of behaviour

1. **Choosing on either side shows the other at once**, and never opens anything.
2. **A box is drawn only where the place is known.** A table's place is known as a whole, and not that of its rows, so the ribbon starts at the whole table. The enlarged picture is only scrolled near the row.
3. **A change is saved with Enter, and the app then waits**, saying that it is kept only once it is, and then what the check of its table says of your figures, or that it was not checked. One more Enter goes to the next mark.
4. **What was read stays in sight:** struck through beside the new figure.
5. **A row that was lost can be added**: above the row where the sums show that it is missing, above any other row below the headings, below the last row of a table, and above or below a row that was added. It is typed where it will stand. An added row is reached and changed as any other row is.
6. **"Right as read" is as good an answer as a change.** The button for a change says "Change it", and not "Correct", which could be read as a claim.
7. **Where a check could not run, or ran on only part of the document, that is said first**, in both views, and never "No problem found" or "Every mark is dealt with". A part that was left unread, or a sum that was kept as read, still says so when it is chosen. After a change, each check is listed as not run on what it has not looked at since.
8. **Sums run over the whole document.** While a page is not read, none are shown, and the app says which page is missing.
9. **Motion answers an action**, in under 200 ms. What moves by itself is text appearing as it is read, and once, as the app opens, the start page's headline. With `prefers-reduced-motion` nothing moves.
10. **Every action works by keyboard**, and what has the focus is in sight, with a ring, and clear of the bars over it: after each step it is on the mark, or on what comes next, and after a question from a menu, on the menu's button. Single letters can be turned off as keys, for both views at once.
11. **What is being typed is not lost** by looking at the page, and going elsewhere saves it, as leaving a table's cell does everywhere. While it is typed, no key answers, undoes or starts it over. What could not be saved is kept when the document is left, and the list of documents says so. Nothing is called kept that was not: after another window saved first, or had the document read again, the app says what became of each change until the person closes the note. A reading that left no part unread is not given up without a question. Before a document is read again, also by giving the file again, the app says how many changes the new reading starts without, and lists them afterwards until the person closes the list, which can be folded to one line meanwhile. A change taken back and not saved counts like one typed and not saved. "Deleted" is said only of what the app says was deleted.
12. **A figure shows its picture** (asked for by the owner on 2026-12-28). A chart, a photograph, a drawing or a seal stands in the text where it is read, cut from the page's picture by its box, at about its size on the page, so that a logo stays small. Under it the app says what was not read: what it shows, or all but its lettering, which follows as text; and its caption follows as the reading order has it. It keeps its room before the picture is there, and is never inverted. A logo or an emblem in a header or footer is shown the same way, in its place. Under each, two plain buttons save it as a PNG or copy it, where the app has the document's file to cut it from (#372). A button that is at work says "Making it…", as on the download screen. Each keeps the room of the longest it says, so that none moves. What was had, copied or saved, is said of one picture at a time, until the next press; why one could not be had stays at it until it is tried again; another reading takes both.
13. **A changed place says so for as long as it is true:** "Changed by you", and, until a check has looked at it again, "Not checked since you changed it.", in both views, in the list and to a screen reader. A mark left open on a table where something else was changed says "Worked out before your change, and not again since." A mark is answered only by an answer to it: a change of all that it names, a row added where one is missing, or "Right as read".
14. **A table keeps its headings** as it is scrolled: at the top of the text's side where it fits, and else at the top of its own frame, which for a long table takes three quarters of the height, so that the headings and the sideways scrollbar are both in sight. Headings that would take more than about a third of the height scroll with their rows.
15. **A column that may be missing is a gap**, ruled and widened between the two columns where the place is known, and no column that was read is coloured for it. Where the place is not known the mark is on the table as a whole. It is always "may have lost": no check can tell that one has.
16. **A side that holds more fades away.** Of a table wider than its place, what is cut at the edge or goes under the first column fades out, so that no part of a figure is read as a whole one; a line below says that there is more. What is gone to in such a table, and what was just put there, is brought clear of that fade and of the column that stays.
17. **What a check could not judge in small tables makes no marks.** One line under what was checked says how many tables were not checked, and the headline is "No problem found in what was checked". A table that lies on its side, is too grainy or has no picture is named there with its reason; the others open from the line; each is a way to its table, which says why when it is chosen.
18. **A sum that holds after a change says so.** Its mark turns to the blue of a change, says "Adds up now", and is no longer counted; what it said of the read figures stays, as what was found in what was read.
19. **Taking a document away is one screen**, opened by one button: a sheet over the desk headed "Take it with you.", which says first what the files will not hold and what is still open in them, and only then offers the files, as a list of contents in three groups: to read and send, the figures, and for programs and notes. A row is one compact thing, its name with a line of words close under it, its button on the name's line and a second, quieter one beside it where the same comes another way, so that all there is is seen at one look: every row at 1280 x 800, and the first group whole on a phone. It is no menu. A file is offered only where there is something to put in it; the pictures, and the Markdown with them, with how many. A zip that could not take every picture says how many it holds and why, on the screen and in its list. PDF is the browser's print window: its button brings every page, picture and formula first, says how far it is with a way to stop, and prints nothing where one cannot be had. On a phone it fills the screen.
20. **The language is asked for quietly.** "Not named" is first in the list and an ordinary choice, and nobody is pressed to choose. Its line is small, one line also on a phone, with "Change" that looks small and is 44 px to press; the start page keeps its one headline and one black button. The list gives each language's own name first and the English one beside it, so that it is found and read with or without a font for its letters.
21. **No marks are not taken for right words.** Where the language is not English, or most letters are not Latin, the headline is "Nothing was marked", never "No problem found", with a line that no check reads the words. While the letters are counted it is "Checking the letters…", and nothing is concluded. The one question, about two kinds of letters, is a line above the text that takes no focus, marks nothing and is asked once.

## Words

Plain, in sentence case, and about the document: "178.60 was read as paid out, but the balance falls by 118.60 on this row." A row is named by its own words, "9 Mar, Water, Eastmere Supply", and not by a number. The app says "No problem found", with what was checked, and never that something is correct.

## The answers

Given by the owner on 2026-12-27.

| Question | Answer |
|---|---|
| Which of the two directions? | Both, in one app, with a switch. Side by side opens first |
| The look | Not the plain first round: one with more character, like an editorial magazine. The editor's desk was then agreed. On 2026-12-30 the owner asked for a calmer and finer look, and chose the desk, cleared, by day first |
| Colours and signs | Agreed as above |
| The wording of the marks | Agreed as above |
| How correcting feels | It waits after each change, in both views |
| A row that was lost | It can be added; the plan has it since |
| The typefaces | Redaction and Atkinson Hyperlegible Next, with the amendment of ADR 0005 |
| Formulas | Temml |

## Known weaknesses

- A phone's strip shows the figures and not the row's name, which is in the panel's words.
- On a phone a mark with three answers has two lines of buttons.
- The names of files are set in Redaction, which has no Indian scripts: those are the system's.
- Not yet tried: a screen reader; task 14.10 does so. Safari itself has not been tried, only the WebKit that the tests drive.
