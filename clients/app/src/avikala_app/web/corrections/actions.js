// What can be done with what is chosen (14.8), in the panel below the text and
// below "One at a time": the buttons for what is offered, the two while something
// is typed, and after a change the word that it is kept.

import { hint } from "../dock.js";
import { provide } from "../places.js";
import { icon } from "../signs.js";
import { html, nothing } from "../vendor/lit-html/lit-html.js";

/** @typedef {import("../marks/desk.js").Desk} Desk */

/** @param {string} words @param {() => void} run @param {unknown} [mark]
 * @param {string} [look] */
const button = (words, run, mark = nothing, look = "button") =>
  html`<button class=${look} type="button" @click=${run}>${words} ${mark}</button>`;

// What is said of a change just made: that it is kept only once it is.
export const DONE = {
  kept: "The change is kept. It was not checked.",
  back: "Back to what was read: no change of yours is kept there.",
  checking: "The change is kept. Its table is being checked again…",
  holds: "The change is kept. Checked again: the figures add up.",
  fails:
    "The change is kept. Checked again: something in its table still needs a look.",
  // Not of its totals: a table may state none that is recognised.
  checked: "The change is kept. Its table was checked again.",
  unjudged: "The change is kept. Checked again: a total here could not be judged.",
  saving: "Saving the change…",
  unsaved: "The change is not saved yet.",
  // Of an app that keeps nothing and has stopped: there is nowhere to save it.
  ended: "The change is not saved, and cannot be.",
};

/** @param {Desk} desk */
function actions(desk) {
  const at = desk.correcting;
  if (!at) return nothing;
  if (at.editing)
    return html`${button("Save", at.save, hint(desk, "Enter"), "button main")}
      ${button("Leave as it was", at.leave, hint(desk, "Esc"))}
      ${at.lines ? html`<p class="quiet small">Shift + Enter makes a new line.</p>` : nothing}`;
  const { change, row, right } = at.offers;
  const main = at.done ? "button" : "button main";
  // Below the text it is said at the panel's foot, in a place of its own.
  return html`${
    at.done && desk.view !== "side"
      ? html`<p class="done">${DONE[at.done]}</p>`
      : nothing
  }${row?.missing ? button(row.label, at.addRow, hint(desk, "E"), main) : nothing}
  ${
    change
      ? button(
          change.label,
          at.change,
          row?.missing ? nothing : hint(desk, "E"),
          row?.missing ? "button" : main,
        )
      : nothing
  }
  ${right ? button(right, at.right, hint(desk, "A")) : nothing}
  ${
    // A mark for letters may be of the language, not of what was read.
    desk.current?.check === "language_script" && desk.nameLanguage
      ? button("Change the language", desk.nameLanguage)
      : nothing
  }
  <span class="lesser">${lesser(desk)}</span>`;
}

/** What can be done too, less often: beside the others, or on a phone in a menu.
 * @param {Desk} desk */
function lesser(desk) {
  const at = desk.correcting;
  if (!at || at.editing) return nothing;
  const { row, below, undo, redo, takeOut, putBack } = at.offers;
  return html`${row && !row.missing ? button(row.label, at.addRow, nothing, "button plain") : nothing}
  ${below ? button(below.label, at.addBelow, nothing, "button plain") : nothing}
  ${takeOut ? button("Take the row out", at.takeOut, nothing, "button plain") : nothing}
  ${putBack ? button("Put back what was read", at.putBack, nothing, "button plain") : nothing}
  ${
    undo
      ? html`<button class="button plain" type="button" @click=${at.undo}>
        ${icon("undo")} Undo ${hint(desk, "U")}</button>`
      : nothing
  }
  ${
    redo
      ? html`<button class="button plain" type="button" @click=${at.redo}>
        ${icon("redo")} Redo ${hint(desk, "⇧U")}</button>`
      : nothing
  }`;
}

/** After a change, what is said of it and the way on, which stay at the panel's
 * foot. @param {Desk} desk */
function way(desk) {
  const at = desk.correcting;
  if (!at?.done || at.editing || desk.view !== "side") return nothing;
  return html`<div class="way"><p class="done">${DONE[at.done]}</p>
    ${
      desk.marked
        ? button("Next mark", at.next, hint(desk, "J"), "button main next")
        : nothing
    }</div>`;
}

provide("actions", (_, desk) => actions(/** @type {Desk} */ (desk)));
provide("lesser", (_, desk) => lesser(/** @type {Desk} */ (desk)));
provide("way", (_, desk) => way(/** @type {Desk} */ (desk)));
