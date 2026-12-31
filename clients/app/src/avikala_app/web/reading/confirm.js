// A question before something is removed for good. It opens with the answer that
// keeps it in focus, and Escape gives that answer.

import { marked } from "../text/marked.js";
import { html, render } from "../vendor/lit-html/lit-html.js";

/**
 * @param {{ head: string, text: string, action: string, keep?: string,
 *   signal?: AbortSignal }} question `signal`: the view that asks is left, and
 *   the question goes unanswered.
 * @returns {Promise<boolean>} Whether it is to be done.
 */
export function confirm({ head, text, action, keep = "Keep it", signal }) {
  // A second press before the question was there asks nothing more.
  if (signal?.aborted || document.querySelector("dialog.ask[open]"))
    return Promise.resolve(false);
  const dialog = document.createElement("dialog");
  dialog.className = "ask";
  dialog.setAttribute("aria-labelledby", "asked");
  render(
    html`<h2 id="asked" dir="auto">${marked(head)}</h2>
      <p>${text}</p>
      <div class="acts">
        <button class="button" type="button" autofocus
          @click=${() => dialog.close()}>${keep}</button>
        <button class="button main" type="button"
          @click=${() => dialog.close("yes")}>${action}</button>
      </div>`,
    dialog,
  );
  document.body.append(dialog);
  dialog.showModal();
  const leave = () => dialog.close();
  signal?.addEventListener("abort", leave);
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      signal?.removeEventListener("abort", leave);
      dialog.remove();
      resolve(dialog.returnValue === "yes");
    });
  });
}
