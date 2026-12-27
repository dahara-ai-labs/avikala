# Rules of the blind page comparison

Fixed on 2026-12-27, before any output of the pages they govern had been produced or looked at. A list of further pages may be chosen beforehand for a stated reason, which is recorded with the run.

## What counts as a loss or change

Content a reader would care about that is missing, wrong, invented, garbled, in an order that changes the meaning, or in a table whose values can no longer be matched to rows and columns.

Not counted: page headers, footers and page numbers left out or kept; pure form (spacing, line breaks, hyphenation, ligatures, Markdown, HTML or LaTeX markup, typographic marks); text that is part of a photograph or drawing unless it is a block of text, a table or a headline; split accents; a flattened variable superscript or subscript.

Counted: a changed number, also when it is a flattened exponent or stacked fraction that now reads as another number.

One cause on one page is one item. A formula that a converter announces it did not read is counted apart; the figures are also given with these included. "Cannot tell" is not counted as a loss. "Invented" content counts as a change. A single misread word is a fault.

## Question 1: which converter loses less?

Primary figure, on the pages of `pages/new25.txt`, read in full and blind: losses per 100 pages for each converter, the share of pages with at least one loss, and the paired difference of two converters with a 95 % bootstrap interval over pages.

The reader is told only that converters X and Y wrote the outputs; which is which is drawn at random for each page; image and formula placeholders are made the same.

"Better" means: the paired difference in losses per 100 pages is below zero and its interval excludes zero. Otherwise the result is "not shown".

A second figure: the share of content units with a fault. The content list is made for each page from the page picture alone, and the reader judges every output against it.

## Question 2: does the picture model catch what is wrong?

Every region of our pipeline's output that has text is scored. A second, separate reader labels each region wrong or right by looking at the page, without seeing any score (the rules above, applied inside the region).

Reported: of the wrong regions, the share that falls among the 5 %, 10 % and 20 % lowest-scored regions of all pages together, with a 95 % bootstrap interval over pages; AUROC; flags per clean page (a page with no wrong region) at each budget; and how many page-level losses lie in no region at all. No threshold is tuned or recommended from these pages. A region the renderer or the engine cannot handle is reported, not dropped silently.

## Question 3

Seconds a page for each part, as a guide only.

## Added 2026-12-27, after the first run

- Question 2 is asked of the pages of `pages/new25.txt`, with any further list chosen beforehand for a stated reason: the lists given to `regions`.
- With several comparisons in one reading, "better" goes by the interval adjusted for their number (Bonferroni), and the 95 % interval is shown beside it.
- A region the pipeline failed, or gave no text, has no score. It is counted and reported by its label, and counts as not caught in the share of all wrong regions.
- Two readers read independently where they can, each all the outputs of its pages, and how far they agree is reported.
