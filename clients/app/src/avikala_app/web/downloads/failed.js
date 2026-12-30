// A file that could not be made after its screen was closed (14.9): said in a
// line on whatever page one is, until it is closed. The screen is not opened over
// what a person has gone on to, and the focus is left where it is.

import { sign } from "../signs.js";
import { marked } from "../text/marked.js";
import { html } from "../vendor/lit-html/lit-html.js";

/** @typedef {import("./model.js").Kind} Kind */
/** @typedef {{ name: string, kind: Kind, words: string }} Failure */

// By the document's ID, so that going to another page does not take the word away.
/** @type {Map<string, Failure>} */
const held = new Map();
/** @type {Set<() => void>} */
const listening = new Set();

/** Tell `listener` of each that fails; what is returned ends that.
 * @param {() => void} listener */
export function onFailure(listener) {
  listening.add(listener);
  return () => {
    listening.delete(listener);
  };
}

/** @param {string} id @param {Failure} failure */
export function keepFailure(id, failure) {
  held.set(id, failure);
  for (const listener of listening) listener();
}

/** What is still to be said of a document, which its screen takes over.
 * @param {string} id */
export function takeFailure(id) {
  const found = held.get(id);
  // The line goes from the page, as the screen says it now.
  if (held.delete(id)) for (const listener of listening) listener();
  return found;
}

/**
 * @param {() => void} redraw After one of them was closed.
 * @param {string} [shown] The document that is on screen, whose screen can be
 *   opened from here.
 */
export const failureNotes = (redraw, shown) =>
  [...held].map(
    ([id, { name, words }]) => html`<div class="unsaved field" data-kind="failed"
      role="alert">${sign("failed")}
      <p>A file of <bdi>${marked(name)}</bdi> could not be made.
        <span dir="auto">${marked(words)}</span></p>
      ${
        id === shown
          ? html`<button class="button" type="button" @click=${() => {
              /** @type {HTMLElement | null} */ (
                document.querySelector(".take-button")
              )?.click();
            }}>Open downloads</button>`
          : html`<a class="button" href=${`#doc=${encodeURIComponent(id)}`}>Open the
              document</a>`
      }
      <button class="button" type="button" @click=${() => {
        held.delete(id);
        redraw();
      }}>Close</button></div>`,
  );
