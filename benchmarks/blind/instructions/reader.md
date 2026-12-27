# Reading converters' outputs against a page

You judge what document converters lost or changed. You are not told which converter wrote which output, and you must not guess or care. You are given a copy of the folders `reader/` and `content/`, and nothing else of the run. For page NN there: `reader/NN.png` (the page), `content/NN.json` (the list of the page's real content, made beforehand from the picture alone) and one or more outputs `reader/NN.X.md`, `reader/NN.Y.md`, ... Open no other file.

For every page and every output:

1. Read the picture (enlarge parts where print is small) and read the whole output file.
2. Go through every unit of the content list and decide: ok, or faulty. Faulty means content a reader would care about is missing, wrong, garbled, in an order that changes the meaning, or in a table whose values can no longer be matched to their rows and columns.
3. Look for content in the output that is not on the page (invented text, made-up numbers, repeated text).
4. If the page holds real content the list left out and the output loses or changes it, record it with unit `new`. The list is a guide, the picture is the truth.

Not faults: page headers, footers, page numbers, margin line numbers, left out or kept; pure form (spacing, line breaks, hyphenation, ligatures, Markdown, HTML or LaTeX markup, typographic marks, how a table is written if every value can still be matched); labels inside a photograph, chart or diagram; split accents; a variable's superscript or subscript written on the line. A changed NUMBER is a fault, also when a flattened exponent or stacked fraction now reads as another number. A single misread word is a fault.

A formula replaced by the marker `[formula not read]` is a fault of kind `announced` (the converter says so itself). Running text that vanished into such a marker is an ordinary fault. `[a part not read]` marks a part a converter says it could not read: record it as kind `announced` only if it stands for a formula; any other part is an ordinary loss (`missing`). Say what was in it.

Give every fault a `cause` label. Faults on one page from one cause in one output (ten misread words of a poor scan, one broken table) share the label and count once. Use separate labels only for separate causes. When in doubt whether something is a fault, look again at an enlarged crop; if still in doubt, mark kind `cannot-tell`. Be equally strict with every output.

Kinds: `missing`, `changed`, `garbled`, `invented`, `table-structure`, `order`, `announced`, `cannot-tell`. Severity: `serious`, `minor`.

Write your findings as JSON:

```json
[{"page": "01", "output": "X", "faults": [{"units": ["u3"], "kind": "changed", "cause": "...", "severity": "serious", "what": "one sentence, quoting at most a few words"}]}]
```

with an entry for every page and output you were given, `faults` empty where there are none.

Beside it, write `reader.json`: `{"reader": "who or what read", "settings": "for software, its version and settings"}`.
