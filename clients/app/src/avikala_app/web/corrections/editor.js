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
 * @property {boolean[]} [long] Which of them had several lines when typing began.
 * @property {(at: number, value: string) => void} typed
 * @property {() => void} commit
 * @property {() => void} leave
 */

/** Whether a key is part of putting a character together, as for a script typed
 * through an input method. Safari gives the Enter that ends it as any other but
 * for its code, 229. @param {KeyboardEvent} event */
const composing = (event) => event.isComposing || event.keyCode === 229;

/** @param {Editing} editing @param {boolean} long */
const pressed = (editing, long) => (/** @type {KeyboardEvent} */ event) => {
  const key = composing(event) ? "" : event.key;
  if (key === "Escape") editing.leave();
  // In a long text, Enter with Shift starts a line.
  else if (key === "Enter" && !(long && event.shiftKey)) editing.commit();
  else {
    // The field's own keys: the table and the page are not told of them.
    event.stopPropagation();
    return;
  }
  event.preventDefault();
  event.stopPropagation();
};

const own = (/** @type {Event} */ event) => event.stopPropagation();

/** A line to type in; a text of several lines is typed in several, as a line
 * would drop its breaks. Which it is stays as it was when typing began, so that
 * the field under the person is never another. @param {Editing} editing
 * @param {number} at @param {string} label */
export const field = (editing, at, label) =>
  editing.long?.[at]
    ? area(editing, label, at)
    : html`<input class="edit" type="text" dir="auto" autocomplete="off"
      spellcheck="false" aria-label=${label} .value=${editing.values[at] ?? ""}
      @click=${own} @input=${(/** @type {Event} */ event) =>
        editing.typed(at, /** @type {HTMLInputElement} */ (event.target).value)}
      @keydown=${pressed(editing, false)} />`;

/** A field of several lines, for a text or a formula. @param {Editing} editing
 * @param {string} [label] @param {number} [at] */
export const area = (editing, label = "What the page says", at = 0) =>
  html`<textarea class="edit" dir="auto" autocomplete="off" spellcheck="false" rows="4"
    aria-label=${label} .value=${editing.values[at] ?? ""} @click=${own}
    @input=${(/** @type {Event} */ event) =>
      editing.typed(at, /** @type {HTMLTextAreaElement} */ (event.target).value)}
    @keydown=${pressed(editing, true)}></textarea>`;

/**
 * What was read, struck through, beside what was put, each said to be which, and
 * whether its table was checked again with it.
 *
 * @param {string} read @param {string} now @param {boolean} [checked]
 */
export const changed = (read, now, checked = false) =>
  html`${sign("corrected")}<span class="away">${
    checked
      ? "Changed by you. Checked again with its table. "
      : "Changed by you. Not checked since you changed it. "
  }</span>${
    read
      ? html`<span class="away">Read as </span><s class="was" dir="auto">${markedUpTo(read, MOST)}</s> <span
        class="away">, now </span>`
      : nothing
  }<span class="now" dir="auto">${
    now ? markedUpTo(now, MOST) : html`<span class="quiet">empty</span>`
  }</span>`;
