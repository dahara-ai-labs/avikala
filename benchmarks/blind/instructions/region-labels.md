# Saying which regions of an output are wrong

For page NN: `boxed/NN.png` is the page with numbered red boxes (regions), `boxed/NN_clean.png` the page without boxes (larger; enlarge parts of it to read small print), `boxed/NN.regions.txt` the text a converter wrote for each numbered region. Open no other file. You are not shown any score.

For every numbered entry in the text file, except those saying `(figure) no text written`, compare the text with what is inside its box and give one verdict:

- `right`: nothing a reader would care about is lost, changed or added.
- `wrong`: it is. Includes empty text for a box that holds content, a failure the tool reports, a changed number, a single misread word, a table whose values can no longer be matched to rows and columns, text invented or repeated.
- `cannot-tell`.

Not wrong: pure form (spacing, line breaks, hyphenation, ligatures, markup such as HTML or LaTeX, typographic marks); split accents; a variable's superscript or subscript written on the line. A changed number IS wrong, also when a flattened exponent or fraction now reads as another number. When in doubt, enlarge and look again. Judge the text against the picture, not against what would be sensible.

Then, for the page, list real content that lies in NO box (not page headers, footers or numbers, not decoration, not labels inside a picture), and figures that hold a block of text, a table or a headline that no region writes.

Write one JSON file in `labels/`:

```json
[{"page": "01", "regions": [{"i": 1, "v": "right"}, {"i": 2, "v": "wrong", "note": "a few words"}], "outside": ["few words each"]}]
```
