// The keys, listed, with the switch that turns single letters off as keys for both
// views at once (WCAG 2.1.4). Arrows, Enter and Escape are keys either way.

import { icon } from "../signs.js";
import { html } from "../vendor/lit-html/lit-html.js";

const LETTERS = "avikala-letters";

/** Whether single letters are keys, as the tab has it. */
export const lettersOn = () => sessionStorage.getItem(LETTERS) !== "off";

/** @param {boolean} on */
export const keepLetters = (on) => sessionStorage.setItem(LETTERS, on ? "on" : "off");

/** What each letter and key does; those of a single character first. */
const LIST = [
  ["Next mark, mark before", ["J", "K"]],
  ["Next page, page before, side by side", ["]", "["]],
  ["Change it, or add the missing row", ["E"]],
  ["Right as read", ["A"]],
  ["Undo, redo", ["U", "⇧U"]],
  ["Show larger, or the whole page", ["Z"]],
  ["Everything that was found", ["O"]],
  ["Side by side, one at a time", ["V"]],
  ["This list", ["?"]],
  ["Next part, part before", ["↓", "↑"]],
  ["Cell to cell in a table", ["←", "→"]],
  ["Choose", ["Enter"]],
  ["New line while typing a text", ["⇧Enter"]],
  ["Close, or let go", ["Esc"]],
];

/** @param {import("./desk.js").Desk} desk */
export function keyList(desk) {
  const close = (/** @type {Event} */ event) =>
    /** @type {HTMLElement} */ (event.currentTarget).closest("dialog")?.close();
  return html`<dialog class="keys" aria-label="Keys"
    @click=${(/** @type {Event} */ event) => event.target === event.currentTarget && close(event)}>
    <div class="overhead">
      <h2>Keys</h2>
      <button class="button plain icon" type="button" aria-label="Close" @click=${close}>
        ${icon("close")}
      </button>
    </div>
    <ul>
      ${LIST.map(
        ([name, keys]) =>
          html`<li><span>${name}</span><span>${
            /** @type {string[]} */ (keys).map((key) => html`<kbd>${key}</kbd>`)
          }</span></li>`,
      )}
    </ul>
    <label class="toggle">
      <input type="checkbox" .checked=${desk.letters}
        @change=${(/** @type {Event} */ event) =>
          desk.setLetters(
            /** @type {HTMLInputElement} */ (event.currentTarget).checked,
          )} />
      Use single letters and signs as keys
    </label>
    <p class="quiet small">The arrows, Enter and Escape are keys either way.</p>
  </dialog>`;
}
