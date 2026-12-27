# Rules of the first test

Kept as the record of what was fixed before that test. It scored the marks of a checker that compared a converter's output with the text of the file; that checker is not kept here, so this test cannot be run again from this directory. Its page draw is: `pages/build50.txt`, `pages/test150.txt` and `pages/read25.txt`, which the blind comparison's draw leaves out or reads.

```text
Written 2026-12-27, before any Docling output was produced or looked at.
Primary figure: real losses or changes in Docling's output found by the frozen checker's marks, per 100 pages, over all 150 test pages (scans included, as drawn).
Precision: of all marks on the 150 (several marks of one cause on one page = one), the share judged "real loss or change". "Real but trivial", "wrong mark" and "cannot tell" count against it.
Also reported, apart: pages with the file's own text only; scans only; precision with trivial counted as right (lenient).
Page headers and footers: counted apart, never a loss.
Bar: >= 2 per 100 pages AND >= 50 % of marks right.

Added 2026-12-27, before any Docling output for any page had been read (one build page's status line only):
Losses that Docling's own output announces (the "formula-not-decoded" placeholder) are counted apart, like headers and footers,
because a user sees them without any checker. The primary figures exclude them; the figures with them included are also given.
```
