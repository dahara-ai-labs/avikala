// A figure in the text (the owner, 2026-12-28): its picture, cut from the page's
// picture by its box, at its place in the reading order, with what was not read of
// it. The viewer sizes it and gives it the page's picture, as it does the pages.

import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { kindWord, sentence } from "./words.js";

/** @typedef {import("../types.js").Element} Part */

const MAKING = "Making it…";

// A browser that cannot put a picture on the clipboard is offered no copy.
const copies = () =>
  Boolean(globalThis.ClipboardItem && globalThis.navigator?.clipboard?.write);

/** @param {Event} event @param {"save" | "copy"} how @param {Part} element */
function asked(event, how, element) {
  event.currentTarget?.dispatchEvent(
    new CustomEvent("take-picture", {
      bubbles: true,
      detail: { how, element: element.id },
    }),
  );
}

/**
 * The ways one picture is taken by itself, shown where the document has a file
 * of its own to cut it from. A press on them is not a choice of the part.
 *
 * @param {Part} element @param {number} page
 * @param {Place} place
 */
export function ways(element, page, { picture, reached, told }) {
  const said = told?.said;
  // A button keeps the room of the longest it says, so that no other moves.
  /** @param {"save" | "copy"} how @param {string} word @param {string} [after] */
  const way = (how, word, after = word) => {
    const making = told?.making(how) ?? false;
    const done = how === "copy" && told?.copied;
    return html`<button type="button" class="button plain" tabindex=${reached ? "0" : "-1"}
      aria-disabled=${making ? "true" : nothing}
      @click=${(/** @type {Event} */ event) => asked(event, how, element)}><span
        class="word" data-also=${after} data-making=${MAKING}><span>${
          making ? MAKING : done ? after : word
        }</span></span><span class="away"> (picture ${picture} of page ${page})</span></button>`;
  };
  return html`<div class="ways" @click=${(/** @type {Event} */ event) => event.stopPropagation()}>
    ${way("save", "Save as PNG")}${copies() ? way("copy", "Copy", "Copied") : nothing}
    <span class=${said?.failed ? "said trouble" : "said away"} role="status">${
      said?.words ?? ""
    }</span>
  </div>`;
}

/**
 * @typedef {object} Place Where one picture is, for the ways it is taken.
 * @property {number} picture Which of its page's pictures it is, from 1.
 * @property {boolean} reached Whether Tab reaches its part.
 * @property {import("./take.js").Told} [told] What is being made of it, and said.
 */

/**
 * @param {Part} element
 * @param {number} page
 * @param {boolean} pictured Whether the page's picture can be shown.
 * @param {Place} [place] Where it can be taken by itself.
 */
export const figureView = (element, page, pictured, place) => html`<div class="picture">
  ${
    pictured
      ? html`<div class="crop" .box=${element.box}><img
          alt=${`${kindWord(element)} on page ${page}, cut from the page`} hidden
          draggable="false" /></div>`
      : nothing
  }
  <p class="why">${sentence(element)}</p>
  ${pictured && place ? ways(element, page, place) : nothing}
</div>`;

/**
 * The pictures of figures in `root`, each with the box of its figure.
 *
 * @param {Element} root
 * @returns {{ image: HTMLImageElement, box: [number, number, number, number] }[]}
 */
export const figures = (root) =>
  [...root.querySelectorAll(".picture .crop")].map((crop) => ({
    image: /** @type {HTMLImageElement} */ (crop.firstElementChild),
    box: /** @type {Element & { box: [number, number, number, number] }} */ (crop).box,
  }));
