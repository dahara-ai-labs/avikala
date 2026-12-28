// What is drawn of one page is bounded, so that no result, however large or
// strange, stops the page answering or passes the budget of what it holds (C321).
// What is cut says so, and stays whole in the result.

/** The most that is drawn. A dense page of a real document is far within each. */
export const LIMITS = {
  /** Parts of a page. */
  parts: 500,
  /** Blocks of one part, such as of a page read whole. */
  blocks: 500,
  /** Characters of one text, and of all the texts of a page. */
  characters: 50_000,
  pageCharacters: 200_000,
  /** Runs of text and of math of all the texts of a page. */
  runs: 3000,
  /** Places of all the tables of a page. */
  places: 5000,
  /** Characters of one cell. */
  cell: 2000,
  /** Formulas drawn of a page, and the characters of LaTeX in all of them. */
  formulas: 200,
  latex: 40_000,
};

/**
 * What is left of a page's budget, taken from as the page is drawn, from its first
 * part to its last, so that each drawing of it cuts the same.
 *
 * @typedef {{ characters: number, runs: number, places: number, formulas: number,
 *   latex: number, undrawn: number }} Budget
 */

/** @returns {Budget} */
export const budget = () => ({
  characters: LIMITS.pageCharacters,
  runs: LIMITS.runs,
  places: LIMITS.places,
  formulas: LIMITS.formulas,
  latex: LIMITS.latex,
  // Not of the budget: the formulas that it left as their source.
  undrawn: 0,
});

/**
 * The first `most` characters of `text`, and how many of it are left out.
 *
 * @param {string} text
 * @param {number} most
 */
export function cutText(text, most) {
  if (text.length <= most) return { text, left: 0 };
  // Not between the two halves of one character.
  const code = text.charCodeAt(most - 1);
  const end = code >= 0xd800 && code <= 0xdbff ? most - 1 : most;
  return { text: text.slice(0, end), left: text.length - end };
}

/** A count as the app writes it. @param {number} count */
export const told = (count) => count.toLocaleString("en-US");
