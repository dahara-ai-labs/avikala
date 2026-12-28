# The app

<!-- impeccable:product-schema 1 -->

What the app is for, whom it serves and what it may never claim. How it looks and behaves is in [`DESIGN.md`](DESIGN.md). The choices behind it (C301 to C325) are in [`plans/milestone-14-app.md`](../../plans/milestone-14-app.md).

## Platform

web

## Users

- **Somebody who needs the figures:** a bookkeeper, an analyst, a person with a stack of statements. Careful, a little tired, and distrustful of machines for good reason. The question is always the same: "can I use this number?" They are here to finish.
- **Somebody who judges the reader:** a developer with five minutes and their worst scan. They look for where it breaks, and respect being shown.
- **We, testing it:** many documents, quick comparisons, the exact reason at hand.

## Product Purpose

A person drops in a document, sees its pages appear as they are read, compares each page with what was read, goes through every failed and doubtful part, corrects it, and takes the result away. It succeeds when they can say which figures they checked and why they trust the rest.

## Positioning

The page is the evidence. Whatever was read is one step from its place on the page, and whatever failed, or did not pass a check, is marked with a reason before anybody has to find it. That something is not marked means only that no check found anything, and the app says which checks ran.

## Operating Context

First on a person's own computer, for documents they would not send anywhere. Later as a public demo of documents that we made and read beforehand. The person often has the document's figures to enter elsewhere, and works with the keyboard.

## Capabilities and Constraints

- It takes PDF, PNG and JPEG.
- Nothing leaves the computer, unless the person starts it with an engine elsewhere; then the app says so all the time.
- What was read is never overwritten. Corrections are kept beside it, and each keeps what stood there before.
- A recogniser gives a place on the page for a whole table, not for its rows or cells. The app never draws a place it does not know.
- A page read whole has no places at all, and the app says so.
- The words of the interface are English. A document may be in any language and any direction.

## Product Principles

1. **Never claim that something is correct.** The app says "No problem found", and what was checked. Where a check could not run, it says that first.
2. **Say what happened and what to do**, in plain words: "178.60 was read as paid out, but the balance falls by 118.60 on this row."
3. **A mark is a question to the person**, and "right as read" is as good an answer as a correction.
4. **Colour has a meaning or is not there.** Each meaning also has a sign, an outline and a word.
5. **It answers at once and never jumps.**

## Accessibility & Inclusion

WCAG 2.2 AA, in light and dark. Every action works by keyboard, by pointer without dragging, and with a screen reader.

## Evidence on Hand

Five sample documents of our own, with invented names and planted mistakes, in `src/avikala_app/samples/`, made by `scripts/make_samples.py`. There are no customers, testimonials or measured figures to show, and none may be made up.
