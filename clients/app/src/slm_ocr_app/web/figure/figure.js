// A figure in the text (the owner, 2026-12-28): its picture, cut from the page's
// picture by its box, at its place in the reading order, with what was not read of
// it. The viewer sizes it and gives it the page's picture, as it does the pages.

import { html, nothing } from "../vendor/lit-html/lit-html.js";
import { kindWord, sentence } from "./words.js";

/** @typedef {import("../types.js").Element} Part */

/**
 * @param {Part} element
 * @param {number} page
 * @param {boolean} pictured Whether the page's picture can be shown.
 */
export const figureView = (element, page, pictured) => html`<div class="picture">
  ${
    pictured
      ? html`<div class="crop" .box=${element.box}><img
          alt=${`${kindWord(element)} on page ${page}, cut from the page`} hidden
          draggable="false" /></div>`
      : nothing
  }
  <p class="why">${sentence(element)}</p>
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
