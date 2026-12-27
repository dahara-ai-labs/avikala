// The characters that reorder the text around them (C310). A browser obeys them, and
// so can show a number as another; the app shows them as marks instead. The marks of
// direction that text written from right to left needs are left as they are.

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

// More marks than this are written out in the text itself, in place of one element
// for each.
const MOST_MARKS = 200;

/**
 * `text` as the strings between those characters and, for each, its name. A text
 * that holds very many is one string, with their names written where they stood.
 *
 * @param {string} text
 * @returns {(string | { mark: string })[]}
 */
export function pieces(text) {
  const parts = text.split(REORDERING);
  // The split puts each character between two strings.
  if (parts.length > 2 * MOST_MARKS + 1)
    return [parts.map((part, at) => (at % 2 ? `[${NAMES.get(part)}]` : part)).join("")];
  return parts
    .map((part) => {
      const mark = NAMES.get(part);
      return mark ? { mark } : part;
    })
    .filter((part) => part !== "");
}

/** Whether `text` holds a character that reorders it. @param {string} text */
export const reorders = (text) => REORDERING.test(text);

/** `text` with those characters written out by name. @param {string} text */
export const named = (text) =>
  pieces(text)
    .map((piece) => (typeof piece === "string" ? piece : `[${piece.mark}]`))
    .join("");
