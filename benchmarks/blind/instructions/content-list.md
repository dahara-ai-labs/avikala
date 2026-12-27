# Making the content list of a page

Done once for each page, before any converter output of it is read, from the picture alone.

For each picture `reader/NN.png`, list every piece of real content a person would want from a text version of the page. Look only at the picture. Open no other file. The list is later used to judge converters' outputs, so it must be complete and neutral.

One unit each for: a heading or title; a paragraph; a list (or each long list item if the items are unrelated); a table; a displayed formula; a caption; a footnote; a block of other text (letterhead, stamp, handwritten note, text set inside a picture that is really a block of text or a headline).

Leave out: page headers, page footers, page numbers, running titles, watermarks and margin line numbers; decoration; labels inside a photograph, chart or diagram (but keep the chart's title if it stands as a headline).

For each unit record: `id` (`u1`, `u2`, ... in reading order), `kind`, `place` (a few words), `first` (its first 5 words), `last` (its last 5 words), `keep` (what must survive: for a table, its column heads, row heads and at least 8 of its values with the row and column each belongs to, or all if fewer; for a formula, its form in words or LaTeX; for text, any numbers, names and negations in it).

Write `content/NN.json`: `{"page": "NN", "units": [...]}`. An empty page gives an empty list.
