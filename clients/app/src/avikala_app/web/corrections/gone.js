// What went with a document that was deleted elsewhere while a change of it was
// not saved (14.8): said on whatever page one is, until it is closed.

import { sign } from "../signs.js";
import { marked } from "../text/marked.js";
import { html } from "../vendor/lit-html/lit-html.js";
import { closeWent, wentWith } from "./held.js";

/** @param {() => void} redraw After one of them was closed. */
export const wentNotes = (redraw) =>
  wentWith().map(
    ([id, name]) => html`<div class="unsaved field" data-kind="failed" role="alert">
      ${sign("failed")}
      <p><bdi>${marked(name)}</bdi> was deleted in another window, so what you had
        changed in it was not saved, and is gone.</p>
      <button class="button" type="button" @click=${() => {
        closeWent(id);
        redraw();
      }}>Close</button></div>`,
  );
