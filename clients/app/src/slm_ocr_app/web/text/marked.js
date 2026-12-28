// A string of a document, as text: with the characters that reorder it shown as
// marks (C310).

import { html } from "../vendor/lit-html/lit-html.js";
import { pieces } from "./controls.js";
import { cutText, told } from "./limits.js";

/**
 * The text, as itself where nothing in it is marked: a list of one costs the page
 * nodes, of which it has a budget (C321).
 *
 * @param {string} text
 */
export function marked(text) {
  const made = pieces(text).map((piece) =>
    typeof piece === "string"
      ? piece
      : html`<span class="control"
          title="An invisible character that reorders text">${piece.mark}</span>`,
  );
  return made.length === 1 ? made[0] : made;
}

/**
 * A string of a document up to `most` characters, saying how many more there are.
 *
 * @param {string} text
 * @param {number} most
 */
export function markedUpTo(text, most) {
  const { text: kept, left } = cutText(text, most);
  return left
    ? [
        marked(kept),
        html`<span class="cut-mark"> … cut: ${told(left)} more characters</span>`,
      ]
    : marked(kept);
}
