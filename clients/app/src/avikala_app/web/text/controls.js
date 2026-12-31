// The characters that reorder the text around them (C310). A browser obeys them, and
// so can show a number as another; the app shows them as marks instead. So are those
// that are not seen at all. The marks of direction that text written from right to
// left needs are left as they are, and so are the joiners U+200C and U+200D, which
// words of many scripts are written with.

const NAMES = new Map([
  ["\u202a", "LRE"],
  ["\u202b", "RLE"],
  ["\u202c", "PDF"],
  ["\u202d", "LRO"],
  ["\u202e", "RLO"],
  ["\u2066", "LRI"],
  ["\u2067", "RLI"],
  ["\u2068", "FSI"],
  ["\u2069", "PDI"],
]);

const REORDERING = /([\u202a-\u202e\u2066-\u2069])/;

// Those that are named where they stand: the ones that reorder, those with no
// width, the soft hyphen, and tags, which can spell words that a program reads and
// nobody sees. So is the Mongolian vowel separator, but between two Mongolian
// letters.
const MARKED =
  /([\u202a-\u202e\u2066-\u2069\u00ad\u200b\u2060-\u2064\ufeff\u{e0000}-\u{e007f}]|(?<![\u1820-\u18aa]|\u180b|\u180c|\u180d|\u180f)\u180e|\u180e(?![\u1820-\u18aa]))/u;

// The flags of England, Scotland and Wales are tags that show, and stay whole.
const FLAGS =
  /(\u{1f3f4}\u{e0067}\u{e0062}(?:\u{e0065}\u{e006e}\u{e0067}|\u{e0073}\u{e0063}\u{e0074}|\u{e0077}\u{e006c}\u{e0073})\u{e007f})/u;

/** @param {string} one @returns {string} */
const nameOf = (one) =>
  NAMES.get(one) ??
  `U+${(one.codePointAt(0) ?? 0).toString(16).toUpperCase().padStart(4, "0")}`;

// More marks than this are written out in the text itself, in place of one element
// for each.
const MOST_MARKS = 50;

/**
 * `text` as the strings between the characters to be named and, for each, its
 * name. A text that holds very many is one string, with their names written where they stood.
 *
 * @param {string} text
 * @returns {(string | { mark: string })[]}
 */
export function pieces(text) {
  // A split puts what it splits at between two strings.
  const found = text
    .split(FLAGS)
    .flatMap((run, at) =>
      at % 2
        ? [run]
        : run.split(MARKED).map((part, i) => (i % 2 ? { mark: nameOf(part) } : part)),
    );
  if (found.filter((piece) => typeof piece !== "string").length > MOST_MARKS)
    return [
      found
        .map((piece) => (typeof piece === "string" ? piece : `[${piece.mark}]`))
        .join(""),
    ];
  return found.filter((piece) => piece !== "");
}

/** Whether `text` holds a character that reorders it. @param {string} text */
export const reorders = (text) => REORDERING.test(text);

/** `text` with those characters written out by name. @param {string} text */
export const named = (text) =>
  pieces(text)
    .map((piece) => (typeof piece === "string" ? piece : `[${piece.mark}]`))
    .join("");
