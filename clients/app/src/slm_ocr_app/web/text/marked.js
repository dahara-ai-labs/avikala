// A string of a document, as text: with the characters that reorder it shown as
// marks (C310).

import { html } from "../vendor/lit-html/lit-html.js";
import { pieces } from "./controls.js";

/** @param {string} text */
export const marked = (text) =>
  pieces(text).map((piece) =>
    typeof piece === "string"
      ? piece
      : html`<span class="control"
          title="An invisible character that reorders text">${piece.mark}</span>`,
  );
