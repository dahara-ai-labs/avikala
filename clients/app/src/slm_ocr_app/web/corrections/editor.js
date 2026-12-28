// What a person types in place of what was read, and both shown side by side (14.8).
// Every string is text, set apart by its direction (C310).

import { sign } from "../signs.js";
import { markedUpTo } from "../text/marked.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";

// The most characters of what was read, and of what was put, that one place shows.
const MOST = 2000;

/**
 * @typedef {object} Editing What is being typed, and what is done with it.
 * @property {string[]} values One, or one for each column of a new row.
 * @property {(at: number, value: string) => void} typed
 * @property {() => void} commit
 * @property {() => void} leave
 */

/** @param {Editing} editing @param {boolean} long */
const pressed = (editing, long) => (/** @type {KeyboardEvent} */ event) => {
  if (event.isComposing) return;
  if (event.key === "Escape") editing.leave();
  // In a long text, Enter with Shift starts a line.
  else if (event.key === "Enter" && !(long && event.shiftKey)) editing.commit();
  else {
    // The field's own keys: the table and the page are not told of them.
    event.stopPropagation();
    return;
  }
  event.preventDefault();
  event.stopPropagation();
};

const own = (/** @type {Event} */ event) => event.stopPropagation();

/** A line to type in. @param {Editing} editing @param {number} at
 * @param {string} label */
export const field = (editing, at, label) =>
  html`<input class="edit" type="text" dir="auto" autocomplete="off" spellcheck="false"
    aria-label=${label} .value=${editing.values[at] ?? ""} @click=${own}
    @input=${(/** @type {Event} */ event) =>
      editing.typed(at, /** @type {HTMLInputElement} */ (event.target).value)}
    @keydown=${pressed(editing, false)} />`;

/** A field of several lines, for a text or a formula. @param {Editing} editing */
export const area = (editing) =>
  html`<textarea class="edit" dir="auto" autocomplete="off" spellcheck="false" rows="4"
    aria-label="What the page says" .value=${editing.values[0] ?? ""} @click=${own}
    @input=${(/** @type {Event} */ event) =>
      editing.typed(0, /** @type {HTMLTextAreaElement} */ (event.target).value)}
    @keydown=${pressed(editing, true)}></textarea>`;

/**
 * What was read, struck through, beside what was put.
 *
 * @param {string} read @param {string} now
 */
export const changed = (read, now) =>
  html`${sign("corrected")}<span class="away">Corrected: </span>${
    read ? html`<s class="was" dir="auto">${markedUpTo(read, MOST)}</s> ` : nothing
  }<span class="now" dir="auto">${
    now ? markedUpTo(now, MOST) : html`<span class="quiet">empty</span>`
  }</span>`;
