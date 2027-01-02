# Milestone 18: Details — task breakdown

| | |
|---|---|
| Version | v1 — 2026-12-30 (agreed by the owner the same day) |
| Goal | A program can ask what a document states, such as its dates and the numbers that carry a check digit, each with its place and how sure it is, and can filter by it without hiding the document it needs |
| Exit evidence | A judgement on documents made by somebody who has not seen the rules, with bars fixed before any rule was written; a kind that gives false values is dropped, not softened. The released command and loader give the same facts for the same result |
| Real GPU | None. No engine is needed for the rules |

Choice IDs (C441, …) are this file's; decision IDs (D8, …) refer to [`plans/01-decisions.md`](01-decisions.md), and terms in **bold** are defined in [`GLOSSARY.md`](../GLOSSARY.md), which gains **detail** with this file.

Today a result, and the LangChain metadata made of it, say where a piece of text is from and how sure its reading is, not what is in it.

## Tasks

| Task | Issue | Needs | Status |
|---|---|---|---|
| 18.1 Take out what a document states: dates, numbers with a check digit, script, counts | #373 | `main` | Done |
| 18.2 LangChain: metadata to filter by, from the details of a document | #374 | 18.1 | Done |
| 18.3 Count what is on a page, and name the language of code | #387 | 18.1 | Done |

## Settled choices

| ID | Choice |
|---|---|
| C441 | A **detail** says what the document says, not that it is true. Its mark is `proved` (a shape and a check digit that fits), `as_read` (it can mean one thing) or `unsure` (two things, a check digit that does not fit, or no value). No value without its place and its mark; what can be read two ways is given as no one value. |
| C442 | The rules are a pure function in core over a finished result, `find_details`, as `check_result` is. No contract changes: results of 1.0.0 work. Rules alone, with no model and no new dependency; the check digits are written here, as `python-stdnum` is LGPL ([ADR 0005](../docs/adr/0005-licence-and-terms-constraints.md)). |
| C443 | The order of a numeric date comes only from the person or from another date of the same document, written with the same sign, with a four-digit year, where no date shows the other order. Never from a guess at the country. |
| C444 | Values known to be personal (a labelled birth date, Aadhaar, card, PAN, e-mail) are left out unless their kind is named, and counted by place. A date can be somebody's birth date where nothing near says so: dates are meant for invoices, statements, contracts, letters and minutes, not for identity papers, certificates, or forms and lists about people, among which a policy, a will or an application that names people with their dates of birth counts. In the command, `--personal` with no kind asks for every one. Aadhaar and card numbers are only ever their last four digits. Numbers are not looked for inside an address: one with 8 digits or more after its host is cut to scheme and host. A labelled number that fails is given whole only with the length of its kind and nothing that passes as an Aadhaar or card number. |
| C445 | What was looked for is a list of its own, `looked_for`, not entries of the result's `checks`, so that no released key changes its meaning (C408). |
| C446 | The flat facts that a filter uses are computed in core, by `summarise_dates`, so that the command, the app and the loader cannot differ. The range of dates is the outer edges over every reading, and `dates_open` says that it may not hold every date. A picture or a chart that was not read does not set it: `pictures_not_read` counts them. |
| C447 | Month names and labels are one data file. A language is claimed in the documentation only after a reader of it has confirmed its words. Marathi, Nepali and Assamese are not offered. |
| C448 | Not taken out: names, postal addresses, telephone numbers, amounts, every label and value of a page. |
| C449 | What is on a page is counted from the result by `count_contents`, which searches nothing, so that whoever leaves the dates out still has the counts. The shares are of whole pages, from the exact union of the elements' boxes. A count that would be wrong, such as of words in a script without spaces, is left out. |
| C450 | The language of code is told by rules of our own over a fixed list, with no model and no dependency; where two languages would read the code alike, or none is certain, no name is given. |
| C451 | Both functions take rows of a table, so that a piece of a long table carries the figures of its rows alone. |

## 18.1 The details in core

**Accept when**
- No value without its place and its mark; no value that can be read two ways is given as one.
- Every rule has tests with bait: versions, part numbers, sections, telephone lists, random numbers.
- A result of 500 pages takes under a second; nothing raises for what a document holds; results of 1.0.0 work.
- Judged on documents made for it by somebody who has not seen the rules, with bars fixed beforehand.

## 18.2 LangChain

Needs 18.1.

**Accept when**
- Released metadata keys keep their names and meaning; values are flat and never empty.
- Each piece and each document gets the counts of `count_contents`. The facts of `summarise_dates` are apart from them, and only where the caller switches them on (`dates=True`), as a date can be somebody's birth date. The whole list goes to a function of the caller's, with or without the switch.
- Values known to be personal are off unless asked for.
- The piece of a document that was not read stays in sight of the filters that are recommended.
- The filters are documented for the common stores and run in tests for those that need no server.

## 18.3 Counts and the language of code

Needs 18.1.

**Accept when**
- Each figure is defined in one sentence in the docs; a result of any 1.x version works; 500 pages take no noticeable time.
- The language of code is judged on fresh samples with bars fixed beforehand, a wrong name weighing more than "not known".

## Out of scope

Codes such as QR codes, labelled values such as an invoice number or a total, the kind of a document, and details in the result format, the HTTP contract, the app or the exports. Each needs its own step and the owner's yes.
