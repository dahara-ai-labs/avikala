// A figure in the text (the owner, 2026-12-28): its picture, cut from the page's
// picture by its box, at its place in the reading order, with what was not read of
// it. The viewer sizes it and gives it the page's picture, as it does the pages.

import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { kindWord, sentence } from "./words.js";

/** @typedef {import("../types.js").Element} Part */

// A browser that cannot put a picture on the clipboard is offered no copy.
const copies = () =>
  Boolean(globalThis.ClipboardItem && globalThis.navigator?.clipboard?.write);

/** @param {Event} event @param {"save" | "copy"} how @param {Part} element */
function asked(event, how, element) {
  const button = /** @type {HTMLElement} */ (event.currentTarget);
  button.dispatchEvent(
    new CustomEvent("take-picture", {
      bubbles: true,
      detail: { how, element: element.id, button },
    }),
  );
}

/**
 * The ways one picture is taken by itself, shown where the document has a file
 * of its own to cut it from. A press on them is not a choice of the part.
 *
 * @param {Part} element @param {number} page
 * @param {{ picture: number, reached: boolean }} place Which of its page's
 *   pictures it is, and whether Tab reaches its part.
 */
export function ways(element, page, { picture, reached }) {
  /** @param {"save" | "copy"} how @param {string} word */
  const way = (how, word) =>
    html`<button type="button" class="button plain" tabindex=${reached ? "0" : "-1"}
      @click=${(/** @type {Event} */ event) => asked(event, how, element)}><span
        class="word">${word}</span><span class="away"> (picture ${picture} of page ${page})</span></button>`;
  return html`<div class="ways" @click=${(/** @type {Event} */ event) => event.stopPropagation()}>
    ${way("save", "Save as PNG")}${copies() ? way("copy", "Copy") : nothing}
    <span class="said" role="status"></span>
  </div>`;
}

/**
 * @param {Part} element
 * @param {number} page
 * @param {boolean} pictured Whether the page's picture can be shown.
 * @param {{ picture: number, reached: boolean }} [place] Where it can be taken by
 *   itself.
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
